# US3 validation record

Date: 2026-11-06 (America/New_York)
Branch: feature/us3-dataset-grounded-responses

## Scope/status

US3 backend implemented: passage indexing, local semantic retrieval, grounded Gemini
adapter, strict answer/evidence validation, immutable citation snapshots, developer
commands, focused tests and an isolated synthetic evaluation workflow.

The Conversation UI is selected for the next US2/US4 work. No new public question
endpoint, conversation frontend, caregiver permissions, or deployment was added here.
The live-generation acceptance gate remains **incomplete**; do not call US3 fully
accepted or describe the synthetic retrieval run as proof of answer accuracy.

## Local verification

- 52 deterministic Django tests: indexing, query scope/readiness, source changes,
  source move/delete during generation, citation mapping, strict schema/exact quotes,
  safe malformed SDK envelopes, one-attempt rate limits/continuation handling,
  evaluation scoring, administrator metadata ownership, CLI and actual PDF upload.
- Django system check: no issues.
- Migration drift check: no changes detected.
- Dependency consistency: pip check passed.
- Additive migration applied successfully to the local development database.
- Two explicitly synthetic demo profiles seeded (IDs 1 and 2), three sources indexed.
  Existing sources are not overwritten by the seeding command.

## Real embedding evaluation

Actual CPU Sentence Transformers model: multi-qa-MiniLM-L6-cos-v1 at immutable revision
b207367332321f8e44f96e224ef15bc607f4dbf0. Chunker signature offset-v2 preserves
tokenizer-normalized Unicode characters as original source substrings.

All 20 retrieval/isolation checks passed in a disposable SQLite database:

- Supporting spans found in top six for 10/10 answerable cases.
- Both opposing supporting records found for 2/2 conflict cases.
- Supporting spans found for 2/2 document-instruction cases.
- No other-profile evidence returned across all 20 cases.
- Four missing-fact cases are included, but only live generation can demonstrate
  that the model abstains appropriately on them.

Observed on this Mac/Python 3.13.7: model warm-up approximately 3.2 seconds, mean warm
retrieval approximately 0.005 seconds, peak process RSS approximately 503 MiB. These
measurements describe a small synthetic fixture process, not a production web host.
Ignored local report: .cache/us3-retrieval.json.

## Live generation investigation

- The account lists gemini-2.5-flash but generation returns HTTP 404 with a retirement
  notice for new users recommending gemini-3.8-flash.
- Verified the current standard 3.8 Flash pricing page lists free-tier input/output.
  Default and local model configuration changed to gemini-3.8-flash; no billing changes.
- Updated generation options for current Google migration guidance: omit temperature/
  candidate_count on 3.x, use LOW thinking level. Disable SDK retry and automatic
  continuation to preserve one bounded provider attempt.
- Both structured and minimal 3.8 Flash GenerateContent requests returned upstream
  HTTP 504. A tiny diagnostic on the recommended Interactions API returned HTTP 503.
  The minimal requests do not involve retrieval or our answer schema, so this is not
  evidence that those components caused the live failures.
- No successful grounded live answers were available to grade. No automatic fallback,
  paid service, or fabricated answer was introduced. Stop further repeated diagnostics.
- Ignored local reports .cache/us3-live*.json preserve safe statuses and synthetic data.
  Re-run `evaluate_rag --live` when the provider is responding; this gate still needs
  the full 20 cases plus human assessment of the returned claims and quotations.

## Review corrections

Independent reviewer checked the branch and reproduced three material problems;
each received a failing regression before correction:

1. Token offsets dropped decomposed trailing accents. Chunk boundaries now include
   ignored character gaps and source endings; the signature bump forces reindexing.
2. Malformed HTTP-200 SDK envelopes escaped as raw parser/type errors. The adapter
   now returns a safe invalid_response category without exposing provider payloads.
3. Evaluation checked facts without their evidence pairing. Gold records now require
   their actual cited source, supporting quote, and the corresponding claim; swapped
   conflict citations and unrelated-source answers fail the scorer.

Additional corrections: out-of-range huge vector coordinates fail safely, index
metadata is read-only in admin, selected-case evaluation failures exit nonzero, and
move/delete source races have explicit regressions. Exact gold-span matching is a
conservative automated check; legitimate shorter quotations require human review.

## Remaining boundaries

Valid source IDs and exact quotes establish traceability, not semantic entailment or
the truth of an uploaded record. The focused fixtures do not complete the broader US9
evaluation story. Top-six retrieval is not exhaustive conflict detection. End-user
authorization, hosting resources, and upgrading the existing Django 5.0 development
setup remain team integration work, as specified in the approved design.

References verified during implementation:

- https://ai.google.dev/gemini-api/docs/pricing?sid=4323e669-367d-4e2f-b0be-2b51d68ae70f
- https://ai.google.dev/gemini-api/docs/latest-model
- https://github.com/googleapis/python-genai
- https://huggingface.co/api/models/sentence-transformers/multi-qa-MiniLM-L6-cos-v1
