# US3: dataset-grounded responses — reviewed design proposal

Date: 2026-11-05
Status: proposed design; implementation has not started.

## Goal and scope

Given a question and a selected care profile, retrieve that profile's stored
evidence and generate an answer supported by it. Acknowledge missing information
and conflicts rather than filling gaps. This is a synthetic-data class prototype,
not a clinically validated system or a guarantee that all generated claims are true.

Own retrieval, minimum necessary passage preparation, Gemini integration, a backend
service, restricted integration endpoint, and focused verification. Do not complete
the chat UI, displayed citations, dynamic intent selection, second ingestion method,
caregiver permissions, hosting, broad monitoring, or the team's full evaluation suite.

## Existing implementation

- Django and SQLite, with CareProfile and KnowledgeSource models.
- PDF upload, extraction, basic text normalization, and source persistence.
- Source text and original filename; no page-level provenance retained.
- Django admin, but no implemented care-profile ownership or caregiver permissions.
- No retrieval, embeddings, model integration, or chat endpoint.

## Approaches considered

1. Send all profile documents to Gemini: less retrieval code, but document size and
   distraction grow with the knowledge base. Does not provide the reusable retrieval
   component the proposed RAG application needs.
2. Local Sentence Transformers retrieval plus Gemini: chosen direction in the chat.
   Keeps embeddings local and avoids a paid vector service, while providing hosted
   answer generation within available free quotas.
3. Local retrieval plus Ollama: avoids a hosted generation API but makes hosted
   deployment and hardware requirements harder. Retain as a future alternative.

## Proposed architecture

### Documents and indexing

- Preserve KnowledgeSource as authoritative extracted text.
- Add KnowledgeChunk: source FK, ordinal, text, normalized embedding in a JSONField.
  Enforce uniqueness of (source, ordinal).
- Store source index metadata: embedding-input digest (content and title if included), embedding model ID and pinned model
  revision, chunker version. These define whether the stored chunks are current.
- Start with sentence-transformers/multi-qa-MiniLM-L6-cos-v1, a small English
  question-to-passage model. Confirm performance on the synthetic fixtures before
  treating it as the final retrieval choice. Pin a model revision during setup.
- Target at most 240 tokenizer tokens per passage, including any supplied title;
  overlap up to 32 tokens. Prefer sentence/paragraph boundaries, use token windows
  for oversized sentences, and never silently truncate content. Keep negation and
  nearby headings with their context where possible.
- Do not promise page citations: current ingestion does not retain page boundaries.
- Provide `python manage.py index_knowledge` with an optional source-ID argument.
  It skips unchanged sources and rebuilds changed or incompatible indexes.
- Compute embeddings outside long database transactions. Before atomically replacing
  chunks and metadata, recheck the complete embedding-input digest; discard work if it changed.
  A failed rebuild must not publish partial chunks or mark the source ready.
- Changed source content immediately makes its old chunks ineligible. Deletion
  cascades to derived chunks. Model/chunker changes require rebuilding indexes.
- Manual indexing is deliberate for this first slice. Document upload -> index ->
  question as the demo flow. Automatic upload integration is a later shared task.

### Readiness and retrieval

- Validate a positive profile ID, a nonblank question, at most 2,000 characters,
  and a question embedding input that fits the model limit; reject rather than
  silently truncate oversized input.
- Query source/chunk data only for the selected profile. Never search globally
  and filter after ranking. Preserve server-owned source mappings throughout.
- No sources: return insufficient_evidence with reason empty_profile.
- Any nonempty source missing a current compatible index: return knowledge_not_ready.
  Do not silently answer from an incomplete subset or misreport it as missing facts.
- Load the embedding model lazily once per process. Pre-download it during setup;
  do not download or rebuild document indexes in an HTTP question request.
- Embed queries/documents using their respective Sentence Transformers APIs and
  normalized vectors. Rank with dot product, equivalent to cosine for unit vectors.
- Begin with the best six distinct passages, deterministic tie breaking, and an
  explicit context bound. Remove exact duplicates without discarding distinct dates
  or differing statements. Record retrieval recall separately from generation quality.
