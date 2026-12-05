"""The care profile a caregiver is currently working in (US14).

The selected profile's id is kept in the session, but the session is never
trusted: on every request the id is checked against the caregiver's current
grants (``shared_profiles``). A selection whose grant was revoked is dropped,
and the page says so without naming the patient.

Only caregiver accounts select a profile. Patients always work in their own
profile, and staff keep the demo profile.
"""
from dataclasses import dataclass, field

from accounts.models import Account, account_type

from .access import is_signed_in, shared_profiles

SESSION_KEY = "selected_care_profile_id"


@dataclass
class Selection:
    profiles: list = field(default_factory=list)  # every profile shared with the caregiver
    profile: object = None                         # the selected one, or None
    revoked: bool = False                          # the previous selection lost its grant


def uses_selector(user):
    # Staff keep the existing demo-profile behaviour even with a caregiver account.
    return is_signed_in(user) and not user.is_staff and account_type(user) == Account.CAREGIVER


def current_selection(request):
    """The caregiver's validated selection, or None for everyone else. Cached per request."""
    if hasattr(request, "_care_selection"):
        return request._care_selection
    selection = None
    if uses_selector(request.user):
        profiles = list(shared_profiles(request.user))
        stored = request.session.get(SESSION_KEY)
        profile = next((item for item in profiles if item.pk == stored), None)
        revoked = stored is not None and profile is None
        if profile is None and len(profiles) == 1:
            # One shared profile needs no choice.
            profile = profiles[0]
        _store(request, profile)
        selection = Selection(profiles, profile, revoked)
    request._care_selection = selection
    return selection


def select(request, profile):
    """Select a profile the caller has already checked the user can access."""
    _store(request, profile)
    if hasattr(request, "_care_selection"):
        del request._care_selection


def _store(request, profile):
    pk = profile.pk if profile else None
    if request.session.get(SESSION_KEY) == pk:
        return
    if pk is None:
        request.session.pop(SESSION_KEY, None)
    else:
        request.session[SESSION_KEY] = pk
