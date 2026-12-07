from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from knowledge.access import owned_profile, paused_shared_profiles

from .forms import CaregiverGrantForm, CaregiverRegistrationForm, PatientRegistrationForm
from .models import Account, CaregiverAccess, account_type

SIGNUP_FORMS = {Account.PATIENT: PatientRegistrationForm, Account.CAREGIVER: CaregiverRegistrationForm}


@never_cache
@require_GET
def register_choice(request):
    if request.user.is_authenticated:
        return redirect("home")
    return render(request, "accounts/register_choice.html", {"active_page": "register"})


@sensitive_post_parameters("password1", "password2")
@never_cache
@require_http_methods(["GET", "POST"])
def register(request, kind):
    if request.user.is_authenticated:
        return redirect("home")
    form = SIGNUP_FORMS[kind](request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("home")
    return render(request, "accounts/register.html", {"form": form, "kind": kind, "active_page": "register"},
                  status=400 if form.is_bound else 200)


def render_caregivers(request, profile, form, status=200):
    access = profile.caregiver_access.select_related("caregiver__account") if profile else []
    return render(request, "accounts/caregivers.html", {
        "owned": profile,
        # Keep the nav's Chat link on the user's own profile.
        "profile": profile,
        "form": form,
        "caregivers": access,
        "paused": paused_shared_profiles(request.user),
        "active_page": "caregivers",
    }, status=status)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def caregivers(request):
    """Patients grant, list and remove caregivers for the care profile they own."""
    if account_type(request.user) == Account.CAREGIVER:
        # Caregivers find their shared profiles on the home page.
        if request.method == "GET":
            return redirect("home")
        return HttpResponseForbidden("Caregiver accounts can't give access to care profiles.")
    profile = owned_profile(request.user)
    if request.method == "GET":
        return render_caregivers(request, profile, CaregiverGrantForm(profile=profile) if profile else None)
    if profile is None:
        return render_caregivers(request, None, None, status=403)
    form = CaregiverGrantForm(request.POST, profile=profile)
    if form.is_valid():
        try:
            with transaction.atomic():
                CaregiverAccess.objects.create(care_profile=profile, caregiver=form.caregiver)
        except IntegrityError:
            form.add_error("username", f"{form.caregiver.username} already has access.")
        else:
            messages.success(request, f"{form.caregiver.username} can now use your care profile.")
            return redirect("caregivers")
    return render_caregivers(request, profile, form, status=400)


@login_required
@never_cache
@require_POST
def revoke_caregiver(request, access_id):
    # Only the owner of the profile can revoke; anyone else gets a 404.
    access = get_object_or_404(
        CaregiverAccess.objects.select_related("caregiver"),
        pk=access_id, care_profile__owner=request.user, care_profile__owner__is_active=True,
    )
    username = access.caregiver.username
    access.delete()
    messages.success(request, f"{username} no longer has access to your care profile.")
    return redirect("caregivers")
