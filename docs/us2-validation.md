# US2 validation — 2026-11-06

Branch: `feature/us2-natural-language-chat`, based on merged US3 (`618f3a1`).

- Django suite: 62 discovered, 61 passed; optional browser integration skipped in
  ordinary suite. Run from `TheRecord/`: `../.venv/bin/python manage.py test`.
- Explicit Playwright/installed Chrome integration: 1/1 passed against Django's
  disposable live test server/database. Generation mocked at the service boundary;
  these checks do not make Gemini calls or claim new model-quality validation.
- Browser checks: real enhanced and plain form submissions, multiple turns,
  pending edits, single in-flight request, unexpected HTML rejection, service
  errors retaining input, specific validation feedback on unchanged input only,
  stale field error clearing on edit, live status outside the busy subtree,
  refresh clearing page history, and 320px layout width. Desktop/mobile screenshots
  visually inspected. This verifies DOM accessibility behavior, not a full manual
  screen-reader audit.
- Server checks: access denial before profile lookup/service, fixed route profile,
  blank/over-limit validation, escaping question/model text, status codes,
  marked HTML fragments, no-store on view responses, CSRF enforcement, missing
  profiles, unsupported methods, staff-only upload-preview link, and tokenizer
  correction associated with the field in ordinary POST.
- Django system check, JS syntax check and whitespace check passed.

A fresh independent reviewer found two accessibility issues (validation associated
with an edited draft and a busy ancestor around the live status). Both were
reproduced with failing regressions, corrected and verified with the full suite.
The existing US3 live-provider validation remains in `docs/us3-validation.md`;
no retrieval or generation behavior changed here.

Temporary access is active staff only for synthetic-data testing. US13 owns care
profile permissions; US4 will add visible source evidence controls. Conversations
are page-local; no conversation history is persisted or sent back as model memory.

## Approved home/style update

Implemented the approved simplified vintage-window mockup: shared warm-cream shell,
orange title bar, amber actions, pale green replies, one system sans-serif family,
consistent thin brown borders, and restrained shadows. Home now provides the demo
chat entry; existing uploader/preview is at `/documents/`, POST stays `/upload/`.
No profile picker, caregiver access changes, document manager or generation changes.

Final verification: 69 Django tests discovered, 68 passed and optional browser test
skipped; explicit installed-Chrome integration 1/1 passed. Navigation checks include
Home -> documents -> Home -> chat, signed-out home, configured and missing demo
profiles, exact uppercase demo marker matching, valid 64-bit profile IDs, invalid
upload retaining navigation, visible/accessibility name agreement for Send, and
long unbroken profile text wrapping at 320px. Existing keyboard/pending/error and
plain-form browser checks remain green. System check, JS syntax and diff checks pass.

Fresh independent review findings were fixed and verified with regressions: exact
case-sensitive marker matching, Send's accessible name, invalid-upload navigation,
long text clipping and upper-bound ID validation. Browser fixtures explicitly reset
the demo setting and use a root-scoped test session cookie so local configuration
cannot alter navigation assertions. Desktop/chat renders were visually inspected.
