"""Business logic for rent calculations and the resident dashboard.

Views stay thin; every figure the dashboard shows is derived here.
"""

import calendar
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Exists, OuterRef, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import (
    Notice,
    NoticeRead,
    Payment,
    RentCharge,
    Tenancy,
)

ZERO = Decimal("0")


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, n: int) -> date:
    idx = d.year * 12 + (d.month - 1) + n
    return date(idx // 12, idx % 12 + 1, 1)


def charges_with_paid(qs=None):
    """Charges annotated with confirmed paid total (`paid_total`)."""
    qs = RentCharge.objects.all() if qs is None else qs
    return qs.annotate(
        paid_total=Coalesce(
            Sum("payments__amount", filter=Q(payments__status=Payment.Status.CONFIRMED)),
            Value(ZERO),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    )


def active_tenancy(user):
    return (
        Tenancy.objects.select_related("room__unit__building")
        .filter(resident=user, status=Tenancy.Status.ACTIVE)
        .first()
    )


def outstanding(tenancy) -> Decimal:
    total = ZERO
    for charge in charges_with_paid(tenancy.charges.all()):
        total += charge.balance
    return total


def next_due_date(tenancy, today=None) -> date:
    today = today or timezone.localdate()
    unpaid = [c for c in charges_with_paid(tenancy.charges.all()) if c.balance > 0]
    if unpaid:
        return min(c.due_date for c in unpaid)
    billed = set(tenancy.charges.values_list("period", flat=True))
    period = month_start(today)
    while True:
        last_day = calendar.monthrange(period.year, period.month)[1]
        candidate = period.replace(day=min(tenancy.due_day, last_day))
        if candidate >= today and period not in billed:
            return candidate
        period = add_months(period, 1)


def notices_for(user):
    """Published notices the resident may see, annotated with `is_read`."""
    tenancy = active_tenancy(user)
    audience = Q(audience=Notice.Audience.ALL)
    if tenancy:
        audience |= Q(
            audience=Notice.Audience.BUILDING,
            building=tenancy.room.unit.building_id,
        )
        audience |= Q(audience=Notice.Audience.ROOM, room=tenancy.room_id)
    return (
        Notice.objects.filter(
            audience, is_published=True, published_at__lte=timezone.now()
        )
        .annotate(
            is_read=Exists(NoticeRead.objects.filter(notice=OuterRef("pk"), user=user))
        )
        .order_by("-published_at", "-id")
    )


def rent_summary(tenancy) -> dict:
    today = timezone.localdate()
    current = charges_with_paid(
        tenancy.charges.filter(period=month_start(today))
    ).first()
    due = next_due_date(tenancy, today)
    summary = {
        "period": None,
        "status": "NO_CHARGE",
        "amount": None,
        "paid": None,
        "percent_paid": 0,
        "next_due_date": due,
        "outstanding": outstanding(tenancy),
    }
    if current:
        pct = int(min(current.paid_amount / current.amount, 1) * 100)
        summary.update(
            period=current.period,
            status=current.status,
            amount=current.amount,
            paid=current.paid_amount,
            percent_paid=pct,
        )
    return summary


@transaction.atomic
def generate_charges(period: date) -> int:
    """Create the rent charge for `period` for every tenancy active in it.

    Idempotent: re-running never duplicates a month.
    """
    period = month_start(period)
    last_day = calendar.monthrange(period.year, period.month)[1]
    end = period.replace(day=last_day)
    tenancies = Tenancy.objects.filter(
        status=Tenancy.Status.ACTIVE, start_date__lte=end
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=period))
    created = 0
    for tenancy in tenancies:
        _, was_created = RentCharge.objects.get_or_create(
            tenancy=tenancy,
            period=period,
            defaults={
                "amount": tenancy.monthly_rent,
                "due_date": period.replace(day=min(tenancy.due_day, last_day)),
            },
        )
        created += was_created
    return created


def dashboard(user, request=None) -> dict:
    tenancy = active_tenancy(user)
    notices = list(notices_for(user)[:3])
    unread = notices_for(user).filter(is_read=False).count()
    return {
        "tenancy": tenancy,
        "rent": rent_summary(tenancy) if tenancy else None,
        "notices": notices,
        "unread_notice_count": unread,
    }
