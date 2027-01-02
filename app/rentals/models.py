from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from app.properties import availability
from app.properties.models import Building, RentKind, Room, Seat, Unit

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
    # Exactly one of flat / room / seat is set: what is being rented.
    flat = models.ForeignKey(
        Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="tenancies"
    )
    room = models.ForeignKey(
        Room, on_delete=models.PROTECT, null=True, blank=True, related_name="tenancies"
    )
    seat = models.ForeignKey(
        Seat, on_delete=models.PROTECT, null=True, blank=True, related_name="tenancies"
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    # Snapshot of the agreed rent: later changes to the place's rent must not
    # rewrite history.
    monthly_rent = models.DecimalField(
        validators=[MinValueValidator(Decimal("0.01"))], **MONEY
    )
    security_deposit = models.DecimalField(default=0, **MONEY)
    advance_months = models.PositiveSmallIntegerField(
        default=0,
        validators=[MaxValueValidator(2)],
        help_text="Advance rent months collected at move-in (0, 1, or 2).",
    )
    advance_remaining = models.PositiveSmallIntegerField(
        default=0,
        validators=[MaxValueValidator(2)],
    )
    due_day = models.PositiveSmallIntegerField(
        default=10,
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
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(flat__isnull=False, room__isnull=True, seat__isnull=True)
                    | models.Q(flat__isnull=True, room__isnull=False, seat__isnull=True)
                    | models.Q(flat__isnull=True, room__isnull=True, seat__isnull=False)
                ),
                name="tenancy_has_exactly_one_target",
            ),
        ]

    @property
    def target(self):
        return self.seat or self.room or self.flat

    @property
    def kind(self):
        return availability.kind_of(self.target)

    @property
    def unit(self):
        """The flat this tenancy sits in (the flat itself for a whole-flat rental)."""
        return availability.flat_of(self.target)

    @property
    def building(self):
        return self.unit.building

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be before start date."})
        chosen = [x for x in (self.flat_id, self.room_id, self.seat_id) if x]
        if len(chosen) != 1:
            raise ValidationError("Choose exactly one of flat, room or seat.")
        if self.status == self.Status.ACTIVE:
            availability.ensure_free(self.target, exclude_tenancy_id=self.pk)

    def __str__(self):
        return f"{self.resident} – {self.target}"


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
    amount = models.DecimalField(validators=[MinValueValidator(Decimal("0.00"))], **MONEY)
    base_rent = models.DecimalField(default=Decimal("0.00"), **MONEY)
    extra_bills_amount = models.DecimalField(default=Decimal("0.00"), **MONEY)
    extra_bills_detail = models.JSONField(default=list, blank=True)
    advance_covered = models.BooleanField(default=False)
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
        OTHER = "OTHER", "Others"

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
        FLAT = "FLAT", "One flat"
        ROOM = "ROOM", "One room"

    title = models.CharField(max_length=200)
    body = models.TextField()
    audience = models.CharField(
        max_length=10, choices=Audience.choices, default=Audience.ALL
    )
    building = models.ForeignKey(
        Building, on_delete=models.CASCADE, null=True, blank=True, related_name="notices"
    )
    flat = models.ForeignKey(
        Unit, on_delete=models.CASCADE, null=True, blank=True, related_name="notices"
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
        if self.audience == self.Audience.FLAT and not self.flat_id:
            raise ValidationError({"flat": "Choose a flat for this audience."})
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
    room_type = models.CharField(max_length=10, choices=RentKind.choices)
    building = models.ForeignKey(
        Building, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # What was asked for: at most one of flat / room / seat (none = just a preference).
    flat = models.ForeignKey(
        Unit, on_delete=models.SET_NULL, null=True, blank=True, related_name="applications"
    )
    room = models.ForeignKey(
        Room, on_delete=models.SET_NULL, null=True, blank=True, related_name="applications"
    )
    seat = models.ForeignKey(
        Seat, on_delete=models.SET_NULL, null=True, blank=True, related_name="applications"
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

    @property
    def target(self):
        return self.seat or self.room or self.flat

    def __str__(self):
        return f"Application by {self.applicant} ({self.get_status_display()})"


class HostelMealMonth(models.Model):
    """Per-hostel monthly meal rate."""

    hostel = models.ForeignKey(
        Unit, on_delete=models.CASCADE, related_name="meal_months"
    )
    month = models.DateField(help_text="First day of the month, e.g. 2026-12-01.")
    meal_price = models.DecimalField(
        validators=[MinValueValidator(Decimal("0.00"))], default=Decimal("0.00"), **MONEY
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-month"]
        constraints = [
            models.UniqueConstraint(
                fields=["hostel", "month"], name="unique_meal_price_per_hostel_month"
            )
        ]

    def __str__(self):
        return f"{self.hostel} – {self.month:%Y-%m}: {self.meal_price}"


class MealEntry(models.Model):
    """Daily meal count for a member in a hostel."""

    hostel = models.ForeignKey(
        Unit, on_delete=models.CASCADE, related_name="meal_entries"
    )
    resident = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="meal_entries"
    )
    date = models.DateField()
    count = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date", "resident_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["hostel", "resident", "date"],
                name="unique_meal_entry_per_resident_day",
            )
        ]

    def __str__(self):
        return f"{self.resident} – {self.date}: {self.count}"


class LedgerEntry(models.Model):
    """Money in or out that is not a rent payment: expenses and other income."""

    class Kind(models.TextChoices):
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"

    CATEGORIES = {
        Kind.INCOME: ("MEAL", "SERVICE_FEE", "OTHER"),
        Kind.EXPENSE: (
            "ELECTRICITY", "WATER", "GAS", "INTERNET", "SALARY", "MAINTENANCE",
            "CLEANING", "BUILDING_RENT", "FOOD", "OTHER",
        ),
    }

    kind = models.CharField(max_length=7, choices=Kind.choices)
    category = models.CharField(max_length=20)
    amount = models.DecimalField(validators=[MinValueValidator(Decimal("0.01"))], **MONEY)
    date = models.DateField()
    method = models.CharField(
        max_length=10, choices=Payment.Method.choices, default=Payment.Method.CASH
    )
    building = models.ForeignKey(
        "properties.Building",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="ledger_entries"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name_plural = "ledger entries"

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} ({self.date})"
