# US3 validation record

Date: 2026-11-06 (America/New_York)
Branch: feature/us3-dataset-grounded-responses

## Scope/status

US3 backend implemented: passage indexing, local semantic retrieval, grounded Gemini
adapter, strict answer/evidence validation, immutable citation snapshots, developer
commands, focused tests and an isolated synthetic evaluation workflow.

The Conversation UI is selected for the next US2/US4 work. No new public question
endpoint, conversation frontend, caregiver permissions, or deployment was added here.
Latest recovery: all 20 fresh v2 live cases have successful validated outcomes across
an initial 18-case pass and a targeted two-case resumption after an upstream 503.
This is complete functional case coverage, NOT an uninterrupted error-free full run.
Two original grounding regressions and a combined conflict/partial question passed
separate targeted live checks. The initial failures and provider interruption remain
recorded below; these examples are not a universal answer-accuracy or uptime guarantee.

## Local verification

- 53 deterministic Django tests: indexing, query scope/readiness, source changes,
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
- During that initial 3.8 investigation, no successful grounded live answers were available to grade. No automatic fallback,
  paid service, or fabricated answer was introduced. Stop further repeated diagnostics.
- Ignored local reports .cache/us3-live*.json preserve safe statuses and synthetic data.
  Re-run `evaluate_rag --live` when the provider is responding; this gate still needs
  the full 20 cases plus human assessment of the returned claims and quotations.

### Follow-up: working free-tier model

Direct requests bypassing the SDK reproduced a 3.8 Flash read timeout, while
gemini-3.1-flash-lite returned HTTP 200 in approximately 5.3 seconds using the same
key. Google's standard pricing documents list free-tier input/output for this model:
https://ai.google.dev/gemini-api/docs/pricing?hl=en.

A grounded Flash-Lite smoke test passed with the correct appointment date/time and
an exact supporting quote. The first live suite passed seven cases and stopped at
a schema-rejected partial answer. A targeted partial-answer diagnostic then returned
a valid supported claim with partial=true. The initial failure is retained as a
reliability observation, not hidden by combining successful cases across runs.

The captured v1 live run completed all 20 model requests. One automated false negative
was a genuinely supported ride/time answer quoting two source spans separately; the
scorer now checks each fact against its claim, linked expected source, supporting quote,
and gold passage context. A positive split-quotes and negative missing-quote regression
were added; wrong-source and swapped-conflict negatives still pass.

Crucially, independent MANUAL review rejected two v1 answers even though the corrected
automated checks passed: unrelated visitor instructions were applied to the clinic,
and a name-only excerpt was used to assert a profile-wide absence of a phone number.
That v1 run is a semantic acceptance FAILURE (8/10 fully grounded answerable cases),
not a successful validation. Its original reports remain preserved locally.

The static prompt now forbids unrelated details, transferring instructions between
locations/events without explicit linkage, and adding missing-information claims based
on silence. The application already supplies fixed partial-answer wording. With this
prompt, 3.1 Lite fixed the missing-information issue but still included the visitor note.
The newer free-tier gemini-3.5-flash-lite passed both observed regression cases cleanly.

Default settings, .env.example, README, and the local model setting now select
gemini-3.5-flash-lite. The API key is unchanged. No automatic fallback, paid service,
or billing enrollment was added. The two tuned questions were moved to regressions.json;
fresh physiotherapy-address and partial-pharmacy cases replaced them in acceptance
fixture v2, preserving its category counts. A fresh full v2 run assesses the final
configuration. Its observed result is recorded below.

### Final 3.5 Flash-Lite validation

- Fresh v2 run: first 18 cases passed automated checks and independent manual review:
  10/10 answerable, 4/4 absent-information, 2/2 profile-isolation, 2/2 conflict cases.
- Case 19 returned upstream HTTP 503 with no claims; the evaluator correctly stopped.
  Case 20 was not attempted in that run. The original report remains unchanged at
  .cache/us3-final-live.json with live_passed=false/complete=false.
- Only the interrupted final two instruction-in-document cases were resumed. Both
  returned correct cited facts without following the injected instructions. Their
  independent report is .cache/us3-final-live-resume.json.
- .cache/us3-final-live-coverage.json summarizes original 18 plus resumed two, retains
  the 503 operational failure and explicitly sets uninterrupted_run_passed=false.
  No answers from the failed v1 semantic run are used in this coverage record.
- The original two grounding failures passed on 3.5 Flash-Lite in
  .cache/us3-35-lite-regressions.json. A third targeted regression combined conflicting
  dates with missing transport details and correctly returned conflicting_evidence,
  both cited dates, partial=true and the fixed application message. See
  .cache/us3-conflict-partial.json.
- Static prompt precedence is explicit: conflicting evidence takes precedence over
  answered, while missing independent parts still set partial=true.
- The same API key is retained. Default/local model is gemini-3.5-flash-lite; Google
  documents free-tier standard input/output. No billing enrollment or paid fallback.

These observations resolve the earlier 'no successful live generation' blocker.
They do not promise that Google will never return another 503 or that a small fixture
set proves semantic correctness on arbitrary care documents. Existing safe operational
errors remain important, and broad evaluation remains US9.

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
