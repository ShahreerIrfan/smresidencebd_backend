"""Inventory: Building -> Flat (Unit) -> Room -> Seat.

Three things can be rented: a whole Flat, a whole Room, or a single Seat. Each
has its own rent; a null rent on a Flat/Room means it is not rented as a whole.
Which of them is free at any moment is decided in `availability.py`.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

MONEY = {"max_digits": 10, "decimal_places": 2}


class RentKind(models.TextChoices):
    SEAT = "SEAT", "Seat"
    ROOM = "ROOM", "Room"
    FULL_FLAT = "FULL_FLAT", "Full Flat"


class Status(models.TextChoices):
    AVAILABLE = "AVAILABLE", "Available"
    MAINTENANCE = "MAINTENANCE", "Under maintenance"


class FlatType(models.TextChoices):
    HOSTEL = "HOSTEL", "Hostel (rented seat by seat)"
    WHOLE = "WHOLE", "Whole flat"


class Furnishing(models.TextChoices):
    NONE = "NONE", "Unfurnished"
    SEMI = "SEMI", "Semi-furnished"
    FULL = "FULL", "Fully furnished"


class Amenity(models.Model):
    """A facility an admin can attach to a building, flat or room (Wi-Fi, lift...)."""

    name = models.CharField(max_length=80, unique=True)
    icon = models.CharField(
        max_length=40, blank=True, help_text="Optional icon name for the website."
    )

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "amenities"

    def __str__(self):
        return self.name


class Building(models.Model):
    name = models.CharField(max_length=150, unique=True)
    address = models.TextField()
    area = models.CharField(max_length=100, default="মহাখালী")
    landmark = models.CharField(max_length=200, blank=True)
    map_lat = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    map_lng = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True
    )
    total_floors = models.PositiveSmallIntegerField(null=True, blank=True)
    description = models.TextField(blank=True)
    amenities = models.ManyToManyField(Amenity, blank=True, related_name="buildings")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def clean(self):
        if (self.map_lat is None) != (self.map_lng is None):
            raise ValidationError("Give both map latitude and longitude, or neither.")

    def __str__(self):
        return self.name


class Unit(models.Model):
    """A flat inside a building."""

    building = models.ForeignKey(
        Building, on_delete=models.CASCADE, related_name="units"
    )
    block = models.CharField(max_length=20, blank=True)
    floor = models.PositiveSmallIntegerField(default=0)
    # The flat's display name (e.g. "বি-২" or "Rose View").
    unit_number = models.CharField(max_length=100)
    hostel_name = models.CharField(max_length=120, blank=True, default="")
    description = models.TextField(blank=True)
    flat_type = models.CharField(
        max_length=6, choices=FlatType.choices, default=FlatType.HOSTEL
    )
    size_sqft = models.PositiveIntegerField(null=True, blank=True)
    bedrooms = models.PositiveSmallIntegerField(default=0)
    bathrooms = models.PositiveSmallIntegerField(default=0)
    balconies = models.PositiveSmallIntegerField(default=0)
    furnishing = models.CharField(
        max_length=5, choices=Furnishing.choices, default=Furnishing.NONE
    )
    whole_rent = models.DecimalField(
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Monthly rent for the whole flat. Leave empty if it is not rented as a whole.",
        **MONEY,
    )
    extra_bills = models.JSONField(default=list, blank=True)
    show_on_website = models.BooleanField(default=True)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.AVAILABLE
    )
    amenities = models.ManyToManyField(Amenity, blank=True, related_name="units")

    class Meta:
        verbose_name = "flat"
        ordering = ["building", "block", "floor", "unit_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["building", "block", "unit_number"],
                name="unique_unit_per_building_block",
            )
        ]

    def __str__(self):
        block = f"ব্লক {self.block} " if self.block else ""
        return f"{self.building.name} – {block}ফ্ল্যাট {self.unit_number}"


class Room(models.Model):
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="rooms")
    room_number = models.CharField(max_length=20)
    size_sqft = models.PositiveIntegerField(null=True, blank=True)
    attached_bath = models.BooleanField(default=False)
    balcony = models.BooleanField(default=False)
    ac = models.BooleanField(default=False)
    furnishing = models.CharField(
        max_length=5, choices=Furnishing.choices, default=Furnishing.NONE
    )
    whole_rent = models.DecimalField(
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Monthly rent for the whole room. Leave empty if it is only rented seat by seat.",
        **MONEY,
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.AVAILABLE
    )
    description = models.TextField(blank=True)
    amenities = models.ManyToManyField(Amenity, blank=True, related_name="rooms")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["unit", "room_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "room_number"], name="unique_room_number_per_unit"
            ),
        ]

    @property
    def building(self):
        return self.unit.building

    def __str__(self):
        block = f"ব্লক {self.unit.block} – " if self.unit.block else ""
        return f"{block}রুম {self.room_number}"


class Seat(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="seats")
    seat_number = models.CharField(max_length=20)
    rent = models.DecimalField(
        validators=[MinValueValidator(Decimal("0.01"))], **MONEY
    )
    extra_bills = models.JSONField(default=list, blank=True)
    show_on_website = models.BooleanField(default=True)
    size_sqft = models.PositiveIntegerField(null=True, blank=True)
    attached_bath = models.BooleanField(default=False)
    balcony = models.BooleanField(default=False)
    ac = models.BooleanField(default=False)
    furnishing = models.CharField(
        max_length=5, choices=Furnishing.choices, default=Furnishing.NONE
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.AVAILABLE
    )
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["room", "seat_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["room", "seat_number"], name="unique_seat_number_per_room"
            )
        ]

    @property
    def unit(self):
        return self.room.unit

    @property
    def building(self):
        return self.room.unit.building

    def __str__(self):
        return f"{self.room} – সিট {self.seat_number}"


class Photo(models.Model):
    """A picture of a building, a flat or a room (exactly one of the three)."""

    building = models.ForeignKey(
        Building, on_delete=models.CASCADE, null=True, blank=True, related_name="photos"
    )
    unit = models.ForeignKey(
        Unit, on_delete=models.CASCADE, null=True, blank=True, related_name="photos"
    )
    room = models.ForeignKey(
        Room, on_delete=models.CASCADE, null=True, blank=True, related_name="photos"
    )
    image = models.ImageField(upload_to="properties/")
    caption = models.CharField(max_length=150, blank=True)
    is_cover = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_cover", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(building__isnull=False, unit__isnull=True, room__isnull=True)
                    | models.Q(building__isnull=True, unit__isnull=False, room__isnull=True)
                    | models.Q(building__isnull=True, unit__isnull=True, room__isnull=False)
                ),
                name="photo_has_exactly_one_owner",
            )
        ]

    def clean(self):
        owners = [self.building_id, self.unit_id, self.room_id]
        if sum(x is not None for x in owners) != 1:
            raise ValidationError("A photo belongs to exactly one building, flat or room.")

    def __str__(self):
        return f"Photo of {self.building or self.unit or self.room}"
