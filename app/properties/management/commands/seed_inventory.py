"""Seed 3 buildings, 9 flats, 27 rooms and seats, every one with a unique photo.

Safe to run more than once: if the buildings in PLAN already exist, they are
skipped. Pass `--reset` (or run when none of the current PLAN buildings exist
yet) to clear existing inventory first.
Seats have no photo of their own, so they are only created inside rooms that do.
"""

from decimal import Decimal
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from app.properties.models import Building, FlatType, Furnishing, Photo, Room, Seat, Unit

IMAGES = Path(__file__).resolve().parents[2] / "seed_images"

D = Decimal

PLAN = [
    {
        "name": "Greenview Residence",
        "address": "রোড ৪, মহাখালী, ঢাকা",
        "area": "মহাখালী",
        "landmark": "তিতুমীর কলেজের কাছে",
        "total_floors": 5,
        "description": "নিরিবিলি পরিবেশে আধুনিক সুযোগ-সুবিধাসম্পন্ন আবাসিক ভবন।",
        "image": "building-1.webp",
        "flats": [
            {
                "name": "G-101", "floor": 1, "type": FlatType.HOSTEL,
                "image": "flat-1-1.webp",
                "size_sqft": 1050, "bedrooms": 3, "bathrooms": 2, "balconies": 1,
                "furnishing": Furnishing.SEMI,
                "description": "ছাত্র ও চাকরিজীবীদের জন্য নিরাপদ সিট ভিত্তিক হোস্টেল ফ্ল্যাট।",
                "rooms": [
                    {
                        "number": "1", "image": "room-1-1-1.webp",
                        "size_sqft": 180, "attached_bath": True, "furnishing": Furnishing.SEMI,
                        "seats": ["1", "2", "3"], "seat_rent": D("4500"),
                    },
                    {
                        "number": "2", "image": "room-1-1-2.webp",
                        "size_sqft": 175, "balcony": True, "furnishing": Furnishing.SEMI,
                        "seats": ["1", "2", "3"], "seat_rent": D("4600"),
                    },
                    {
                        "number": "3", "image": "room-1-1-3.webp",
                        "size_sqft": 195, "attached_bath": True, "balcony": True, "furnishing": Furnishing.SEMI,
                        "seats": ["1", "2", "3", "4"], "seat_rent": D("4300"),
                    },
                ],
            },
            {
                "name": "G-201", "floor": 2, "type": FlatType.ROOMS,
                "image": "flat-1-2.webp",
                "size_sqft": 1250, "bedrooms": 3, "bathrooms": 2, "balconies": 2,
                "furnishing": Furnishing.SEMI,
                "description": "তিন রুমের ফ্ল্যাট, প্রতিটি রুম আলাদা ভাড়া হয়।",
                "rooms": [
                    {
                        "number": "1", "image": "room-1-2-1.webp", "rent": D("9200"),
                        "size_sqft": 200, "attached_bath": True, "balcony": True,
                        "furnishing": Furnishing.SEMI,
                    },
                    {
                        "number": "2", "image": "room-1-2-2.webp", "rent": D("8800"),
                        "size_sqft": 180, "balcony": True, "furnishing": Furnishing.SEMI,
                    },
                    {
                        "number": "3", "image": "room-1-2-3.webp", "rent": D("10200"),
                        "size_sqft": 215, "attached_bath": True, "ac": True,
                        "furnishing": Furnishing.FULL,
                    },
                ],
            },
            {
                "name": "G-301", "floor": 3, "type": FlatType.WHOLE,
                "image": "flat-1-3.webp", "rent": D("28000"),
                "size_sqft": 1350, "bedrooms": 3, "bathrooms": 2, "balconies": 2,
                "furnishing": Furnishing.SEMI,
                "description": "পরিবারের জন্য তিন বেডরুমের সম্পূর্ণ ফ্ল্যাট।",
                "rooms": [
                    {"number": "1", "image": "room-1-3-1.webp", "size_sqft": 210, "attached_bath": True},
                    {"number": "2", "image": "room-1-3-2.webp", "size_sqft": 190, "balcony": True},
                    {"number": "3", "image": "room-1-3-3.webp", "size_sqft": 185},
                ],
            },
        ],
    },
    {
        "name": "Banani Crest",
        "address": "ব্লক বি, রোড ৭, বনানী, ঢাকা",
        "area": "বনানী",
        "landmark": "বনানী বাজারের পাশে",
        "total_floors": 6,
        "description": "লিফট ও সার্বক্ষণিক নিরাপত্তাসহ আধুনিক অ্যাপার্টমেন্ট ভবন।",
        "image": "building-2.webp",
        "flats": [
            {
                "name": "B-101", "floor": 1, "type": FlatType.HOSTEL,
                "image": "flat-2-1.webp",
                "size_sqft": 1100, "bedrooms": 3, "bathrooms": 2, "balconies": 1,
                "furnishing": Furnishing.FULL,
                "description": "ফার্নিশড হোস্টেল ফ্ল্যাট, ওয়াইফাই ও জেনারেটর সুবিধাসহ।",
                "rooms": [
                    {
                        "number": "1", "image": "room-2-1-1.webp",
                        "size_sqft": 190, "attached_bath": True, "ac": True,
                        "furnishing": Furnishing.FULL,
                        "seats": ["1", "2", "3"], "seat_rent": D("5200"),
                    },
                    {
                        "number": "2", "image": "room-2-1-2.webp",
                        "size_sqft": 185, "balcony": True, "furnishing": Furnishing.FULL,
                        "seats": ["1", "2", "3"], "seat_rent": D("5000"),
                    },
                    {
                        "number": "3", "image": "room-2-1-3.webp",
                        "size_sqft": 200, "attached_bath": True, "furnishing": Furnishing.FULL,
                        "seats": ["1", "2", "3", "4"], "seat_rent": D("4800"),
                    },
                ],
            },
            {
                "name": "B-201", "floor": 2, "type": FlatType.ROOMS,
                "image": "flat-2-2.webp",
                "size_sqft": 1300, "bedrooms": 3, "bathrooms": 2, "balconies": 2,
                "furnishing": Furnishing.FULL,
                "description": "চাকরিজীবী ও ব্যাচেলরদের জন্য ফার্নিশড রুম।",
                "rooms": [
                    {
                        "number": "1", "image": "room-2-2-1.webp", "rent": D("11500"),
                        "size_sqft": 220, "attached_bath": True, "ac": True,
                        "furnishing": Furnishing.FULL,
                    },
                    {
                        "number": "2", "image": "room-2-2-2.webp", "rent": D("10200"),
                        "size_sqft": 190, "balcony": True, "furnishing": Furnishing.FULL,
                    },
                    {
                        "number": "3", "image": "room-2-2-3.webp", "rent": D("10800"),
                        "size_sqft": 205, "attached_bath": True, "furnishing": Furnishing.FULL,
                    },
                ],
            },
            {
                "name": "B-401", "floor": 4, "type": FlatType.WHOLE,
                "image": "flat-2-3.webp", "rent": D("34000"),
                "size_sqft": 1450, "bedrooms": 3, "bathrooms": 3, "balconies": 2,
                "furnishing": Furnishing.FULL,
                "description": "বনানীতে ফ্যামিলি থাকার জন্য প্রিমিয়াম ফ্ল্যাট।",
                "rooms": [
                    {"number": "1", "image": "room-2-3-1.webp", "size_sqft": 230, "attached_bath": True, "ac": True},
                    {"number": "2", "image": "room-2-3-2.webp", "size_sqft": 200, "balcony": True},
                    {"number": "3", "image": "room-2-3-3.webp", "size_sqft": 195, "attached_bath": True},
                ],
            },
        ],
    },
    {
        "name": "Gulshan Haven",
        "address": "রোড ১২, গুলশান-১, ঢাকা",
        "area": "গুলশান-১",
        "landmark": "গুলশান ১ সার্কেলের কাছে",
        "total_floors": 4,
        "description": "প্রধান সড়কের কাছে পরিচ্ছন্ন ও শান্তিপূর্ণ আবাসন।",
        "image": "building-3.webp",
        "flats": [
            {
                "name": "H-101", "floor": 1, "type": FlatType.HOSTEL,
                "image": "flat-3-1.webp",
                "size_sqft": 1080, "bedrooms": 3, "bathrooms": 2, "balconies": 1,
                "furnishing": Furnishing.SEMI,
                "description": "গুলশান-১ এ সাশ্রয়ী সিট ভিত্তিক আবাসন।",
                "rooms": [
                    {
                        "number": "1", "image": "room-3-1-1.webp",
                        "size_sqft": 180, "attached_bath": True,
                        "furnishing": Furnishing.SEMI,
                        "seats": ["1", "2", "3"], "seat_rent": D("5500"),
                    },
                    {
                        "number": "2", "image": "room-3-1-2.webp",
                        "size_sqft": 175, "balcony": True,
                        "furnishing": Furnishing.SEMI,
                        "seats": ["1", "2", "3"], "seat_rent": D("5400"),
                    },
                    {
                        "number": "3", "image": "room-3-1-3.webp",
                        "size_sqft": 190, "attached_bath": True, "ac": True,
                        "furnishing": Furnishing.FULL,
                        "seats": ["1", "2", "3", "4"], "seat_rent": D("5200"),
                    },
                ],
            },
            {
                "name": "H-201", "floor": 2, "type": FlatType.ROOMS,
                "image": "flat-3-2.webp",
                "size_sqft": 1280, "bedrooms": 3, "bathrooms": 2, "balconies": 2,
                "furnishing": Furnishing.SEMI,
                "description": "তিন রুমের প্রশস্ত ফ্ল্যাট, আলাদা ভাড়া দেওয়া হয়।",
                "rooms": [
                    {
                        "number": "1", "image": "room-3-2-1.webp", "rent": D("11000"),
                        "size_sqft": 200, "attached_bath": True, "balcony": True,
                        "furnishing": Furnishing.SEMI,
                    },
                    {
                        "number": "2", "image": "room-3-2-2.webp", "rent": D("12000"),
                        "size_sqft": 215, "attached_bath": True, "ac": True,
                        "furnishing": Furnishing.FULL,
                    },
                    {
                        "number": "3", "image": "room-3-2-3.webp", "rent": D("10500"),
                        "size_sqft": 185, "balcony": True,
                        "furnishing": Furnishing.SEMI,
                    },
                ],
            },
            {
                "name": "H-301", "floor": 3, "type": FlatType.WHOLE,
                "image": "flat-3-3.webp", "rent": D("36000"),
                "size_sqft": 1500, "bedrooms": 3, "bathrooms": 3, "balconies": 2,
                "furnishing": Furnishing.FULL,
                "description": "গুলশান-১ এ পরিবারের জন্য সম্পূর্ণ ফ্ল্যাট।",
                "rooms": [
                    {"number": "1", "image": "room-3-3-1.webp", "size_sqft": 240, "attached_bath": True, "ac": True},
                    {"number": "2", "image": "room-3-3-2.webp", "size_sqft": 210, "balcony": True},
                    {"number": "3", "image": "room-3-3-3.webp", "size_sqft": 200, "attached_bath": True},
                ],
            },
        ],
    },
]


