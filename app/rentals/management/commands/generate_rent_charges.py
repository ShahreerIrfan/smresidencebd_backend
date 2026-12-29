from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from app.rentals.services import generate_charges


class Command(BaseCommand):
    help = "Create monthly rent charges for all active tenancies (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--month", help="YYYY-MM (default: current month)")

    def handle(self, *args, **opts):
        if opts["month"]:
            try:
                year, month = map(int, opts["month"].split("-"))
                period = date(year, month, 1)
            except ValueError:
                raise CommandError("--month must look like 2027-01")
        else:
            period = timezone.localdate().replace(day=1)
        created = generate_charges(period)
        self.stdout.write(self.style.SUCCESS(f"{created} charge(s) created for {period:%Y-%m}."))
