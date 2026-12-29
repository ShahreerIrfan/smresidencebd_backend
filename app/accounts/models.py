from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models

from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        CUSTOMER = "CUSTOMER", "Customer"

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=255, blank=True)
    mobile = models.CharField(max_length=15, unique=True, null=True, blank=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.CUSTOMER)
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    date_joined = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        self.mobile = self.mobile or None
        super().save(*args, **kwargs)

    def __str__(self):
        return self.full_name or self.email


class CustomerProfile(models.Model):
    class RentalPreference(models.TextChoices):
        SEAT = "SEAT", "Seat"
        ROOM = "ROOM", "Room"
        FULL_FLAT = "FULL_FLAT", "Full Flat"

    class DocumentType(models.TextChoices):
        NID = "NID", "National ID"
        PASSPORT = "PASSPORT", "Passport"
        BIRTH_REG = "BIRTH_REG", "Birth Registration"

    class OccupationType(models.TextChoices):
        STUDENT = "STUDENT", "Student"
        JOB = "JOB", "Employed"
        BUSINESS = "BUSINESS", "Business"
        OTHER = "OTHER", "Other"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )

    rental_preference = models.CharField(
        max_length=10, choices=RentalPreference.choices, blank=True, default=""
    )
    document_type = models.CharField(max_length=10, choices=DocumentType.choices)
    document_number = models.CharField(max_length=50)

    # Address line = house / road / village. Upazila (thana) and district are
    # kept separately so they can be filtered and reported on.
    permanent_address = models.TextField()
    permanent_upazila = models.CharField(max_length=100, blank=True, default="")
    permanent_district = models.CharField(max_length=100, blank=True, default="")
    current_address = models.TextField(blank=True)
    current_upazila = models.CharField(max_length=100, blank=True, default="")
    current_district = models.CharField(max_length=100, blank=True, default="")
    same_as_permanent = models.BooleanField(default=False)

    occupation_type = models.CharField(
        max_length=10, choices=OccupationType.choices, default=OccupationType.OTHER
    )
    # School / university / workplace name. Optional.
    institution = models.CharField(max_length=255, blank=True)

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
