from decimal import Decimal

from rest_framework import serializers

from app.properties import availability
from app.properties.models import RentKind
from app.properties.serializers import SLUG, photo_urls

from .models import (
    Notice,
    Payment,
    RentalApplication,
    RentCharge,
    ServiceRequest,
    Tenancy,
)


class TenancySerializer(serializers.ModelSerializer):
    kind = serializers.SerializerMethodField()
    label = serializers.SerializerMethodField()
    building = serializers.CharField(source="unit.building.name")
    block = serializers.CharField(source="unit.block")
    floor = serializers.IntegerField(source="unit.floor")
    flat_number = serializers.CharField(source="unit.unit_number")
    room_number = serializers.SerializerMethodField()
    seat_number = serializers.SerializerMethodField()
    shared_with = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    images = serializers.SerializerMethodField()

    class Meta:
        model = Tenancy
        fields = [
            "id",
            "kind",
            "label",
            "building",
            "block",
            "floor",
            "flat_number",
            "room_number",
            "seat_number",
            "shared_with",
            "monthly_rent",
            "security_deposit",
            "due_day",
            "start_date",
            "end_date",
            "cover_image",
            "images",
        ]

    def get_kind(self, obj):
        return SLUG[obj.kind]

    def get_label(self, obj):
        return str(obj.target)

    def get_room_number(self, obj):
        room = obj.room or (obj.seat.room if obj.seat_id else None)
        return room.room_number if room else None

    def get_seat_number(self, obj):
        return obj.seat.seat_number if obj.seat_id else None

    def get_shared_with(self, obj):
        """Residents currently in the same room (the design's "শেয়ার ২ জন")."""
        if obj.seat_id:
            return Tenancy.objects.filter(
                status=Tenancy.Status.ACTIVE, seat__room_id=obj.seat.room_id
            ).count()
        return 1

    def get_images(self, obj):
        return photo_urls(obj.target, self.context.get("request"))

    def get_cover_image(self, obj):
        urls = self.get_images(obj)
        return urls[0] if urls else None


class RentSummarySerializer(serializers.Serializer):
    period = serializers.DateField(allow_null=True)
    status = serializers.CharField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    base_rent = serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True)
    extra_bills_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, allow_null=True
    )
    extra_bills_detail = serializers.ListField(default=list)
    advance_covered = serializers.BooleanField(default=False)
    paid = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    percent_paid = serializers.IntegerField()
    next_due_date = serializers.DateField()
    outstanding = serializers.DecimalField(max_digits=12, decimal_places=2)
    due_day = serializers.IntegerField()
    advance_months = serializers.IntegerField()
    advance_remaining = serializers.IntegerField()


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
            "base_rent",
            "extra_bills_amount",
            "extra_bills_detail",
            "advance_covered",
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


class PaymentCreateSerializer(serializers.Serializer):
    charge = serializers.PrimaryKeyRelatedField(queryset=RentCharge.objects.all())
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01")
    )
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    transaction_id = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    note = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )

    def validate_charge(self, charge):
        user = self.context["request"].user
        if charge.tenancy.resident_id != user.pk:
            raise serializers.ValidationError("You can only pay your own bills.")
        if charge.balance <= 0:
            raise serializers.ValidationError("এই বিলের কোনো বকেয়া নেই।")
        return charge

    def validate(self, attrs):
        method = attrs["method"]
        txn = (attrs.get("transaction_id") or "").strip()
        if method in (Payment.Method.BKASH, Payment.Method.NAGAD) and not txn:
            raise serializers.ValidationError(
                {"transaction_id": "বিকাশ বা নগদ পেমেন্টের জন্য ট্রানজেকশন আইডি দিন।"}
            )
        if attrs["amount"] > attrs["charge"].balance:
            raise serializers.ValidationError(
                {"amount": "বকেয়া পরিমাণের চেয়ে বেশি টাকা দেওয়া যাবে না।"}
            )
        attrs["transaction_id"] = txn
        return attrs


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
    room_type = serializers.ChoiceField(choices=RentKind.choices, required=False)

    class Meta:
        model = RentalApplication
        fields = [
            "id",
            "room_type",
            "building",
            "flat",
            "room",
            "seat",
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
        targets = [attrs.get(k) for k in ("flat", "room", "seat") if attrs.get(k)]
        if len(targets) > 1:
            raise serializers.ValidationError("Choose only one of flat, room or seat.")
        if targets:
            target = targets[0]
            if not availability.is_available(target):
                raise serializers.ValidationError(
                    "This place is not available for rent right now."
                )
            attrs["room_type"] = availability.kind_of(target)
            attrs["building"] = availability.flat_of(target).building
        elif not attrs.get("room_type"):
            raise serializers.ValidationError(
                {"room_type": "Choose what kind of place you want."}
            )
        return attrs
