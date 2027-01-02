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

from django.core.exceptions import ValidationError

from app.properties import availability

from .models import (
    Notice,
    NoticeRead,
    Payment,
    RentalApplication,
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
        Tenancy.objects.select_related(
            "flat__building",
            "room__unit__building",
            "seat__room__unit__building",
        )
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
        unit = tenancy.unit
        audience |= Q(audience=Notice.Audience.BUILDING, building=unit.building_id)
        audience |= Q(audience=Notice.Audience.FLAT, flat=unit.pk)
        room_id = tenancy.room_id or (tenancy.seat.room_id if tenancy.seat_id else None)
        if room_id:
            audience |= Q(audience=Notice.Audience.ROOM, room=room_id)
    return (
        Notice.objects.filter(
            audience, is_published=True, published_at__lte=timezone.now()
        )
        .annotate(
            is_read=Exists(NoticeRead.objects.filter(notice=OuterRef("pk"), user=user))
        )
        .order_by("-published_at", "-id")
    )


def _target_extra_bills(tenancy) -> tuple[list, Decimal]:
    raw = getattr(tenancy.target, "extra_bills", None) or []
    bills = []
    total = ZERO
    for item in raw:
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        amt = Decimal(str(item.get("amount", "0")))
        bills.append({"name": name, "amount": str(amt.quantize(Decimal("0.01")))})
        total += amt
    return bills, total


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
        "base_rent": None,
        "extra_bills_amount": None,
        "extra_bills_detail": [],
        "advance_covered": False,
        "paid": None,
        "percent_paid": 0,
        "next_due_date": due,
        "outstanding": outstanding(tenancy),
        "due_day": tenancy.due_day,
        "advance_months": tenancy.advance_months,
        "advance_remaining": tenancy.advance_remaining,
    }
    if current:
        pct = 100 if current.amount == 0 else int(min(current.paid_amount / current.amount, 1) * 100)
        summary.update(
            period=current.period,
            status=current.status,
            amount=current.amount,
            base_rent=current.base_rent,
            extra_bills_amount=current.extra_bills_amount,
            extra_bills_detail=current.extra_bills_detail,
            advance_covered=current.advance_covered,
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
    tenancies = (
        Tenancy.objects.filter(status=Tenancy.Status.ACTIVE, start_date__lte=end)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=period))
        .select_related("flat", "room", "seat")
    )
    created = 0
    for tenancy in tenancies:
        bills, extra_total = _target_extra_bills(tenancy)
        base_rent = tenancy.monthly_rent
        _, was_created = RentCharge.objects.get_or_create(
            tenancy=tenancy,
            period=period,
            defaults={
                "amount": base_rent + extra_total,
                "base_rent": base_rent,
                "extra_bills_amount": extra_total,
                "extra_bills_detail": bills,
                "due_date": period.replace(day=min(tenancy.due_day, last_day)),
            },
        )
        created += was_created
    return created


@transaction.atomic
def apply_advance_for_month(tenancy: Tenancy, period: date) -> RentCharge:
    """Use 1 month of advance rent for `period`: base rent becomes 0, extra bills remain due."""
    period = month_start(period)
    if tenancy.advance_remaining <= 0:
        raise ValidationError("অ্যাডভান্স ভাড়ার কোনো মাস বাকি নেই।")
    existing = RentCharge.objects.filter(tenancy=tenancy, period=period).first()
    if existing and existing.advance_covered:
        raise ValidationError("এই মাসের জন্য অ্যাডভান্স ইতিমধ্যেই সমন্বয় করা হয়েছে।")

    last_day = calendar.monthrange(period.year, period.month)[1]
    bills, extra_total = _target_extra_bills(tenancy)
    due_date = period.replace(day=min(tenancy.due_day, last_day))
    note = "অ্যাডভান্স থেকে মূল ভাড়া সমন্বয় (শুধু অতিরিক্ত বিল)"
    if existing:
        existing.base_rent = ZERO
        existing.extra_bills_amount = extra_total
        existing.extra_bills_detail = bills
        existing.amount = extra_total
        existing.advance_covered = True
        existing.note = note
        existing.save(
            update_fields=[
                "base_rent",
                "extra_bills_amount",
                "extra_bills_detail",
                "amount",
                "advance_covered",
                "note",
            ]
        )
        charge = existing
    else:
        charge = RentCharge.objects.create(
            tenancy=tenancy,
            period=period,
            amount=extra_total,
            base_rent=ZERO,
            extra_bills_amount=extra_total,
            extra_bills_detail=bills,
            advance_covered=True,
            due_date=due_date,
            note=note,
        )
    tenancy.advance_remaining -= 1
    tenancy.save(update_fields=["advance_remaining", "updated_at"])
    return charge


