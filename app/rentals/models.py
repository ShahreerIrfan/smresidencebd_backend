from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from app.properties.models import Building, Room

User = settings.AUTH_USER_MODEL
MONEY = {"max_digits": 10, "decimal_places": 2}


class Tenancy(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACTIVE = "ACTIVE", "Active"
        ENDED = "ENDED", "Ended"

    resident = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="tenancies"
    )
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="tenancies")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    # Snapshot of the agreed rent: later changes to Room.monthly_rent must not
    # rewrite history.
    monthly_rent = models.DecimalField(
        validators=[MinValueValidator(Decimal("0.01"))], **MONEY
    )
    security_deposit = models.DecimalField(default=0, **MONEY)
    due_day = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text="Day of the month rent is due (1-28).",
    )
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ACTIVE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "tenancies"
        ordering = ["-start_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["resident"],
                condition=models.Q(status="ACTIVE"),
                name="one_active_tenancy_per_resident",
            )
        ]

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be before start date."})
        if self.status == self.Status.ACTIVE and self.room_id:
            others = Tenancy.objects.filter(
                room_id=self.room_id, status=self.Status.ACTIVE
            ).exclude(pk=self.pk)
            if others.count() >= self.room.capacity:
                raise ValidationError("This room is already at full capacity.")

    def __str__(self):
        return f"{self.resident} – {self.room}"


class RentCharge(models.Model):
    """One month's rent bill. Status is derived from payments, never stored."""

    class Status(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partially paid"
        PAID = "PAID", "Paid"
        OVERDUE = "OVERDUE", "Overdue"

    tenancy = models.ForeignKey(
        Tenancy, on_delete=models.CASCADE, related_name="charges"
    )
    period = models.DateField(help_text="First day of the billed month.")
    amount = models.DecimalField(validators=[MinValueValidator(Decimal("0.01"))], **MONEY)
    due_date = models.DateField()
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenancy", "period"], name="unique_charge_per_month"
            )
        ]

    def clean(self):
        if self.period and self.period.day != 1:
            raise ValidationError({"period": "Period must be the first day of a month."})

    @property
    def paid_amount(self):
        annotated = getattr(self, "paid_total", None)
        if annotated is not None:
            return annotated
        total = self.payments.filter(status=Payment.Status.CONFIRMED).aggregate(
            t=Sum("amount")
        )["t"]
        return total or Decimal("0")

    @property
    def balance(self):
        return max(self.amount - self.paid_amount, Decimal("0"))

    @property
    def status(self):
        paid = self.paid_amount
        if paid >= self.amount:
            return self.Status.PAID
        if self.due_date < timezone.localdate():
            return self.Status.OVERDUE
        return self.Status.PARTIAL if paid > 0 else self.Status.UNPAID

    def __str__(self):
        return f"{self.tenancy} – {self.period:%Y-%m}"


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        BKASH = "BKASH", "bKash"
        NAGAD = "NAGAD", "Nagad"
        BANK = "BANK", "Bank transfer"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"

    charge = models.ForeignKey(
        RentCharge, on_delete=models.PROTECT, related_name="payments"
    )
    amount = models.DecimalField(validators=[MinValueValidator(Decimal("0.01"))], **MONEY)
    method = models.CharField(max_length=10, choices=Method.choices)
    transaction_id = models.CharField(max_length=100, blank=True)
    paid_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.CONFIRMED
    )
    recorded_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payments",
    )
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_at", "-id"]

    def __str__(self):
        return f"{self.amount} ({self.get_method_display()}) – {self.charge}"


class ServiceRequest(models.Model):
    class Kind(models.TextChoices):
        REQUEST = "REQUEST", "Service request"
        COMPLAINT = "COMPLAINT", "Complaint / problem"

    class Category(models.TextChoices):
        MAINTENANCE = "MAINTENANCE", "Maintenance"
        CLEANING = "CLEANING", "Cleaning"
        WATER_FILTER = "WATER_FILTER", "Water filter"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    resident = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="service_requests"
    )
    tenancy = models.ForeignKey(
        Tenancy,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_requests",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.REQUEST)
    category = models.CharField(
        max_length=15, choices=Category.choices, default=Category.OTHER
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.title}"


class Notice(models.Model):
    class Audience(models.TextChoices):
        ALL = "ALL", "Everyone"
        BUILDING = "BUILDING", "One building"
        ROOM = "ROOM", "One room"

    title = models.CharField(max_length=200)
    body = models.TextField()
    audience = models.CharField(
        max_length=10, choices=Audience.choices, default=Audience.ALL
    )
    building = models.ForeignKey(
        Building, on_delete=models.CASCADE, null=True, blank=True, related_name="notices"
    )
    room = models.ForeignKey(
        Room, on_delete=models.CASCADE, null=True, blank=True, related_name="notices"
    )
    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def clean(self):
        if self.audience == self.Audience.BUILDING and not self.building_id:
            raise ValidationError({"building": "Choose a building for this audience."})
        if self.audience == self.Audience.ROOM and not self.room_id:
            raise ValidationError({"room": "Choose a room for this audience."})

    def save(self, *args, **kwargs):
        if self.is_published and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class NoticeRead(models.Model):
    notice = models.ForeignKey(Notice, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notice_reads")
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["notice", "user"], name="unique_notice_read_per_user"
            )
        ]

    def __str__(self):
        return f"{self.user} read {self.notice}"


class RentalApplication(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    applicant = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="rental_applications"
    )
    room_type = models.CharField(max_length=10, choices=Room.RoomType.choices)
    building = models.ForeignKey(
        Building, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    room = models.ForeignKey(
        Room, on_delete=models.SET_NULL, null=True, blank=True, related_name="applications"
    )
    desired_move_in = models.DateField(null=True, blank=True)
    message = models.TextField(blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.SUBMITTED
    )
    reviewed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["applicant"],
                condition=models.Q(status="SUBMITTED"),
                name="one_open_application_per_user",
            )
        ]

    def __str__(self):
        return f"Application by {self.applicant} ({self.get_status_display()})"
