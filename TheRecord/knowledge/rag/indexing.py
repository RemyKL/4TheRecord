import hashlib
import re
from bisect import bisect_right

from django.db import transaction

from knowledge.models import KnowledgeChunk, KnowledgeSource
from .embedding import validate_vector
from .errors import RAGError


def content_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_text(text, tokenizer, limit=240, overlap=32):
    """Use tokenizer offsets so every emitted passage is an original substring."""
    if not text.strip():
        return []
    budget = limit - tokenizer.num_special_tokens_to_add(pair=False)
    if budget <= overlap or overlap < 0:
        raise ValueError("Token budget must exceed overlap")
    offsets = [tuple(pair) for pair in tokenizer(
        text, add_special_tokens=False, return_offsets_mapping=True, truncation=False,
    )["offset_mapping"] if pair[1] > pair[0]]
    if not offsets:
        raise RAGError("knowledge_not_ready", "unindexable_source")
    boundaries = [match.end() for match in re.finditer(r"[.!?](?:\s+|$)|\n+", text)]
    token_ends = [end for _, end in offsets]
    chunks, start = [], 0
    while start < len(offsets):
        end = min(start + budget, len(offsets))
        if end < len(offsets):
            boundary_index = bisect_right(boundaries, offsets[end - 1][1]) - 1
            if boundary_index >= 0:
                candidate = bisect_right(token_ends, boundaries[boundary_index])
                if start + budget // 2 <= candidate <= end:
                    end = candidate
        # Context-sensitive tokenization of substrings can differ from full-source tokens.
        while end > start:
            # The tokenizer can normalize away combining marks/control characters.
            # Assign gaps to the preceding token, including trailing source characters.
            char_start = 0 if start == 0 else offsets[start][0]
            char_end = offsets[end][0] if end < len(offsets) else len(text)
            chunk = text[char_start:char_end].strip()
            if len(tokenizer(chunk, add_special_tokens=True, truncation=False)["input_ids"]) <= limit:
                break
            end -= 1
        if end <= start:
            raise RAGError("knowledge_not_ready", "unindexable_source")
        chunks.append(chunk)
        if end == len(offsets):
            break
        start = max(start + 1, end - overlap)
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
    texts = split_text(content, embedder.tokenizer, limit=min(240, embedder.token_limit))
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


def index_source(source_id, embedder, *, lease_deadline=None):
    source = KnowledgeSource.objects.get(pk=source_id)
    existing = list(source.chunks.all())
    if source.content.strip():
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
