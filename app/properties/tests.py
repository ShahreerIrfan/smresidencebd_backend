from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from app.rentals import services
from app.rentals.models import Tenancy

from . import availability
from .models import Building, Room, Seat, Unit

User = get_user_model()


def user(n):
    return User.objects.create_user(email=f"u{n}@example.com", password="pass-12345-x")


def build():
    """A flat (rent 20000) with two rooms: R1 (rent 12000, seats A/B) and R2 (seats C)."""
    b = Building.objects.create(name="B1", address="Mohakhali")
    flat = Unit.objects.create(building=b, floor=1, unit_number="1A", whole_rent=Decimal("20000"))
    r1 = Room.objects.create(unit=flat, room_number="R1", whole_rent=Decimal("12000"))
    r2 = Room.objects.create(unit=flat, room_number="R2")
    sa = Seat.objects.create(room=r1, seat_number="A", rent=Decimal("5000"))
    sb = Seat.objects.create(room=r1, seat_number="B", rent=Decimal("5000"))
    sc = Seat.objects.create(room=r2, seat_number="C", rent=Decimal("4000"))
    return b, flat, r1, r2, sa, sb, sc


class OverlapTests(TestCase):
    def setUp(self):
        self.b, self.flat, self.r1, self.r2, self.sa, self.sb, self.sc = build()

    def rent(self, target, n):
        return services.create_tenancy(user(n), target)

    def test_everything_free_at_first(self):
        for t in (self.flat, self.r1, self.sa, self.sb, self.sc):
            self.assertTrue(availability.is_available(t), t)
        # R2 has no whole rent, so it is only rentable seat by seat.
        self.assertFalse(availability.is_available(self.r2))

    def test_seat_blocks_its_room_and_flat_but_not_sibling_seat(self):
        self.rent(self.sa, 1)
        self.assertFalse(availability.is_available(self.sa))
        self.assertFalse(availability.is_available(self.r1))
        self.assertFalse(availability.is_available(self.flat))
        self.assertTrue(availability.is_available(self.sb))
        self.assertTrue(availability.is_available(self.sc))

    def test_room_blocks_its_seats_and_flat(self):
        self.rent(self.r1, 1)
        self.assertFalse(availability.is_available(self.sa))
        self.assertFalse(availability.is_available(self.sb))
        self.assertFalse(availability.is_available(self.flat))
        self.assertTrue(availability.is_available(self.sc))

    def test_flat_blocks_everything_below(self):
        self.rent(self.flat, 1)
        for t in (self.r1, self.sa, self.sb, self.sc):
            self.assertFalse(availability.is_available(t), t)

    def test_cannot_rent_blocked_place(self):
        self.rent(self.sa, 1)
        with self.assertRaises(ValidationError):
            self.rent(self.r1, 2)
        with self.assertRaises(ValidationError):
            self.rent(self.flat, 3)
        self.assertEqual(Tenancy.objects.count(), 1)

    def test_ended_tenancy_frees_the_place(self):
        t = self.rent(self.sa, 1)
        t.status = "ENDED"
        t.save()
        self.assertTrue(availability.is_available(self.flat))

    def test_maintenance_spreads_down_only(self):
        self.r1.status = "MAINTENANCE"
        self.r1.save()
        self.assertFalse(availability.is_available(self.r1))
        self.assertFalse(availability.is_available(self.sa))
        self.assertTrue(availability.is_available(self.sc))
        self.assertTrue(availability.is_available(self.flat))
        self.flat.status = "MAINTENANCE"
        self.flat.save()
        self.assertFalse(availability.is_available(self.sc))

    def test_inactive_building_closes_everything(self):
        self.b.is_active = False
        self.b.save()
        self.assertFalse(availability.is_available(self.sc))

    def test_rent_snapshot_is_taken_from_the_place(self):
        t = self.rent(self.sa, 1)
        self.sa.rent = Decimal("9999")
        self.sa.save()
        t.refresh_from_db()
        self.assertEqual(t.monthly_rent, Decimal("5000.00"))

    def test_listing_queries_match(self):
        self.rent(self.sa, 1)
        self.assertEqual(set(availability.available_seats()), {self.sb, self.sc})
        self.assertEqual(list(availability.available_rooms()), [])
        self.assertEqual(list(availability.available_flats()), [])


