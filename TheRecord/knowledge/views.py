import logging
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .access import can_access_chat, owned_profile
from .forms import DocumentUploadForm
from .models import CareProfile, KnowledgeSource


logger = logging.getLogger(__name__)


def demo_profile():
    """Testing entry point, not an account/profile selection policy."""
    # Unowned only: a user naming their own profile "[DEMO] …" must not become the staff demo.
    profiles = CareProfile.objects.filter(owner__isnull=True, display_name__regex=r"^\[DEMO\]")
    configured = str(getattr(settings, "DEMO_CARE_PROFILE_ID", "")).strip()
    if configured:
        if not configured.isdecimal() or len(configured) > 19:
            return None
        profile_id = int(configured)
        if not 0 < profile_id <= 9223372036854775807:
            return None
        return profiles.filter(pk=profile_id).first()
    return profiles.order_by("pk").first()


def nav_profile(user):
    """The profile linked from navigation: the user's own, else the staff demo."""
    return owned_profile(user) or (demo_profile() if can_access_chat(user) else None)


@never_cache
@require_GET
def home(request):
    owned = owned_profile(request.user)
    profile = nav_profile(request.user)
    return render(request, "knowledge/home.html", {"profile": profile, "active_page": "home",
                  "owns_profile": owned is not None, "can_chat": profile is not None or can_access_chat(request.user)})


@login_required
@require_GET
def documents(request):
    form = DocumentUploadForm(user=request.user)
    source = None
    # Only preview this browser session's upload, and only if still accessible.
    source_id = request.session.get("uploaded_source_id")
    if source_id is not None:
        source = (
            KnowledgeSource.objects.select_related("care_profile")
            .filter(pk=source_id, care_profile__in=form.fields["care_profile"].queryset)
            .first()
        )
    return render(request, "knowledge/documents.html", {"form": form, "source": source, "can_chat": True,
                  "profile": nav_profile(request.user)})


@login_required
@require_POST
def upload_document(request):
    form = DocumentUploadForm(request.POST, request.FILES, user=request.user)
    if form.is_valid():
        document = form.cleaned_data["document"]
        try:
            with transaction.atomic():
                source = KnowledgeSource.objects.create(
                    care_profile=form.cleaned_data["care_profile"],
                    title=Path(document.name).stem,
                    content=form.extracted_text,
                    source_reference=document.name,
                )
        except DatabaseError:
            logger.exception("Unable to save the uploaded knowledge source")
            form.add_error(None, "The document could not be saved. Please try again.")
        else:
            request.session["uploaded_source_id"] = source.pk
            messages.success(
                request,
                f'Uploaded "{source.title}" to {source.care_profile.display_name}.',
            )
            return redirect("documents")

    return render(request, "knowledge/documents.html", {"form": form,
                  "profile": nav_profile(request.user)}, status=400)
