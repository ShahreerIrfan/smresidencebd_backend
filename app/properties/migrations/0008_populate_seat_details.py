from django.db import migrations


def populate_seat_details(apps, schema_editor):
    Seat = apps.get_model("properties", "Seat")
    for seat in Seat.objects.select_related("room").all():
        room = seat.room
        seat.size_sqft = room.size_sqft if room.size_sqft is not None else 180
        seat.attached_bath = room.attached_bath
        seat.balcony = room.balcony
        seat.ac = room.ac
        seat.furnishing = room.furnishing
        seat.save(
            update_fields=[
                "size_sqft",
                "attached_bath",
                "balcony",
                "ac",
                "furnishing",
            ]
        )


class Migration(migrations.Migration):

    dependencies = [
        ("properties", "0007_seat_ac_seat_attached_bath_seat_balcony_and_more"),
    ]

    operations = [
        migrations.RunPython(populate_seat_details, migrations.RunPython.noop),
    ]
