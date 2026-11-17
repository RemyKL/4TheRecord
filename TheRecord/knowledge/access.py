"""Shared care-profile access rules for chat, uploads and document previews.

- An older adult owns one care profile (``CareProfile.owner``).
- The owner can grant other registered users caregiver access
  (``accounts.CaregiverAccess``). Grants are read from the database on every
  request, so revoking one blocks the caregiver's next request.
- Active staff additionally reach unowned (synthetic demo) profiles for testing.
  Staff status never opens a profile that belongs to a user; staff need the
  owner's caregiver grant like anyone else.
"""
from django.db.models import Q

from .models import CareProfile


def is_signed_in(user):
    return user.is_authenticated and user.is_active


def can_access_chat(user):
    """Staff testing gate for the synthetic demo profile."""
    return is_signed_in(user) and user.is_staff


def accessible_profiles(user):
    if not is_signed_in(user):
        return CareProfile.objects.none()
    allowed = Q(owner=user) | Q(caregiver_access__caregiver=user)
    if user.is_staff:
        allowed |= Q(owner__isnull=True)
    return CareProfile.objects.filter(allowed).distinct()


def shared_profiles(user):
    """Profiles other people have shared with this user as a caregiver."""
    if not is_signed_in(user):
        return CareProfile.objects.none()
    return CareProfile.objects.filter(caregiver_access__caregiver=user).exclude(owner=user).order_by(
        "display_name", "pk"
    )


def owned_profile(user):
    if not is_signed_in(user):
        return None
    return CareProfile.objects.filter(owner=user).first()
