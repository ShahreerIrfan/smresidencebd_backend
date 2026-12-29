from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from app.properties.models import Building, Room, Seat, Unit
from app.rentals.models import Notice, Payment, Tenancy
from app.rentals.services import add_months, generate_charges

User = get_user_model()


class Command(BaseCommand):
    help = "Create demo data for the resident dashboard (development only)."

    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG=True.")

        building, _ = Building.objects.get_or_create(
            name="SM Residence", defaults={"address": "মহাখালী, ঢাকা"}
        )
        unit, _ = Unit.objects.get_or_create(
            building=building, block="বি", unit_number="২", defaults={"floor": 2}
        )
        room, _ = Room.objects.get_or_create(
            unit=unit, room_number="২০৮", defaults={"whole_rent": Decimal("14000")}
        )
        seat, _ = Seat.objects.get_or_create(
            room=room, seat_number="১", defaults={"rent": Decimal("8000")}
        )
        Seat.objects.get_or_create(
            room=room, seat_number="২", defaults={"rent": Decimal("8000")}
        )
        user, created = User.objects.get_or_create(
            email="resident@example.com", defaults={"full_name": "ইরফান হোসেন"}
        )
        if created:
            user.set_password("demo-pass-12345")
            user.save()

        today = timezone.localdate()
        tenancy, _ = Tenancy.objects.get_or_create(
            resident=user,
            status=Tenancy.Status.ACTIVE,
            defaults={
                "seat": seat,
                "start_date": add_months(today.replace(day=1), -3),
                "monthly_rent": seat.rent,
            },
        )
        for back in (3, 2, 1, 0):
            generate_charges(add_months(today.replace(day=1), -back))
        for charge in tenancy.charges.all():
            if not charge.payments.exists():
                Payment.objects.create(
                    charge=charge,
                    amount=charge.amount,
                    method=Payment.Method.BKASH,
                    transaction_id=f"DEMO{charge.pk}",
                    paid_at=timezone.now() - timedelta(days=1),
                )
        for title in ("ফেব্রুয়ারি মাসের ভাড়া সংক্রান্ত নির্দেশনা", "আবাসনের সাধারণ পরিষ্কার পরিচ্ছন্নতা"):
            Notice.objects.get_or_create(
                title=title, defaults={"body": title, "is_published": True}
            )
        self.stdout.write(
            self.style.SUCCESS("Demo ready: resident@example.com / demo-pass-12345")
        )
