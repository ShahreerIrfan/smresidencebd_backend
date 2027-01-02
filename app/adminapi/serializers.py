from decimal import Decimal, InvalidOperation

from django.db import transaction
from rest_framework import serializers

from app.properties.models import Amenity, Building, FlatType, Furnishing, Photo, Room, Seat, Unit

MAX_PHOTO_BYTES = 5 * 1024 * 1024


def clean_extra_bills(value):
    if value is None:
        return []
    if not isinstance(value, list):
        raise serializers.ValidationError("Additional bills must be a list.")
    cleaned = []
    for item in value:
        if not isinstance(item, dict):
            raise serializers.ValidationError("Each bill must have a name and amount.")
        name = str(item.get("name", "")).strip()
        if not name:
            raise serializers.ValidationError("Bill name is required.")
        try:
            amount = Decimal(str(item.get("amount", "")))
            if amount < 0:
                raise ValueError
        except (InvalidOperation, ValueError):
            raise serializers.ValidationError(f"Invalid amount for {name}.")
        cleaned.append({"name": name[:80], "amount": str(amount.quantize(Decimal("0.01")))})
    return cleaned


class AmenitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Amenity
        fields = ["id", "name", "icon"]


class _WithAmenities(serializers.ModelSerializer):
    amenities = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Amenity.objects.all(), required=False
    )


class BuildingSerializer(_WithAmenities):
    class Meta:
        model = Building
        fields = [
            "id", "name", "address", "area", "landmark", "map_lat", "map_lng",
            "total_floors", "description", "amenities", "is_active",
            "flat_count", "room_count", "seat_count",
        ]

    flat_count = serializers.SerializerMethodField()
    room_count = serializers.SerializerMethodField()
    seat_count = serializers.SerializerMethodField()

    # Counts come from the list queryset annotations; a freshly saved object has none.
    def _count(self, obj, name, lookup):
        value = getattr(obj, name, None)
        if value is None:
            value = {
                "_flats": obj.units.count(),
                "_rooms": Room.objects.filter(unit__building=obj).count(),
                "_seats": Seat.objects.filter(room__unit__building=obj).count(),
            }[lookup]
        return value

    def get_flat_count(self, obj):
        return self._count(obj, "n_flats", "_flats")

    def get_room_count(self, obj):
        return self._count(obj, "n_rooms", "_rooms")

    def get_seat_count(self, obj):
        return self._count(obj, "n_seats", "_seats")

    def validate_extra_bills(self, value):
        return clean_extra_bills(value)

    def validate(self, attrs):
        lat = attrs.get("map_lat", getattr(self.instance, "map_lat", None))
        lng = attrs.get("map_lng", getattr(self.instance, "map_lng", None))
        if (lat is None) != (lng is None):
            raise serializers.ValidationError(
                "Give both map latitude and longitude, or neither."
            )
        return attrs


class FlatSerializer(_WithAmenities):
    class Meta:
        model = Unit
        fields = [
            "id", "building", "block", "floor", "unit_number", "hostel_name", "description", "flat_type", "size_sqft", "bedrooms",
            "bathrooms", "balconies", "furnishing", "whole_rent", "extra_bills", "show_on_website", "status", "amenities",
        ]
        # `block` is optional; spelled out because the (building, block, number)
        # uniqueness rule would otherwise make DRF require it.
        extra_kwargs = {"block": {"required": False, "default": ""}}

    def validate_extra_bills(self, value):
        return clean_extra_bills(value)


class RoomSerializer(_WithAmenities):
    class Meta:
        model = Room
        fields = [
            "id", "unit", "room_number", "size_sqft", "attached_bath", "balcony", "ac",
            "furnishing", "whole_rent", "status", "description", "amenities",
        ]


class SeatSerializer(serializers.ModelSerializer):
    class Meta:
        model = Seat
        fields = [
            "id", "room", "seat_number", "rent", "extra_bills", "show_on_website", "size_sqft", "attached_bath",
            "balcony", "ac", "furnishing", "status", "notes",
        ]

    def validate_extra_bills(self, value):
        return clean_extra_bills(value)


class PhotoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Photo
        fields = ["id", "building", "unit", "room", "image", "caption", "is_cover"]

    def validate_image(self, value):
        if value.size > MAX_PHOTO_BYTES:
            raise serializers.ValidationError("Photo must be 5 MB or smaller.")
        return value

    def validate_extra_bills(self, value):
        return clean_extra_bills(value)

    def validate(self, attrs):
        owners = [attrs.get(k) for k in ("building", "unit", "room")]
        if self.instance is None and sum(o is not None for o in owners) != 1:
            raise serializers.ValidationError(
                "Choose exactly one of building, unit (flat) or room."
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        photo = super().create(validated_data)
        self._single_cover(photo)
        return photo

    @transaction.atomic
    def update(self, instance, validated_data):
        photo = super().update(instance, validated_data)
        self._single_cover(photo)
        return photo

    @staticmethod
    def _single_cover(photo):
        if photo.is_cover:
            siblings = Photo.objects.filter(
                building_id=photo.building_id, unit_id=photo.unit_id, room_id=photo.room_id
            ).exclude(pk=photo.pk)
            siblings.update(is_cover=False)


# ---- quick create ----------------------------------------------------------


class QuickSeatSerializer(serializers.Serializer):
    seat_number = serializers.CharField(max_length=20)
    rent = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))


class QuickRoomSerializer(serializers.Serializer):
    room_number = serializers.CharField(max_length=20)
    whole_rent = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True
    )
    extra_bills = serializers.ListField(required=False, default=list)
    seats = QuickSeatSerializer(many=True, required=False)

    def validate_seats(self, seats):
        numbers = [s["seat_number"] for s in seats]
        if len(numbers) != len(set(numbers)):
            raise serializers.ValidationError("Seat numbers must be different in a room.")
        return seats


class QuickFlatSerializer(serializers.Serializer):
    building = serializers.PrimaryKeyRelatedField(queryset=Building.objects.all())
    block = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    floor = serializers.IntegerField(min_value=0, default=0)
    unit_number = serializers.CharField(max_length=100)
    hostel_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")
    flat_type = serializers.ChoiceField(choices=FlatType.choices, default=FlatType.HOSTEL)
    whole_rent = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True
    )
    extra_bills = serializers.ListField(required=False, default=list)
    size_sqft = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    bedrooms = serializers.IntegerField(min_value=0, required=False, default=0)
    bathrooms = serializers.IntegerField(min_value=0, required=False, default=0)
    balconies = serializers.IntegerField(min_value=0, required=False, default=0)
    furnishing = serializers.ChoiceField(
        choices=Furnishing.choices, required=False, default=Furnishing.NONE
    )
    rooms = QuickRoomSerializer(many=True, required=False)

    def validate_extra_bills(self, value):
        return clean_extra_bills(value)

    def validate(self, attrs):
        if Unit.objects.filter(
            building=attrs["building"], block=attrs["block"], unit_number=attrs["unit_number"]
        ).exists():
            raise serializers.ValidationError(
                {"unit_number": "A flat with this name already exists in the building."}
            )
        if attrs["flat_type"] == FlatType.WHOLE:
            if attrs.get("rooms"):
                raise serializers.ValidationError({"rooms": "A whole flat has no rooms."})
            if attrs.get("whole_rent") is None:
                raise serializers.ValidationError({"whole_rent": "Give the flat rent."})
        numbers = [r["room_number"] for r in attrs.get("rooms", [])]
        if len(numbers) != len(set(numbers)):
            raise serializers.ValidationError({"rooms": "Room numbers must be different."})
        return attrs

    @transaction.atomic
    def create(self, data):
        flat = Unit.objects.create(
            building=data["building"], block=data["block"], floor=data["floor"],
            unit_number=data["unit_number"], hostel_name=data.get("hostel_name", ""),
            description=data["description"],
            whole_rent=data.get("whole_rent"), extra_bills=data.get("extra_bills", []), flat_type=data["flat_type"],
            size_sqft=data.get("size_sqft"), bedrooms=data.get("bedrooms", 0),
            bathrooms=data.get("bathrooms", 0), balconies=data.get("balconies", 0),
            furnishing=data.get("furnishing", Furnishing.NONE),
        )
        for r in data.get("rooms", []):
            room = Room.objects.create(
                unit=flat, room_number=r["room_number"], whole_rent=r.get("whole_rent")
            )
            Seat.objects.bulk_create(
                [Seat(room=room, seat_number=s["seat_number"], rent=s["rent"])
                 for s in r.get("seats", [])]
            )
        return flat
