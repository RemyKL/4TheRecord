from dataclasses import replace

from pydantic import ValidationError

from .contracts import AnswerClaim, AnswerResult, CitationExcerpt, CitationSnapshot
from .errors import RAGError
from .gemini import GeminiProvider
from .intents import STRATEGY_BY_INTENT
from .prompts import build_prompt
from .rules import find_rule, strategy_for
from .retrieval import capture_revision, retrieve


def _assert_current(snapshot):
    if capture_revision(snapshot.profile_id) != snapshot.revision:
        raise RAGError("knowledge_not_ready", "source_changed")


def _validated_answer(payload, snapshot, prompt):
    try:
        # The schema the provider was asked for, sized for the selected intent.
        output = prompt.output_model.model_validate(payload)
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
    strategy = STRATEGY_BY_INTENT[prompt.intent]
    return AnswerResult(output.status, claims=tuple(claims), citations=citations, partial=output.partial,
                        intent=prompt.intent, notice=strategy.notice)


def answer_question(profile_id, question, *, embedder=None, provider=None):
    """Internal service. HTTP callers must authorize the selected profile first."""
    prompt = None
    rule = None
    if isinstance(question, str) and question.strip() and len(question) <= 2000:
        rule = find_rule(profile_id, question)
    if rule and rule.action == rule.Action.FIXED_RESPONSE:
        # Written by an admin; returned as is, without retrieval or a provider call.
        return AnswerResult("answered", reason_code="admin_fixed_response", intent="custom_response",
                            rule=rule.name, response_text=rule.response_text.strip())
    try:
        snapshot = retrieve(profile_id, question, embedder)
        _assert_current(snapshot)
        if not snapshot.passages:
            return AnswerResult("insufficient_evidence", reason_code="empty_profile")
        strategy = strategy_for(rule, question) if rule else None
        prompt = build_prompt(question.strip(), snapshot.passages, strategy)
        _assert_current(snapshot)
        payload = (provider or GeminiProvider()).generate(prompt)
        _assert_current(snapshot)
        return replace(_validated_answer(payload, snapshot, prompt), rule=rule.name if rule else "")
    except RAGError as exc:
        # Keep the selected intent and rule on failures so they can be traced.
        return AnswerResult(exc.status, reason_code=exc.reason, intent=prompt.intent if prompt else "",
                            rule=rule.name if rule else "")
