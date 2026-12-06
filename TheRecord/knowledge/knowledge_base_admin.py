import logging

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .access import can_access_chat
from .models import KnowledgeChunk, KnowledgeSource
from .rag import embedding
from .rag.errors import RAGError
from .rag.indexing import index_source
from .views import nav_profile


logger = logging.getLogger(__name__)


@require_http_methods(["GET", "POST"])
def knowledge_base_reset(request):
    if not can_access_chat(request.user):
        return render(request, "knowledge/chat_access.html", status=403)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "clear":
            if request.POST.get("confirmation") != "DELETE":
                messages.error(request, "Type DELETE exactly to confirm clearing the knowledge base.")
                return redirect("knowledge_base_reset")
            try:
                with transaction.atomic():
                    source_count = KnowledgeSource.objects.count()
                    KnowledgeSource.objects.all().delete()
            except DatabaseError:
                logger.exception("Unable to clear the chatbot knowledge base")
                messages.error(request, "The knowledge base could not be cleared. Try again.")
            else:
                messages.success(request, f"Deleted {source_count} saved documents and their search indexes.")
            return redirect("knowledge_base_reset")

        if action == "rebuild":
            source_ids = list(KnowledgeSource.objects.order_by("pk").values_list("pk", flat=True))
            if not source_ids:
                messages.info(request, "There are no saved documents to rebuild.")
                return redirect("knowledge_base_reset")

            if settings.DOCUMENT_INDEXING_MODE == "queued":
                try:
                    queued = KnowledgeSource.objects.filter(pk__in=source_ids).update(
                        index_due_at=timezone.now(), index_attempts=0,
                    )
                except DatabaseError:
                    logger.exception("Unable to queue a knowledge-base rebuild")
                    messages.error(request, "The search-index rebuild could not be queued. Try again.")
                    return redirect("knowledge_base_reset")
                messages.success(request, f"Queued a search-index rebuild for {queued} saved documents.")
                return redirect("knowledge_base_reset")

            try:
                embedder = embedding.get_embedder()
            except RAGError as exc:
                logger.warning("Unable to start a knowledge-base rebuild (%s)", exc.reason)
                messages.error(request, "Search is unavailable. No indexes were rebuilt; try again later.")
                return redirect("knowledge_base_reset")

            rebuilt = failed = skipped = 0
            for source_id in source_ids:
                try:
                    index_source(source_id, embedder, force=True)
                except KnowledgeSource.DoesNotExist:
                    skipped += 1
                    continue
                except RAGError as exc:
                    logger.warning("Unable to rebuild the index for source %s (%s)", source_id, exc.reason)
                    failed += 1
                except DatabaseError:
                    logger.exception("Unable to save the rebuilt index for source %s", source_id)
                    failed += 1
                else:
                    rebuilt += 1

            if failed:
                messages.error(
                    request,
                    f"Rebuilt {rebuilt} indexes; {failed} failed and {skipped} were removed before rebuilding. "
                    "Existing indexes were retained for failed documents.",
                )
            elif skipped:
                messages.warning(
                    request,
                    f"Rebuilt {rebuilt} indexes; {skipped} documents were removed before rebuilding.",
                )
            else:
                messages.success(request, f"Rebuilt search indexes for {rebuilt} saved documents.")
            return redirect("knowledge_base_reset")

        messages.error(request, "Choose a valid knowledge-base action.")
        return redirect("knowledge_base_reset")

    return render(request, "knowledge/knowledge_base_reset.html", {
        "source_count": KnowledgeSource.objects.count(),
        "chunk_count": KnowledgeChunk.objects.count(),
        "documents": Paginator(
            KnowledgeSource.objects.select_related("care_profile").order_by("pk"), 25,
        ).get_page(request.GET.get("page")),
        "profile": nav_profile(request.user),
        "active_page": "knowledge-base",
        "can_chat": True,
    })


@require_POST
def knowledge_base_delete_document(request, source_id):
    if not can_access_chat(request.user):
        return render(request, "knowledge/chat_access.html", status=403)

    source = get_object_or_404(KnowledgeSource, pk=source_id)
    title = source.title
    try:
        with transaction.atomic():
            source.delete()
    except DatabaseError:
        logger.exception("Unable to delete knowledge-base source %s", source_id)
        messages.error(request, "The document could not be deleted. Try again.")
    else:
        messages.success(request, f'Deleted "{title}" and its search index.')
    return redirect("knowledge_base_reset")
