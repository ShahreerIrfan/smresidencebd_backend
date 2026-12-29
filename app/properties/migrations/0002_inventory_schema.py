import django.core.validators
import django.db.models.deletion
from decimal import Decimal

from django.db import migrations, models

MONEY = {"max_digits": 10, "decimal_places": 2}
STATUS = [("AVAILABLE", "Available"), ("MAINTENANCE", "Under maintenance")]
FURNISHING = [("NONE", "Unfurnished"), ("SEMI", "Semi-furnished"), ("FULL", "Fully furnished")]


def rent_field(help_text):
    return models.DecimalField(
        null=True,
        blank=True,
        validators=[django.core.validators.MinValueValidator(Decimal("0.01"))],
        help_text=help_text,
        **MONEY,
    )


class Migration(migrations.Migration):
    dependencies = [("properties", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="Amenity",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, unique=True)),
                ("icon", models.CharField(blank=True, help_text="Optional icon name for the website.", max_length=40)),
            ],
            options={"verbose_name_plural": "amenities", "ordering": ["name"]},
        ),
        # Building
        migrations.AddField("building", "landmark", models.CharField(blank=True, max_length=200)),
        migrations.AddField("building", "map_lat", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
        migrations.AddField("building", "map_lng", models.DecimalField(blank=True, decimal_places=6, max_digits=9, null=True)),
        migrations.AddField("building", "total_floors", models.PositiveSmallIntegerField(blank=True, null=True)),
        migrations.AddField("building", "description", models.TextField(blank=True)),
        migrations.AddField("building", "amenities", models.ManyToManyField(blank=True, related_name="buildings", to="properties.amenity")),
        # Flat
        migrations.AlterModelOptions("unit", options={"ordering": ["building", "block", "floor", "unit_number"], "verbose_name": "flat"}),
        migrations.AddField("unit", "size_sqft", models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField("unit", "bedrooms", models.PositiveSmallIntegerField(default=0)),
        migrations.AddField("unit", "bathrooms", models.PositiveSmallIntegerField(default=0)),
        migrations.AddField("unit", "balconies", models.PositiveSmallIntegerField(default=0)),
        migrations.AddField("unit", "furnishing", models.CharField(choices=FURNISHING, default="NONE", max_length=5)),
        migrations.AddField("unit", "whole_rent", rent_field("Monthly rent for the whole flat. Leave empty if it is not rented as a whole.")),
        migrations.AddField("unit", "status", models.CharField(choices=STATUS, default="AVAILABLE", max_length=12)),
        migrations.AddField("unit", "amenities", models.ManyToManyField(blank=True, related_name="units", to="properties.amenity")),
        # Room
        migrations.AddField("room", "size_sqft", models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField("room", "attached_bath", models.BooleanField(default=False)),
        migrations.AddField("room", "balcony", models.BooleanField(default=False)),
        migrations.AddField("room", "ac", models.BooleanField(default=False)),
        migrations.AddField("room", "furnishing", models.CharField(choices=FURNISHING, default="NONE", max_length=5)),
        migrations.AddField("room", "whole_rent", rent_field("Monthly rent for the whole room. Leave empty if it is only rented seat by seat.")),
        migrations.AddField("room", "amenities", models.ManyToManyField(blank=True, related_name="rooms", to="properties.amenity")),
        # Seat
        migrations.CreateModel(
            name="Seat",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("seat_number", models.CharField(max_length=20)),
                ("rent", models.DecimalField(validators=[django.core.validators.MinValueValidator(Decimal("0.01"))], **MONEY)),
                ("status", models.CharField(choices=STATUS, default="AVAILABLE", max_length=12)),
                ("notes", models.CharField(blank=True, max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("room", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="seats", to="properties.room")),
            ],
            options={"ordering": ["room", "seat_number"]},
        ),
        migrations.AddConstraint("seat", models.UniqueConstraint(fields=("room", "seat_number"), name="unique_seat_number_per_room")),
        # Photo
        migrations.CreateModel(
            name="Photo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image", models.ImageField(upload_to="properties/")),
                ("caption", models.CharField(blank=True, max_length=150)),
                ("is_cover", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("building", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="photos", to="properties.building")),
                ("room", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="photos", to="properties.room")),
                ("unit", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="photos", to="properties.unit")),
            ],
            options={"ordering": ["-is_cover", "id"]},
        ),
        migrations.AddConstraint(
            "photo",
            models.CheckConstraint(
                condition=(
                    models.Q(building__isnull=False, unit__isnull=True, room__isnull=True)
                    | models.Q(building__isnull=True, unit__isnull=False, room__isnull=True)
                    | models.Q(building__isnull=True, unit__isnull=True, room__isnull=False)
                ),
                name="photo_has_exactly_one_owner",
            ),
        ),
    ]
