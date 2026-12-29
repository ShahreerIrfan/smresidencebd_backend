from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_user_avatar")]

    operations = [
        # The old free-text "occupation" held a workplace/institution name.
        migrations.RenameField("customerprofile", "occupation", "institution"),
        migrations.AddField(
            "customerprofile",
            "occupation_type",
            models.CharField(
                max_length=10,
                default="OTHER",
                choices=[
                    ("STUDENT", "Student"),
                    ("JOB", "Employed"),
                    ("BUSINESS", "Business"),
                    ("OTHER", "Other"),
                ],
            ),
        ),
        migrations.AddField(
            "customerprofile",
            "permanent_upazila",
            models.CharField(max_length=100, blank=True, default=""),
        ),
        migrations.AddField(
            "customerprofile",
            "permanent_district",
            models.CharField(max_length=100, blank=True, default=""),
        ),
        migrations.AddField(
            "customerprofile",
            "current_upazila",
            models.CharField(max_length=100, blank=True, default=""),
        ),
        migrations.AddField(
            "customerprofile",
            "current_district",
            models.CharField(max_length=100, blank=True, default=""),
        ),
    ]
