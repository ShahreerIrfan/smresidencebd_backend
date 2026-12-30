from django.db import migrations


def fix_seat1_email(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    if User.objects.filter(email="seat@gmail.com").exists():
        return
    User.objects.filter(email="seat@gamil.com").update(email="seat@gmail.com")


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0006_seed_15_customers"),
    ]

    operations = [
        migrations.RunPython(fix_seat1_email, migrations.RunPython.noop),
    ]
