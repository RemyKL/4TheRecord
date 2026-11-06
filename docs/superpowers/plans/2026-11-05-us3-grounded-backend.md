# US3 Grounded Backend Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. The user authorized implementation in this chat; do not request another implementation approval. Use a fresh whole-branch reviewer at the end.

**Goal:** Implement profile-scoped semantic retrieval and Gemini-backed, evidence-validated answers, independently testable without the future chat UI.

**Architecture:** Canonical sources stay in SQLite. A manual command builds tokenizer-bounded passages and local embeddings; retrieval constructs immutable evidence snapshots. A bounded Gemini call returns claims that the application validates and maps to server-owned citations.

**Tech Stack:** Existing Django/SQLite, Sentence Transformers, Google GenAI SDK, Python unittest/Django tests.

**Spec:** docs/superpowers/specs/2026-11-05-us2-us3-us4-design.md

## Global constraints

- Existing branch: feature/us3-dataset-grounded-responses; work in the requested project checkout.
- Synthetic documents/questions only. No paid services, billing enrollment, push, merge, deployment, or key disclosure.
- US3 scope only in this implementation; retain the approved Conversation mockup for US2/US4. Refine colors/type then.
- Passage cap 240 tokenizer tokens including special tokens; overlap up to 32 content tokens; 384 finite normalized embedding dimensions.
- Up to six passages; question <=2,000 characters and model input limit; serialized context <=16,000 characters.
- One Gemini attempt, no retries, timeout 20 seconds, output cap 2,048 tokens.
- At most three claims of <=240 characters, each with 1–2 exact nonblank evidence quotes <=240 characters.
- Preserve source canonical text; derived indexing must publish atomically and detect changed/incomplete/incompatible data.
- No chat endpoint/public auth work in US3; CLI is developer-only. No automatic model downloads in a question request.

## Review focus

1. Source changed/moved/added during generation: detect profile-wide revisions and discard stale answer (Tasks 2/3).
2. Token offsets, long unbroken strings and Unicode: preserve exact source substrings without truncation (Task 1).
3. Valid-looking but unsupported source references/quotes or malformed responses: reject whole result (Task 3).
4. Missing model/API configuration: controlled service failure, never missing-evidence or synthetic production answer (Tasks 1/3/4).
5. Same title/different source and equivalent reindexing: immutable citation identity uses source snapshots, not mutable chunk IDs (Tasks 2/3).

## Task 1: passage storage and atomic indexing

Files: knowledge/models.py; migrations/0002_knowledgechunk_source_index.py;
knowledge/rag/{__init__,embedding,indexing,errors}.py;
knowledge/management/commands/{prepare_embeddings,index_knowledge}.py;
knowledge/tests/{__init__,helpers,test_indexing}.py; requirements/configuration.

Interfaces: LocalEmbedder exposes signature, dimension, token_limit, tokenizer,
encode_documents(texts), encode_query(text). index_source(source_id, embedder) returns
number of passages; split_text(text, tokenizer, limit=240, overlap=32) returns exact
source substrings. get_embedder() is cached and local-only; prepare_embeddings is the
explicit model-download entry point. IndexUnavailable and SourceChanged are typed failures.

- [x] Write tests for chunk bounds/coverage, canonical text unchanged, skip unchanged,
  content edits, empty text, incompatible vectors, atomic failed rebuild, concurrent
  content change, and source deletion. Run and observe missing-feature failures.
- [x] Implement minimal chunk/index models, tokenizer offset splitting and atomic
  replacement; validate vector dimensions/normalization before persistence.
- [x] Add download/index commands and local-only lazy adapter with pinned model revision.
- [x] Run indexing tests, baseline regressions and migration checks; commit Task 1.

## Task 2: profile-scoped evidence retrieval

Files: knowledge/rag/{contracts,retrieval}.py; knowledge/tests/test_retrieval.py.

Interfaces: capture_revision(profile_id) -> str; retrieve(profile_id, question,
embedder) -> EvidenceSnapshot(profile_id, revision, passages). EvidencePassage contains
evidence_id, source_id, ordinal, text, title, source_reference, source_digest, score.

- [x] Write tests with deterministic 384-dimensional vectors for selected-profile
  scope, ordering/ties, missing/incompatible/corrupt index, empty profiles, validation,
  duplicate-source provenance and stable snapshots after equivalent reindexing. Run RED.
- [x] Implement compatible-index eligibility, query embedding, dot ranking and immutable
  source snapshots. Distinguish missing facts/readiness/invalid input/unavailable.
- [x] Run retrieval/indexing tests; commit Task 2.

