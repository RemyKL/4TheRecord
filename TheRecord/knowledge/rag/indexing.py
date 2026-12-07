import hashlib
import re

from django.db import transaction

from knowledge.models import KnowledgeChunk, KnowledgeSource
from .embedding import PASSAGE_CHAR_LIMIT, PASSAGE_OVERLAP, validate_vector
from .errors import RAGError


def content_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_text(text, limit=PASSAGE_CHAR_LIMIT, overlap=PASSAGE_OVERLAP):
    """Split into bounded exact excerpts, preferring sentence and line breaks."""
    if not 0 <= overlap < limit // 2:
        raise ValueError("Overlap must be less than half the passage limit")
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            tail_start = start + limit // 2
            tail = text[tail_start:end]
            boundaries = list(re.finditer(r"\n+|[.!?]\s+", tail))
            if not boundaries:
                boundaries = list(re.finditer(r"\s+", tail))
            if boundaries:
                end = tail_start + boundaries[-1].end()

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(text):
            break

        next_start = end - overlap
        if overlap and not text[next_start - 1].isspace():
            boundary = re.search(r"\s+", text[next_start:end])
            if boundary:
                next_start += boundary.end()
        start = next_start
    return chunks


def validate_index(source, chunks, embedder):
    if source.indexed_digest != content_digest(source.content) or source.index_signature != embedder.signature:
        raise RAGError("knowledge_not_ready", "index_missing_or_stale")
    if not chunks or len(chunks) != source.indexed_chunk_count:
        raise RAGError("knowledge_not_ready", "index_incomplete")
    for ordinal, chunk in enumerate(chunks):
        if chunk.ordinal != ordinal or not chunk.text.strip() or chunk.text not in source.content:
            raise RAGError("knowledge_not_ready", "index_corrupt")
        validate_vector(chunk.embedding, embedder.dimension)


def prepare_index(content, embedder):
    """Compute and validate an index before taking a database write lock."""
    texts = split_text(content)
    vectors = embedder.encode_documents(texts) if texts else []
    if len(vectors) != len(texts):
        raise RAGError("knowledge_not_ready", "invalid_embedding_count")
    for vector in vectors:
        validate_vector(vector, embedder.dimension)
    metadata = {
        "indexed_digest": content_digest(content),
        "index_signature": embedder.signature,
        "indexed_chunk_count": len(texts),
    }
    return metadata, list(zip(texts, vectors))


def write_chunks(source_id, passages):
    """Write prepared chunks within the caller's transaction."""
    KnowledgeChunk.objects.bulk_create([
        KnowledgeChunk(source_id=source_id, ordinal=ordinal, text=text, embedding=vector)
        for ordinal, (text, vector) in enumerate(passages)
    ])


def replace_index(current, source_id, metadata, passages):
    """Publish only if the caller's source and claim checks still match."""
    with transaction.atomic():
        # Update first to acquire the write lock before replacing any chunks.
        if not current.update(**metadata):
            raise RAGError("knowledge_not_ready", "source_changed")
        KnowledgeChunk.objects.filter(source_id=source_id).delete()
        write_chunks(source_id, passages)
    return len(passages)


def index_source(source_id, embedder, *, lease_deadline=None, force=False):
    source = KnowledgeSource.objects.get(pk=source_id)
    if source.content.strip() and not force:
        existing = list(source.chunks.all())
        try:
            validate_index(source, existing, embedder)
            return len(existing)
        except RAGError:
            pass

    metadata, passages = prepare_index(source.content, embedder)
    current = KnowledgeSource.objects.filter(pk=source_id, content=source.content)
    if lease_deadline is not None:
        current = current.filter(index_due_at=lease_deadline)
    return replace_index(current, source_id, metadata, passages)
