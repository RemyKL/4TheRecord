from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import pre_save
from django.dispatch import receiver

from knowledge.models import CareProfile


class Account(models.Model):
    """The account type chosen at signup, kept beside Django's own User.

    - Patients own a care profile and decide which caregivers can use it.
    - Caregivers never own a care profile; they use profiles shared with them.

    Users created outside signup (``createsuperuser``, the admin) have no
    Account until an administrator adds one, so they can't be given access.
    """

    PATIENT = "patient"
    CAREGIVER = "caregiver"
    TYPES = [(PATIENT, "Patient"), (CAREGIVER, "Caregiver")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="account")
    account_type = models.CharField(max_length=16, choices=TYPES)

    def __str__(self):
        return f"{self.user} ({self.get_account_type_display()})"

    def clean(self):
        if self.account_type == self.CAREGIVER and CareProfile.objects.filter(owner_id=self.user_id).exists():
            raise ValidationError({"account_type": "This user owns a care profile, so it must be a patient account."})

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


@receiver(pre_save, sender=CareProfile)
def caregivers_cannot_own_profiles(sender, instance, raw=False, **kwargs):
    if raw or instance.owner_id is None:
        return
    if Account.objects.filter(user_id=instance.owner_id, account_type=Account.CAREGIVER).exists():
        raise ValidationError("Caregiver accounts can't own a care profile.")


def account_type(user):
    """The user's account type, or None (signed out, or no Account yet)."""
    if not getattr(user, "is_authenticated", False):
        return None
    try:
        return user.account.account_type
    except Account.DoesNotExist:
        return None


class CaregiverAccessQuerySet(models.QuerySet):
    def active(self):
        """Grants that open a profile: only those held by a caregiver account."""
        return self.filter(caregiver__account__account_type=Account.CAREGIVER)

    def paused(self):
        """Grants kept from before account types whose holder isn't a caregiver."""
        return self.exclude(caregiver__account__account_type=Account.CAREGIVER)


class CaregiverAccess(models.Model):
    """A patient's grant letting a caregiver account use their care profile.

    Revoking access deletes the row; access checks query this table on every
    request, so the caregiver's next request is refused. Grants held by an
    account that isn't a caregiver (left over from before account types) are
    kept but give no access; see migration 0002.
    """

    care_profile = models.ForeignKey(CareProfile, on_delete=models.CASCADE, related_name="caregiver_access")
    caregiver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="caregiver_access"
    )
    granted_at = models.DateTimeField(auto_now_add=True)

    objects = CaregiverAccessQuerySet.as_manager()

    class Meta:
        ordering = ("caregiver__username",)
        constraints = [
            models.UniqueConstraint(fields=("care_profile", "caregiver"), name="unique_caregiver_access")
        ]
        verbose_name = "caregiver access"
        verbose_name_plural = "caregiver access"

    def __str__(self):
        return f"{self.caregiver} → {self.care_profile}"

    @property
    def is_paused(self):
        return account_type(self.caregiver) != Account.CAREGIVER
