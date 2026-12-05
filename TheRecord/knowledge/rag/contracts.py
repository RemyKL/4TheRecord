from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


@dataclass(frozen=True)
class EvidencePassage:
    evidence_id: str
    source_id: int
    ordinal: int
    text: str
    title: str
    source_reference: str
    source_digest: str
    score: float


@dataclass(frozen=True)
class EvidenceSnapshot:
    profile_id: int
    revision: str
    passages: tuple[EvidencePassage, ...]


@dataclass(frozen=True)
class CitationExcerpt:
    quote: str
    passage: str


@dataclass(frozen=True)
class CitationSnapshot:
    number: int
    source_id: int
    source_digest: str
    title: str
    source_reference: str
    excerpts: tuple[CitationExcerpt, ...]


@dataclass(frozen=True)
class AnswerClaim:
    text: str
    citation_numbers: tuple[int, ...]


@dataclass(frozen=True)
class AnswerResult:
    status: str
    reason_code: str = ""
    claims: tuple[AnswerClaim, ...] = ()
    citations: tuple[CitationSnapshot, ...] = ()
    partial: bool = False
    # Question intent that selected the prompt strategy (US8), and its fixed notice.
    intent: str = ""
    notice: str = ""
    # Admin prompt rule that matched, and its fixed response text if it supplied one.
    rule: str = ""
    response_text: str = ""
    turn_id: str = field(default_factory=lambda: uuid4().hex)
    generated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def answer(self):
        messages = {
            "insufficient_evidence": "I couldn't find that information in the saved records.",
            "conflicting_evidence": "The saved records contain conflicting information.",
            "knowledge_not_ready": "The saved information needs to be indexed before I can answer.",
            "context_limit_exceeded": "The saved information is too large to process for this question.",
            "invalid_input": "Enter a valid, self-contained question within the input limit.",
            "unavailable": "The answering service is unavailable. Please try again later.",
            "invalid_response": "I couldn't validate an answer from the service. Please try again.",
        }
        lines = [messages[self.status]] if self.status in messages else []
        if self.response_text:
            lines.append(self.response_text)
        lines.extend(claim.text for claim in self.claims)
        if self.partial:
            lines.append("Some parts of your question could not be answered from the saved records.")
        if self.notice:
            lines.append(self.notice)
        return "\n".join(lines)
