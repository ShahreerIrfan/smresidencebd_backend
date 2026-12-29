from django.db import migrations


def forwards(apps, schema_editor):
    Room = apps.get_model("properties", "Room")
    Seat = apps.get_model("properties", "Seat")
    Tenancy = apps.get_model("rentals", "Tenancy")
    Application = apps.get_model("rentals", "RentalApplication")

    def seats_of(room_id):
        return list(Seat.objects.filter(room_id=room_id).order_by("id"))

    # Every old record pointed at a Room whose old type tells us what was rented.
    used = {}
    for t in Tenancy.objects.exclude(room__isnull=True).order_by("status", "id"):
        room = Room.objects.get(pk=t.room_id)
        if room.room_type == "SEAT":
            seats = seats_of(room.pk)
            taken = used.setdefault(room.pk, 0)
            if not seats:
                continue
            t.seat = seats[min(taken, len(seats) - 1)] if t.status == "ACTIVE" else seats[0]
            if t.status == "ACTIVE":
                used[room.pk] = taken + 1
            t.room = None
            t.save(update_fields=["seat", "room"])
        elif room.room_type == "FULL_FLAT":
            t.flat_id = room.unit_id
            t.room = None
            t.save(update_fields=["flat", "room"])

    for a in Application.objects.exclude(room__isnull=True):
        room = Room.objects.get(pk=a.room_id)
        if room.room_type == "SEAT":
            seats = seats_of(room.pk)
            a.seat = seats[0] if seats else None
            a.room = None
            a.save(update_fields=["seat", "room"])
        elif room.room_type == "FULL_FLAT":
            a.flat_id = room.unit_id
            a.room = None
            a.save(update_fields=["flat", "room"])


class Migration(migrations.Migration):
    dependencies = [("rentals", "0002_tenancy_targets")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