class PublicApiTests(TestCase):
    def setUp(self):
        self.b, self.flat, self.r1, self.r2, self.sa, self.sb, self.sc = build()
        self.c = APIClient()

    def test_list_has_all_three_kinds_cheapest_first(self):
        data = self.c.get("/api/v1/properties/").json()
        self.assertEqual(
            [(o["kind"], o["id"]) for o in data],
            [("seat", self.sc.id), ("seat", self.sa.id), ("seat", self.sb.id),
             ("room", self.r1.id), ("flat", self.flat.id)],
        )

    def test_kind_filter_and_detail(self):
        seats = self.c.get("/api/v1/properties/?kind=seat").json()
        self.assertEqual({o["kind"] for o in seats}, {"seat"})
        d = self.c.get(f"/api/v1/properties/seat/{self.sa.id}/").json()
        self.assertEqual(d["seat_number"], "A")
        self.assertEqual(d["room_number"], "R1")
        self.assertEqual(d["rent"], "5000.00")

    def test_rented_or_unknown_is_404(self):
        services.create_tenancy(user(1), self.flat)
        self.assertEqual(self.c.get(f"/api/v1/properties/seat/{self.sa.id}/").status_code, 404)
        self.assertEqual(self.c.get("/api/v1/properties/boat/1/").status_code, 404)


class LegacyDataMigrationTests(TransactionTestCase):
    """Old Room rows (SEAT / ROOM / FULL_FLAT) become seats / rooms / flat rent."""

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        # Leave the database at the newest schema for whatever runs next.
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_data_moves(self):
        old = [("properties", "0001_initial"), ("rentals", "0001_initial")]
        apps = self.migrate(old)
        Building, Unit, Room = (apps.get_model("properties", n) for n in ("Building", "Unit", "Room"))
        Tenancy = apps.get_model("rentals", "Tenancy")
        U = apps.get_model("accounts", "User")
        b = Building.objects.create(name="Old", address="x")
        unit = Unit.objects.create(building=b, floor=1, unit_number="1")
        seat_room = Room.objects.create(unit=unit, room_number="S", room_type="SEAT", capacity=2, monthly_rent=Decimal("5000"))
        plain = Room.objects.create(unit=unit, room_number="R", room_type="ROOM", capacity=1, monthly_rent=Decimal("9000"))
        flat_room = Room.objects.create(unit=Unit.objects.create(building=b, floor=2, unit_number="2"), room_number="F", room_type="FULL_FLAT", capacity=1, monthly_rent=Decimal("30000"))
        users = [U.objects.create(email=f"m{i}@example.com", mobile=f"0170000000{i}", password="x") for i in range(3)]
        for u, room in zip(users, (seat_room, plain, flat_room)):
            Tenancy.objects.create(resident=u, room=room, start_date=date.today(), monthly_rent=room.monthly_rent, status="ACTIVE")

        apps = self.migrate([("properties", "0004_drop_legacy_room_fields"), ("rentals", "0004_tenancy_target_constraint")])
        Seat = apps.get_model("properties", "Seat")
        Unit = apps.get_model("properties", "Unit")
        Room = apps.get_model("properties", "Room")
        Tenancy = apps.get_model("rentals", "Tenancy")

        self.assertEqual(list(Seat.objects.filter(room__room_number="S").values_list("rent", flat=True)), [Decimal("5000")] * 2)
        self.assertEqual(Room.objects.get(room_number="R").whole_rent, Decimal("9000"))
        self.assertEqual(Unit.objects.get(unit_number="2").whole_rent, Decimal("30000"))
        kinds = sorted(
            "seat" if t.seat_id else "room" if t.room_id else "flat" for t in Tenancy.objects.all()
        )
        self.assertEqual(kinds, ["flat", "room", "seat"])


class ProductionMediaTests(TestCase):
    """With DEBUG off, only property photos are served from /media/."""

    def test_only_property_photos_are_public(self):
        import importlib
        import tempfile
        from pathlib import Path

        from django.test import override_settings
        from django.urls import clear_url_caches

        import core.urls

        with tempfile.TemporaryDirectory() as root, override_settings(
            DEBUG=False, MEDIA_ROOT=root, ROOT_URLCONF="core.urls"
        ):
            (Path(root) / "properties").mkdir()
            (Path(root) / "avatars").mkdir()
            (Path(root) / "properties" / "a.png").write_bytes(b"x")
            (Path(root) / "avatars" / "me.png").write_bytes(b"x")
            importlib.reload(core.urls)
            clear_url_caches()
            try:
                ok = self.client.get("/media/properties/a.png")
                self.assertEqual(ok.status_code, 200)
                ok.close()
                self.assertIn("max-age=86400", ok["Cache-Control"])
                self.assertEqual(self.client.get("/media/avatars/me.png").status_code, 404)
                self.assertEqual(
                    self.client.get("/media/properties/../avatars/me.png").status_code, 404
                )
            finally:
                importlib.reload(core.urls)
                clear_url_caches()


