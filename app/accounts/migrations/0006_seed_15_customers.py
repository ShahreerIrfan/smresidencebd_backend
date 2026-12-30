from django.contrib.auth.hashers import make_password
from django.db import migrations
from django.utils import timezone


def seed_customers(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    CustomerProfile = apps.get_model("accounts", "CustomerProfile")

    now = timezone.now()
    password_hash = make_password("1234567I")

    specs = [("seat@gamil.com", 1)] + [
        (f"seat{i}@gmail.com", i) for i in range(2, 16)
    ]

    for email, idx in specs:
        mobile = f"+88017110000{idx:02d}"
        if User.objects.filter(email=email).exists():
            continue
        if User.objects.filter(mobile=mobile).exists():
            mobile = None
        user = User.objects.create(
            email=email,
            full_name=f"Seat Customer {idx}",
            mobile=mobile,
            role="CUSTOMER",
            is_active=True,
            password=password_hash,
        )
        CustomerProfile.objects.create(
            user=user,
            rental_preference="SEAT",
            document_type="NID",
            document_number=f"19901234567{idx:02d}",
            permanent_address=f"রোড {idx}, মহাখালী, ঢাকা",
            permanent_upazila="মহাখালী",
            permanent_district="ঢাকা",
            current_address=f"রোড {idx}, মহাখালী, ঢাকা",
            current_upazila="মহাখালী",
            current_district="ঢাকা",
            same_as_permanent=True,
            occupation_type="STUDENT",
            institution="Dhaka University",
            emergency_contact_name=f"Guardian {idx}",
            emergency_contact_relationship="অভিভাবক",
            emergency_contact_mobile=f"+88018110000{idx:02d}",
            terms_accepted_at=now,
            privacy_accepted_at=now,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0005_rental_preference_optional"),
    ]

    operations = [
        migrations.RunPython(seed_customers, migrations.RunPython.noop),
    ]