def ensure_current_charge(tenancy: Tenancy) -> None:
    """Create or sync the current month's unpaid RentCharge for an active tenancy."""
    today = timezone.localdate()
    period = month_start(today)
    last_day = calendar.monthrange(period.year, period.month)[1]
    end = period.replace(day=last_day)
    if tenancy.status != Tenancy.Status.ACTIVE or tenancy.start_date > end:
        return
    if tenancy.end_date and tenancy.end_date < period:
        return
    bills, extra_total = _target_extra_bills(tenancy)
    existing = RentCharge.objects.filter(tenancy=tenancy, period=period).first()
    if existing:
        if existing.payments.filter(status=Payment.Status.CONFIRMED).exists():
            return
        base_rent = ZERO if existing.advance_covered else tenancy.monthly_rent
        new_total = base_rent + extra_total
        if (
            existing.amount != new_total
            or existing.extra_bills_amount != extra_total
            or existing.extra_bills_detail != bills
        ):
            existing.base_rent = base_rent
            existing.extra_bills_amount = extra_total
            existing.extra_bills_detail = bills
            existing.amount = new_total
            existing.save(
                update_fields=[
                    "base_rent",
                    "extra_bills_amount",
                    "extra_bills_detail",
                    "amount",
                ]
            )
        return
    base_rent = tenancy.monthly_rent
    RentCharge.objects.get_or_create(
        tenancy=tenancy,
        period=period,
        defaults={
            "amount": base_rent + extra_total,
            "base_rent": base_rent,
            "extra_bills_amount": extra_total,
            "extra_bills_detail": bills,
            "due_date": period.replace(day=min(tenancy.due_day, last_day)),
        },
    )


def dashboard(user, request=None) -> dict:
    tenancy = active_tenancy(user)
    if tenancy:
        ensure_current_charge(tenancy)
    notices = list(notices_for(user)[:3])
    unread = notices_for(user).filter(is_read=False).count()
    return {
        "tenancy": tenancy,
        "rent": rent_summary(tenancy) if tenancy else None,
        "notices": notices,
        "unread_notice_count": unread,
    }


_TARGET_FIELD = {"SEAT": "seat", "ROOM": "room", "FULL_FLAT": "flat"}


@transaction.atomic
def create_tenancy(
    resident,
    target,
    start_date=None,
    monthly_rent=None,
    security_deposit=0,
    due_day=10,
    advance_months=0,
):
    """Rent `target` to `resident`, safely against concurrent bookings.

    The flat row is locked first, so two people can never get the same seat,
    room or flat (or a part and the whole of the same flat) at the same time.
    """
    availability.lock_flat(target)
    if not availability.is_available(target):
        raise ValidationError("This place is not available for rent.")
    tenancy = Tenancy(
        resident=resident,
        start_date=start_date or timezone.localdate(),
        monthly_rent=monthly_rent or availability.rent_of(target),
        security_deposit=security_deposit,
        advance_months=advance_months,
        advance_remaining=advance_months,
        due_day=due_day,
        status=Tenancy.Status.ACTIVE,
        **{_TARGET_FIELD[availability.kind_of(target)]: target},
    )
    tenancy.full_clean()
    tenancy.save()
    return tenancy


@transaction.atomic
def approve_application(application, reviewer):
    """Approve a submitted application: creates the tenancy for its place."""
    if application.status != RentalApplication.Status.SUBMITTED:
        raise ValidationError("Only submitted applications can be approved.")
    target = application.target
    if target is None:
        raise ValidationError("Choose a flat, room or seat before approving.")
    create_tenancy(
        application.applicant, target, start_date=application.desired_move_in
    )
    application.status = RentalApplication.Status.APPROVED
    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    application.save()
