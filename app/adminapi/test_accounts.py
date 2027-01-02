from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from app.properties.models import Building, Room, Seat, Unit
from app.rentals import services
from app.rentals.models import LedgerEntry, Payment, RentCharge

B = "/api/v1/admin"


class FinanceTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        admin = User.objects.create_user(email="a@example.com", password="pass12345", role="ADMIN")
        self.c = APIClient()
        self.c.force_authenticate(admin)
        building = Building.objects.create(name="B", address="a")
        flat = Unit.objects.create(building=building, unit_number="1")
        seat = Seat.objects.create(
            room=Room.objects.create(unit=flat, room_number="1"), seat_number="1", rent=Decimal("4000")
        )
        resident = User.objects.create_user(email="r@example.com", password="pass12345")
        tenancy = services.create_tenancy(resident, seat)
        services.generate_charges(services.month_start(timezone.localdate()))
        charge = RentCharge.objects.get(tenancy=tenancy)
        Payment.objects.create(charge=charge, amount=Decimal("3000"), method="BKASH")
        Payment.objects.create(charge=charge, amount=Decimal("500"), method="CASH", status="PENDING")
        self.building = building

    def add(self, **data):
        return self.c.post(
            f"{B}/entries/",
            {"date": timezone.localdate().isoformat(), "method": "CASH", **data},
            format="json",
        )

    def test_income_expense_and_net(self):
        self.assertEqual(self.add(kind="EXPENSE", category="SALARY", amount="1200", building=self.building.pk).status_code, 201)
        self.assertEqual(self.add(kind="INCOME", category="SERVICE_FEE", amount="200").status_code, 201)
        # An old entry shows in the trend only if it falls in the six months
        LedgerEntry.objects.create(kind="EXPENSE", category="GAS", amount=Decimal("99"), date=date(2000, 1, 1))

        data = self.c.get(f"{B}/finance/").json()
        self.assertEqual(
            (data["rent_income"], data["other_income"], data["expense"], data["net"]),
            ("3000.00", "200.00", "1200.00", "2000.00"),
        )
        self.assertEqual(data["expense_by_category"], [{"key": "SALARY", "amount": "1200.00"}])
        self.assertEqual(data["trend"][-1]["income"], "3200.00")
        self.assertEqual(data["trend"][-1]["expense"], "1200.00")
        self.assertEqual(len(data["trend"]), 6)
        self.assertEqual(len(data["ledger"]), 3)
        self.assertEqual(data["outstanding"], "1000.00")

    def test_entry_rules(self):
        self.assertEqual(self.add(kind="INCOME", category="SALARY", amount="10").status_code, 400)
        self.assertEqual(self.add(kind="EXPENSE", category="GAS", amount="0").status_code, 400)
        entry = self.add(kind="EXPENSE", category="GAS", amount="10").json()
        self.assertEqual(self.c.patch(f"{B}/entries/{entry['id']}/", {"amount": "15"}, format="json").status_code, 200)
        self.assertEqual(self.c.delete(f"{B}/entries/{entry['id']}/").status_code, 204)
        self.assertEqual(self.c.get(f"{B}/finance/?month=bad").status_code, 400)
        self.assertEqual(APIClient().get(f"{B}/finance/").status_code, 401)