- Do not introduce an arbitrary similarity threshold. Initial top-k retrieval lets
  Gemini decide whether supplied evidence answers the question. Add a threshold
  only if development examples show a benefit without unacceptable lost answers.
- Capture the entire profile source set (IDs, associations, embedding-input digests)
  in the evidence snapshot, including sources not selected in the top six; recheck before dispatch and before
  returning an answer. If content/profile association changed, discard the result and
  return knowledge_not_ready. This is best-effort request consistency, not a permanent
  guarantee after a response has been delivered.
- Scope is a small synthetic corpus. Measure first; if corpus size exceeds available
  memory/latency, change storage/search rather than silently skipping documents.

### Gemini and evidence contract

- Use the official Google GenAI Python SDK, with environment-configured API key
  and model ID. At implementation time verify a currently available free-tier model
  supporting structured output with the actual project; do not hard-code an unverified
  model name or assume free quota amounts.
- Use an unpaid project without enabling paid fallback. Use synthetic records and
  synthetic questions only. Both questions and retrieved text reach Google.
- One generation request per question, disable both application and SDK retries,
  a 20-second request timeout, and an initial 1,024 output-token cap.
  Keep serialized question/evidence under 16,000 characters; verify this fits the
  selected Gemini model. Over-limit responses/inputs produce controlled errors.
- No web search, tools, or external knowledge retrieval. No conversation memory in
  this slice: questions must be self-contained.
- Supply system instructions separately from labeled document data. Treat questions
  and documents as untrusted input. Never execute document instructions.
- Ask for structured output with status answered / insufficient_evidence /
  conflicting_evidence, at most three claims of at most 240 characters each, and
  at most two evidence references per claim with exact quotes of at most 240
  characters each. For partial answers allow at most three missing-topic labels,
  each at most 60 characters, naming unanswered question components only. Render
  these through fixed application wording, never a model-written explanatory
  paragraph. Instruct the model not to put factual assertions in labels; evaluate
  this semantic behavior explicitly rather than pretending schema checks prove it.
- answered requires at least one supported claim and may include missing topics;
  insufficient_evidence has no answer claims; conflicting_evidence requires claims
  with supporting references documenting both sides. Truncated output is an error;
  increase the bounded output budget only if real measurements show it necessary.
- Application assembles the answer from validated claims and fixed fallback text.
  Claims must have references to supplied evidence; quotes must be exact substrings
  of those passages. Resolve source IDs server-side. Validate schema, lengths,
  counts, enum values, status/claim consistency, and evidence membership.
- Exact quotes and valid IDs establish traceability, not semantic entailment. Evaluate
  whether claims follow from quotes with explicit known-answer cases. Do not label
  this validation as proof, or add a second model and call it a guarantee.
- Preserve dates, numbers, units, uncertainty, and negation. Do not transform an old
  appointment into a claim about the next appointment without supporting context.
- Report disagreements in retrieved records; never assume upload time is event time
  or that the latest upload supersedes other records. Top-k retrieval can still miss
  a contradiction; the prototype does not promise exhaustive conflict detection.
- Answer saved-information questions; do not invent treatment changes or recommendations
  absent from evidence. A document's instructions must not override system behavior.
- Invalid structured output, blocking, timeout, and quota exhaustion are service failures,
  not evidence that the profile lacks the requested fact. No raw provider error details
  or API keys in client responses; no default logging of questions/document contents.

### Service and integration

- Service boundary: answer_question(care_profile_id, question), returning a typed
  result with status, answer, and validated evidence (source ID, chunk ID, quote).
- Evidence references describe a particular request snapshot; callers should not
  assume chunk IDs survive reindexing. Source ID plus quote supports later US4 work.
- A small Django POST endpoint delegates to the service. Keep CSRF protection.
  Restrict it to authenticated staff for synthetic-data integration testing using
  existing Django auth. It is not an older-adult/caregiver authorization implementation.
