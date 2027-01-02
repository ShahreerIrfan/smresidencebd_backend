"""One-call view of a building: flats -> rooms -> seats with who lives where."""

from django.db.models import Prefetch, Q

from app.properties.models import Room, Seat, Status, Unit
from app.rentals.models import Tenancy


def _occupant(tenancy):
    if tenancy is None:
        return None
    return {
        "tenancy_id": tenancy.pk,
        "resident_id": tenancy.resident_id,
        "name": tenancy.resident.full_name or tenancy.resident.email,
        "since": tenancy.start_date,
    }


def building_tree(building):
    flats = list(
        Unit.objects.filter(building=building).prefetch_related(
            Prefetch("rooms", queryset=Room.objects.order_by("room_number")),
            Prefetch("rooms__seats", queryset=Seat.objects.order_by("seat_number")),
        )
    )
    active = Tenancy.objects.filter(status=Tenancy.Status.ACTIVE).filter(
        Q(flat__building=building)
        | Q(room__unit__building=building)
        | Q(seat__room__unit__building=building)
    ).select_related("resident")
    by_flat, by_room, by_seat = {}, {}, {}
    for t in active:
        if t.flat_id:
            by_flat[t.flat_id] = t
        elif t.room_id:
            by_room[t.room_id] = t
        else:
            by_seat[t.seat_id] = t

    ok = building.is_active
    nodes = []
    for flat in flats:
        flat_t = by_flat.get(flat.pk)
        room_nodes = []
        any_below = False
        for room in flat.rooms.all():
            room_t = by_room.get(room.pk)
            seat_nodes = []
            seat_taken = False
            for seat in room.seats.all():
                seat_t = by_seat.get(seat.pk)
                seat_taken |= seat_t is not None
                free = (
                    ok and flat.status == Status.AVAILABLE and room.status == Status.AVAILABLE
                    and seat.status == Status.AVAILABLE
                    and not (flat_t or room_t or seat_t)
                )
                seat_nodes.append({
                    "id": seat.pk, "seat_number": seat.seat_number, "rent": seat.rent,
                    "extra_bills": seat.extra_bills,
                    "show_on_website": seat.show_on_website,
                    "size_sqft": seat.size_sqft, "attached_bath": seat.attached_bath,
                    "balcony": seat.balcony, "ac": seat.ac, "furnishing": seat.furnishing,
                    "status": seat.status, "notes": seat.notes,
                    "occupant": _occupant(seat_t), "available": free,
                })
            any_below |= bool(room_t) or seat_taken
            room_free = (
                ok and flat.status == Status.AVAILABLE and room.status == Status.AVAILABLE
                and room.whole_rent is not None and not (flat_t or room_t or seat_taken)
            )
            room_nodes.append({
                "id": room.pk, "room_number": room.room_number, "whole_rent": room.whole_rent,
                "status": room.status, "size_sqft": room.size_sqft,
                "attached_bath": room.attached_bath, "balcony": room.balcony, "ac": room.ac,
                "furnishing": room.furnishing, "description": room.description,
                "occupant": _occupant(room_t),
                "available": room_free, "seats": seat_nodes,
            })
        flat_free = (
            ok and flat.status == Status.AVAILABLE and flat.whole_rent is not None
            and not (flat_t or any_below)
        )
        nodes.append({
            "id": flat.pk, "block": flat.block, "floor": flat.floor,
            "unit_number": flat.unit_number, "hostel_name": flat.hostel_name, "description": flat.description, "flat_type": flat.flat_type, "whole_rent": flat.whole_rent,
            "extra_bills": flat.extra_bills,
            "show_on_website": flat.show_on_website,
            "status": flat.status, "size_sqft": flat.size_sqft, "bedrooms": flat.bedrooms,
            "bathrooms": flat.bathrooms, "balconies": flat.balconies,
            "furnishing": flat.furnishing, "occupant": _occupant(flat_t),
            "available": flat_free, "rooms": room_nodes,
        })
    return {"building": building.pk, "flats": nodes}
