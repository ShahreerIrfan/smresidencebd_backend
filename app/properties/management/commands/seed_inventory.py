"""Add sample buildings, flats, rooms and seats, every one with a photo.

Safe to run more than once: a building that already exists (by name) is left
alone. Run it on purpose, e.g. `python manage.py seed_inventory`.
Seats have no photo of their own, so they are only created inside rooms that do.
"""

from decimal import Decimal
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from app.properties.models import Building, FlatType, Photo, Room, Seat, Unit

IMAGES = Path(__file__).resolve().parents[2] / "seed_images"

D = Decimal

PLAN = [
    {
        "name": "Krishnachura Residence",
        "address": "মহাখালী, ঢাকা",
        "image": "krishnachura-residence.webp",
        "flats": [
            {
                "name": "A-101", "floor": 1, "type": FlatType.HOSTEL,
                "image": "apartment-courtyard.webp",
                "description": "সিট ভিত্তিক হোস্টেল ফ্ল্যাট, ছাত্র-ছাত্রীদের জন্য উপযোগী।",
                "rooms": [
                    {"number": "1", "image": "shared-seat.webp", "seats": ["1", "2", "3"], "seat_rent": D("4500")},
                    {"number": "2", "image": "shared-seat.webp", "seats": ["1", "2", "3"], "seat_rent": D("4500")},
                ],
            },
            {
                "name": "A-201", "floor": 2, "type": FlatType.ROOMS,
                "image": "south-balcony.webp",
                "description": "দক্ষিণ বারান্দাসহ ফ্ল্যাট, প্রতিটি রুম আলাদা ভাড়া হয়।",
                "rooms": [
                    {"number": "1", "image": "private-room.webp", "rent": D("9000")},
                    {"number": "2", "image": "private-room.webp", "rent": D("9500")},
                ],
            },
            {
                "name": "A-301", "floor": 3, "type": FlatType.WHOLE,
                "image": "full-flat.webp", "rent": D("28000"),
                "description": "পরিবারের জন্য পুরো ফ্ল্যাট।",
            },
        ],
    },
    {
        "name": "Aloghor",
        "address": "মহাখালী, ঢাকা",
        "image": "aloghor.webp",
        "flats": [
            {
                "name": "B-101", "floor": 1, "type": FlatType.HOSTEL,
                "image": "apartment-courtyard.webp",
                "description": "খোলামেলা হোস্টেল ফ্ল্যাট।",
                "rooms": [
                    {"number": "1", "image": "shared-seat.webp", "seats": ["1", "2", "3", "4"], "seat_rent": D("4000")},
                    {"number": "2", "image": "shared-seat.webp", "seats": ["1", "2", "3", "4"], "seat_rent": D("4000")},
                ],
            },
            {
                "name": "B-201", "floor": 2, "type": FlatType.WHOLE,
                "image": "full-flat.webp", "rent": D("25000"),
                "description": "পুরো ফ্ল্যাট, আলো-বাতাসপূর্ণ।",
            },
        ],
    },
]


def add_photo(owner: dict, filename: str, caption: str) -> None:
    path = IMAGES / filename
    photo = Photo(caption=caption, is_cover=True, **owner)
    photo.image.save(filename, ContentFile(path.read_bytes()), save=False)
    photo.save()


class Command(BaseCommand):
    help = "Add sample buildings, flats, rooms and seats, all with photos."

    @transaction.atomic
    def handle(self, *args, **opts):
        made = skipped = 0
        for b in PLAN:
            if Building.objects.filter(name=b["name"]).exists():
                skipped += 1
                self.stdout.write(f"skip (exists): {b['name']}")
                continue
            building = Building.objects.create(name=b["name"], address=b["address"])
            add_photo({"building": building}, b["image"], b["name"])
            for f in b["flats"]:
                flat = Unit.objects.create(
                    building=building, unit_number=f["name"], floor=f["floor"],
                    flat_type=f["type"], description=f["description"],
                    whole_rent=f.get("rent"),
                )
                add_photo({"unit": flat}, f["image"], f"ফ্ল্যাট {f['name']}")
                for r in f.get("rooms", []):
                    room = Room.objects.create(
                        unit=flat, room_number=r["number"], whole_rent=r.get("rent")
                    )
                    add_photo({"room": room}, r["image"], f"রুম {r['number']}")
                    for n in r.get("seats", []):
                        Seat.objects.create(room=room, seat_number=n, rent=r["seat_rent"])
            made += 1
        self.stdout.write(self.style.SUCCESS(f"buildings added: {made}, skipped: {skipped}"))