## Task 3: grounded generation and immutable citations

Files: knowledge/rag/{contracts,prompts,gemini,service}.py;
knowledge/tests/{test_service,test_gemini}.py; TheRecord/settings.py.

Interfaces: build_prompt(question, passages) -> Prompt; GeminiProvider.generate(prompt)
-> dict; answer_question(profile_id, question, *, embedder=None, provider=None) ->
AnswerResult. Result exposes immutable claims/citations/status/reason/partial/turn ID/time.
Evidence IDs are server-defined; model cannot supply source metadata or links.

- [x] Write tests for grounded result/citation mapping, missing/conflicting/partial
  answers, unknown IDs, mismatched quotes, extra fields, missing claims, oversized
  context, errors/timeouts, and profile-source changes before/after provider dispatch.
  Assert externally visible outcomes and no calls on validation/readiness failures. Run RED.
- [x] Implement JSON schema plus independent strict validation, static prompt boundary,
  one-attempt SDK client and result assembly. Use fixed application fallback wording.
- [x] Check installed SDK config and a synthetic MockTransport request for timeout,
  schema configuration, retry behavior, blocked/truncated/malformed outputs.
- [x] Run all deterministic tests and Django checks; commit Task 3.

## Task 4: developer workflow and focused regression tests

Files: management/commands/{ask_knowledge,seed_demo_records}.py;
knowledge/tests/{test_commands,test_uploads}.py; README.md; .env.example.

Interfaces: seed_demo_records creates only clearly named synthetic profiles/sources,
without changing real existing sources; ask_knowledge --profile-id ID --question TEXT
prints a JSON-safe AnswerResult and controlled failures. No UI or public endpoint.

- [x] Write command behavior tests and real synthetic PDF upload regression tests;
  observe failures for missing commands. Keep existing upload route/extraction behavior.
- [x] Implement commands, environment/configuration docs, setup/index/ask instructions,
  and named limitations/auth/UI handoff. Explain no automatic .env loading unless added.
- [x] Run full Django suite/check/migration check; commit Task 4.

## Task 5: real embeddings, acceptance fixture and independent review

Files: knowledge/evaluation/{__init__,cases.json}; management/commands/evaluate_rag.py;
knowledge/tests/test_evaluation.py; docs/us3-validation.md.

Interfaces: opt-in evaluate_rag exercises isolated synthetic data in a temporary
transaction and rolls it back, using actual pinned local embeddings; --live additionally
requires configured Gemini. Gold data is source facts/quotes and required/forbidden facts.

- [x] Freeze 20 cases before tuning (10 answerable, 4 absent, 2 isolation, 2 conflict,
  2 injection); specify required facts, partial status and supporting source spans.
- [x] Write evaluator validation/isolation tests, run RED, implement and run GREEN.
- [x] Download/warm model explicitly and run actual embedding evaluation. Report recall,
  isolation and conflicts separately. Do not conflate fake-vector tests with real retrieval.
- [x] Run live evaluation if a key/model is locally configured. If unavailable, record
  this gate as incomplete; do not invent results or pause independent work.
- [x] Run all tests/checks, inspect diff, fresh whole-branch review, fix material findings
  with regressions, and record verification and remaining limits. Commit reviewed work.

## Execution rulings/progress

- User explicitly asked to implement now; that supersedes a redundant plan-approval
  handoff. Execute natively in the existing clean feature branch in the requested
  directory; do not create another checkout or an identical second branch.
- Keep current Django pin initially; do not silently upgrade a teammate's framework.
  Its unsupported 5.0/Python 3.13 combination remains a documented deployment concern;
  change it only if a concrete runtime failure requires compatibility work.
- Conversation is the selected UI direction. Record-only backend changes must not
  embed assumptions about colors or typography in the service contract.

Execution record (2026-11-06): US3 backend/commands/evaluator implemented; 52 deterministic tests and real 20-case retrieval checks pass. Live acceptance was attempted and is INCOMPLETE because Google returned upstream 503/504 on structured and minimal requests. No live answer accuracy claim is made. Independent review corrections and setup details are in docs/us3-validation.md.

Recovery record (2026-11-06): same key works with free-tier Flash-Lite. The final
default is 3.5 Flash-Lite after 3.1 exposed two semantic failures. Tightened the static
grounding policy, retained failures as regressions, and replaced their acceptance
questions before testing. 53 deterministic tests pass. All 20 fresh v2 cases now have
validated outcomes across 18 initial answers plus two resumed after a provider 503; this was not one
uninterrupted successful run. Three targeted regressions also passed. See the detailed
validation record for original failures, source/quote checks and remaining limits.
