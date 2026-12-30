from django.http import Http404
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import availability
from .serializers import PREFETCH, SLUG, offer

KIND_BY_SLUG = {v: k for k, v in SLUG.items()}
QUERYSETS = {
    "SEAT": availability.available_seats,
    "ROOM": availability.available_rooms,
    "FULL_FLAT": availability.available_flats,
}
RENTABLE_QUERYSETS = {
    "SEAT": availability.rentable_seats,
    "ROOM": availability.rentable_rooms,
    "FULL_FLAT": availability.rentable_flats,
}
BUILDING_LOOKUP = {
    "SEAT": "room__unit__building_id",
    "ROOM": "unit__building_id",
    "FULL_FLAT": "building_id",
}
RENT_FIELD = {"SEAT": "rent", "ROOM": "whole_rent", "FULL_FLAT": "whole_rent"}


def available(kind_key, building=None, include_unavailable=False):
    qs_fn = RENTABLE_QUERYSETS[kind_key] if include_unavailable else QUERYSETS[kind_key]
    qs = qs_fn().prefetch_related(*PREFETCH[kind_key])
    if building:
        qs = qs.filter(**{BUILDING_LOOKUP[kind_key]: building})
    return qs.order_by(RENT_FIELD[kind_key], "id")


class PublicOfferListView(GenericAPIView):
    """Everything that can be rented right now: seats, rooms and whole flats."""

    permission_classes = [AllowAny]
    throttle_scope = "anon"
    pagination_class = None

    def get(self, request):
        slug = request.query_params.get("kind")
        building = request.query_params.get("building")
        include_unavailable = request.query_params.get("include_unavailable") in (
            "1",
            "true",
            "yes",
        )
        kinds = [KIND_BY_SLUG[slug]] if slug in KIND_BY_SLUG else list(QUERYSETS)
        items = []
        for key in kinds:
            if include_unavailable:
                avail_ids = set(
                    available(key, building, include_unavailable=False).values_list(
                        "pk", flat=True
                    )
                )
                items += [
                    offer(t, request, available=(t.pk in avail_ids))
                    for t in available(key, building, include_unavailable=True)
                ]
            else:
                items += [
                    offer(t, request, available=True)
                    for t in available(key, building, include_unavailable=False)
                ]
        items.sort(key=lambda o: (float(o["rent"]), o["kind"], o["id"]))
        return Response(items)


class PublicOfferDetailView(GenericAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "anon"

    def get(self, request, kind, pk):
        key = KIND_BY_SLUG.get(kind)
        if key is None:
            raise Http404
        target = available(key).filter(pk=pk).first()
        if target is None:
            raise Http404
        return Response(offer(target, request, detail=True))
