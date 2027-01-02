import io
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient

from app.properties.models import Amenity, Building, Room, Seat, Unit
from app.rentals import services
from app.rentals.models import Payment, RentalApplication, RentCharge

User = get_user_model()
BASE = "/api/v1/admin"


def make(email, role="CUSTOMER"):
    return User.objects.create_user(email=email, password="pass-12345-x", role=role)


class AdminApiTestBase(TestCase):
    def setUp(self):
        self.admin = make("admin@example.com", "ADMIN")
        self.customer = make("c@example.com")
        self.c = APIClient()
        self.c.force_authenticate(self.admin)


class PermissionTests(AdminApiTestBase):
    def test_only_admins(self):
        for path in ("/overview/", "/buildings/", "/flats/", "/seats/", "/amenities/"):
            anon = APIClient().get(BASE + path)
            self.assertEqual(anon.status_code, 401, path)
            cust = APIClient()
            cust.force_authenticate(self.customer)
            self.assertEqual(cust.get(BASE + path).status_code, 403, path)
            self.assertEqual(self.c.get(BASE + path).status_code, 200, path)

    def test_customer_cannot_write(self):
        cust = APIClient()
        cust.force_authenticate(self.customer)
        res = cust.post(BASE + "/buildings/", {"name": "X", "address": "y"}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_admin_cannot_use_resident_endpoints(self):
        self.assertEqual(self.c.get("/api/v1/me/dashboard/").status_code, 403)
        cust = APIClient()
        cust.force_authenticate(self.customer)
        self.assertEqual(cust.get("/api/v1/me/dashboard/").status_code, 200)


class InventoryCrudTests(AdminApiTestBase):
    def test_build_the_hierarchy(self):
        wifi = Amenity.objects.create(name="Wi-Fi")
        b = self.c.post(BASE + "/buildings/", {
            "name": "Tower 1", "address": "Mohakhali", "landmark": "Near BRAC", "map_lat": "23.7781",
            "map_lng": "90.4000", "total_floors": 8, "amenities": [wifi.id],
        }, format="json")
        self.assertEqual(b.status_code, 201, b.content)
        flat = self.c.post(BASE + "/flats/", {
            "building": b.json()["id"], "floor": 3, "unit_number": "3A", "bedrooms": 3,
            "whole_rent": "25000.00",
        }, format="json")
        self.assertEqual(flat.status_code, 201, flat.content)
        room = self.c.post(BASE + "/rooms/", {
            "unit": flat.json()["id"], "room_number": "R1", "attached_bath": True,
        }, format="json")
        self.assertEqual(room.status_code, 201, room.content)
        seat = self.c.post(BASE + "/seats/", {
            "room": room.json()["id"], "seat_number": "1", "rent": "5000",
        }, format="json")
        self.assertEqual(seat.status_code, 201, seat.content)
        dup = self.c.post(BASE + "/seats/", {"room": room.json()["id"], "seat_number": "1", "rent": "1"}, format="json")
        self.assertEqual(dup.status_code, 400)

    def test_map_needs_both_coordinates(self):
        res = self.c.post(BASE + "/buildings/", {"name": "X", "address": "y", "map_lat": "23.1"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_edit_rent_inline(self):
        b = Building.objects.create(name="B", address="a")
        flat = Unit.objects.create(building=b, unit_number="1")
        room = Room.objects.create(unit=flat, room_number="1")
        seat = Seat.objects.create(room=room, seat_number="1", rent=Decimal("4000"))
        res = self.c.patch(f"{BASE}/seats/{seat.id}/", {"rent": "4500"}, format="json")
        self.assertEqual(res.status_code, 200)
        seat.refresh_from_db()
        self.assertEqual(seat.rent, Decimal("4500"))

    def test_photo_upload_needs_one_owner_and_single_cover(self):
        b = Building.objects.create(name="B", address="a")
        buf = io.BytesIO()
        Image.new("RGB", (2, 2), "white").save(buf, "PNG")
        png = buf.getvalue()
        def upload(**extra):
            return self.c.post(BASE + "/photos/", {
                "image": SimpleUploadedFile("a.png", png, content_type="image/png"), **extra,
            }, format="multipart")
        self.assertEqual(upload().status_code, 400)
        one = upload(building=b.id, is_cover="true")
        self.assertEqual(one.status_code, 201, one.content)
        two = upload(building=b.id, is_cover="true")
        self.assertEqual(two.status_code, 201)
        covers = b.photos.filter(is_cover=True)
        self.assertEqual(covers.count(), 1)
        self.assertEqual(covers.get().pk, two.json()["id"])


class QuickCreateTests(AdminApiTestBase):
    def setUp(self):
        super().setUp()
        self.b = Building.objects.create(name="B", address="a")

    def payload(self, **over):
        data = {
            "building": self.b.id, "floor": 2, "unit_number": "2B", "whole_rent": "20000", "flat_type": "HOSTEL",
            "rooms": [
                {"room_number": "1", "whole_rent": "11000", "seats": [
                    {"seat_number": "A", "rent": "5000"}, {"seat_number": "B", "rent": "5000"}]},
                {"room_number": "2", "seats": [{"seat_number": "C", "rent": "4000"}]},
            ],
        }
        data.update(over)
        return data

    def test_creates_everything(self):
        res = self.c.post(BASE + "/flats/quick-create/", self.payload(), format="json")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual((Unit.objects.count(), Room.objects.count(), Seat.objects.count()), (1, 2, 3))
        self.assertEqual(len(res.json()["rooms"]), 2)

    def test_flat_type_rules(self):
        url = BASE + "/flats/quick-create/"
        whole = {"building": self.b.id, "unit_number": "W1", "flat_type": "WHOLE"}
        self.assertEqual(self.c.post(url, whole, format="json").status_code, 400)  # no rent
        self.assertEqual(
            self.c.post(url, {**whole, "whole_rent": "9000"}, format="json").status_code, 201
        )
        rooms = {"building": self.b.id, "unit_number": "H1", "flat_type": "HOSTEL", "rooms": [{"room_number": "1", "seats": [{"seat_number": "A", "rent": "3000"}]}]}
        self.assertEqual(self.c.post(url, {"building": self.b.id, "unit_number": "R1", "flat_type": "ROOMS"}, format="json").status_code, 400)
        # HOSTEL with seats succeeds
        self.assertEqual(self.c.post(url, rooms, format="json").status_code, 201)
        # verify HOSTEL and WHOLE
        self.assertEqual(
            sorted(Unit.objects.values_list("flat_type", flat=True)), ["HOSTEL", "WHOLE"]
        )

    def test_atomic_on_failure(self):
        bad = self.payload(rooms=[
            {"room_number": "1", "seats": [{"seat_number": "A", "rent": "5000"}, {"seat_number": "A", "rent": "5"}]},
        ])
        res = self.c.post(BASE + "/flats/quick-create/", bad, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Unit.objects.count(), 0)

    def test_duplicate_flat_rejected(self):
        self.c.post(BASE + "/flats/quick-create/", self.payload(), format="json")
        again = self.c.post(BASE + "/flats/quick-create/", self.payload(), format="json")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(Unit.objects.count(), 1)


class TreeAndDeleteTests(AdminApiTestBase):
    def setUp(self):
        super().setUp()
        self.b = Building.objects.create(name="B", address="a")
        self.flat = Unit.objects.create(building=self.b, unit_number="1", whole_rent=Decimal("20000"))
        self.room = Room.objects.create(unit=self.flat, room_number="1", whole_rent=Decimal("9000"))
        self.s1 = Seat.objects.create(room=self.room, seat_number="A", rent=Decimal("4000"))
        self.s2 = Seat.objects.create(room=self.room, seat_number="B", rent=Decimal("4000"))

    def tree(self):
        flat = self.c.get(f"{BASE}/buildings/{self.b.id}/tree/").json()["flats"][0]
        return flat, flat["rooms"][0], flat["rooms"][0]["seats"]

    def test_tree_shows_occupant_and_availability(self):
        flat, room, seats = self.tree()
        self.assertTrue(flat["available"] and room["available"] and seats[0]["available"])
        services.create_tenancy(make("t@example.com"), self.s1)
        flat, room, seats = self.tree()
        self.assertFalse(flat["available"])
        self.assertFalse(room["available"])
        self.assertEqual(seats[0]["occupant"]["name"], "t@example.com")
        self.assertFalse(seats[0]["available"])
        self.assertTrue(seats[1]["available"])

    def test_delete_blocked_by_tenancy_history(self):
        services.create_tenancy(make("t@example.com"), self.s1)
        res = self.c.delete(f"{BASE}/flats/{self.flat.id}/")
        self.assertEqual(res.status_code, 409)
        self.assertTrue(Unit.objects.filter(pk=self.flat.pk).exists())
        free = self.c.delete(f"{BASE}/seats/{self.s2.id}/")
        self.assertEqual(free.status_code, 204)


class OverviewTests(AdminApiTestBase):
    def test_counts_and_income(self):
        b = Building.objects.create(name="B", address="a")
        flat = Unit.objects.create(building=b, unit_number="1", whole_rent=Decimal("20000"))
        room = Room.objects.create(unit=flat, room_number="1")
        seat = Seat.objects.create(room=room, seat_number="A", rent=Decimal("4000"))
        customer = make("t@example.com")
        services.create_tenancy(customer, seat)
        other = make("o@example.com")
        RentalApplication.objects.create(applicant=other, room_type="FULL_FLAT", flat=flat)
        data = self.c.get(BASE + "/overview/").json()
        self.assertEqual(data["totals"], {"buildings": 1, "flats": 1, "rooms": 1, "seats": 1})
        self.assertEqual(data["rented"]["seat"], 1)
        self.assertEqual(Decimal(str(data["monthly_income"])), Decimal("4000"))
        self.assertEqual(data["available"], {"seat": 0, "room": 0, "flat": 0})
        self.assertEqual(data["pending_applications"], 1)

    def test_occupancy_map(self):
        b = Building.objects.create(name="B", address="a")
        flat = Unit.objects.create(building=b, unit_number="1")
        room = Room.objects.create(unit=flat, room_number="1")
        taken = Seat.objects.create(room=room, seat_number="1", rent=Decimal("4000"))
        Seat.objects.create(room=room, seat_number="2", rent=Decimal("4000"))
        services.create_tenancy(make("x@example.com"), taken)
        data = self.c.get(BASE + "/occupancy/").json()
        seats = data[0]["flats"][0]["rooms"][0]["seats"]
        self.assertEqual(data[0]["name"], "B")
        self.assertEqual([bool(x["occupant"]) for x in seats], [True, False])
        self.assertEqual(seats[0]["occupant"]["due"], "4000.00")
        Payment.objects.create(charge=RentCharge.objects.get(), amount=Decimal("4000"), method="CASH")
        data = self.c.get(BASE + "/occupancy/").json()
        self.assertEqual(data[0]["flats"][0]["rooms"][0]["seats"][0]["occupant"]["due"], "0.00")
        self.assertEqual(APIClient().get(BASE + "/occupancy/").status_code, 401)

    def test_month_finance(self):
        b = Building.objects.create(name="B", address="a")
        flat = Unit.objects.create(building=b, unit_number="1")
        room = Room.objects.create(unit=flat, room_number="1")
        for i, email in enumerate(["x@example.com", "y@example.com"], 1):
            seat = Seat.objects.create(room=room, seat_number=str(i), rent=Decimal("4000"))
            services.create_tenancy(make(email), seat)
        # Loading the dashboard bills every active tenancy, once
        self.c.get(BASE + "/overview/")
        self.assertEqual(RentCharge.objects.count(), 2)
        first, second = RentCharge.objects.order_by("tenancy__seat__seat_number")
        Payment.objects.create(charge=first, amount=first.amount, method="CASH")
        Payment.objects.create(charge=second, amount=Decimal("1000"), method="BKASH", status="PENDING")

        money = self.c.get(BASE + "/overview/").json()["finance"]
        self.assertEqual(RentCharge.objects.count(), 2)
        self.assertEqual(money["expected"], "8000.00")
        self.assertEqual(money["collected"], "4000.00")
        self.assertEqual(money["due"], "4000.00")
        self.assertEqual(money["pending"], "1000.00")
        self.assertEqual((money["bills"], money["paid_bills"], money["owing_count"]), (2, 1, 1))
        self.assertEqual(money["by_kind"]["SEAT"], {"expected": "8000.00", "collected": "4000.00"})
        self.assertEqual(money["top_dues"][0]["due"], "4000.00")
        self.assertEqual(money["top_dues"][0]["location"][-1], "সিট 2")

    def test_approve_application_creates_tenancy(self):
        b = Building.objects.create(name="B", address="a")
        flat = Unit.objects.create(building=b, unit_number="1", whole_rent=Decimal("20000"))
        app = RentalApplication.objects.create(
            applicant=make("t@example.com"), room_type="FULL_FLAT", flat=flat,
            desired_move_in=date(2027, 1, 1),
        )
        services.approve_application(app, self.admin)
        app.refresh_from_db()
        self.assertEqual(app.status, "APPROVED")
        self.assertEqual(app.applicant.tenancies.get().flat, flat)


class BuildingCountsTests(AdminApiTestBase):
    def test_list_has_counts_and_edit_name(self):
        b = Building.objects.create(name="B1", address="x", area="y")
        flat = Unit.objects.create(building=b, unit_number="1")
        room = Room.objects.create(unit=flat, room_number="1")
        Seat.objects.create(room=room, seat_number="1", rent=Decimal("1000"))
        row = self.c.get(BASE + "/buildings/").json()
        row = row["results"][0] if isinstance(row, dict) else row[0]
        self.assertEqual((row["flat_count"], row["room_count"], row["seat_count"]), (1, 1, 1))
        res = self.c.patch(f"{BASE}/buildings/{b.id}/", {"name": "Renamed"}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["name"], "Renamed")
        self.assertEqual(res.json()["seat_count"], 1)
