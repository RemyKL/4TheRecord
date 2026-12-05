"""Add Patient/Caregiver account types and classify every existing user.

Migration plan (no user, care profile, record or grant is deleted):

1. Anyone who owns a care profile becomes a Patient. Their profile, documents
   and the grants they gave to others are untouched.
2. Everyone else becomes a Caregiver. Their existing grants keep working.
3. Accounts that were acting as both (owning a profile *and* holding a grant to
   someone else's profile) become Patients, because their own records can't
   move. The grants they hold are kept in ``CaregiverAccess`` but paused: access
   checks only honour grants held by caregiver accounts. The profile owner
   sees each paused grant on Manage caregivers and can remove it; the person
   can sign up for a separate caregiver account and be granted access again.

Reversing the migration drops the account types. Paused grants were never
changed, so they work again exactly as before.
"""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def classify_users(apps, schema_editor):
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    Account = apps.get_model("accounts", "Account")
    CareProfile = apps.get_model("knowledge", "CareProfile")
    owners = set(CareProfile.objects.filter(owner__isnull=False).values_list("owner_id", flat=True))
    Account.objects.bulk_create(
        Account(user_id=pk, account_type="patient" if pk in owners else "caregiver")
        for pk in User.objects.exclude(account__isnull=False).values_list("pk", flat=True).iterator()
    )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
        ("knowledge", "0004_document_index_queue"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Account",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("account_type", models.CharField(choices=[("patient", "Patient"), ("caregiver", "Caregiver")], max_length=16)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="account", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.RunPython(classify_users, migrations.RunPython.noop),
    ]
