import logging
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.db import DatabaseError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .access import can_access_chat
from .forms import DocumentUploadForm
from .models import CareProfile, KnowledgeSource


logger = logging.getLogger(__name__)


def document_preview_lines(content):
    """Identify short title-style labels at the start of a text section."""
    starts_section = True
    connecting_words = {"and", "for", "in", "of", "the", "to", "&", "–", "—"}
    for line in content.splitlines():
        words = line.strip().removesuffix(":").split()
        is_heading = (
            starts_section
            and 1 <= len(words) <= 8
            and words[0][0].isupper()
            and all(
                word in connecting_words
                or (word[0].isupper() and word.replace("-", "").isalpha())
                for word in words
            )
        )
        yield line, is_heading
        starts_section = not line.strip()


def demo_profile():
    """Testing entry point, not an account/profile selection policy."""
    profiles = CareProfile.objects.filter(display_name__regex=r"^\[DEMO\]")
    configured = str(getattr(settings, "DEMO_CARE_PROFILE_ID", "")).strip()
    if configured:
        if not configured.isdecimal() or len(configured) > 19:
            return None
        profile_id = int(configured)
        if not 0 < profile_id <= 9223372036854775807:
            return None
        return profiles.filter(pk=profile_id).first()
    return profiles.order_by("pk").first()


@never_cache
@require_GET
def home(request):
    profile = demo_profile() if can_access_chat(request.user) else None
    return render(request, "knowledge/home.html", {"profile": profile, "active_page": "home",
                  "can_chat": can_access_chat(request.user)})


@never_cache
@require_GET
def documents(request):
    form = DocumentUploadForm()
    source = None
    # Consume a pending preview once. The home link starts a fresh upload.
    source_id = request.session.pop("uploaded_source_id", None)
    if source_id is not None and request.GET.get("new") != "1":
        source = (
            KnowledgeSource.objects.select_related("care_profile")
            .filter(pk=source_id)
            .first()
        )
    return render(request, "knowledge/documents.html", {
        "form": form,
        "source": source,
        "preview_lines": document_preview_lines(source.content) if source else (),
        "can_chat": can_access_chat(request.user),
        "profile": demo_profile() if can_access_chat(request.user) else None,
    })


@require_POST
def upload_document(request):
    form = DocumentUploadForm(request.POST, request.FILES)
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
                  "can_chat": can_access_chat(request.user),
                  "profile": demo_profile() if can_access_chat(request.user) else None}, status=400)
