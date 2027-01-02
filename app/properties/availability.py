"""The single source of truth for "can this be rented right now?".

Rules (the same thing can never be rented twice, at any level):
- Flat   free  <=> no active tenancy on the flat, on any of its rooms or seats.
- Room   free  <=> none on the flat, the room, or any of the room's seats.
- Seat   free  <=> none on the flat, the room, or the seat itself.
- A flat or room is only rentable as a whole if it has a `whole_rent`.
- MAINTENANCE on a flat or room closes everything below it; on a seat, just it.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from .models import Room, Seat, Status, Unit


def _active_tenancies():
    from app.rentals.models import Tenancy  # local: rentals imports properties

    return Tenancy.objects.filter(status=Tenancy.Status.ACTIVE)


def kind_of(target) -> str:
    if isinstance(target, Seat):
        return "SEAT"
    if isinstance(target, Room):
        return "ROOM"
    if isinstance(target, Unit):
        return "FULL_FLAT"
    raise TypeError(f"Not a rentable target: {target!r}")


def flat_of(target) -> Unit:
    if isinstance(target, Seat):
        return target.room.unit
    if isinstance(target, Room):
        return target.unit
    return target


def rent_of(target):
    return target.rent if isinstance(target, Seat) else target.whole_rent


def _conflicts(target):
    """Active tenancies that make `target` unavailable."""
    tenancies = _active_tenancies()
    if isinstance(target, Seat):
        return tenancies.filter(
            Q(seat=target) | Q(room_id=target.room_id) | Q(flat_id=target.room.unit_id)
        )
    if isinstance(target, Room):
        return tenancies.filter(
            Q(room=target) | Q(flat_id=target.unit_id) | Q(seat__room=target)
        )
    return tenancies.filter(
        Q(flat=target) | Q(room__unit=target) | Q(seat__room__unit=target)
    )


def has_conflict(target, exclude_tenancy_id=None) -> bool:
    qs = _conflicts(target)
    if exclude_tenancy_id:
        qs = qs.exclude(pk=exclude_tenancy_id)
    return qs.exists()


def _open_statuses(target) -> bool:
    flat = flat_of(target)
    if not flat.building.is_active or flat.status != Status.AVAILABLE:
        return False
    if isinstance(target, Seat):
        return target.room.status == Status.AVAILABLE and target.status == Status.AVAILABLE
    if isinstance(target, Room):
        return target.status == Status.AVAILABLE
    return True


def is_available(target, exclude_tenancy_id=None) -> bool:
    return (
        rent_of(target) is not None
        and _open_statuses(target)
        and not has_conflict(target, exclude_tenancy_id)
    )


def ensure_free(target, exclude_tenancy_id=None):
    """Raise ValidationError if an active tenancy already covers `target`."""
    if has_conflict(target, exclude_tenancy_id):
        raise ValidationError(
            "This place (or part of it) is already rented, so it cannot be rented again."
        )


@transaction.atomic
def lock_flat(target) -> Unit:
    """Serialise concurrent bookings inside one flat (row lock on the flat)."""
    return Unit.objects.select_for_update().get(pk=flat_of(target).pk)


# ---- querysets for the public listing -------------------------------------


def available_flats():
    busy = _active_tenancies().filter(
        Q(flat=OuterRef("pk"))
        | Q(room__unit=OuterRef("pk"))
        | Q(seat__room__unit=OuterRef("pk"))
    )
    return (
        Unit.objects.select_related("building")
        .filter(
            status=Status.AVAILABLE,
            whole_rent__isnull=False,
            building__is_active=True,
            show_on_website=True,
        )
        .exclude(Exists(busy))
    )


def available_rooms():
    busy = _active_tenancies().filter(
        Q(room=OuterRef("pk"))
        | Q(flat=OuterRef("unit_id"))
        | Q(seat__room=OuterRef("pk"))
    )
    return (
        Room.objects.select_related("unit__building")
        .filter(
            status=Status.AVAILABLE,
            whole_rent__isnull=False,
            unit__status=Status.AVAILABLE,
            unit__building__is_active=True,
        )
        .exclude(Exists(busy))
    )


def available_seats():
    busy = _active_tenancies().filter(
        Q(seat=OuterRef("pk"))
        | Q(room=OuterRef("room_id"))
        | Q(flat=OuterRef("room__unit_id"))
    )
    return (
        Seat.objects.select_related("room__unit__building")
        .filter(
            status=Status.AVAILABLE,
            room__status=Status.AVAILABLE,
            room__unit__status=Status.AVAILABLE,
            room__unit__building__is_active=True,
            room__unit__show_on_website=True,
            show_on_website=True,
        )
        .exclude(Exists(busy))
    )


def rentable_flats():
    return Unit.objects.select_related("building").filter(
        whole_rent__isnull=False,
        building__is_active=True,
        show_on_website=True,
    )


def rentable_rooms():
    return Room.objects.select_related("unit__building").filter(
        whole_rent__isnull=False,
        unit__building__is_active=True,
    )


def rentable_seats():
    return Seat.objects.select_related("room__unit__building").filter(
        room__unit__building__is_active=True,
        room__unit__show_on_website=True,
        show_on_website=True,
    )


def resolve(kind: str, pk: int):
    """Look a target up by its URL kind ('seat' | 'room' | 'flat'). None if missing."""
    model = {"seat": Seat, "room": Room, "flat": Unit}.get(kind)
    if model is None:
        return None
    return model.objects.filter(pk=pk).first()
