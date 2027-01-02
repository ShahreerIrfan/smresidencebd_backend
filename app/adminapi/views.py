from django.db.models import Count, Sum
from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from app.properties import availability
from app.properties.models import Amenity, Building, Photo, Room, Seat, Unit
from app.rentals.models import RentalApplication, Tenancy

from .finance import dues_by_tenancy, money, month_finance
from .permissions import IsAdminRole
from .serializers import (
    AmenitySerializer,
    BuildingSerializer,
    FlatSerializer,
    PhotoSerializer,
    QuickFlatSerializer,
    RoomSerializer,
    SeatSerializer,
)
from .tree import building_tree

IN_USE = (
    "এটি মোছা যাবে না, কারণ এর সাথে ভাড়ার তথ্য (চলমান বা পুরনো) যুক্ত আছে। "
    "মোছার বদলে অবস্থা 'রক্ষণাবেক্ষণ' করে দিন।"
)


class AdminViewSet(ModelViewSet):
    """Base for every inventory endpoint: admin only, no pagination, safe delete."""

    permission_classes = [IsAdminRole]
    pagination_class = None
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    filter_params: dict = {}

    def get_queryset(self):
        qs = super().get_queryset()
        for param, lookup in self.filter_params.items():
            value = self.request.query_params.get(param)
            if value:
                qs = qs.filter(**{lookup: value})
        return qs

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response({"detail": IN_USE}, status=status.HTTP_409_CONFLICT)


class AmenityViewSet(AdminViewSet):
    queryset = Amenity.objects.all()
    serializer_class = AmenitySerializer


class BuildingViewSet(AdminViewSet):
    queryset = Building.objects.prefetch_related("amenities").annotate(
        n_flats=Count("units", distinct=True),
        n_rooms=Count("units__rooms", distinct=True),
        n_seats=Count("units__rooms__seats", distinct=True),
    )
    serializer_class = BuildingSerializer

    @action(detail=True, methods=["get"])
    def tree(self, request, pk=None):
        return Response(building_tree(self.get_object()))


class FlatViewSet(AdminViewSet):
    queryset = Unit.objects.prefetch_related("amenities")
    serializer_class = FlatSerializer
    filter_params = {"building": "building_id", "status": "status"}

    @action(detail=False, methods=["post"], url_path="quick-create")
    def quick_create(self, request):
        ser = QuickFlatSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        flat = ser.save()
        tree = building_tree(flat.building)
        node = next(f for f in tree["flats"] if f["id"] == flat.pk)
        return Response(node, status=status.HTTP_201_CREATED)


class RoomViewSet(AdminViewSet):
    queryset = Room.objects.prefetch_related("amenities")
    serializer_class = RoomSerializer
    filter_params = {"flat": "unit_id", "building": "unit__building_id", "status": "status"}


class SeatViewSet(AdminViewSet):
    queryset = Seat.objects.all()
    serializer_class = SeatSerializer
    filter_params = {"room": "room_id", "status": "status"}


class PhotoViewSet(AdminViewSet):
    queryset = Photo.objects.all()
    serializer_class = PhotoSerializer
    filter_params = {"building": "building_id", "flat": "unit_id", "room": "room_id"}


class OccupancyView(APIView):
    """Every building with its flats, rooms and seats, who is in each and what they owe."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        dues = dues_by_tenancy()
        buildings = []
        for b in Building.objects.order_by("name"):
            flats = building_tree(b)["flats"]
            rooms = [room for flat in flats for room in flat["rooms"]]
            seats = [seat for room in rooms for seat in room["seats"]]
            for node in [*flats, *rooms, *seats]:
                if occupant := node["occupant"]:
                    occupant["due"] = money(dues.get(occupant["tenancy_id"], 0))
            buildings.append(
                {"id": b.pk, "name": b.name, "is_active": b.is_active, "flats": flats}
            )
        return Response(buildings)


class OverviewView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        active = Tenancy.objects.filter(status=Tenancy.Status.ACTIVE)
        income = active.aggregate(t=Sum("monthly_rent"))["t"] or 0
        rented = {
            "seat": active.filter(seat__isnull=False).count(),
            "room": active.filter(room__isnull=False).count(),
            "flat": active.filter(flat__isnull=False).count(),
        }
        open_apps = RentalApplication.objects.filter(
            status=RentalApplication.Status.SUBMITTED
        )
        return Response({
            "totals": {
                "buildings": Building.objects.count(),
                "flats": Unit.objects.count(),
                "rooms": Room.objects.count(),
                "seats": Seat.objects.count(),
            },
            "rented": rented,
            "available": {
                "seat": availability.available_seats().count(),
                "room": availability.available_rooms().count(),
                "flat": availability.available_flats().count(),
            },
            "monthly_income": income,
            "finance": month_finance(),
            "pending_applications": open_apps.count(),
            "recent_applications": [
                {
                    "id": a.pk,
                    "applicant": a.applicant.full_name or a.applicant.email,
                    "kind": a.room_type,
                    "target": str(a.target) if a.target else None,
                    "created_at": a.created_at,
                }
                for a in open_apps.select_related("applicant")[:5]
            ],
        })
