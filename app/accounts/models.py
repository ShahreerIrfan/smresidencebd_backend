from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        CUSTOMER = "CUSTOMER", "Customer"

    mobile = models.CharField(max_length=15, unique=True)
    full_name = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    date_joined = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "mobile"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"

    def __str__(self):
        return f"{self.full_name or self.mobile}"


class CustomerProfile(models.Model):
    class RentalPreference(models.TextChoices):
        SEAT = "SEAT", "Seat"
        ROOM = "ROOM", "Room"
        FULL_FLAT = "FULL_FLAT", "Full Flat"

    class DocumentType(models.TextChoices):
        NID = "NID", "National ID"
        PASSPORT = "PASSPORT", "Passport"
        BIRTH_REG = "BIRTH_REG", "Birth Registration"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )

    rental_preference = models.CharField(
        max_length=10, choices=RentalPreference.choices
    )
    document_type = models.CharField(max_length=10, choices=DocumentType.choices)
    document_number = models.CharField(max_length=50)

    permanent_address = models.TextField()
    current_address = models.TextField(blank=True)
    same_as_permanent = models.BooleanField(default=False)

    occupation = models.CharField(max_length=255, blank=True)

    emergency_contact_name = models.CharField(max_length=255)
    emergency_contact_relationship = models.CharField(max_length=100)
    emergency_contact_mobile = models.CharField(max_length=15)

    terms_accepted_at = models.DateTimeField()
    terms_version = models.CharField(max_length=20, default="1.0")
    privacy_accepted_at = models.DateTimeField()
    privacy_version = models.CharField(max_length=20, default="1.0")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "customer profile"
        verbose_name_plural = "customer profiles"

    def __str__(self):
        return f"Profile: {self.user}"
