# 4TheRecord

Care information companion for CS 2340. The app implements **US3** profile-scoped retrieval and evidence-validated Gemini
responses, plus **US2** natural-language questions and **US4** visible source citations
through a staff conversation page.

The existing PDF upload interface is preserved. The conversation page uses temporary
staff access for synthetic-data testing; caregiver permissions belong to US13.
Replies include numbered citations and expandable extracted-text evidence.

## Local setup

Run commands from the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r TheRecord/requirements.txt
python TheRecord/manage.py migrate
```

Gemini provides both embeddings and answer generation. The application has no
PyTorch or model download dependency.

Create `.env` **at the repository root**, alongside this README:

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
```

`.env` is ignored by Git. `.env.example` contains placeholders only. Settings load
the root `.env` automatically; explicitly exported environment variables take priority.
Restart a running Django process after editing configuration. Never paste or commit a key.

Use an unpaid Gemini API project and **synthetic documents and questions only**.
Google's unpaid-service terms prohibit submitting sensitive, confidential, or personal
information. Every extracted passage is sent to Gemini when indexing a PDF.
Questions are sent for embedding, and the question and selected passages are sent
for answer generation. No billing enrollment or paid fallback
is performed by this project. Actual free-tier availability and quotas are account/model
dependent: https://ai.google.dev/gemini-api/docs/pricing and https://ai.google.dev/gemini-api/terms.

Gemini 2.5 Flash was listed by the API but rejected generation for this new account
with HTTP 404. Gemini 3.8 Flash returned 503/504 errors/timeouts. The working default
is now 3.5 Flash-Lite, which supports free-tier generation and produced validated
grounded answers with this key. The model remains configurable through GEMINI_MODEL.

## Try US3 without a chat UI

```sh
python TheRecord/manage.py seed_demo_records
python TheRecord/manage.py index_knowledge
python TheRecord/manage.py ask_knowledge --profile-id PROFILE_ID --question "When is my follow-up appointment?"
```

Replace `PROFILE_ID` with the synthetic profile ID printed by `seed_demo_records`.
Seeding is idempotent and does not overwrite existing records. These records are
clearly named `[DEMO] ... — synthetic`.

### Upload and search on PythonAnywhere Free

In the website's virtualenv, from the deployed repo root, run:

```sh
python TheRecord/manage.py migrate --noinput
python TheRecord/manage.py prepare_embeddings
```

Use the same Django settings and database as the site's WSGI process. If the
deployment serves a collected static directory, run `collectstatic --noinput`
with its configured `STATIC_ROOT` to publish the updated upload script. Resolve
any API key, quota, or connectivity error before reloading the site.
`prepare_embeddings` sends a synthetic check to the Gemini embedding endpoint.
For a clean install, use `pip install --no-cache-dir -r TheRecord/requirements.txt`
in the web app's virtualenv. On older deployments the ignored
`.cache/sentence-transformers/` and installed ML packages may still occupy disk
space. Use a clean virtualenv with the current requirements and remove the old
environment once the Web tab points to the working replacement. Stop any existing
indexing worker before switching to inline mode, leave `DOCUMENT_INDEXING_MODE` unset, and
reload the website from PythonAnywhere's Web tab.

Register at `/accounts/register/` as a **patient** (gets a care profile and manages
caregivers) or a **caregiver** (no profile of their own; sees profiles shared with them
on the home page). Run `manage.py migrate` after pulling: `accounts.0002_account`
makes existing profile owners patients and everyone else caregivers. Accounts that
owned a profile *and* were a caregiver become patients; their caregiver grants are kept
but paused until removed. Users made with `createsuperuser` have no account type until
one is set in the admin. Upload a text-based PDF at `/documents/`.
The upload response shows **Ready to search** after indexing succeeds, and the
user can follow its chat link and ask right away. No worker is needed. If an
upload times out, check Documents before trying again. Care-profile owners can
use **Index now** in Documents to recover older pending or failed uploads.
Staff can do the same for unowned demo profiles. Legacy MiniLM indexes are
incompatible with Gemini vectors. For existing **synthetic** uploads, use
**Index now** or run `index_knowledge --source-id ID` with the production
database. The extracted text is retained, so the PDF is unnecessary. Run
`index_knowledge` without an ID only if every saved record is synthetic.

### Optional document indexing worker

For deployments with a supervised worker, set `DOCUMENT_INDEXING_MODE=queued`
in the web app and worker environments. Prepare embeddings and migrate using
the same virtualenv and settings as the web app, then start the worker:

```sh
python TheRecord/manage.py process_document_indexes --backfill
```

