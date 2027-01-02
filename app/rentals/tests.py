from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from app.properties.models import Building, Room, Seat, Unit

from . import services
from .models import Notice, Payment, RentalApplication, RentCharge, Tenancy

User = get_user_model()


def make_room(rent="8000"):
    building = Building.objects.create(name="B1", address="Mohakhali")
    unit = Unit.objects.create(building=building, block="B", floor=2, unit_number="2")
    return Room.objects.create(
        unit=unit,
        room_number="208",
        whole_rent=Decimal(rent),
    )


def make_user(email):
    return User.objects.create_user(email=email, password="pass-12345-x")


class RentMathTests(TestCase):
    def setUp(self):
        self.room = make_room()
        self.user = make_user("a@example.com")
        today = timezone.localdate()
        self.tenancy = Tenancy.objects.create(
            resident=self.user,
            room=self.room,
            start_date=today.replace(day=1),
            monthly_rent=Decimal("8000"),
        )

    def test_charge_generation_is_idempotent(self):
        period = timezone.localdate().replace(day=1)
        self.assertEqual(services.generate_charges(period), 1)
        self.assertEqual(services.generate_charges(period), 0)
        self.assertEqual(RentCharge.objects.count(), 1)

    def test_partial_payment_and_outstanding(self):
        services.generate_charges(timezone.localdate())
        charge = RentCharge.objects.get()
        Payment.objects.create(charge=charge, amount=Decimal("3000"), method="CASH")
        Payment.objects.create(
            charge=charge, amount=Decimal("1000"), method="CASH", status="REJECTED"
        )
        self.assertEqual(services.outstanding(self.tenancy), Decimal("5000"))
        self.assertIn(charge.status, ("PARTIAL", "OVERDUE"))
        Payment.objects.create(charge=charge, amount=Decimal("5000"), method="BKASH")
        charge = RentCharge.objects.get()
        self.assertEqual(charge.status, "PAID")
        self.assertEqual(services.outstanding(self.tenancy), Decimal("0"))

    def test_overdue_when_past_due_and_unpaid(self):
        charge = RentCharge.objects.create(
            tenancy=self.tenancy,
            period=date(2020, 1, 1),
            amount=Decimal("100"),
            due_date=date(2020, 1, 5),
        )
        self.assertEqual(charge.status, "OVERDUE")

    def test_next_due_date_after_all_paid(self):
        services.generate_charges(timezone.localdate())
        charge = RentCharge.objects.get()
        Payment.objects.create(charge=charge, amount=charge.amount, method="CASH")
        due = services.next_due_date(self.tenancy)
        self.assertGreater(due, timezone.localdate() - timedelta(days=1))
        self.assertNotEqual(due.replace(day=1), charge.period)

    def test_same_place_cannot_be_rented_twice(self):
        again = Tenancy(
            resident=make_user("b@example.com"),
            room=self.room,
            start_date=date.today(),
            monthly_rent=Decimal("8000"),
        )
        with self.assertRaises(ValidationError):
            again.full_clean()

    def test_target_is_exactly_one(self):
        none = Tenancy(
            resident=make_user("c@example.com"),
            start_date=date.today(),
            monthly_rent=Decimal("1"),
        )
        with self.assertRaises(ValidationError):
            none.full_clean()

    def test_one_active_tenancy_per_resident(self):
        other_room = Room.objects.create(
            unit=self.room.unit,
            room_number="209",
            whole_rent=Decimal("5000"),
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Tenancy.objects.create(
                resident=self.user,
                room=other_room,
                start_date=date.today(),
                monthly_rent=Decimal("5000"),
            )


class ResidentApiTests(TestCase):
    def setUp(self):
        self.room = make_room()
        self.a = make_user("a@example.com")
        self.b = make_user("b@example.com")
        today = timezone.localdate()
        self.ta = Tenancy.objects.create(
            resident=self.a, room=self.room, start_date=today, monthly_rent=Decimal("8000")
        )
        services.generate_charges(today)
        self.client = APIClient()

    def test_requires_auth(self):
        self.assertEqual(self.client.get("/api/v1/me/dashboard/").status_code, 401)

    def test_dashboard_shape(self):
        Notice.objects.create(title="Hello", body="x", is_published=True)
        self.client.force_authenticate(self.a)
        res = self.client.get("/api/v1/me/dashboard/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["tenancy"]["room_number"], "208")
        self.assertEqual(data["rent"]["outstanding"], "8000.00")
        self.assertEqual(len(data["notices"]), 1)
        self.assertEqual(data["unread_notice_count"], 1)

    def test_dashboard_without_tenancy(self):
        self.client.force_authenticate(self.b)
        data = self.client.get("/api/v1/me/dashboard/").json()
        self.assertIsNone(data["tenancy"])
        self.assertIsNone(data["rent"])

    def test_cannot_see_other_residents_data(self):
        self.client.force_authenticate(self.a)
        created = self.client.post(
            "/api/v1/me/service-requests/", {"title": "Fan broken", "category": "MAINTENANCE"}
        )
        self.assertEqual(created.status_code, 201)
        pk = created.json()["id"]
        self.client.force_authenticate(self.b)
        self.assertEqual(self.client.get(f"/api/v1/me/service-requests/{pk}/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/me/charges/").json()["count"], 0)
        self.assertEqual(self.client.get("/api/v1/me/payments/").json()["count"], 0)

    def test_service_request_needs_tenancy(self):
        self.client.force_authenticate(self.b)
        res = self.client.post("/api/v1/me/service-requests/", {"title": "x"})
        self.assertEqual(res.status_code, 400)

    def test_resident_cannot_set_status(self):
        self.client.force_authenticate(self.a)
        pk = self.client.post(
            "/api/v1/me/service-requests/", {"title": "x", "status": "CLOSED"}
        ).json()["id"]
        self.assertEqual(
            self.client.get(f"/api/v1/me/service-requests/{pk}/").json()["status"], "OPEN"
        )

    def test_notice_scoping_and_read(self):
        other_room = Room.objects.create(
            unit=self.room.unit,
            room_number="300",
            whole_rent=Decimal("5000"),
        )
        mine = Notice.objects.create(
            title="mine", body="x", audience="ROOM", room=self.room, is_published=True
        )
        Notice.objects.create(
            title="theirs", body="x", audience="ROOM", room=other_room, is_published=True
        )
        Notice.objects.create(title="draft", body="x")
        self.client.force_authenticate(self.a)
        titles = [n["title"] for n in self.client.get("/api/v1/me/notices/").json()["results"]]
        self.assertEqual(titles, ["mine"])
        self.assertEqual(
            self.client.post(f"/api/v1/me/notices/{mine.pk}/read/").status_code, 200
        )
        self.assertEqual(self.client.get("/api/v1/me/dashboard/").json()["unread_notice_count"], 0)

    def test_one_open_application(self):
        self.client.force_authenticate(self.b)
        body = {"room_type": "ROOM"}
        self.assertEqual(self.client.post("/api/v1/me/applications/", body).status_code, 201)
        self.assertEqual(self.client.post("/api/v1/me/applications/", body).status_code, 400)
        self.assertEqual(RentalApplication.objects.count(), 1)

    def test_change_password(self):
        self.client.force_authenticate(self.a)
        bad = self.client.post(
            "/api/v1/me/change-password/", {"old_password": "nope", "new_password": "Brand-new-9981"}
        )
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post(
            "/api/v1/me/change-password/",
            {"old_password": "pass-12345-x", "new_password": "Brand-new-9981"},
        )
        self.assertEqual(ok.status_code, 200)
        self.a.refresh_from_db()
        self.assertTrue(self.a.check_password("Brand-new-9981"))

    def test_profile_update(self):
        self.client.force_authenticate(self.a)
        res = self.client.patch(
            "/api/v1/me/profile/", {"full_name": "New Name", "mobile": "01712345678"}, format="json"
        )
        self.assertEqual(res.status_code, 200)
        self.a.refresh_from_db()
        self.assertEqual(self.a.mobile, "+8801712345678")
        self.assertEqual(
            self.client.patch("/api/v1/me/profile/", {"email": "x@y.com"}, format="json").json()["email"],
            "a@example.com",
        )


class PublicPropertiesTests(TestCase):
    def test_rented_rooms_hidden(self):
        room = make_room()
        client = APIClient()
        rooms = [o for o in client.get("/api/v1/properties/").json() if o["kind"] == "room"]
        self.assertEqual(len(rooms), 1)
        Tenancy.objects.create(
            resident=make_user("z@example.com"),
            room=room,
            start_date=date.today(),
            monthly_rent=Decimal("1"),
        )
        self.assertEqual(len(client.get("/api/v1/properties/").json()), 0)


class CustomerMealTests(TestCase):
    """Seat-only meal management with 10:00 PM cutoff for tomorrow."""

    def test_only_seat_resident_eligible_and_10pm_cutoff_enforced(self):
        from datetime import datetime
        from unittest.mock import patch
        from zoneinfo import ZoneInfo

        from django.contrib.auth import get_user_model

        from app.properties.models import FlatType
        from app.rentals.models import Tenancy

        User = get_user_model()
        seat_user = User.objects.create_user(
            email="seat@example.com", password="pass12345", full_name="Seat User"
        )
        room_user = User.objects.create_user(
            email="room@example.com", password="pass12345", full_name="Room User"
        )
        b = Building.objects.create(name="B1", address="Dhaka")
        hostel = Unit.objects.create(
            building=b, unit_number="H1", hostel_name="My Hostel", floor=1, flat_type=FlatType.HOSTEL
        )
        r1 = Room.objects.create(unit=hostel, room_number="1")
        s1 = Seat.objects.create(room=r1, seat_number="1", rent=Decimal("4500"))
        r_flat = Unit.objects.create(
            building=b, unit_number="R1", floor=2, flat_type=FlatType.WHOLE, whole_rent=Decimal("18000")
        )
        r2 = Room.objects.create(unit=r_flat, room_number="1", whole_rent=Decimal("9000"))

        Tenancy.objects.create(
            resident=seat_user, seat=s1, start_date=date(2026, 12, 1), monthly_rent=Decimal("4500")
        )
        Tenancy.objects.create(
            resident=room_user, room=r2, start_date=date(2026, 12, 1), monthly_rent=Decimal("9000")
        )

        tz = ZoneInfo("Asia/Dhaka")
        c = APIClient()

        # Room resident is not eligible
        c.force_authenticate(room_user)
        self.assertEqual(c.get("/api/v1/me/meals/").json()["eligible"], False)
        self.assertEqual(
            c.patch("/api/v1/me/meals/", {"date": "2026-12-31", "count": 2}, format="json").status_code,
            403,
        )

        # Seat resident before 10:00 PM can set tomorrow's meals
        c.force_authenticate(seat_user)
        before_10 = datetime(2026, 12, 30, 21, 30, tzinfo=tz)
        with patch("app.rentals.views.timezone.localtime", return_value=before_10):
            res = c.get("/api/v1/me/meals/?month=2026-12")
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()["eligible"])
            self.assertTrue(res.json()["can_edit_tomorrow"])

            ok = c.patch("/api/v1/me/meals/", {"date": "2026-12-31", "count": 2}, format="json")
            self.assertEqual(ok.status_code, 200, ok.content)
            self.assertEqual(ok.json()["entries"]["2026-12-31"], 2)

            # Today is locked
            bad_today = c.patch("/api/v1/me/meals/", {"date": "2026-12-30", "count": 1}, format="json")
            self.assertEqual(bad_today.status_code, 400)

        # After 10:00 PM, tomorrow is locked, day after tomorrow is editable
        after_10 = datetime(2026, 12, 30, 22, 5, tzinfo=tz)
        with patch("app.rentals.views.timezone.localtime", return_value=after_10):
            bad_tmw = c.patch("/api/v1/me/meals/", {"date": "2026-12-31", "count": 1}, format="json")
            self.assertEqual(bad_tmw.status_code, 400)
            ok_next = c.patch("/api/v1/me/meals/", {"date": "2027-01-01", "count": 1}, format="json")
            self.assertEqual(ok_next.status_code, 200, ok_next.content)

    def test_dashboard_auto_generates_current_month_charge(self):
        from django.contrib.auth import get_user_model
        from app.properties.models import Building, FlatType, Room, Seat, Unit
        from app.rentals.models import Tenancy

        User = get_user_model()
        u = User.objects.create_user(email="auto@example.com", password="pass12345", full_name="Auto")
        b = Building.objects.create(name="Auto Bldg", address="Dhaka")
        h = Unit.objects.create(building=b, unit_number="A1", floor=1, flat_type=FlatType.HOSTEL)
        r = Room.objects.create(unit=h, room_number="1")
        s = Seat.objects.create(
            room=r,
            seat_number="1",
            rent=Decimal("4500"),
            extra_bills=[{"name": "পানি বিল", "amount": "200.00"}],
        )
        Tenancy.objects.create(
            resident=u, seat=s, start_date=timezone.localdate(), monthly_rent=Decimal("4500")
        )

        c = APIClient()
        c.force_authenticate(u)
        res = c.get("/api/v1/me/dashboard/")
        self.assertEqual(res.status_code, 200)
        rent = res.json()["rent"]
        self.assertIn(rent["status"], ("UNPAID", "OVERDUE"))
        self.assertEqual(Decimal(rent["amount"]), Decimal("4700.00"))
        self.assertEqual(Decimal(rent["outstanding"]), Decimal("4700.00"))

    def test_customer_payment_submission_and_admin_approve_or_decline(self):
        from django.contrib.auth import get_user_model
        from app.properties.models import Building, FlatType, Room, Seat, Unit
        from app.rentals.models import Tenancy

        User = get_user_model()
        cust = User.objects.create_user(email="payc@example.com", password="pass12345", full_name="Pay C")
        adm = User.objects.create_user(
            email="paya@example.com", password="pass12345", full_name="Pay A", role="ADMIN"
        )
        b = Building.objects.create(name="Pay Bldg", address="Dhaka")
        h = Unit.objects.create(building=b, unit_number="P1", floor=1, flat_type=FlatType.HOSTEL)
        r = Room.objects.create(unit=h, room_number="1")
        s = Seat.objects.create(room=r, seat_number="1", rent=Decimal("4000"))
        Tenancy.objects.create(resident=cust, seat=s, start_date=timezone.localdate(), monthly_rent=Decimal("4000"))

        c = APIClient()
        c.force_authenticate(cust)
        charge_id = c.get("/api/v1/me/charges/").json()["results"][0]["id"]

        # bKash requires transaction_id
        bad = c.post(
            "/api/v1/me/payments/",
            {"charge": charge_id, "amount": "4000", "method": "BKASH"},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)

        # Valid bKash creates PENDING payment; outstanding stays 4000
        ok = c.post(
            "/api/v1/me/payments/",
            {"charge": charge_id, "amount": "4000", "method": "BKASH", "transaction_id": "TXN123"},
            format="json",
        )
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()["status"], "PENDING")
        pid = ok.json()["id"]
        self.assertEqual(Decimal(c.get("/api/v1/me/dashboard/").json()["rent"]["outstanding"]), Decimal("4000.00"))

        # Admin declines -> still due
        a = APIClient()
        a.force_authenticate(adm)
        rej = a.post(f"/api/v1/admin/payments/{pid}/reject/")
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(rej.json()["status"], "REJECTED")
        self.assertEqual(Decimal(c.get("/api/v1/me/dashboard/").json()["rent"]["outstanding"]), Decimal("4000.00"))

        # Customer submits again, admin confirms -> due becomes 0
        ok2 = c.post(
            "/api/v1/me/payments/",
            {"charge": charge_id, "amount": "4000", "method": "OTHER", "note": "Rocket"},
            format="json",
        )
        self.assertEqual(ok2.status_code, 201)
        pid2 = ok2.json()["id"]
        conf = a.post(f"/api/v1/admin/payments/{pid2}/confirm/")
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["status"], "CONFIRMED")
        self.assertEqual(Decimal(c.get("/api/v1/me/dashboard/").json()["rent"]["outstanding"]), Decimal("0.00"))

        # Admin list with source=customer hides payments the admin recorded
        Payment.objects.create(charge_id=charge_id, amount=Decimal("100"), method="CASH", recorded_by=adm)
        listed = a.get("/api/v1/admin/payments/?source=customer").json()
        self.assertEqual({row["id"] for row in listed["results"]}, {pid, pid2})
        self.assertTrue(listed["results"][0]["target"])
        self.assertEqual(listed["results"][0]["location"], ["Pay Bldg", "ফ্ল্যাট P1", "রুম 1", "সিট 1"])
        bill = listed["results"][0]["bill"]
        self.assertEqual(bill["amount"], "4000.00")
        self.assertEqual(bill["extra_bills_amount"], "0.00")
        self.assertEqual(bill["extra_bills_detail"], [])
        pending = a.get("/api/v1/admin/payments/?source=customer&status=PENDING").json()
        self.assertEqual(pending["count"], 0)

        summary = a.get("/api/v1/admin/payments/summary/?source=customer").json()
        self.assertEqual(summary["CONFIRMED"], {"count": 1, "total": "4000.00"})
        self.assertEqual(summary["REJECTED"], {"count": 1, "total": "4000.00"})
        self.assertEqual(summary["PENDING"], {"count": 0, "total": "0.00"})
        self.assertEqual(c.get("/api/v1/admin/payments/summary/").status_code, 403)

        # Office payment: the admin looks up the customer's dues and records against them
        Tenancy.objects.filter(resident=cust).update(monthly_rent=Decimal("4000"))
        RentCharge.objects.filter(pk=charge_id).update(amount=Decimal("5000"))
        dues = a.get(f"/api/v1/admin/residents/{cust.pk}/dues/").json()
        self.assertEqual(dues["pending_amount"], "0.00")
        self.assertEqual([row["id"] for row in dues["charges"]], [charge_id])
        balance = Decimal(dues["charges"][0]["balance"])

        over = a.post(
            "/api/v1/admin/payments/",
            {"charge": charge_id, "amount": str(balance + 1), "method": "CASH"},
            format="json",
        )
        self.assertEqual(over.status_code, 400)

        paid = a.post(
            "/api/v1/admin/payments/",
            {"charge": charge_id, "amount": str(balance), "method": "CASH"},
            format="json",
        )
        self.assertEqual(paid.status_code, 201, paid.content)
        self.assertEqual(paid.json()["status"], "CONFIRMED")
        self.assertTrue(paid.json()["by_admin"])
        self.assertEqual(c.get(f"/api/v1/admin/residents/{cust.pk}/dues/").status_code, 403)

        # List filters, applied to both the list and the summary
        def ids(query):
            return {row["id"] for row in a.get(f"/api/v1/admin/payments/?{query}").json()["results"]}

        office_id = paid.json()["id"]
        everything = ids("")
        self.assertIn(office_id, ids("source=office"))
        self.assertNotIn(pid, ids("source=office"))
        self.assertEqual(ids("method=BKASH"), {pid})
        self.assertEqual(ids("q=TXN123"), {pid})
        self.assertEqual(ids("q=Pay C"), everything)
        self.assertEqual(ids("q=nobody"), set())
        month = timezone.localdate().strftime("%Y-%m")
        today = timezone.localdate().isoformat()
        self.assertEqual(ids(f"month={month}&from={today}&to={today}"), everything)
        self.assertEqual(ids("month=2000-01"), set())
        self.assertEqual(ids("from=bad"), set())
        only = a.get("/api/v1/admin/payments/summary/?method=BKASH").json()
        self.assertEqual(sum(row["count"] for row in only.values()), 1)
