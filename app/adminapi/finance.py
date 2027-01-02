"""This month's rent money for the admin dashboard."""

from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from app.properties import availability
from app.rentals import services
from app.rentals.models import Payment, RentCharge, Tenancy

from .ops_serializers import location_parts

ZERO = Decimal("0.00")
KINDS = ("SEAT", "ROOM", "FULL_FLAT")


def money(value):
    return f"{value:.2f}"


def month_finance():
    period = services.month_start(timezone.localdate())
    # Bills are otherwise created only when a customer is looked at, which would
    # leave the others out of the total. Existing bills are not touched.
    services.generate_charges(period)

    charges = services.charges_with_paid(
        RentCharge.objects.select_related(
            "tenancy__resident",
            "tenancy__flat__building",
            "tenancy__room__unit__building",
            "tenancy__seat__room__unit__building",
        )
    )
    pending = dict(
        Payment.objects.filter(status=Payment.Status.PENDING)
        .values_list("charge_id")
        .annotate(total=Sum("amount"))
        .order_by()
    )

    expected = collected = waiting = ZERO
    bills = paid_bills = 0
    kinds = {kind: {"expected": ZERO, "collected": ZERO} for kind in KINDS}
    owing = {}

    for charge in charges:
        paid = min(charge.paid_total, charge.amount)
        due = charge.amount - paid
        target = charge.tenancy.target
        if charge.period == period:
            bills += 1
            paid_bills += due == 0
            expected += charge.amount
            collected += paid
            waiting += min(pending.get(charge.pk, ZERO), due)
            kind = kinds[availability.kind_of(target)]
            kind["expected"] += charge.amount
            kind["collected"] += paid
        if due > 0 and charge.period <= period:
            user = charge.tenancy.resident
            row = owing.setdefault(
                user.pk,
                {
                    "id": user.pk,
                    "name": user.full_name or user.email,
                    "mobile": user.mobile,
                    "location": location_parts(target),
                    "due": ZERO,
                },
            )
            row["due"] += due

    top = sorted(owing.values(), key=lambda r: r["due"], reverse=True)
    return {
        "month": period,
        "expected": money(expected),
        "collected": money(collected),
        "due": money(expected - collected),
        "pending": money(waiting),
        "bills": bills,
        "paid_bills": paid_bills,
        "total_due": money(sum((r["due"] for r in top), ZERO)),
        "owing_count": len(top),
        "by_kind": {
            k: {name: money(value) for name, value in v.items()} for k, v in kinds.items()
        },
        "top_dues": [{**r, "due": money(r["due"])} for r in top[:6]],
    }


def dues_by_tenancy():
    """Unpaid amount of each active tenancy, up to and including this month."""
    period = services.month_start(timezone.localdate())
    services.generate_charges(period)
    charges = services.charges_with_paid(
        RentCharge.objects.filter(
            tenancy__status=Tenancy.Status.ACTIVE, period__lte=period
        )
    )
    dues = {}
    for charge in charges:
        due = charge.amount - charge.paid_total
        if due > 0:
            dues[charge.tenancy_id] = dues.get(charge.tenancy_id, ZERO) + due
    return dues
