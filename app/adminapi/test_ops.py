from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from app.properties.models import Building, Room, Seat, Unit
from app.rentals import services
from app.rentals.models import Notice, Payment, RentalApplication, RentCharge, ServiceRequest, Tenancy

User = get_user_model()
B = "/api/v1/admin"


def make(email, role="CUSTOMER"):
    return User.objects.create_user(email=email, password="pass-12345-x", role=role)


class OpsBase(TestCase):
    def setUp(self):
        self.admin = make("admin@example.com", "ADMIN")
        self.c = APIClient()
        self.c.force_authenticate(self.admin)
        b = Building.objects.create(name="B", address="a")
        self.flat = Unit.objects.create(building=b, unit_number="1", whole_rent=Decimal("20000"))
        self.room = Room.objects.create(unit=self.flat, room_number="1", whole_rent=Decimal("9000"))
        self.s1 = Seat.objects.create(room=self.room, seat_number="A", rent=Decimal("4000"))
        self.s2 = Seat.objects.create(room=self.room, seat_number="B", rent=Decimal("4500"))
        self.user = make("r@example.com")


class PermissionTests(OpsBase):
    def test_all_ops_endpoints_are_admin_only(self):
        cust = APIClient()
        cust.force_authenticate(self.user)
        for path in ("applications", "tenancies", "residents", "charges", "payments", "notices", "service-requests"):
            self.assertEqual(APIClient().get(f"{B}/{path}/").status_code, 401, path)
            self.assertEqual(cust.get(f"{B}/{path}/").status_code, 403, path)
            self.assertEqual(self.c.get(f"{B}/{path}/").status_code, 200, path)