class SeedInventoryTests(TestCase):
    """seed_inventory creates buildings, flats, rooms and seats, all with photos."""

    def test_seed_inventory_creates_objects_with_photos_and_is_idempotent(self):
        import hashlib
        import tempfile
        from io import StringIO

        from django.core.management import call_command
        from django.test import override_settings

        from app.properties.models import Photo

        Building.objects.create(name="Legacy Building", address="Dhaka")

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            out = StringIO()
            call_command("seed_inventory", stdout=out)
            self.assertFalse(Building.objects.filter(name="Legacy Building").exists())
            self.assertEqual(Building.objects.count(), 3)
            self.assertEqual(Unit.objects.count(), 9)
            self.assertEqual(Room.objects.count(), 27)
            self.assertEqual(Seat.objects.count(), 30)
            self.assertEqual(Photo.objects.count(), 39)

            hashes = set()
            for b in Building.objects.all():
                self.assertTrue(b.photos.exists(), f"{b.name} missing photo")
            for u in Unit.objects.all():
                self.assertTrue(u.photos.exists(), f"{u} missing photo")
            for r in Room.objects.all():
                self.assertTrue(r.photos.exists(), f"{r} missing photo")
            for p in Photo.objects.all():
                with p.image.open("rb") as fh:
                    hashes.add(hashlib.md5(fh.read()).hexdigest())
            self.assertEqual(len(hashes), 39)

            out2 = StringIO()
            call_command("seed_inventory", stdout=out2)
            self.assertIn("buildings added: 0, skipped: 3, photos restored: 0", out2.getvalue())

            # Simulate an empty mounted media volume while DB rows already exist.
            sample_photo = Photo.objects.first()
            sample_photo.image.storage.delete(sample_photo.image.name)
            self.assertFalse(sample_photo.image.storage.exists(sample_photo.image.name))

            out3 = StringIO()
            call_command("seed_inventory", stdout=out3)
            self.assertIn("photos restored: 1", out3.getvalue())
            self.assertTrue(sample_photo.image.storage.exists(sample_photo.image.name))

    def test_seed_inventory_skips_objects_without_image(self):
        import tempfile
        from io import StringIO
        from unittest.mock import patch

        from django.core.management import call_command
        from django.test import override_settings

        from app.properties.management.commands import seed_inventory as cmd_mod

        fake_plan = [
            {
                "name": "No Image Building",
                "address": "Dhaka",
                "image": "does-not-exist.webp",
                "flats": [],
            },
            {
                "name": "Valid Building",
                "address": "Dhaka",
                "image": "aloghor.webp",
                "flats": [
                    {
                        "name": "V-101",
                        "floor": 1,
                        "type": "ROOMS",
                        "image": "missing-flat.webp",
                        "description": "No image flat",
                        "rooms": [
                            {"number": "1", "image": "private-room.webp", "rent": Decimal("8000")}
                        ],
                    },
                    {
                        "name": "V-102",
                        "floor": 1,
                        "type": "ROOMS",
                        "image": "south-balcony.webp",
                        "description": "Valid flat",
                        "rooms": [
                            {"number": "1", "image": "missing-room.webp", "rent": Decimal("8000")},
                            {"number": "2", "image": "single-room.webp", "rent": Decimal("8500")},
                        ],
                    },
                ],
            },
        ]

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            with patch.object(cmd_mod, "PLAN", fake_plan):
                call_command("seed_inventory", stdout=StringIO())

            self.assertFalse(Building.objects.filter(name="No Image Building").exists())
            self.assertTrue(Building.objects.filter(name="Valid Building").exists())
            self.assertFalse(Unit.objects.filter(unit_number="V-101").exists())
            self.assertTrue(Unit.objects.filter(unit_number="V-102").exists())
            self.assertFalse(Room.objects.filter(room_number="1").exists())
            self.assertTrue(Room.objects.filter(room_number="2").exists())
