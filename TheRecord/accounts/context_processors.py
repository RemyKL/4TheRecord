from knowledge.selection import current_selection

from .models import Account, account_type


def account(request):
    """Lets navigation adapt to the account type, and shows a caregiver's selected patient."""
    kind = account_type(getattr(request, "user", None))
    context = {"account_type": kind, "is_patient": kind == Account.PATIENT, "is_caregiver": kind == Account.CAREGIVER}
    if hasattr(request, "session"):
        context["care_selection"] = current_selection(request)
    return context