class ApplicationFlowTests(OpsBase):
    def test_approve_creates_tenancy_and_blocks_place(self):
        app = RentalApplication.objects.create(applicant=self.user, room_type="SEAT", seat=self.s1)
        res = self.c.post(f"{B}/applications/{app.id}/approve/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["status"], "APPROVED")
        t = Tenancy.objects.get()
        self.assertEqual(t.seat, self.s1)
        self.assertEqual(t.monthly_rent, Decimal("4000.00"))
        again = self.c.post(f"{B}/applications/{app.id}/approve/")
        self.assertEqual(again.status_code, 400)

    def test_approve_preference_needs_a_target_then_accepts_one(self):
        app = RentalApplication.objects.create(applicant=self.user, room_type="SEAT")
        self.assertEqual(self.c.post(f"{B}/applications/{app.id}/approve/").status_code, 400)
        ok = self.c.post(f"{B}/applications/{app.id}/approve/", {"target": {"kind": "seat", "id": self.s2.id}}, format="json")
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(Tenancy.objects.get().seat, self.s2)

    def test_approve_fails_if_place_was_taken(self):
        services.create_tenancy(make("x@example.com"), self.room)
        app = RentalApplication.objects.create(applicant=self.user, room_type="SEAT", seat=self.s1)
        res = self.c.post(f"{B}/applications/{app.id}/approve/")
        self.assertEqual(res.status_code, 400)
        app.refresh_from_db()
        self.assertEqual(app.status, "SUBMITTED")

    def test_reject_keeps_note(self):
        app = RentalApplication.objects.create(applicant=self.user, room_type="ROOM")
        res = self.c.post(f"{B}/applications/{app.id}/reject/", {"admin_note": "Full"}, format="json")
        self.assertEqual(res.json()["status"], "REJECTED")
        self.assertEqual(res.json()["admin_note"], "Full")


class TenancyTests(OpsBase):
    def test_create_edit_end(self):
        res = self.c.post(f"{B}/tenancies/", {
            "resident": self.user.id, "target": {"kind": "seat", "id": self.s1.id},
            "security_deposit": "8000", "due_day": 10,
        }, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        tid = res.json()["id"]
        # a second active tenancy for the same person, or for a blocked place, is refused
        self.assertEqual(self.c.post(f"{B}/tenancies/", {
            "resident": self.user.id, "target": {"kind": "seat", "id": self.s2.id}}, format="json").status_code, 400)
        other = make("o@example.com")
        self.assertEqual(self.c.post(f"{B}/tenancies/", {
            "resident": other.id, "target": {"kind": "room", "id": self.room.id}}, format="json").status_code, 400)
        patched = self.c.patch(f"{B}/tenancies/{tid}/", {"monthly_rent": "4200"}, format="json")
        self.assertEqual(patched.json()["monthly_rent"], "4200.00")
        ended = self.c.post(f"{B}/tenancies/{tid}/end/", {"end_date": str(timezone.localdate())}, format="json")
        self.assertEqual(ended.json()["status"], "ENDED")
        # the room is free again
        ok = self.c.post(f"{B}/tenancies/", {
            "resident": other.id, "target": {"kind": "room", "id": self.room.id}}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)

    def test_residents_list_hides_taken_when_free_only(self):
        services.create_tenancy(self.user, self.s1)
        make("free@example.com")
        data = self.c.get(f"{B}/residents/?free=1&q=example.com").json()["results"]
        self.assertEqual([r["email"] for r in data], ["free@example.com"])
        both = self.c.get(f"{B}/residents/?q=example.com").json()["results"]
        self.assertEqual(len(both), 2)


class BillingTests(OpsBase):
    def test_generate_record_and_reject_payment(self):
        services.create_tenancy(self.user, self.s1, start_date=date(2026, 1, 1))
        gen = self.c.post(f"{B}/charges/generate/", {"month": "2026-03"}, format="json")
        self.assertEqual(gen.json()["created"], 1)
        self.assertEqual(self.c.post(f"{B}/charges/generate/", {"month": "2026-03"}, format="json").json()["created"], 0)
        charge = RentCharge.objects.get()
        listed = self.c.get(f"{B}/charges/?month=2026-03").json()["results"]
        self.assertEqual(listed[0]["balance"], "4000.00")
        pay = self.c.post(f"{B}/payments/", {"charge": charge.id, "amount": "1500", "method": "CASH"}, format="json")
        self.assertEqual(pay.status_code, 201, pay.content)
        self.assertEqual(pay.json()["status"], "CONFIRMED")
        self.assertEqual(self.c.get(f"{B}/charges/?month=2026-03").json()["results"][0]["balance"], "2500.00")
        rejected = self.c.post(f"{B}/payments/{pay.json()['id']}/reject/")
        self.assertEqual(rejected.json()["status"], "REJECTED")
        self.assertEqual(self.c.get(f"{B}/charges/?month=2026-03").json()["results"][0]["balance"], "4000.00")
        self.assertEqual(Payment.objects.get().recorded_by, self.admin)

    def test_bad_month(self):
        self.assertEqual(self.c.post(f"{B}/charges/generate/", {"month": "nope"}, format="json").status_code, 400)


class NoticeAndRequestTests(OpsBase):
    def test_notice_publish_and_audience_rules(self):
        bad = self.c.post(f"{B}/notices/", {"title": "t", "body": "b", "audience": "BUILDING"}, format="json")
        self.assertEqual(bad.status_code, 400)
        ok = self.c.post(f"{B}/notices/", {"title": "t", "body": "b", "audience": "ALL", "is_published": True}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertIsNotNone(ok.json()["published_at"])
        self.assertEqual(Notice.objects.get().created_by, self.admin)

    def test_service_request_status_update_only(self):
        sr = ServiceRequest.objects.create(resident=self.user, title="Tap", description="leaks")
        res = self.c.patch(f"{B}/service-requests/{sr.id}/", {"status": "RESOLVED", "admin_note": "Fixed", "title": "hack"}, format="json")
        self.assertEqual(res.status_code, 200)
        sr.refresh_from_db()
        self.assertEqual((sr.status, sr.admin_note, sr.title), ("RESOLVED", "Fixed", "Tap"))


class MealHostelsTests(OpsBase):
    def test_meal_hostels_lists_only_hostel_flats_with_counts(self):
        from app.properties.models import Building, FlatType, Room, Seat, Unit
        from app.rentals.models import Tenancy

        building = Building.objects.create(name="Test Building", address="Dhaka")
        hostel = Unit.objects.create(
            building=building,
            unit_number="H-1",
            hostel_name="Green Hostel",
            floor=1,
            flat_type=FlatType.HOSTEL,
        )
        Unit.objects.create(
            building=building,
            unit_number="W-1",
            floor=2,
            flat_type=FlatType.WHOLE,
            whole_rent=Decimal("20000"),
        )
        room = Room.objects.create(unit=hostel, room_number="1")
        s1 = Seat.objects.create(room=room, seat_number="1", rent=Decimal("4500"))
        Seat.objects.create(room=room, seat_number="2", rent=Decimal("4500"))
        Tenancy.objects.create(resident=self.user, seat=s1, start_date=date(2026, 1, 1), monthly_rent=Decimal("4500"))

        res = self.c.get(f"{B}/meals/hostels/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["hostel_name"], "Green Hostel")
        self.assertEqual(data[0]["room_count"], 1)
        self.assertEqual(data[0]["seat_count"], 2)
        self.assertEqual(data[0]["occupied_seats"], 1)

        self.c.force_authenticate(self.user)
        self.assertEqual(self.c.get(f"{B}/meals/hostels/").status_code, 403)

    def test_meal_sheet_get_and_patch_price_and_entries(self):
        from app.properties.models import Building, FlatType, Room, Seat, Unit
        from app.rentals.models import Tenancy

        building = Building.objects.create(name="Meal Bldg", address="Dhaka")
        hostel = Unit.objects.create(
            building=building,
            unit_number="M-1",
            hostel_name="Dhaka Hostel",
            floor=1,
            flat_type=FlatType.HOSTEL,
        )
        room = Room.objects.create(unit=hostel, room_number="1")
        s1 = Seat.objects.create(room=room, seat_number="1", rent=Decimal("4500"))
        Tenancy.objects.create(
            resident=self.user,
            seat=s1,
            start_date=date(2026, 12, 1),
            monthly_rent=Decimal("4500"),
        )

        res = self.c.get(f"{B}/meals/hostels/{hostel.id}/?month=2026-12")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(len(body["dates"]), 31)
        self.assertEqual(len(body["members"]), 1)
        self.assertEqual(body["members"][0]["id"], self.user.id)

        patch = self.c.patch(
            f"{B}/meals/hostels/{hostel.id}/",
            {
                "month": "2026-12",
                "meal_price": "65.00",
                "entries": [
                    {"resident_id": self.user.id, "date": "2026-12-02", "count": 2},
                ],
            },
            format="json",
        )
        self.assertEqual(patch.status_code, 200, patch.content)
        pbody = patch.json()
        self.assertEqual(pbody["meal_price"], "65.00")
        self.assertEqual(pbody["entries"][str(self.user.id)]["2026-12-02"], 2)


class AdvanceAndExtraBillsTests(OpsBase):
    def test_advance_covers_base_rent_only_and_charges_extra_bills_on_moveout_month(self):
        from app.properties.models import Building, FlatType, Room, Seat, Unit

        b = Building.objects.create(name="Adv Bldg", address="Dhaka")
        h = Unit.objects.create(
            building=b, unit_number="A-1", floor=1, flat_type=FlatType.HOSTEL
        )
        r = Room.objects.create(unit=h, room_number="1")
        seat = Seat.objects.create(
            room=r,
            seat_number="1",
            rent=Decimal("5000"),
            extra_bills=[
                {"name": "কারেন্ট বিল", "amount": "500.00"},
                {"name": "পানি বিল", "amount": "200.00"},
            ],
        )

        res = self.c.post(
            f"{B}/tenancies/",
            {
                "resident": self.user.id,
                "target": {"kind": "seat", "id": seat.id},
                "start_date": "2027-01-01",
                "advance_months": 1,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        tid = res.json()["id"]
        self.assertEqual(res.json()["due_day"], 10)
        self.assertEqual(res.json()["advance_months"], 1)
        self.assertEqual(res.json()["advance_remaining"], 1)

        # Normal month charge = base rent (5000) + extra bills (700) = 5700, due on 10th
        self.c.post(f"{B}/charges/generate/", {"month": "2027-01"}, format="json")
        c1 = self.c.get(f"{B}/charges/?tenancy={tid}&month=2027-01").json()["results"][0]
        self.assertEqual(Decimal(c1["amount"]), Decimal("5700.00"))
        self.assertEqual(c1["due_date"], "2027-01-10")

        # Move-out month: apply advance -> base rent becomes 0, extra bills (700) still charged!
        adv = self.c.post(
            f"{B}/tenancies/{tid}/apply-advance/",
            {"month": "2027-02"},
            format="json",
        )
        self.assertEqual(adv.status_code, 200, adv.content)
        self.assertEqual(adv.json()["advance_remaining"], 0)
        c2 = self.c.get(f"{B}/charges/?tenancy={tid}&month=2027-02").json()["results"][0]
        self.assertTrue(c2["advance_covered"])
        self.assertEqual(Decimal(c2["base_rent"]), Decimal("0.00"))
        self.assertEqual(Decimal(c2["extra_bills_amount"]), Decimal("700.00"))
        self.assertEqual(Decimal(c2["amount"]), Decimal("700.00"))
