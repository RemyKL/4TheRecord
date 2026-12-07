"""Durable indexing jobs backed by the uploaded source rows."""

import logging
from datetime import timedelta
from types import SimpleNamespace

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .models import KnowledgeSource
from .rag import embedding
from .rag.errors import RAGError
from .rag.indexing import index_source, validate_index

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
LEASE_DURATION = timedelta(minutes=15)
PROCESSING = "Processing"
READY = "Ready to search"
FAILED = "Indexing failed"
UNQUEUED = "Needs indexing"


def has_valid_index(source, embedder):
    try:
        validate_index(source, list(source.chunks.all()), embedder)
    except RAGError:
        return False
    return True


def index_status(source):
    if not source.content.strip():
        return "No searchable text"
    if source.index_due_at is not None:
        return PROCESSING if settings.DOCUMENT_INDEXING_MODE == "queued" else UNQUEUED
    index_format = SimpleNamespace(signature=embedding.INDEX_SIGNATURE, dimension=embedding.DIMENSION)
    if has_valid_index(source, index_format):
        return READY
    return FAILED if source.index_attempts >= MAX_ATTEMPTS else UNQUEUED


def queue_backfill(embedder):
    sources = KnowledgeSource.objects.filter(index_due_at__isnull=True, index_attempts__lt=MAX_ATTEMPTS)
    for source in sources.prefetch_related("chunks").iterator(chunk_size=25):
        if source.content.strip() and not has_valid_index(source, embedder):
            sources.filter(pk=source.pk).update(index_due_at=timezone.now(), index_attempts=0)


def process_next_index(embedder):
    """Claim one due source with a conditional update that also works on SQLite."""
    now = timezone.now()
    due = KnowledgeSource.objects.filter(index_due_at__lte=now)
    candidate = due.order_by("index_due_at", "pk").values("pk", "index_due_at", "index_attempts").first()
    if candidate is None:
        return False

    claim = due.filter(**candidate)
    # Expired final claims are terminal. A published index remains usable.
    if candidate["index_attempts"] >= MAX_ATTEMPTS:
        claim.update(index_due_at=None)
        return True

    lease_deadline = now + LEASE_DURATION
    if not claim.update(index_due_at=lease_deadline, index_attempts=F("index_attempts") + 1):
        return True

    source_id = candidate["pk"]
    attempt = candidate["index_attempts"] + 1
    active_claim = KnowledgeSource.objects.filter(pk=source_id, index_due_at=lease_deadline)
    try:
        index_source(source_id, embedder, lease_deadline=lease_deadline, force=True)
    except KnowledgeSource.DoesNotExist:
        return True
    except RAGError as exc:
        logger.warning("Document indexing failed for source %s on attempt %s (%s)", source_id, attempt, exc.reason)
        retry_at = timezone.now() + timedelta(seconds=30 * attempt)
        active_claim.update(index_due_at=retry_at if attempt < MAX_ATTEMPTS else None)
    else:
        active_claim.update(index_due_at=None, index_attempts=0)
    return True
