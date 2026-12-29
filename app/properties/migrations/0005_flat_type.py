from django.db import migrations, models


def infer_type(apps, schema_editor):
    Unit = apps.get_model("properties", "Unit")
    for flat in Unit.objects.all():
        rooms = list(flat.rooms.all())
        if any(r.seats.exists() for r in rooms):
            flat.flat_type = "HOSTEL"
        elif rooms:
            flat.flat_type = "ROOMS"
        else:
            flat.flat_type = "WHOLE"
        flat.save(update_fields=["flat_type"])


class Migration(migrations.Migration):
    dependencies = [("properties", "0004_drop_legacy_room_fields")]

    operations = [
        migrations.AddField(
            model_name="unit",
            name="flat_type",
            field=models.CharField(
                choices=[
                    ("HOSTEL", "Hostel (rented seat by seat)"),
                    ("ROOMS", "Rooms (rented room by room)"),
                    ("WHOLE", "Whole flat"),
                ],
                default="ROOMS",
                max_length=6,
            ),
        ),
        migrations.RunPython(infer_type, migrations.RunPython.noop),
    ]