def has_image(filename: str | None) -> bool:
    return bool(filename) and (IMAGES / filename).is_file()


def add_photo(owner: dict, filename: str, caption: str) -> None:
    path = IMAGES / filename
    photo = Photo(caption=caption, is_cover=True, **owner)
    photo.image.save(filename, ContentFile(path.read_bytes()), save=False)
    photo.save()


def clear_inventory() -> None:
    from app.rentals.models import Payment, RentCharge, Tenancy

    Payment.objects.all().delete()
    RentCharge.objects.all().delete()
    Tenancy.objects.all().delete()
    Photo.objects.all().delete()
    Seat.objects.all().delete()
    Room.objects.all().delete()
    Unit.objects.all().delete()
    Building.objects.all().delete()


def restore_missing_seed_photos() -> int:
    restored = 0
    for photo in Photo.objects.exclude(image=""):
        storage = photo.image.storage
        if storage.exists(photo.image.name):
            continue
        seed_file = IMAGES / Path(photo.image.name).name
        if seed_file.is_file():
            storage.save(photo.image.name, ContentFile(seed_file.read_bytes()))
            restored += 1
    return restored


class Command(BaseCommand):
    help = "Add sample buildings, flats, rooms and seats, all with unique photos."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing buildings, flats, rooms, seats and photos before seeding.",
        )

    @transaction.atomic
    def handle(self, *args, **opts):
        plan_names = [b["name"] for b in PLAN]
        if opts.get("reset") or (
            Building.objects.exists()
            and not Building.objects.filter(name__in=plan_names).exists()
        ):
            clear_inventory()
            self.stdout.write("cleared existing inventory")

        made = skipped = 0
        for b in PLAN:
            if Building.objects.filter(name=b["name"]).exists():
                skipped += 1
                self.stdout.write(f"skip (exists): {b['name']}")
                continue
            if not has_image(b.get("image")):
                skipped += 1
                self.stdout.write(f"skip (no image): {b['name']}")
                continue
            building = Building.objects.create(
                name=b["name"],
                address=b["address"],
                area=b.get("area", "মহাখালী"),
                landmark=b.get("landmark", ""),
                total_floors=b.get("total_floors"),
                description=b.get("description", ""),
            )
            add_photo({"building": building}, b["image"], b["name"])
            for f in b["flats"]:
                if not has_image(f.get("image")):
                    self.stdout.write(f"skip flat (no image): {b['name']} / {f['name']}")
                    continue
                flat = Unit.objects.create(
                    building=building,
                    unit_number=f["name"],
                    floor=f["floor"],
                    flat_type=f["type"],
                    description=f["description"],
                    whole_rent=f.get("rent"),
                    size_sqft=f.get("size_sqft"),
                    bedrooms=f.get("bedrooms", 0),
                    bathrooms=f.get("bathrooms", 0),
                    balconies=f.get("balconies", 0),
                    furnishing=f.get("furnishing", Furnishing.NONE),
                )
                add_photo({"unit": flat}, f["image"], f"ফ্ল্যাট {f['name']}")
                for r in f.get("rooms", []):
                    if not has_image(r.get("image")):
                        self.stdout.write(
                            f"skip room (no image): {b['name']} / {f['name']} / {r['number']}"
                        )
                        continue
                    room = Room.objects.create(
                        unit=flat,
                        room_number=r["number"],
                        whole_rent=r.get("rent"),
                        size_sqft=r.get("size_sqft"),
                        attached_bath=r.get("attached_bath", False),
                        balcony=r.get("balcony", False),
                        ac=r.get("ac", False),
                        furnishing=r.get("furnishing", Furnishing.NONE),
                    )
                    add_photo({"room": room}, r["image"], f"রুম {r['number']}")
                    for n in r.get("seats", []):
                        Seat.objects.create(room=room, seat_number=n, rent=r["seat_rent"])
            made += 1
        restored = restore_missing_seed_photos()
        self.stdout.write(
            self.style.SUCCESS(
                f"buildings added: {made}, skipped: {skipped}, photos restored: {restored}"
            )
        )
