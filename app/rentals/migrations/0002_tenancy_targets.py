import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("properties", "0003_move_room_data"),
        ("rentals", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            "tenancy",
            "room",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="tenancies", to="properties.room"),
        ),
        migrations.AddField(
            "tenancy",
            "flat",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="tenancies", to="properties.unit"),
        ),
        migrations.AddField(
            "tenancy",
            "seat",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="tenancies", to="properties.seat"),
        ),
        migrations.AddField(
            "rentalapplication",
            "flat",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="applications", to="properties.unit"),
        ),
        migrations.AddField(
            "rentalapplication",
            "seat",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="applications", to="properties.seat"),
        ),
        migrations.AddField(
            "notice",
            "flat",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="notices", to="properties.unit"),
        ),
        migrations.AlterField(
            "notice",
            "audience",
            models.CharField(
                choices=[("ALL", "Everyone"), ("BUILDING", "One building"), ("FLAT", "One flat"), ("ROOM", "One room")],
                default="ALL",
                max_length=10,
            ),
        ),
    ]
