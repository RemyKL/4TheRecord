import logging
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .access import can_access_chat, is_signed_in, owned_profile, shared_profiles
from .document_indexing import FAILED, READY, UNQUEUED, index_status
from .forms import DocumentUploadForm
from .models import CareProfile, KnowledgeSource
from .rag import embedding
from .rag.errors import RAGError
from .rag.indexing import prepare_index, replace_index, write_chunks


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
    if not is_signed_in(request.user):
        return redirect("login")
    profile = nav_profile(request.user)
    if profile:
        return redirect("profile_chat", profile_id=profile.pk)
    shared = list(shared_profiles(request.user)[:2])
    if len(shared) == 1:
        return redirect("profile_chat", profile_id=shared[0].pk)
    if shared:
        return redirect("caregivers")
    return render(request, "knowledge/home.html", {"can_chat": can_access_chat(request.user)})


@never_cache
@login_required
@require_GET
def documents(request):
    form = DocumentUploadForm(user=request.user)
    source = None
    # Consume a pending preview once, and only if still accessible. The home link starts a fresh upload.
    source_id = request.session.pop("uploaded_source_id", None)
    if source_id is not None and request.GET.get("new") != "1":
        source = (
            KnowledgeSource.objects.select_related("care_profile")
            .filter(pk=source_id, care_profile__in=form.fields["care_profile"].queryset)
            .first()
        )
    documents = KnowledgeSource.objects.filter(
        care_profile__in=form.fields["care_profile"].queryset,
    ).select_related("care_profile").prefetch_related("chunks").order_by("-pk")
    inline = settings.DOCUMENT_INDEXING_MODE == "inline"
    document_page = Paginator(documents, 25).get_page(request.GET.get("page"))
    rows = []
    for document in document_page:
        status = index_status(document)
        rows.append({
            "source": document,
            "status": status,
            "can_retry": status in (FAILED, UNQUEUED) and manages_index(request.user, document),
        })
    return render(request, "knowledge/documents.html", {
        "form": form,
        "document_rows": rows,
        "inline_indexing": inline,
        "search_status": index_status(source) if source else None,
        "document_page": document_page,
        "source": source,
        "preview_lines": document_preview_lines(source.content) if source else (),
        "can_chat": True,
        "profile": nav_profile(request.user),
    })


@login_required
@require_POST
def upload_document(request):
    form = DocumentUploadForm(request.POST, request.FILES, user=request.user)
    inline = settings.DOCUMENT_INDEXING_MODE == "inline"
    status_code = 400
    if form.is_valid():
        document = form.cleaned_data["document"]
        profile = form.cleaned_data["care_profile"]
        try:
            if inline:
                metadata, passages = prepare_index(form.extracted_text, embedding.get_embedder())
                if not passages:
                    raise RAGError("knowledge_not_ready", "unindexable_source")
                if not form.fields["care_profile"].queryset.filter(pk=profile.pk).exists():
                    raise Http404
            else:
                metadata = {"index_due_at": timezone.now()}

            with transaction.atomic():
                source = KnowledgeSource.objects.create(
                    care_profile=profile,
                    title=Path(document.name).stem,
                    content=form.extracted_text,
                    source_reference=document.name,
                    **metadata,
                )
                if inline:
                    write_chunks(source.pk, passages)
        except RAGError as exc:
            logger.warning("Unable to index an uploaded document (%s)", exc.reason)
            if exc.status == "unavailable":
                form.add_error(None, "Search is temporarily unavailable. Try uploading again later.")
                status_code = 503
            else:
                form.add_error(None, "The PDF could not be indexed for search. Try another text-based PDF.")
        except DatabaseError:
            logger.exception("Unable to save the uploaded knowledge source")
            form.add_error(None, "The document could not be saved. Please try again.")
            status_code = 503
        else:
            request.session["uploaded_source_id"] = source.pk
            messages.success(
                request, f'Uploaded "{source.title}" to {profile.display_name}.', extra_tags="document-upload",
            )
            return redirect("documents")

    return render(request, "knowledge/documents.html", {
        "form": form, "inline_indexing": inline, "can_chat": True, "profile": nav_profile(request.user),
    }, status=status_code)


def manages_index(user, source):
    owner_id = source.care_profile.owner_id
    return user.is_active and (owner_id == user.pk or (owner_id is None and user.is_staff))


@login_required
@require_POST
def retry_document_index(request, source_id):
    source = get_object_or_404(KnowledgeSource.objects.select_related("care_profile"), pk=source_id)
    if not manages_index(request.user, source):
        raise Http404
    status = index_status(source)
    current = KnowledgeSource.objects.filter(
        pk=source.pk, care_profile__owner_id=source.care_profile.owner_id,
        content=source.content, index_attempts=source.index_attempts, index_due_at=source.index_due_at,
        indexed_digest=source.indexed_digest, index_signature=source.index_signature,
        indexed_chunk_count=source.indexed_chunk_count,
    )
    if settings.DOCUMENT_INDEXING_MODE == "inline" and status in (FAILED, UNQUEUED):
        try:
            metadata, passages = prepare_index(source.content, embedding.get_embedder())
            metadata.update(index_due_at=None, index_attempts=0)
            replace_index(current, source.pk, metadata, passages)
        except RAGError as exc:
            logger.warning("Unable to index saved source %s (%s)", source.pk, exc.reason)
            messages.error(request, "The document could not be indexed. Refresh Documents before trying again.")
        except DatabaseError:
            logger.exception("Unable to save the index for source %s", source.pk)
            messages.error(request, "The document index could not be saved. Try again.")
        else:
            messages.success(request, READY)
    elif settings.DOCUMENT_INDEXING_MODE == "queued" and status in (FAILED, UNQUEUED):
        current.update(index_due_at=timezone.now(), index_attempts=0)
    return redirect("documents")
