import json

from knowledge.models import CareProfile, KnowledgeSource
from .contracts import EvidencePassage, EvidenceSnapshot
from .embedding import get_embedder, validate_vector
from .errors import RAGError
from .indexing import content_digest, validate_index


def validate_question(profile_id, question):
    if type(profile_id) is not int or profile_id <= 0:
        raise RAGError("invalid_input", "invalid_profile")
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        raise RAGError("invalid_input", "invalid_question")
    return question.strip()


def _source_revision(sources):
    return content_digest(json.dumps([
        (source.pk, source.care_profile_id, content_digest(source.content), source.title,
         source.source_reference, source.indexed_digest, source.index_signature, source.indexed_chunk_count)
        for source in sources
    ], ensure_ascii=False))


def capture_revision(profile_id):
    return _source_revision(KnowledgeSource.objects.filter(care_profile_id=profile_id).order_by("pk"))


def retrieve(profile_id, question, embedder=None):
    question = validate_question(profile_id, question)
    if not CareProfile.objects.filter(pk=profile_id).exists():
        raise RAGError("invalid_input", "profile_not_found")
    sources = list(KnowledgeSource.objects.filter(care_profile_id=profile_id).order_by("pk").prefetch_related("chunks"))
    revision = _source_revision(sources)
    nonempty = [source for source in sources if source.content.strip()]
    if not nonempty:
        return EvidenceSnapshot(profile_id, revision, ())
    embedder = embedder or get_embedder()
    if len(embedder.tokenizer(question, add_special_tokens=True, truncation=False)["input_ids"]) > embedder.token_limit:
        raise RAGError("invalid_input", "question_token_limit")
    eligible = []
    for source in nonempty:
        chunks = list(source.chunks.all())
        validate_index(source, chunks, embedder)
        seen = set()
        for chunk in chunks:
            if chunk.text not in seen:
                eligible.append((source, chunk))
                seen.add(chunk.text)
    query = embedder.encode_query(question)
    validate_vector(query, embedder.dimension)
    passages = []
    for source, chunk in eligible:
        score = sum(a * b for a, b in zip(query, chunk.embedding))
        passages.append(EvidencePassage(
            evidence_id=f"s{source.pk}-p{chunk.ordinal}", source_id=source.pk, ordinal=chunk.ordinal,
            text=chunk.text, title=source.title, source_reference=source.source_reference,
            source_digest=content_digest(json.dumps([source.content, source.title, source.source_reference])),
            score=score,
        ))
    passages.sort(key=lambda passage: (-passage.score, passage.source_id, passage.ordinal))
    return EvidenceSnapshot(profile_id, revision, tuple(passages[:6]))