Both processes must use the same persistent database and embedding model
revision. With SQLite, run one worker and point it at the same database file
as Django. If you set `RAG_EVALUATION_DB`, use the same absolute path for both
processes. `--backfill` queues old missing, corrupt, or stale indexes.
`--once` drains jobs currently due and exits, which can be used as a one-time
backfill in either mode. A crashed worker's claim expires after 15 minutes
and can then be handled after restart, subject to the retry limit.
`index_knowledge --source-id ID` remains available for manual repairs.

The CLI emits JSON with status, answer, claims, and citation snapshots. Every claim
references application-numbered citations. Each citation contains its source title,
filename/reference, exact quote, and the retrieved passage. This is **extracted text**,
not an original PDF download or page citation. No original PDFs are retained by the
existing uploader. The CLI is a trusted developer tool, not an end-user access control.

## Backend boundaries

`knowledge.rag.service.answer_question(profile_id, question)` returns an immutable
`AnswerResult`. Web callers must authorize the selected profile before calling it.
`knowledge.rag.prompts.build_prompt` selects the prompt per question at runtime (US8,
below).

### US8: intent-based prompt selection

Each question is classified when it is asked (`knowledge/rag/intents.py`), and
`build_prompt` assembles that intent's prompt: the shared grounding/safety policy, the
intent's instructions, output rules filled with its limits, a structured-output schema
sized for it, and a generation temperature. The same schema validates the answer.

| Intent | Example | Behavior |
| --- | --- | --- |
| `factual` (fallback) | When is Margaret's follow-up? | Only the requested facts; up to 3 claims. |
| `summary` | What do you know about Margaret? | Distinct care-relevant facts; up to 5 claims. |
| `explanation` | Why does Margaret see Dr. Rowan? | Only reasons the records state; up to 4 claims of 320 characters; `partial` if no reason is recorded. |
| `draft_message` (creative) | Write a reminder for Margaret about her follow-up | Warm, message-style sentences, each still cited; up to 4 claims; temperature 0.6. |
| `care_advice` | Should I give Margaret another tablet? | Never recommends; reports relevant recorded instructions; the app adds a fixed medical-advice notice. |

Classification is deterministic regular-expression matching: no extra Gemini request,
and the same question always picks the same strategy. Strategies are checked in priority
order (advice, draft, summary, explanation), and the first match wins. To add or tune a
behavior, edit `STRATEGIES`; `test_intents.py` lists the expected classifications and
checks that every US3/US9 evaluation question still uses the factual prompt. The intent
appears in `AnswerResult.intent`, in `ask_knowledge` JSON, and as a label on chat
answers. Temperature applies to Gemini 2.x only; Gemini 3 models keep their default.
Every intent still requires cited quotes, so "creative" answers rephrase recorded facts
but never add unsupported sentences.

**Admin prompt rules.** Admins customize behavior on the website at **Admin → Prompt
rules** (`/admin/knowledge/promptrule/`), without code changes. A rule matches questions
that contain a phrase, equal a phrase, or match a regular expression. Matching ignores
capitalization, extra spaces and end punctuation. A rule can apply to every care profile
or to one. Rules are checked before the built-in question types, lowest priority number
first, and the first enabled match wins. Each rule does one of two things:

- **Fixed response:** shows the admin's text exactly as written, with no retrieval or
  Gemini call. It is not checked against the records, so use it for app or facility
  information, not care facts.
- **Custom instructions:** adds the admin's text to the prompt, optionally on top of a
  chosen question type. Answers must still cite the records; the grounding policy
  overrides any instruction that conflicts with it.

The list page has a **Test a question** box that shows which rule would match, and each
rule records its match count and last match time. The matched rule's name appears in
`AnswerResult.rule` and in `ask_knowledge` JSON; fixed responses carry the label "Saved
response" in the chat.

- Canonical text stays in `KnowledgeSource`; `KnowledgeChunk` stores derived text/embeddings.
- Indexing uses at most 1,100 characters per passage, with up to 120 characters
  of overlap. Passages are exact excerpts from the extracted text.
- `gemini-embedding-2` returns a 768-dimensional vector per passage or question.
  Requests use groups of up to 32 passages under a 20-second embedding budget.
  SQLite stores the vectors. The index signature includes the model, dimensions
  and passage format, so incompatible vectors are never compared.
- A changed/unindexed/corrupt source blocks answers for that profile until reindexed.
  Rebuilds publish atomically. Equivalent rebuilds do not invalidate answer snapshots.
- Retrieval ranks only the selected profile's passages, returning up to six. A new,
  changed, moved, or deleted source during generation invalidates the result.
