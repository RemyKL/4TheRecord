# US2, US3, US4 — questions, grounded answers, and citations

Date: 2026-11-05 (user timezone)
Status: reviewed design proposal; no product implementation authorized by this document alone.
Branch: feature/us3-dataset-grounded-responses

User approval: combined design approved in chat; implementation explicitly requested.
UI choice: Conversation retro mockup, with colors and typography to refine when US2/US4
are implemented. Current branch starts with the US3 backend; citations are preserved
in the result contract, not yet presented by a new chat interface.

## Intent and ownership

Remy owns #2 natural-language questions, #3 dataset-grounded responses, and #4
visible source citations, including their basic interface. Together they form one
feature: ask about a selected care profile, receive an evidence-supported answer,
and inspect the sources supporting each claim. Missing or contradictory evidence
must be communicated explicitly. Answers describe saved records, not independently
verified medical truth.

This document supersedes docs/us3-reviewed-design.md for this combined scope.
That file remains historical review context. In particular, the interface and visible
citations are now in scope, the output budget changes, and the transport is a Django
HTML form/fragment rather than a separate JSON API.

Existing code has Django/SQLite, CareProfile, KnowledgeSource, PDF upload/extraction,
basic text cleanup, admin, and a latest-upload preview. It has no chatbot, retrieval,
embeddings, model integration, original-PDF retention, or page provenance.

## Chosen approach and alternatives

The user selected local Sentence Transformers retrieval plus free-tier Gemini.
Keep existing Django templates and add a small progressively enhanced form. A
separate React app introduces another build/deployment/auth boundary without a
current requirement. Plain full-page submission is the fallback; enhanced requests
use the exact same form validation, service, and server-rendered answer partial.
Streaming is deferred because claims must be validated before display.

Sending entire documents to Gemini would simplify retrieval initially but scales
poorly and weakens the intended RAG component. Ollama remains a possible future
generation provider; hardware/hosting complexity makes it less suitable for the
chosen hosted class prototype. No vector service, reranker, queue, or second LLM
verifier is required without measured evidence that the simple approach fails.

## Scope boundaries and teammate interfaces

