from pydantic import ValidationError

from .contracts import AnswerClaim, AnswerResult, CitationExcerpt, CitationSnapshot
from .errors import RAGError
from .gemini import GeminiProvider
from .prompts import GroundedOutput, build_prompt
from .retrieval import capture_revision, retrieve


def _assert_current(snapshot):
    if capture_revision(snapshot.profile_id) != snapshot.revision:
        raise RAGError("knowledge_not_ready", "source_changed")


def _validated_answer(payload, snapshot):
    try:
        output = GroundedOutput.model_validate(payload)
    except ValidationError as exc:
        raise RAGError("invalid_response", "invalid_answer_schema") from exc
    passages = {passage.evidence_id: passage for passage in snapshot.passages}
    sources, claims = {}, []
    for claim in output.claims:
        numbers = []
        for reference in claim.evidence:
            passage = passages.get(reference.evidence_id)
            if passage is None or reference.quote not in passage.text:
                raise RAGError("invalid_response", "invalid_answer_evidence")
            key = (passage.source_id, passage.source_digest)
            if key not in sources:
                sources[key] = {"passage": passage, "number": len(sources) + 1, "excerpts": []}
            source = sources[key]
            excerpt = CitationExcerpt(reference.quote, passage.text)
            if excerpt not in source["excerpts"]:
                source["excerpts"].append(excerpt)
            if source["number"] not in numbers:
                numbers.append(source["number"])
        claims.append(AnswerClaim(claim.text, tuple(numbers)))
    citations = tuple(CitationSnapshot(
        number=source["number"], source_id=source["passage"].source_id,
        source_digest=source["passage"].source_digest, title=source["passage"].title,
        source_reference=source["passage"].source_reference, excerpts=tuple(source["excerpts"]),
    ) for source in sources.values())
    return AnswerResult(output.status, claims=tuple(claims), citations=citations, partial=output.partial)


def answer_question(profile_id, question, *, embedder=None, provider=None):
    """Internal service. HTTP callers must authorize the selected profile first."""
    try:
        snapshot = retrieve(profile_id, question, embedder)
        _assert_current(snapshot)
        if not snapshot.passages:
            return AnswerResult("insufficient_evidence", reason_code="empty_profile")
        prompt = build_prompt(question.strip(), snapshot.passages)
        _assert_current(snapshot)
        payload = (provider or GeminiProvider()).generate(prompt)
        _assert_current(snapshot)
        return _validated_answer(payload, snapshot)
    except RAGError as exc:
        return AnswerResult(exc.status, reason_code=exc.reason)
