from django.conf import settings
from django.db import models

from knowledge.models import CareProfile


class CaregiverAccess(models.Model):
    """A profile owner's grant letting another registered user use their care profile.

    Revoking access deletes the row; access checks query this table on every
    request, so the caregiver's next request is refused.
    """

    care_profile = models.ForeignKey(CareProfile, on_delete=models.CASCADE, related_name="caregiver_access")
    caregiver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="caregiver_access"
    )
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("caregiver__username",)
        constraints = [
            models.UniqueConstraint(fields=("care_profile", "caregiver"), name="unique_caregiver_access")
        ]
        verbose_name = "caregiver access"
        verbose_name_plural = "caregiver access"

    def __str__(self):
        return f"{self.caregiver} → {self.care_profile}"
