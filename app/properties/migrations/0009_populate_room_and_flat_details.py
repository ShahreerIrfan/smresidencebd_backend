from django.db import migrations


def populate_room_and_flat_details(apps, schema_editor):
    Room = apps.get_model("properties", "Room")
    Unit = apps.get_model("properties", "Unit")

    for room in Room.objects.filter(size_sqft__isnull=True):
        room.size_sqft = 180
        room.save(update_fields=["size_sqft"])

    for flat in Unit.objects.all():
        changed = []
        if flat.size_sqft is None:
            flat.size_sqft = 1100
            changed.append("size_sqft")
        if flat.bedrooms == 0:
            flat.bedrooms = max(flat.rooms.count(), 2)
            changed.append("bedrooms")
        if flat.bathrooms == 0:
            flat.bathrooms = 2
            changed.append("bathrooms")
        if changed:
            flat.save(update_fields=changed)


class Migration(migrations.Migration):

    dependencies = [
        ("properties", "0008_populate_seat_details"),
    ]

    operations = [
        migrations.RunPython(
            populate_room_and_flat_details, migrations.RunPython.noop
        ),
    ]
