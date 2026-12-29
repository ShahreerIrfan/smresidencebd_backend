from django.db.models import Count, F, Q
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny

from .models import Room
from .serializers import RoomDetailSerializer, RoomSerializer


def public_rooms():
    """Rooms that can be shown publicly: active building, open, with a free seat."""
    return (
        Room.objects.select_related("unit__building")
        .prefetch_related("images")
        .filter(
            status=Room.Status.AVAILABLE,
            unit__building__is_active=True,
        )
        .annotate(
            active_occupants=Count("tenancies", filter=Q(tenancies__status="ACTIVE"))
        )
        .filter(active_occupants__lt=F("capacity"))
    )


class PublicRoomListView(ListAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "anon"
    serializer_class = RoomSerializer

    def get_queryset(self):
        qs = public_rooms()
        params = self.request.query_params
        if params.get("room_type"):
            qs = qs.filter(room_type=params["room_type"])
        if params.get("building"):
            qs = qs.filter(unit__building_id=params["building"])
        return qs.order_by("monthly_rent", "id")


class PublicRoomDetailView(RetrieveAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "anon"
    serializer_class = RoomDetailSerializer

    def get_queryset(self):
        return public_rooms()