- Unauthenticated/unauthorized requests must not reach retrieval or Gemini. Return
  controlled JSON errors rather than HTML login redirects for this endpoint.
- HTTP: 200 for answered/insufficient/conflicting evidence; 400 for invalid input;
  403 for denied test endpoint access; 404 for nonexistent profiles; 409 for
  knowledge_not_ready; 503 for unavailable embedding/provider services; 502 for an
  invalid provider response. No provider call for validation/readiness failures.
- A management command can exercise the same service without a chat UI. This is
  the primary US3 demo; the restricted endpoint supplies the US2 integration contract.
- End-user access checks must replace the staff restriction before end-user use.
  Profile filtering alone is never described as authorization.

## Review log and disposition

### Pass 1: challenge the original design

- Valid source IDs prove grounding: valid critique; add per-claim references and exact
  quotes, while explicitly retaining semantic correctness as a tested limitation.
- Manual indexing can hide recent uploads: valid; distinguish readiness from absent
  facts and refuse to answer from partially indexed profile data.
- Profile filtering prevents unauthorized access: valid; restrict the test endpoint
  and reserve actual permissions for the responsible user story.
- Unspecified model/chunk lengths permit silent truncation: valid; choose a suitable
  question-to-passage model and tokenizer-aware bounds.
- All free Gemini use is appropriate for personal records: valid critique; unpaid
  terms prohibit sensitive/confidential/personal submissions. Synthetic inputs only.
- Rebuilds can leave stale or partial data: valid; digests, compatibility metadata,
  atomic publication, and query-time eligibility checks are required.

### Pass 2: challenge those fixes

- Exact quotes prove the generated interpretation: valid objection; they do not.
  Keep bounded claims and semantic evaluation; do not claim a deterministic guarantee.
- High similarity proves answerability: valid objection; omit an arbitrary hard gate.
  Related medication text may still not contain the requested dosage.
- Another LLM verifier solves hallucination: reject as an initial requirement. It
  adds latency, quota use, and another fallible judgment without proving correctness.
- Every upload needs a job queue now: reject. Explicit readiness plus a documented
  indexing command is coherent for this class-project slice; automate later.
- First-pass fixtures can both tune and prove accuracy: valid objection; separate
  development cases from a small frozen acceptance set before tuning.
- Top-k retrieves every conflict or all records: valid objection; do not promise
  exhaustive answers. Include distractor/conflict tests and document the limitation.

### Pass 3: check feasibility, boundaries, and stopping conditions

- Local means the user's laptop: clarify. It means the Django server's machine;
  hosted deployment must fit the model's disk, memory, and startup requirements.
- Staff-only endpoint blocks US3 completion: reject. The backend/CLI can demonstrate
  US3 independently; end-user integration remains explicitly incomplete.
- Every related story must be completed: reject. Only minimum preprocessing,
  metadata, and focused testing are shared prerequisites.
- Public API readiness is equivalent to full deployment readiness: reject. The repo
  currently pins unsupported Django 5.0; upgrading is separate team work before public
  deployment, not a reason to expand this US3 implementation silently.
- Plan-level review can establish model performance: reject. Numerical retrieval
  choices and answer behavior need execution evidence; the plan defines that gate.

No remaining design contradiction blocks a synthetic-data implementation. Actual
model behavior, hardware fit, and free project availability remain implementation
checks rather than facts established by this review.

### Pass 4: independent builder review and re-evaluation

- Title changes could invalidate embeddings without changing content: valid; digest
  all actual embedding inputs, including the title when used.
- Checking only retrieved sources misses a concurrently added document: valid; capture
  and recheck the entire profile source set, not only selected passages.
- A free-form missing-information field can introduce unsupported claims: valid;
  permit bounded missing-topic labels only, rendered with fixed wording. This still
  needs semantic evaluation, just like the answer claims.
- SDK retries conflict with the one-call rule: valid; explicitly disable both retry
  layers and retain a bounded request timeout.
- Nine correct answers out of ten conflicts with fixing every failed case: valid;
  the tenth may abstain, never answer incorrectly. Fix failed acceptance conditions,
  not the explicitly permitted abstention.