- Questions are self-contained and limited to 2,000 characters. No prior conversation is sent to Gemini.
- One provider attempt, 20-second HTTP timeout, no automatic retries, 2,048 output-token
  cap. Overlarge context, truncation, blocked answers and invalid JSON are controlled failures.
- Structured claims need valid supplied evidence IDs and exact quotes. These checks
  establish traceability, **not proof of semantic correctness or clinical accuracy**.
  Retrieval can miss relevant evidence/contradictions; it does not guarantee an exhaustive record.
- No question/answer history or raw provider-payload logging is added. CLI output and
  opt-in evaluation reports do contain the synthetic question/answer data you request.

## Result statuses

| Status | Meaning |
| --- | --- |
| `answered` | Validated claim/evidence structure; `partial` indicates unanswered parts. |
| `insufficient_evidence` | The profile/evidence does not support an answer. |
| `conflicting_evidence` | Retrieved records disagree; claims preserve both sides. |
| `invalid_input` | Invalid profile/question or input too long. |
| `knowledge_not_ready` | A source is missing an index, changed, or has incompatible/corrupt derived data. |
| `context_limit_exceeded` | Retrieved material exceeds the request bound; no provider call. |
| `unavailable` | Model/config/provider/transport failure; not missing information. |
| `invalid_response` | Output was incomplete or failed schema/evidence validation. |

The CLI exits nonzero for operational/input failures and prints a safe reason code.
For example, `gemini_http_404` indicates an unavailable model/endpoint, `gemini_http_429`
indicates quota/rate limiting, and `gemini_not_configured` indicates missing settings.
Do not enable billing to make a free-tier check pass.

## Verification

```sh
python TheRecord/manage.py test knowledge
python TheRecord/manage.py check
python TheRecord/manage.py makemigrations --check --dry-run
python -m pip check
python TheRecord/manage.py evaluate_rag
python TheRecord/manage.py evaluate_rag --live
python TheRecord/manage.py evaluate_rag --live --suite regression --report .cache/us3-regression.json
```

Normal tests use deterministic doubles only at external/expensive boundaries; no API
key, network, or model download is needed. Real PDF upload/extraction is regression-tested.

`evaluate_rag` runs in a disposable SQLite subprocess with synthetic fixtures
covering facts, absent information, profile isolation, conflicts, and document
instruction attempts. Every evaluation uses Gemini for embeddings. `--live` additionally
sends those synthetic questions/passages to Gemini, paced 13 seconds apart; it stops
on provider/validation failure and never retries automatically. Start with a
single `--case` on a free account because each fixture source consumes embedding
quota. Reports are saved to
`.cache/us3-retrieval.json` / `.cache/us3-live.json`. `--case CASE_ID` runs one case;
`--report PATH` changes the report destination. A subset is not full acceptance.

