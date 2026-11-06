import logging
from pathlib import Path

from django.contrib import messages
from django.db import DatabaseError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from .access import can_access_chat
from .forms import DocumentUploadForm
from .models import KnowledgeSource


logger = logging.getLogger(__name__)


@require_GET
def home(request):
    form = DocumentUploadForm()
    source = None
    # Account ownership is deferred; only preview this browser session's upload.
    source_id = request.session.get("uploaded_source_id")
    if source_id is not None:
        source = (
            KnowledgeSource.objects.select_related("care_profile")
            .filter(pk=source_id)
            .first()
        )
    return render(request, "knowledge/home.html", {"form": form, "source": source, "can_chat": can_access_chat(request.user)})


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
            return redirect("home")

    return render(request, "knowledge/home.html", {"form": form}, status=400)
