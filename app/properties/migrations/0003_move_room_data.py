from django.db import migrations


def forwards(apps, schema_editor):
    Room = apps.get_model("properties", "Room")
    Seat = apps.get_model("properties", "Seat")
    Unit = apps.get_model("properties", "Unit")
    RoomImage = apps.get_model("properties", "RoomImage")
    Photo = apps.get_model("properties", "Photo")

    for room in Room.objects.all():
        if room.room_type == "SEAT":
            for n in range(1, room.capacity + 1):
                Seat.objects.create(room=room, seat_number=str(n), rent=room.monthly_rent)
        elif room.room_type == "FULL_FLAT":
            unit = Unit.objects.get(pk=room.unit_id)
            if unit.whole_rent is None:
                unit.whole_rent = room.monthly_rent
                unit.save(update_fields=["whole_rent"])
        else:
            room.whole_rent = room.monthly_rent
            room.save(update_fields=["whole_rent"])

    for image in RoomImage.objects.all():
        Photo.objects.create(
            room_id=image.room_id,
            image=image.image,
            caption=image.caption,
            is_cover=image.is_cover,
        )


class Migration(migrations.Migration):
    dependencies = [("properties", "0002_inventory_schema")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
