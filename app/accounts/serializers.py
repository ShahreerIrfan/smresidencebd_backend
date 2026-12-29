import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .managers import normalize_mobile
from .models import CustomerProfile

User = get_user_model()


# Bangladeshi identity document formats (digits/letters only, no separators).
DOCUMENT_PATTERNS = {
    "NID": (re.compile(r"^(\d{10}|\d{13}|\d{17})$"), "NID must be 10, 13 or 17 digits."),
    "BIRTH_REG": (re.compile(r"^\d{17}$"), "Birth registration number must be 17 digits."),
    "PASSPORT": (
        re.compile(r"^[A-Z]{1,2}\d{7}$"),
        "Passport number looks like A1234567 (1-2 letters, then 7 digits).",
    ),
}


def clean_document_number(document_type, raw):
    value = re.sub(r"[\s-]", "", raw or "").upper()
    pattern, message = DOCUMENT_PATTERNS[document_type]
    if not pattern.match(value):
        raise serializers.ValidationError({"document_number": message})
    return value


class CustomerProfileSerializer(serializers.ModelSerializer):
    document_number = serializers.CharField(write_only=True)
    document_number_masked = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = CustomerProfile
        fields = [
            "rental_preference",
            "document_type",
            "document_number",
            "document_number_masked",
            "permanent_address",
            "permanent_upazila",
            "permanent_district",
            "current_address",
            "current_upazila",
            "current_district",
            "same_as_permanent",
            "occupation_type",
            "institution",
            "emergency_contact_name",
            "emergency_contact_relationship",
            "emergency_contact_mobile",
        ]

    def get_document_number_masked(self, obj):
        num = obj.document_number
        if len(num) <= 4:
            return "\u2022" * 4
        return "\u2022" * (len(num) - 4) + num[-4:]


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    mobile = serializers.CharField(max_length=15)

    accept_terms = serializers.BooleanField()
    accept_privacy = serializers.BooleanField()
    terms_version = serializers.CharField(max_length=20, default="1.0")
    privacy_version = serializers.CharField(max_length=20, default="1.0")

    rental_preference = serializers.ChoiceField(
        choices=CustomerProfile.RentalPreference.choices, required=False, default=""
    )
    document_type = serializers.ChoiceField(
        choices=CustomerProfile.DocumentType.choices
    )
    document_number = serializers.CharField(max_length=50)

    permanent_address = serializers.CharField()
    permanent_upazila = serializers.CharField(max_length=100)
    permanent_district = serializers.CharField(max_length=100)
    current_address = serializers.CharField(required=False, allow_blank=True, default="")
    current_upazila = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    current_district = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    same_as_permanent = serializers.BooleanField(default=False)

    occupation_type = serializers.ChoiceField(choices=CustomerProfile.OccupationType.choices)
    institution = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")

    emergency_contact_name = serializers.CharField(max_length=255)
    emergency_contact_relationship = serializers.CharField(max_length=100)
    emergency_contact_mobile = serializers.CharField(max_length=15)

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email=email).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return email

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_mobile(self, value):
        try:
            canonical = normalize_mobile(value)
        except ValueError:
            raise serializers.ValidationError(
                "Enter a valid Bangladeshi mobile number (01XXXXXXXXX or +8801XXXXXXXXX)."
            )
        if User.objects.filter(mobile=canonical).exists():
            raise serializers.ValidationError("A user with this mobile number already exists.")
        return canonical

    def validate_accept_terms(self, value):
        if not value:
            raise serializers.ValidationError("You must accept the Terms of Service.")
        return value

    def validate_accept_privacy(self, value):
        if not value:
            raise serializers.ValidationError("You must accept the Privacy Policy.")
        return value

    def validate_emergency_contact_mobile(self, value):
        try:
            return normalize_mobile(value)
        except ValueError:
            raise serializers.ValidationError("Enter a valid Bangladeshi mobile number.")

    def validate(self, attrs):
        attrs["document_number"] = clean_document_number(
            attrs["document_type"], attrs["document_number"]
        )
        if not attrs["same_as_permanent"] and not (
            attrs["current_address"].strip()
            and attrs["current_upazila"].strip()
            and attrs["current_district"].strip()
        ):
            raise serializers.ValidationError(
                {"current_address": "Enter the current address or tick \"same as permanent\"."}
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        now = timezone.now()
        user = User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            full_name=validated_data["full_name"],
            mobile=validated_data["mobile"],
            role=User.Role.CUSTOMER,
        )
        current = {
            "current_address": validated_data["current_address"],
            "current_upazila": validated_data["current_upazila"],
            "current_district": validated_data["current_district"],
        }
        if validated_data["same_as_permanent"]:
            current = {
                "current_address": validated_data["permanent_address"],
                "current_upazila": validated_data["permanent_upazila"],
                "current_district": validated_data["permanent_district"],
            }

        CustomerProfile.objects.create(
            user=user,
            rental_preference=validated_data["rental_preference"],
            document_type=validated_data["document_type"],
            document_number=validated_data["document_number"],
            permanent_address=validated_data["permanent_address"],
            permanent_upazila=validated_data["permanent_upazila"],
            permanent_district=validated_data["permanent_district"],
            **current,
            same_as_permanent=validated_data["same_as_permanent"],
            occupation_type=validated_data["occupation_type"],
            institution=validated_data["institution"],
            emergency_contact_name=validated_data["emergency_contact_name"],
            emergency_contact_relationship=validated_data["emergency_contact_relationship"],
            emergency_contact_mobile=validated_data["emergency_contact_mobile"],
            terms_accepted_at=now,
            terms_version=validated_data.get("terms_version", "1.0"),
            privacy_accepted_at=now,
            privacy_version=validated_data.get("privacy_version", "1.0"),
        )
        return user


class UserSerializer(serializers.ModelSerializer):
    customer_profile = CustomerProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "mobile",
            "role",
            "avatar",
            "is_active",
            "date_joined",
            "customer_profile",
        ]
        read_only_fields = fields


class ProfileSerializer(serializers.ModelSerializer):
    customer_profile = CustomerProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "mobile",
            "role",
            "avatar",
            "customer_profile",
        ]
        read_only_fields = ["id", "email", "role", "customer_profile"]

    def validate_mobile(self, value):
        if not value:
            return None
        try:
            canonical = normalize_mobile(value)
        except ValueError:
            raise serializers.ValidationError(
                "Enter a valid Bangladeshi mobile number (01XXXXXXXXX or +8801XXXXXXXXX)."
            )
        clash = User.objects.filter(mobile=canonical).exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("A user with this mobile number already exists.")
        return canonical

    def validate_avatar(self, value):
        if value is None:
            return value
        if value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("Avatar must be 2 MB or smaller.")
        return value


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_old_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value