Automated fact checks are limited string/flag checks and require human review of the
returned claims and quotes. Passing 20 examples is not a general accuracy guarantee.
`--suite regression` runs two earlier failures retained after prompt tuning plus a
combined conflict/partial-answer case. It uses a separate default report filename.
The replacements in acceptance fixture v2 keep held-out checks separate from tuning.
See `docs/us3-validation.md` for historical results from the earlier MiniLM backend.
See [Story #9 validation](docs/us9-validation.md) for the Gemini accuracy checks,
how to inspect a failed case, and the class demo questions.

## Team integration and runtime limits

- Andy retains ingestion/canonical preprocessing ownership. Retrieval indexing reads
  those sources through existing models. New uploads are indexed inline by default.
- Dhruv supplies end-user profile authorization and selection. No new public endpoint
  bypasses that dependency. The existing uploader still has its original access behavior.
- Vedant handles deployment and dynamic prompt selection (US8). The Django host
  needs outbound access to Gemini for indexing, retrieval, and generation.
- The approved UI direction is the Conversation retro mockup; colors/type remain to refine.
- This repository still pins Django 5.0, an unsupported release, with development-only
  settings. Python 3.12 is its supported Python ceiling; development checks also ran on
  the available Python 3.13.7 without errors. Coordinate a supported Django/runtime and
  deployment configuration before public hosting. This US3 branch does not complete US1/US13.

### US2: ask a question

The conversation page is `/care-profiles/<id>/chat/`. Sign in through
`/admin/login/` with an **active staff** account first (`python manage.py
createsuperuser` from `TheRecord/` if needed). This is temporary staff-only access
for synthetic-data testing, pending US13 care-profile permissions. The latest
upload preview also links to its profile's conversation for staff.

Use the existing seed/index commands for demo records. New uploads are indexed
when uploaded by default. Chat uses local retrieval and the configured Gemini
model. Do not enter real patient information. Each question is
independent. Enhanced conversation history lives only in the page, and a GET
refresh clears it. With JavaScript disabled, the normal form shows the latest
result; refreshing that POST may resubmit the question. Failed requests retain
input for explicit retry. Numbered source links open the evidence behind each supported statement.

Run server tests from `TheRecord/`: `../.venv/bin/python manage.py test`.
The optional real-browser integration test uses Playwright and a disposable Django
test database, with generation mocked at the service boundary (no Gemini usage):

```sh
# From repository root; optional development dependencies stay in ignored .cache.
npm install --no-save --prefix .cache/browser-tests playwright
.cache/browser-tests/node_modules/.bin/playwright install chromium
RUN_BROWSER_TESTS=1 PLAYWRIGHT_MODULE="$PWD/.cache/browser-tests/node_modules/playwright" \
  .venv/bin/python TheRecord/manage.py test knowledge.tests.test_chat_browser
```

Set `CHAT_BROWSER_CHANNEL=chrome` to use an installed Chrome instead of downloading
Chromium. The browser test checks enhanced and plain submissions, multiple turns,
edits during pending requests, single-flight protection, error retention, rejection
of unexpected HTML, history clearing, and 320px reflow. Screenshots are written to
the system temporary directory (synthetic fixtures only).


### Home and navigation

`/` is the simple testing home page; `/documents/` retains the existing uploader
and latest-upload preview. POST uploads still use `/upload/`. The shared navigation
returns to Home or the fixed chat profile. No care-profile picker or new document
management functionality is added.

For active staff, Home links to the first seeded `[DEMO]` profile by ID. Optionally
set `DEMO_CARE_PROFILE_ID` in the root `.env` to another seeded demo ID and restart
the server. An invalid, missing, or non-demo configured ID leaves chat unavailable;
it does not silently choose another profile. Without seeded demo records, run
`seed_demo_records` and `index_knowledge`. Signed-out visitors see staff sign-in,
without a profile identity. This testing default is not US13/US14 authorization.

The enhanced chat shows your question and a loading reply immediately, and clears
its composer for a new draft. The loader becomes the validated response; it does
not stream unvalidated model text. On failure, the sent question stays visible and
its text returns to the composer only if you have not edited a new draft. Loading
animation respects reduced-motion preferences. Limits and the independent-question/
page-only-history explanation are available in “About this chat”.


### US4: inspect an answer’s sources

Each supported statement includes a compact numbered citation chip. Select one
to open its evidence in a side panel, or use the quiet Sources control beneath
the reply to inspect all sources. The panel shows saved titles/references and exact
quotes without expanding the conversation. Escape, Close or the backdrop dismisses
it and returns focus to the trigger. Expand “Read passage context” to inspect the full retrieved passage.
Without JavaScript or dialog support, a native source disclosure remains available
in the page; links target its source summaries and preserve the same evidence. Repeated use of one source shares one card within a
turn, while different turns have independent citation anchors and snapshots.

“Answer generated” describes when the answer was generated, not an appointment or
source-update date. Evidence is the extracted text used at that time and may be
outdated. References are plain text; there are no original-PDF downloads or page
numbers because ingestion does not retain that provenance. No source-detail API,
extra generation call, or persistent chat history is added.

Missing-evidence and service-failure responses do not invent citations. Conflicting
records retain their warning and opposing claims; partial replies keep their fixed
unanswered-parts notice. Source links establish traceability, not clinical accuracy.

Run both optional browser integrations with the existing Playwright setup:

```sh
RUN_BROWSER_TESTS=1 PLAYWRIGHT_MODULE="$PWD/.cache/browser-tests/node_modules/playwright" \
  .venv/bin/python TheRecord/manage.py test knowledge.tests.test_chat_browser knowledge.tests.test_citation_browser knowledge.tests.test_chat_scroll_browser
```

Both use disposable databases and mock generation; no live Gemini calls are made.

The chat uses a viewport-bounded frame: the conversation scrolls independently,
while the header and composer stay in place. New replies enter with a short fade/
rise transition. The log follows a response only when already near the latest
message; reading an older reply preserves that position. Reduced-motion preferences
disable entrance animation and smooth scrolling. The log itself is keyboard-focusable.

Expanded synthetic fixtures and manual questions are in [the demo question guide](docs/demo-question-guide.md). They include ordinary profiles, an intentional appointment-time conflict and an empty-profile case. Seeding adds missing records without resetting edited documents.
