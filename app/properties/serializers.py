"""Public representation of something that can be rented (a flat, room or seat)."""

from . import availability
from .models import Room, Seat, Unit

SLUG = {"SEAT": "seat", "ROOM": "room", "FULL_FLAT": "flat"}

PREFETCH = {
    "SEAT": [
        "room__photos", "room__unit__photos", "room__unit__building__photos",
        "room__amenities", "room__unit__amenities", "room__unit__building__amenities",
    ],
    "ROOM": [
        "photos", "unit__photos", "unit__building__photos",
        "amenities", "unit__amenities", "unit__building__amenities",
    ],
    "FULL_FLAT": ["photos", "building__photos", "amenities", "building__amenities"],
}


def _chain(target):
    """(own object, parents...) from the target up to the building."""
    if isinstance(target, Seat):
        room = target.room
        return [room, room.unit, room.unit.building]
    if isinstance(target, Room):
        return [target, target.unit, target.unit.building]
    return [target, target.building]


def _url(photo, request):
    url = photo.image.url
    return request.build_absolute_uri(url) if request else url


def photo_urls(target, request=None):
    """Own photos first, then the flat's, then the building's."""
    out = []
    for obj in _chain(target):
        out += [_url(p, request) for p in obj.photos.all()]
    return out


def amenity_names(target):
    seen = []
    for obj in _chain(target):
        for a in obj.amenities.all():
            if a.name not in seen:
                seen.append(a.name)
    return seen


def offer(target, request=None, detail=False, available=None):
    kind = availability.kind_of(target)
    flat = availability.flat_of(target)
    building = flat.building
    room = target if isinstance(target, Room) else getattr(target, "room", None)
    photos = photo_urls(target, request)
    is_avail = availability.is_available(target) if available is None else available
    is_seat = isinstance(target, Seat)
    spec_src = target if is_seat else (room or flat)
    data = {
        "kind": SLUG[kind],
        "id": target.pk,
        "building": building.name,
        "area": building.area,
        "block": flat.block,
        "floor": flat.floor,
        "flat_number": flat.unit_number,
        "room_number": room.room_number if room else None,
        "seat_number": target.seat_number if is_seat else None,
        "rent": str(availability.rent_of(target)),
        "extra_bills": target.extra_bills if isinstance(target, (Seat, Unit)) else [],
        "cover_image": photos[0] if photos else None,
        "available": is_avail,
        "size_sqft": (
            target.size_sqft
            if is_seat and target.size_sqft is not None
            else (room.size_sqft if room else flat.size_sqft)
        ),
        "bedrooms": flat.bedrooms if kind == "FULL_FLAT" else None,
        "bathrooms": flat.bathrooms if kind == "FULL_FLAT" else None,
        "attached_bath": target.attached_bath if is_seat else (room.attached_bath if room else None),
        "ac": target.ac if is_seat else (room.ac if room else None),
        "balcony": target.balcony if is_seat else (room.balcony if room else None),
        "furnishing": spec_src.furnishing,
    }
    if detail:
        data.update(
            {
                "address": building.address,
                "landmark": building.landmark,
                "map_lat": str(building.map_lat) if building.map_lat is not None else None,
                "map_lng": str(building.map_lng) if building.map_lng is not None else None,
                "description": (room.description if room else "") or building.description,
                "amenities": amenity_names(target),
                "images": photos,
            }
        )
    return data
