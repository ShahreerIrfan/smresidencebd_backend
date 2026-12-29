from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("properties", "0003_move_room_data"),
        ("rentals", "0003_move_tenancy_data"),
    ]

    operations = [
        migrations.RemoveConstraint("room", "room_capacity_gte_1"),
        migrations.RemoveField("room", "room_type"),
        migrations.RemoveField("room", "capacity"),
        migrations.RemoveField("room", "monthly_rent"),
        migrations.DeleteModel("RoomImage"),
    ]
