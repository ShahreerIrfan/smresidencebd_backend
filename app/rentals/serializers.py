from rest_framework import serializers

from app.properties.models import Room

from .models import (
    Notice,
    Payment,
    RentalApplication,
    RentCharge,
    ServiceRequest,
    Tenancy,
)


class TenancySerializer(serializers.ModelSerializer):
    room_number = serializers.CharField(source="room.room_number")
    room_type = serializers.CharField(source="room.room_type")
    block = serializers.CharField(source="room.unit.block")
    floor = serializers.IntegerField(source="room.unit.floor")
    building = serializers.CharField(source="room.unit.building.name")
    capacity = serializers.IntegerField(source="room.capacity")
    shared_with = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    images = serializers.SerializerMethodField()

    class Meta:
        model = Tenancy
        fields = [
            "id",
            "building",
            "block",
            "floor",
            "room_number",
            "room_type",
            "capacity",
            "shared_with",
            "monthly_rent",
            "security_deposit",
            "due_day",
            "start_date",
            "end_date",
            "cover_image",
            "images",
        ]

    def _url(self, image):
        request = self.context.get("request")
        url = image.image.url
        return request.build_absolute_uri(url) if request else url

    def get_shared_with(self, obj):
        """Total residents currently in the room (the design's "শেয়ার ২ জন")."""
        return obj.room.tenancies.filter(status=Tenancy.Status.ACTIVE).count()

    def get_images(self, obj):
        return [self._url(i) for i in obj.room.images.all()]

    def get_cover_image(self, obj):
        first = obj.room.images.first()
        return self._url(first) if first else None


class RentSummarySerializer(serializers.Serializer):
    period = serializers.DateField(allow_null=True)
    status = serializers.CharField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    paid = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    percent_paid = serializers.IntegerField()
    next_due_date = serializers.DateField()
    outstanding = serializers.DecimalField(max_digits=12, decimal_places=2)


class NoticeSerializer(serializers.ModelSerializer):
    is_read = serializers.BooleanField(read_only=True)

    class Meta:
        model = Notice
        fields = ["id", "title", "body", "published_at", "is_read"]


class RentChargeSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    paid_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = RentCharge
        fields = [
            "id",
            "period",
            "amount",
            "paid_amount",
            "balance",
            "due_date",
            "status",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    period = serializers.DateField(source="charge.period", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "period",
            "amount",
            "method",
            "transaction_id",
            "paid_at",
            "status",
        ]


class ServiceRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceRequest
        fields = [
            "id",
            "kind",
            "category",
            "title",
            "description",
            "status",
            "admin_note",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "status", "admin_note", "created_at", "updated_at"]


class RentalApplicationSerializer(serializers.ModelSerializer):
    class Meta:
        model = RentalApplication
        fields = [
            "id",
            "room_type",
            "building",
            "room",
            "desired_move_in",
            "message",
            "status",
            "admin_note",
            "created_at",
        ]
        read_only_fields = ["id", "status", "admin_note", "created_at"]

    def validate(self, attrs):
        user = self.context["request"].user
        if RentalApplication.objects.filter(
            applicant=user, status=RentalApplication.Status.SUBMITTED
        ).exists():
            raise serializers.ValidationError(
                "You already have an application under review."
            )
        room = attrs.get("room")
        if room and room.status != Room.Status.AVAILABLE:
            raise serializers.ValidationError({"room": "This room is not available."})
        return attrs