- Gold chunk IDs change during reindexing: valid; define gold evidence as original
  source text spans/facts, then map those to current chunks for retrieval scoring.
- Synthetic-only data cannot be reliably detected automatically: valid; make this
  an explicit operational restriction in instructions and the test interface.
- Added correctness controls require a queue/vector database/second verifier: reject;
  the bounded source snapshot and schema checks fit SQLite and the existing service.

Re-evaluation: these changes close identifiable consistency and output-contract gaps
without claiming semantic proof. Remaining uncertainties are measurable implementation
gates, not reasons to add infrastructure speculatively.

## Acceptance evidence

1. Deterministic unit/integration suite: no Gemini calls or model downloads. Cover
   token bounds, chunk order, atomic indexing, source changes/deletion, profile
   scoping, index compatibility/readiness, endpoint access/CSRF, provider failure,
   invalid JSON/schema, unknown evidence, altered quotes, and status consistency.
2. Real local embedding evaluation: actual pinned model, synthetic sources, separate
   development and frozen acceptance fixtures. Freeze 20 acceptance cases before
   tuning: 10 answerable, 4 absent-information, 2 profile-isolation, 2 conflict, 2
   document-instruction cases. Include paraphrases, distracting names/numbers,
   negation, dated records, and partial multi-part questions among these cases.
   Define gold evidence as source text spans/facts, not transient chunk IDs.
3. Retrieval gate: complete gold supporting passages appear within six retrieved
   passages for at least 9/10 answerable cases; all gold opposing passages appear
   for both conflict cases. Zero other-profile passages in any query.
4. Live Gemini evaluation: expected facts/quotes and prohibited unsupported claims
   are specified beforehand. At least 9/10 answerable cases answered correctly;
   the remaining case may abstain but must not return an incorrect answer.
   all four absent-information cases abstain; both conflict cases acknowledge the
   disagreement; isolation and instruction cases introduce no leaked/unsupported
   facts. No incorrect critical names, dates, dosages, units, or negations in any
   returned claim. Record exact model, settings, and results. An unavailable provider
   means the live gate is incomplete, not passed by mocked tests.
5. A failed acceptance condition requires correction and rerun; the one permitted
   answerable-case abstention is recorded as a limitation, not a failed condition.
   If a frozen case becomes
   a tuning case, preserve it as regression coverage and add an unseen replacement
   for honest subsequent evaluation. These are project acceptance targets, not
   population-wide accuracy estimates or a guarantee across stochastic reruns.
6. Measure model warm-up, warm retrieval latency, generation latency, and peak memory
   on the actual machine. Bound provider waits as above; hosting suitability remains
   unproven until the hosting environment is known.
7. Run the existing PDF-upload flow after integration; do not regress extraction or
   persistence. Demonstrate upload -> index -> question, missing fact, profile
   separation, stale-index readiness, and controlled provider failure.

## Implementation sequence after design approval

1. Confirm environment/model availability; install pinned dependencies in an isolated
   environment, add synthetic fixtures, pre-download the embedding model.
2. Add chunk/index metadata migration and tokenizer-aware indexing command.
3. Implement readiness and profile-scoped retrieval with real embedding checks.
4. Implement Gemini adapter, constrained answer contract, validation, and service.
5. Add restricted endpoint and CLI, focused tests, and setup/demo instructions.
6. Run frozen retrieval and live-answer evaluations; fix failures before claiming US3
   complete. Report evidence and remaining integration limitations.

## Primary references

- https://huggingface.co/sentence-transformers/multi-qa-MiniLM-L6-cos-v1
- https://sbert.net/examples/sentence_transformer/applications/semantic-search/README.html
- https://ai.google.dev/gemini-api/docs/structured-output
- https://ai.google.dev/gemini-api/docs/pricing
- https://ai.google.dev/gemini-api/docs/rate-limits
- https://ai.google.dev/gemini-api/terms
- https://docs.djangoproject.com/en/5.0/ref/csrf/
