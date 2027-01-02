"""Day-to-day operations: applications, tenancies, bills, payments, notices, requests."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from app.properties import availability
from app.properties.models import Room, Seat, Unit
from app.rentals.models import (
    Notice,
    Payment,
    RentalApplication,
    RentCharge,
    ServiceRequest,
    Tenancy,
)

User = get_user_model()

TARGET_MODELS = {"seat": Seat, "room": Room, "flat": Unit}


def person(user):
    return {
        "id": user.pk,
        "name": user.full_name or user.email,
        "email": user.email,
        "mobile": user.mobile,
    }


def location_parts(target):
    """Building, flat, room, seat: as deep as the rented target goes."""
    flat = availability.flat_of(target)
    kind = availability.kind_of(target)
    block = f"ব্লক {flat.block}, " if flat.block else ""
    parts = [flat.building.name, f"{block}ফ্ল্যাট {flat.unit_number}"]
    if kind == "SEAT":
        parts += [f"রুম {target.room.room_number}", f"সিট {target.seat_number}"]
    elif kind == "ROOM":
        parts.append(f"রুম {target.room_number}")
    return parts


def target_ref(target):
    if target is None:
        return None
    kind = availability.kind_of(target)
    slug = {"SEAT": "seat", "ROOM": "room", "FULL_FLAT": "flat"}[kind]
    flat = availability.flat_of(target)
    room = target if isinstance(target, Room) else getattr(target, "room", None)
    parts = [
        flat.building.name,
        f"ব্লক {flat.block}" if flat.block else None,
        f"ফ্ল্যাট {flat.unit_number}",
        f"রুম {room.room_number}" if room else None,
        f"সিট {target.seat_number}" if isinstance(target, Seat) else None,
    ]
    label = " · ".join(p for p in parts if p)
    return {"kind": slug, "id": target.pk, "label": label}


def get_target(kind, pk):
    model = TARGET_MODELS.get(kind)
    obj = model.objects.filter(pk=pk).first() if model else None
    if obj is None:
        raise serializers.ValidationError({"target": "That seat, room or flat does not exist."})
    return obj


class TargetInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=list(TARGET_MODELS))
    id = serializers.IntegerField(min_value=1)


class ApplicationSerializer(serializers.ModelSerializer):
    applicant = serializers.SerializerMethodField()
    target = serializers.SerializerMethodField()

    class Meta:
        model = RentalApplication
        fields = [
            "id", "applicant", "room_type", "target", "desired_move_in", "message",
            "status", "admin_note", "created_at", "reviewed_at",
        ]

    def get_applicant(self, obj):
        return person(obj.applicant)

    def get_target(self, obj):
        return target_ref(obj.target)


class TenancySerializer(serializers.ModelSerializer):
    resident = serializers.SerializerMethodField()
    target = serializers.SerializerMethodField()
    building = serializers.CharField(source="unit.building.name", read_only=True)
    building_id = serializers.IntegerField(source="unit.building_id", read_only=True)
    due_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, default=Decimal("0.00")
    )

    class Meta:
        model = Tenancy
        fields = [
            "id", "resident", "target", "building", "building_id", "due_amount",
            "start_date", "end_date", "monthly_rent", "security_deposit",
            "advance_months", "advance_remaining", "due_day", "status",
        ]

    def get_resident(self, obj):
        return person(obj.resident)

    def get_target(self, obj):
        return target_ref(obj.target)


class TenancyDetailSerializer(TenancySerializer):
    customer_profile = serializers.SerializerMethodField()
    charges = serializers.SerializerMethodField()

    class Meta(TenancySerializer.Meta):
        fields = TenancySerializer.Meta.fields + ["customer_profile", "charges"]

    def get_customer_profile(self, obj):
        u = obj.resident
        p = getattr(u, "customer_profile", None)
        avatar = None
        if u.avatar:
            req = self.context.get("request")
            avatar = req.build_absolute_uri(u.avatar.url) if req else u.avatar.url
        return {
            "date_joined": u.date_joined,
            "is_active": u.is_active,
            "avatar": avatar,
            "rental_preference": p.rental_preference if p else "",
            "document_type": p.document_type if p else "",
            "document_number": p.document_number if p else "",
            "permanent_address": p.permanent_address if p else "",
            "permanent_upazila": p.permanent_upazila if p else "",
            "permanent_district": p.permanent_district if p else "",
            "current_address": p.current_address if p else "",
            "current_upazila": p.current_upazila if p else "",
            "current_district": p.current_district if p else "",
            "same_as_permanent": p.same_as_permanent if p else False,
            "occupation_type": p.occupation_type if p else "",
            "institution": p.institution if p else "",
            "emergency_contact_name": p.emergency_contact_name if p else "",
            "emergency_contact_relationship": p.emergency_contact_relationship if p else "",
            "emergency_contact_mobile": p.emergency_contact_mobile if p else "",
            "terms_accepted_at": p.terms_accepted_at if p else None,
            "privacy_accepted_at": p.privacy_accepted_at if p else None,
        }

    def get_charges(self, obj):
        from app.rentals import services

        qs = services.charges_with_paid(obj.charges.order_by("-period")[:12])
        return [
            {
                "id": c.pk,
                "period": c.period,
                "amount": str(c.amount),
                "paid_total": str(c.paid_total),
                "due_date": c.due_date,
                "status": c.status,
            }
            for c in qs
        ]


class TenancyCreateSerializer(serializers.Serializer):
    resident = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role="CUSTOMER", is_active=True)
    )
    target = TargetInput()
    start_date = serializers.DateField(required=False)
    monthly_rent = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False
    )
    security_deposit = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, default=0
    )
    advance_months = serializers.IntegerField(min_value=0, max_value=2, default=0)
    due_day = serializers.IntegerField(min_value=1, max_value=28, default=10)

    def validate_resident(self, user):
        if Tenancy.objects.filter(resident=user, status=Tenancy.Status.ACTIVE).exists():
            raise serializers.ValidationError("This resident already has an active tenancy.")
        return user


class TenancyEditSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenancy
        fields = ["monthly_rent", "security_deposit", "due_day", "end_date"]


class ResidentSerializer(serializers.ModelSerializer):
    has_active_tenancy = serializers.BooleanField(read_only=True)
    document = serializers.SerializerMethodField()
    occupation_type = serializers.CharField(source="customer_profile.occupation_type", default="")
    emergency_contact = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "full_name", "email", "mobile", "date_joined", "has_active_tenancy",
            "document", "occupation_type", "emergency_contact",
        ]

    def get_document(self, obj):
        p = getattr(obj, "customer_profile", None)
        if not p:
            return None
        n = p.document_number
        masked = "\u2022" * max(len(n) - 4, 4) + (n[-4:] if len(n) > 4 else "")
        return {"type": p.document_type, "number": masked}

    def get_emergency_contact(self, obj):
        p = getattr(obj, "customer_profile", None)
        if not p:
            return None
        return {
            "name": p.emergency_contact_name,
            "relationship": p.emergency_contact_relationship,
            "mobile": p.emergency_contact_mobile,
        }


class ChargeSerializer(serializers.ModelSerializer):
    resident = serializers.SerializerMethodField()
    target = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    paid_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = RentCharge
        fields = [
            "id", "tenancy", "resident", "target", "period", "amount",
            "base_rent", "extra_bills_amount", "extra_bills_detail", "advance_covered",
            "paid_amount", "balance", "due_date", "status",
        ]

    def get_resident(self, obj):
        return person(obj.tenancy.resident)

    def get_target(self, obj):
        return str(obj.tenancy.target)


class PaymentSerializer(serializers.ModelSerializer):
    resident = serializers.SerializerMethodField()
    period = serializers.DateField(source="charge.period", read_only=True)
    target = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    bill = serializers.SerializerMethodField()
    by_admin = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            "id", "charge", "resident", "target", "location", "bill", "by_admin", "period", "amount", "method", "transaction_id",
            "paid_at", "status", "note",
        ]
        read_only_fields = ["status"]

    def get_resident(self, obj):
        return person(obj.charge.tenancy.resident)

    def get_target(self, obj):
        return str(obj.charge.tenancy.target)

    def get_location(self, obj):
        return location_parts(obj.charge.tenancy.target)

    def get_by_admin(self, obj):
        return obj.recorded_by_id != obj.charge.tenancy.resident_id

    def validate(self, attrs):
        if attrs["amount"] > attrs["charge"].balance:
            raise serializers.ValidationError(
                {"amount": "বকেয়া পরিমাণের চেয়ে বেশি টাকা নেওয়া যাবে না।"}
            )
        return attrs

    def get_bill(self, obj):
        charge = obj.charge
        return {
            "amount": f"{charge.amount:.2f}",
            "extra_bills_amount": f"{charge.extra_bills_amount:.2f}",
            "extra_bills_detail": charge.extra_bills_detail,
            "advance_covered": charge.advance_covered,
            "balance": f"{charge.balance:.2f}",
        }


class NoticeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notice
        fields = [
            "id", "title", "body", "audience", "building", "flat", "room",
            "is_published", "published_at", "created_at",
        ]
        read_only_fields = ["published_at"]

    def validate(self, attrs):
        probe = {
            f: attrs.get(f, getattr(self.instance, f, None))
            for f in ("audience", "building", "flat", "room")
        }
        try:
            Notice(**probe).clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        return attrs


class ServiceRequestSerializer(serializers.ModelSerializer):
    resident = serializers.SerializerMethodField()
    place = serializers.SerializerMethodField()

    class Meta:
        model = ServiceRequest
        fields = [
            "id", "resident", "place", "kind", "category", "title", "description",
            "status", "admin_note", "created_at",
        ]
        read_only_fields = [
            "kind", "category", "title", "description", "created_at",
        ]

    def get_resident(self, obj):
        return person(obj.resident)

    def get_place(self, obj):
        return str(obj.tenancy.target) if obj.tenancy_id else None
