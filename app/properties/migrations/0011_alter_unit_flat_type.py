from django.db import migrations, models
from django.db.models import Q


def delete_rooms_data(apps, schema_editor):
    Unit = apps.get_model("properties", "Unit")
    Room = apps.get_model("properties", "Room")
    Photo = apps.get_model("properties", "Photo")
    Tenancy = apps.get_model("rentals", "Tenancy")
    RentCharge = apps.get_model("rentals", "RentCharge")
    Payment = apps.get_model("rentals", "Payment")

    room_flats = Unit.objects.filter(flat_type="ROOMS")
    target_rooms = Room.objects.filter(unit__flat_type__in=["ROOMS", "WHOLE"])

    tenancy_q = Q(flat__in=room_flats) | Q(room__in=target_rooms)
    tenancies = Tenancy.objects.filter(tenancy_q)
    charges = RentCharge.objects.filter(tenancy__in=tenancies)
    Payment.objects.filter(charge__in=charges).delete()
    charges.delete()
    tenancies.delete()

    Photo.objects.filter(Q(unit__in=room_flats) | Q(room__in=target_rooms)).delete()
    target_rooms.delete()
    room_flats.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("properties", "0010_unit_hostel_name"),
        ("rentals", "0005_hostelmealmonth_mealentry"),
    ]

    operations = [
        migrations.RunPython(delete_rooms_data, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="unit",
            name="flat_type",
            field=models.CharField(
                choices=[
                    ("HOSTEL", "Hostel (rented seat by seat)"),
                    ("WHOLE", "Whole flat"),
                ],
                default="HOSTEL",
                max_length=6,
            ),
        ),
    ]
