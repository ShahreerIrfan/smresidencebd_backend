from django.db import models


class Building(models.Model):
    name = models.CharField(max_length=150, unique=True)
    address = models.TextField()
    area = models.CharField(max_length=100, default="মহাখালী")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Unit(models.Model):
    """A flat inside a building."""

    building = models.ForeignKey(
        Building, on_delete=models.CASCADE, related_name="units"
    )
    block = models.CharField(max_length=20, blank=True)
    floor = models.PositiveSmallIntegerField(default=0)
    unit_number = models.CharField(max_length=20)

    class Meta:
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
    class RoomType(models.TextChoices):
        SEAT = "SEAT", "Seat"
        ROOM = "ROOM", "Room"
        FULL_FLAT = "FULL_FLAT", "Full Flat"

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        MAINTENANCE = "MAINTENANCE", "Under maintenance"

    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="rooms")
    room_number = models.CharField(max_length=20)
    room_type = models.CharField(max_length=10, choices=RoomType.choices)
    capacity = models.PositiveSmallIntegerField(
        default=1, help_text="Maximum residents who can live here at once."
    )
    monthly_rent = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.AVAILABLE
    )
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["unit", "room_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "room_number"], name="unique_room_number_per_unit"
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__gte=1), name="room_capacity_gte_1"
            ),
        ]

    @property
    def building(self):
        return self.unit.building

    @property
    def occupant_count(self):
        annotated = getattr(self, "active_occupants", None)
        if annotated is not None:
            return annotated
        return self.tenancies.filter(status="ACTIVE").count()

    @property
    def available_seats(self):
        return max(self.capacity - self.occupant_count, 0)

    def __str__(self):
        block = f"ব্লক {self.unit.block} – " if self.unit.block else ""
        return f"{block}রুম {self.room_number}"


class RoomImage(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="rooms/")
    caption = models.CharField(max_length=150, blank=True)
    is_cover = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_cover", "id"]

    def __str__(self):
        return f"Image of {self.room}"
