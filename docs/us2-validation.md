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

## Immediate chat feedback and decluttering

The user requested less explanatory copy, stronger vintage character, and visible
sent messages/loading instead of waiting for a complete response. The chat now
creates a literal-text pending turn immediately and clears the composer. A pending
reply with animated dots is replaced by the server result; unexpected/network errors
become a visible failure on that turn. Failed text is restored only when the draft
has not been edited, including the case where a new draft was deliberately erased.
The original question is never injected as HTML, and no simulated answer streaming
or provider/history changes are introduced.

Longer explanations moved to a native About disclosure. Labels and live status
remain available to assistive technology. Original inline SVG record-card art and
an archival display/humanist text hierarchy provide character without asset/network
dependencies. Existing home/upload/chat navigation is preserved.

Browser regression first failed because the composer was not cleared pending a
response, then passed after implementation. Expanded browser checks cover delayed
response/immediate escaped question, loading placeholder, replacement without a
duplicate turn, reduced motion, operational and network failures, restored untouched
input, edited-and-cleared draft preservation, existing Enter/Shift+Enter/composition,
no-JS submission, 320px reflow and navigation. Server suite: 69 discovered, 68 passed,
optional browser skipped. Explicit Chrome browser integration passed. Home/chat and
pending-response renders were visually inspected.

Fresh review found no critical issues. Its multiline pending-text finding was
reproduced (rendered newlines collapsed) and fixed with a paragraph preserving the
same pre-wrap styling as completed turns. Delayed test replies now use pre-created
independent gates rather than a reused asynchronous resolver. Final browser check
passed after both fixes; Django suite remains 68 passed plus one optional skip,
with system, JS syntax and diff checks clean.

## Composer polish

Removed the visible keyboard hint while retaining Enter/Shift+Enter handling.
Send now sits inside the input surface with a small up-arrow SVG; while pending it
keeps its color and swaps its contents for a circular spinner rather than fading.
The accessible Send name remains stable. About uses an info symbol and plus/minus
indicator instead of a browser triangle, retaining native keyboard/no-JS behavior.

Browser regression failed on the old keyboard hint first, then passed with checks
for nested Send, spinner/arrow visibility before/after requests, reduced-motion
spinner behavior and keyboard disclosure expansion. All previous browser checks
remain green; server suite remains 68 passed and one optional skip. Completed and
pending composer renders were visually inspected, including the mobile reflow check.

## Empty chat sizing and icon send control

Reproduced unwanted document scrolling: empty chat was 834px high at a 1280x800
viewport; textarea itself had equal scroll/client heights (112px). Reduced only
chat empty-state padding/minimum spacing. The full conversation remains naturally
scrollable as it grows; content is not hidden to suppress scrollbars.

Send is now a 48px arrow-only control with aria-label/title “Send question” and the
same pending spinner. Browser checks cover no empty-page overflow at 1280x800 and
1280x720, no empty textarea internal overflow, icon-only contents, accessible name,
large touch target, and existing loading/error/keyboard/mobile/fallback behavior.
The layout regression first failed at 834px, then passed with the fix. Explicit
browser integration passes; server suite remains 68 passed plus one optional skip.

## Approved logo

Replaced the chat stamp with the approved padded orange 4 on an espresso circle,
reconstructed as a two-shape SVG without font dependencies. The same SVG is used
beside the shared wordmark and as the favicon. Logo images are decorative beside
the visible brand name, avoiding duplicate accessible names. Rendered and inspected
at 16, 24 and 48px, plus header/chat contexts. Existing browser integration and
viewport/mobile checks pass; Django suite remains 68 passed plus one optional skip.