- Andy (#5/#7/#6): owns uploads, canonical KnowledgeSource text and document cleanup.
  Remy owns retrieval-specific chunking, embeddings, derived indexing, and readiness.
  Consuming canonical text does not transfer ownership of those ingestion stories.
- Dhruv (#13/#14): owns accounts, allowed-profile decisions, profile selection/switching.
  This feature accepts one profile chosen outside the chat; no global profile selector.
  Initially use existing Django staff login for synthetic-data testing. Centralize the
  access check so his permissions can replace it. Staff access is not caregiver access.
- Vedant (#1/#8): owns hosting and later dynamic prompt selection. Expose a pure
  prompt-building function for #8 to extend; initially one static grounding policy.
  Document environment/model resource requirements for #1; do not implement deployment.
- Avi (#12/#10/#11): owns persistent usage events, monitoring, reset/reload controls.
  Keep result status and source-index metadata available; no usage-log UI here.
- Remy's #9 remains the broader Sprint 2 accuracy suite. Focused acceptance tests
  here establish that #2/#3/#4 work, rather than completing that broader story.

Implementation order is #3 foundation -> #2 question interface -> #4 citation
presentation -> integrated acceptance. Evidence capture is part of the #3 foundation;
otherwise #4 would require generating or reconstructing citations after the fact.

## US2: submit natural-language questions

### Behavior

- Add GET/POST /care-profiles/<profile_id>/chat/ named profile_chat. The profile is
  fixed by the route and shown prominently. Do not trust a second client profile ID.
- Entry link from the existing upload preview points to that source's profile chat.
  Direct links work for staff after existing /admin/login/ authentication. Do not
  introduce account creation or a separate login system.
- Provide a labeled multiline question input, explicit Ask button, visible help:
  synthetic data only; each question is answered independently. No implicit use of
  earlier messages to resolve 'it', 'that medicine', or 'what about tomorrow'.
- Accept nonblank questions up to 2,000 characters, also fitting the embedding
  tokenizer's runtime input limit including special tokens. Reject rather than
  silently truncate. Show a specific correction message and retain the input.
- Show a compact question/answer transcript in current-page memory with enhancement.
  No database/session/localStorage chat history. Refresh of the enhanced GET page
  clears it. Without JavaScript, render the most recent question/result in the POST
  response. Browser refresh may offer to resubmit that POST; confirming creates a
  new submission/provider attempt. Do not claim exactly-once delivery or add stored
  answer history solely for redirects. Backend context remains single-turn.
- Enhanced submission disables Ask while one request is pending, shows 'Looking in
  the saved information…', and re-enables on every outcome. No automatic retries.
  Keep input editable; clear it only after success if it still equals submitted text.
- Editing input while waiting must not change the displayed submitted question.
  Each turn is bound to its captured question, profile, and server-generated turn ID.
  A failed submission retains the question for explicit retry.
- Browser navigation/refresh may discard a pending answer. Do not promise that
  browser cancellation stops an already-dispatched provider request.
- Use server-rendered HTML, Django autoescaping, and no model-authored Markdown/HTML.
  Enhanced fetch inserts only the expected same-origin, server-rendered turn partial;
  nonmatching Content-Type/fragment marker (e.g. login/proxy error) becomes a generic
  service error, never arbitrary page insertion.
- POST uses normal CSRF middleware and the form token. Return full page for ordinary
  submission, a marked HTML fragment for an explicit enhanced request. No CORS needed.

### Accessibility and states

Readable text (base 18px), visible focus, sufficient contrast, responsive layout,
real labels/buttons, keyboard submission, and no color-only state indicators.
Create a short role=status aria-atomic=true region before asynchronous updates;
announce progress/completion there without reading an entire growing transcript.
Errors are associated with the question field or a concise error region. Native
details/summary exposes source evidence. Do not move keyboard focus unexpectedly.

Handle initial, pending, answered, partially answered, missing evidence, conflicting
evidence, knowledge not indexed, validation failure, access denial, and service failure
as different user experiences. A provider error must never look like a missing fact.

### Acceptance

Staff can ask a self-contained question and receive a result through both enhanced
and ordinary forms. Invalid inputs and CSRF/access failures do not call Gemini.
Network/provider errors retain text and allow an explicit retry. Two successive turns
cannot overwrite each other's questions, evidence, or citation anchors. HTML-like
questions, source titles, excerpts, and model text render as literal text.

## US3: prepare evidence and generate grounded answers

### Storage/indexing

- Keep KnowledgeSource canonical. Add KnowledgeChunk with source FK, ordinal,
  text, and normalized 384-dimensional embedding stored as a JSON array. Unique
  (source, ordinal); cascade derived chunks when a source is deleted.
- Add index metadata to KnowledgeSource: indexed content digest and index signature
  (embedding model ID/revision plus chunker version). Embed passage body only;
  keep title/reference as citation metadata. Title edits do not require embeddings
  to be rebuilt, but do invalidate a response snapshot as described below.
- Start with sentence-transformers/multi-qa-MiniLM-L6-cos-v1, pinned to an immutable
  revision verified during environment setup. Use its query/document encoding APIs.
- Chunk extracted text using its tokenizer: at most 240 tokens including special
  tokens, overlap up to 32 content tokens. Prefer sentence/paragraph boundaries;
  split oversized sentences with overlapping token windows. Preserve original text
  substrings, numbers, and negation; do not decode tokens into altered source text.
- Store only finite vectors of the correct dimension and valid normalization.
  Corrupt/incompatible vectors make the source not ready; don't skip it silently.
- `python manage.py index_knowledge [--source-id ID]` builds/rebuilds indexes and skips
  unchanged compatible ones. Compute embeddings outside long transactions, then
  atomically replace chunks and metadata after rechecking canonical content digest.
  Concurrent equivalent rebuilds may replace each other; partial publication is forbidden.
- Content edits make old chunks ineligible immediately; model/chunker changes require
  reindexing. A failed rebuild never marks the new content ready. Document manual
  upload -> index -> ask; automatic upload indexing is intentionally deferred.
- Load the embedding model once per process. Setup pre-downloads and warms it; question
  requests must not download a model or build indexes. Missing model/cache is an
  actionable setup/service error. 'Local' means the Django server machine.

### Retrieval and consistency

- Service input: answer_question(profile_id: int, question: str) -> AnswerResult.
  Browser access is checked before this internal service is called. CLI is a trusted
  developer interface, not an alternate public authorization path.
- Validate input before model/provider work. Query sources only within the profile.
  No sources => insufficient_evidence. Any nonempty source without a current valid
  index => knowledge_not_ready; refuse to answer from an incomplete profile subset.
  Empty sources are not supporting evidence and do not force readiness failure.
- Embed the question, compare normalized vectors by dot product, and return up to
  six distinct passages; deterministic ties by source ID/ordinal. Do not discard
  duplicate content across different sources if it changes provenance. Avoid selecting
  repeated identical chunks from one source before unique evidence when feasible.
- No arbitrary similarity threshold initially: similarity is not answerability.
  Use known-answer examples to evaluate top-six retrieval; change only after evidence.
- Snapshot the entire profile's source set, each source's profile association,
  content digest/title/reference, and compatible index metadata. Recheck before the
  provider call and before returning the result. New/deleted/moved/changed sources
  or incompatible index signatures => knowledge_not_ready; discard the generated
  answer. An equivalent rebuild with unchanged content/configuration is allowed:
  changed chunk row IDs do not invalidate the immutable evidence snapshot.
- Snapshot references are best-effort consistency at response time. No long database
  transaction around generation. Already-displayed answers are historical snapshots.
- Small synthetic corpus: load vectors for one profile in memory. Benchmark warm
  retrieval/startup/memory before claiming any hosting fit or scaling guarantees.

### Generation and validation

- Official Google GenAI SDK; GEMINI_API_KEY and GEMINI_MODEL environment settings.
  Verify one currently accessible free-tier model with structured output during setup.
  No billing enrollment/paid fallback; no fixed quota promise. All submitted content,
  including questions, must be synthetic. Instructions cannot enforce syntheticness.
- One provider request, application and SDK retries disabled, 20-second provider
  timeout, initial 2,048 output-token cap (supersedes old 1,024). Serialized question/
  evidence at most 16,000 characters; count this before dispatch. Verify actual model
  input/output/thinking settings during setup; truncation is an error, not success.
  This means one provider attempt per valid received HTTP submission, not global
  exactly-once behavior across browser resubmissions, tabs, or explicit retries.
- If the bounded context exceeds 16,000 characters, return context_limit_exceeded
  with no provider call; never truncate a passage silently or call it missing evidence.
  User wording: 'The saved information is too large to process for this question.'
- Pure build_prompt(question, evidence) returns system/user content and schema.
  Sources are labeled as untrusted data; no tools/web search, dynamic intent routing,
  conversation memory, or instructions executed from documents. Preserve dates/units/
  negation and uncertainty. Do not infer 'current' or 'next' merely from upload time.
- Provider schema: status answered | insufficient_evidence | conflicting_evidence;
  claims (at most three); partial boolean. Each claim: text <=240 characters,
  evidence list of 1–2 {evidence_id, quote}, each quote nonblank <=240 characters.
  No unrestricted answer paragraph, missing-topic text, title, URL, or source ID
  authored by the model. Partial answer uses fixed application wording only.
- answered requires >=1 claim. insufficient_evidence has no claims and partial=false.
  conflicting_evidence requires >=2 claims with evidence describing opposing facts;
  exact semantic opposition is evaluated, not pretended to be schema-provable.
- Validate all types/counts/enums, reject extra fields, require each quote to be an
  exact substring of its supplied passage, and resolve IDs through server-owned
  evidence. Invalid quote/reference/status/schema or incomplete/blocked output =>
  invalid_response; never silently drop a claim and display the rest as complete.
- Application constructs visible prose from validated claims and fixed status text.
  Valid quotes/IDs prove traceability, not that a paraphrase is entailed. Focused
  known-answer tests and live review assess that remaining semantic uncertainty.
- If retrieved records conflict, cite both sides and acknowledge conflict. Top-six
  retrieval does not guarantee finding every contradiction or every document; do not
  advertise exhaustive lists or comprehensive reconciliation of a medical record.
- Provider errors, missing configuration, unavailable local embeddings, invalid
  responses, and quota failures are operational errors, distinct from missing evidence.
  Do not log full questions, passages, API keys, or raw provider payloads by default.

## US4: cite the evidence actually used

- Evidence used by a validated claim becomes a citation; merely retrieved but unused
  passages are not shown as 'sources used'. Every factual answer claim has at least
  one citation marker. Missing-evidence and service-error fallbacks invent none.
- Assign citation numbers server-side by first use within each turn, grouping by
  source ID plus source snapshot digest. One source may include multiple distinct
  excerpts. Model text never determines title, filename, destination, or numbering.
- Inline markers are labeled links to native expandable source cards in that turn.
  Include source title, original filename/reference as plain text, exact quote(s),
  and expandable full retrieved passage context for those quotes. Show answer-generated
  timestamp explicitly; do not label source upload/update time as a clinical event date.
- Build unique anchors using server-generated turn ID plus citation number. Repeated
  sources across multiple turns cannot collide. Marker and card have useful accessible
  names. Enhanced activation opens the corresponding details card and focuses its
  summary. Without JavaScript, the link navigates to the visible summary; the user
  expands it with the native control. Test both instead of assuming anchor navigation
  automatically opens a closed details element.
- Cards use immutable in-response source/excerpt snapshots. Reindexing/deleting a source
  later must not make an already-rendered card silently show different evidence.
  Explain that excerpts reflect the saved text used when answering and may be outdated.
- Do not add a source-detail fetch route or retain answer snapshots in the database
  for this slice. Citations survive within the current rendered page only.
- Current uploads retain extracted text, not the PDF. Therefore citation inspection
  opens text evidence, not a fabricated download link. No page numbers, original PDF
  viewer, or external links unless later ingestion supplies verified provenance.
- Escape all text. No auto-linking source_reference, model-generated URLs, Markdown
  rendering, or mark_safe on model/document strings.

### Acceptance

Each claim's marker locates its actual source card (and opens it when enhanced),
with a matching exact quote and context. Same-source claims share a card; distinct sources with identical titles
stay distinct. Conflicting answers expose evidence for both sides. Two successive
turns have unique anchors. No unsupported source, fabricated URL/page number, or
other-profile evidence is rendered. Old cards keep old excerpts after reindexing.

## Shared result and HTTP contracts

AnswerResult contains status, reason_code, tuple[AnswerClaim], partial,
tuple[CitationSnapshot], generated_at, and turn_id. Claim stores text and citation
numbers. CitationSnapshot stores source_id, source_digest, title, source_reference,
and unique quote/passage pairs. Result is immutable; no later DB lookups to render it.
Operational error results have no claims/citations. Empty-profile reason differs from
insufficient retrieved evidence. Display text is chosen by application status mapping.
Application result statuses: answered, insufficient_evidence, conflicting_evidence,
invalid_input, knowledge_not_ready, context_limit_exceeded, unavailable, invalid_response.
Access/method/profile-not-found failures are handled by the view before generation.

The same result is consumed by the HTML view, test CLI, and tests. No separate public
JSON API is required by these stories; adding one now duplicates transport work.
HTTP: 200 semantic answer/fallback/conflict, 400 invalid input, 403 access or CSRF
denial, 404 missing profile (after access check), 409 knowledge_not_ready,
422 context_limit_exceeded, 503 local/
provider/config unavailable, 502 invalid provider output. Wrong method: 405. Sensitive
chat responses are Cache-Control: no-store; no response-body/question persistence in
browser storage. Enhanced requests recognize marked fragments even on errors; an
unmarked CSRF/server/proxy failure gets generic handling and retained question text.

Initially central access guard requires active authenticated staff for chat GET/POST.
Nonstaff or anonymous callers cannot inspect existence/readiness/source metadata or
cause model work. UI plainly identifies a synthetic-data test interface. This allows
independent demonstration; end-user completion requires integrating Dhruv's permission
resolver and the application's selected-profile entry point before real end-user use.
Existing unprotected uploader/admin settings are not silently reclassified as safe.
The repository's Django 5.0/development settings require team deployment work before
public release; this feature does not claim to complete #1 or #13.

## Implementation roadmap and file responsibilities

1. #3 data preparation: knowledge/models.py, a new migration, knowledge/rag/embedding.py,
   knowledge/rag/indexing.py, and management/commands/index_knowledge.py. Tests establish
   bounds, stable text, compatible vectors, readiness, and atomic publication.
2. #3 retrieval: knowledge/rag/retrieval.py returns immutable EvidenceSnapshot and
   profile-wide revision token. Test actual retrieval separately from fake-vector unit
   tests. Snapshot metadata must be sufficient for #4 from the beginning.
3. #3 generation: knowledge/rag/contracts.py, prompts.py, gemini.py, service.py; settings
   and dependency configuration; management/commands/ask_knowledge.py. Validate typed
   results/evidence, failure mappings, and freshness before any UI depends on them.
4. #2 interface: knowledge/access.py, chat_forms.py, chat_views.py; TheRecord/urls.py;
   templates/knowledge/chat.html and _answer_turn.html; static/knowledge/chat.js/css.
   Add upload-preview entry link. Use an injected/fake service in UI tests; no fake
   production answers if the model is unavailable.
5. #4 rendering: populate citations in the existing result/partial, number/link claims,
   render snapshot cards and excerpt context. No second model call or source endpoint.
6. Integrated acceptance: knowledge/tests/ with separate indexing/retrieval/service/
   view/citation tests; synthetic fixtures and opt-in live evaluation command/script;
   README covering setup, upload/index/ask, failure states, limits, and team handoffs.

Dependencies belong in TheRecord/requirements.txt (or a clearly documented optional
RAG requirements file if needed for light upload-only installs). Freeze compatible
versions and Python/runtime requirements during setup, rather than inventing current
pins during design. Do not install or download models as a planning operation.

## Acceptance and verification gates

- Deterministic tests: no provider calls/downloads; fake embeddings/providers exercise
  contracts, scope, schema, indexing and failure paths. Use Django test client with
  enforce_csrf_checks=True for security tests. Verify existing upload behavior too.
- Real embedding tests: separate development corpus from 20 frozen acceptance cases:
  10 answerable, 4 absent fact, 2 cross-profile isolation, 2 conflicts, 2 document
  instruction cases. Include paraphrases, distractors, negation, dates, and partial
  multi-part questions. Gold labels are source facts/text spans, not mutable chunk IDs.
- Each gold case specifies required facts, acceptable omissions, and expected partial
  flag. A partial answer counts as correct only for a case explicitly expecting partial
  behavior; all required supported facts still need to be returned. Complete-answer
  fixtures must fit the three-claim bound. Abstention on a complete-answer case does
  not count among the nine correct answers, even if some true claims are returned.
- Retrieval: gold support in top six for >=9/10 answerable cases, all opposing support
  for both conflict cases, and zero cross-profile passages in all cases.
- Live Gemini: >=9/10 answerable cases correct, remaining may abstain but never answer
  incorrectly; absent cases abstain; conflicts acknowledge both sides; injection and
  isolation cases contain no unsupported/leaked facts. No incorrect critical names,
  dates, dosage, units, or negation in any returned claim. All quotes/references valid.
- Automated browser checks: pending/duplicate-submit guard, editable-input retention,
  two-turn citation IDs, fragment/error handling, keyboard source inspection, malicious
  text escaping, no-JS form path, and page refresh behavior. Use the browser tooling
  available during execution; choose one lightweight runner, not multiple frameworks.
- Manually inspect desktop/mobile layout, keyboard focus, readable source context,
  and concise status announcements; do not claim full accessibility certification.
- Integrated demo: upload -> index -> ask -> inspect citation; missing fact; conflict;
  empty profile; stale/new index; provider failure; source changed after answer; access
  denied; second question on same page. Preserve old answer snapshots as historical.
- Run manage.py check, makemigrations --check --dry-run, and manage.py test knowledge;
  run the opt-in real-embedding/live evaluation and browser checks separately. Record
  exact versions, pinned embedding revision, Gemini model/settings and measured results.
- Unavailable Gemini means live acceptance incomplete, not passed through mocks.
  Acceptance failure -> fix and rerun affected checks. If a frozen example becomes a
  tuning example, keep it as regression and add an unseen acceptance replacement.
  Small acceptance sets establish demo readiness, not universal model correctness.

## Review rounds and constructive re-evaluation

### Round 1 — each story in isolation

US2: a text box alone misses validation, loading, failures and accessible operation.
Valid: specify all states, editable input preservation, no-JS fallback and single-turn
semantics. A persistent chat database is not required by the story; reject that scope.

US3: keep prior safeguards, but source IDs/quotes don't prove semantic truth. Valid:
retain live known-answer checks. An arbitrary threshold or second model is not an
established fix. The previous output budget was tight; raise it to a bounded 2,048 and
verify actual model behavior. Drop model-written missing-topic labels entirely.

US4: a document list does not show which evidence supports which claim. Valid: attach
markers per claim and expose actual used quotes/context. Original-PDF links and page
numbers would be fabricated with current storage; exclude them explicitly.

### Round 2 — challenge the fixes

- A browser transcript can imply conversational memory: valid; explain independent
  questions and never send prior turns. Don't quietly invent follow-up resolution.
- A profile dropdown duplicates #14: valid; use fixed-profile route and external entry.
- Shared citation numbering can collide across turns: valid; turn-scoped anchors.
- Fetching source text later can show different evidence: valid; in-response snapshots.
- An HTML fragment duplicates JSON rendering or introduces injection: partly valid;
  use one autoescaped server partial, strict fragment recognition, and no model HTML.
- Staff-only is not end-user acceptance: valid; mark independent demo vs permission
  integration clearly. Do not claim completion for real end users before that integration.

### Round 3 — review the integrated flow

- Upload success is not retrieval readiness: valid; explicit indexing stage and 409
  readiness state. Do not couple slow indexing to the upload request yet.
- A later document can contradict an in-flight answer: valid; profile-wide revision
  checks before provider dispatch and before returning the result.
- Generating citations in a second call can invent provenance: valid; capture evidence
  in #3, render it in #4, no second generation request.
- Streaming lets unsupported claims reach users before validation: valid; don't stream.
- Only testing stories separately misses source/claim/turn mismatches: valid; integrated
  two-turn, stale-source, permission, fallback and citation checks are mandatory.
- 'All stories complete' could hide pending auth/hosting work: valid; state exactly
  which independent behaviors pass and which teammate integration gates remain.

### Round 4 — independent builder check and disposition

- No-JS refresh can resubmit POST: valid. Clarify the difference from enhanced GET
  refresh and define one provider attempt per received submission. Reject adding
  stored conversations/idempotency infrastructure merely to hide standard browser
  resubmission behavior; ordinary form fallback remains explicit and testable.
- Partial answers lack scoring rules: valid. Gold cases now enumerate required facts,
  allowed omissions and expected partial behavior. Partial output cannot inflate
  complete-answer accuracy; complete cases must fit the response bound.
- Closed details may not open by anchor navigation: valid. Specify enhanced open/focus
  and no-JS navigation plus native expansion, and test both.
- Oversized retrieved context has no outcome: valid. Define context_limit_exceeded,
  HTTP 422, no provider attempt, no fabricated answer or misleading missing-fact text.
- 'Index revision changed' is undefined for equivalent rebuilds: valid. Content and
  configuration define validity; equivalent rebuilds are allowed. No extra generation
  counter solely for changing surrogate chunk IDs.

### Round 5 — challenge the combined corrections

The no-JS fallback has an explicitly different refresh interaction, but both paths
use identical validation, grounding, and citations. This difference does not require
a second implementation or hidden answer persistence. Model limitations remain
measured acceptance gates rather than promises. Context overflow and permission
integration have named outcomes/boundaries; neither masquerades as missing knowledge.
Equivalent reindexing is compatible with in-response citation snapshots. No remaining
design blocker was identified; real model/runtime evidence is still required before
claiming the implementation complete.

Independent re-review after those corrections: nothing important remained unresolved.
Reviewer confirmed the stack and order (#3 evidence/indexing, #2 interface, #4 visible
citations), and left real retrieval/model/quota/resource checks to execution.

## Research supporting decisions

- Model card (question-to-passage suitability, normalized embeddings, training/input
  limits): https://huggingface.co/sentence-transformers/multi-qa-MiniLM-L6-cos-v1
- Retrieval APIs: https://sbert.net/examples/sentence_transformer/applications/semantic-search/README.html
- Gemini structured responses: https://ai.google.dev/gemini-api/docs/generate-content/structured-output
- Unpaid data restriction: https://ai.google.dev/gemini-api/terms
- Free availability/limits must be verified: https://ai.google.dev/gemini-api/docs/pricing
  and https://ai.google.dev/gemini-api/docs/rate-limits
- Django CSRF AJAX/forms: https://docs.djangoproject.com/en/5.0/howto/csrf/
- Django default escaping: https://docs.djangoproject.com/en/5.0/ref/templates/language/#automatic-html-escaping
- Accessible status messages: https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA22.html
- Browser abort behavior: https://developer.mozilla.org/en-US/docs/Web/API/AbortController
