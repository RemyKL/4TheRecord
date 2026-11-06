# US4 validation — 2026-11-06

Branch: feature/us4-source-citations, based on main 825aaac after US2 PR #4 merged.

Server tests exercise claim markers, shared cards, distinct same-title sources,
unique turn IDs, multiple exact excerpts/context, literal rendering of HTML-like
claims/titles/quotes/passages, non-link source references, generated timestamps,
conflict/partial explanations, no fake error/absent citations, and rendering immutable
snapshots after deleting their database source.

Actual Chrome integration checks marker opens the correct source and focuses its
summary, exact quote/full-context visibility, repeated-turn independence and unique
IDs, no-JS anchor/native disclosure behavior, escaped text/plain references, and
320px reflow. Existing full US2 interaction/browser tests are retained. Screenshots
of desktop/mobile evidence inspection were visually checked.

TDD: server citation tests failed on missing markers/cards before implementation;
browser citation test failed because the native link alone did not open its card,
then passed with delegated, turn-scoped enhancement. No source fetch endpoint,
provider call, history persistence, model/indexing or account-permission changes.

Verification commands:

- From TheRecord/: ../.venv/bin/python manage.py test
- Optional browser: RUN_BROWSER_TESTS=1 + configured PLAYWRIGHT_MODULE (and optional
  CHAT_BROWSER_CHANNEL=chrome), manage.py test knowledge.tests.test_citation_browser
  knowledge.tests.test_chat_browser
- manage.py check; node --check knowledge/static/knowledge/chat.js; git diff --check

Generation is mocked at the service boundary in browser/view tests; existing US3
retrieval/evidence validation and live-quality evidence remain unchanged. Rendered
citations prove traceability, not entailment or clinical accuracy.


Final results: Django suite 77 discovered, 75 passed and 2 optional browser tests
skipped; explicit Chrome integrations 2/2 passed. System, JS syntax and whitespace
checks pass. Fresh independent review approved the change with no Critical or
Important findings. Both suggested coverage improvements are included: a valid
conflicting-and-partial two-source response, and Enter/Space keyboard activation
for source links/summaries with and without JavaScript. No deferred review findings.

## Compact sources polish

User requested a ChatGPT-inspired interaction with no full evidence section after
every reply. Enhanced replies now show small numbered chips and one Sources/count
control. Both open a modal side panel (full-width mobile) with the original source
content. The DOM snapshot moves into the panel and returns on close, preserving
state, turn-specific IDs and evidence without duplicate IDs, cloning or fetches.
NoJS/unsupported-dialog browsers retain native in-page source inspection.

The initial browser regression failed because a citation did not open a panel.
Final checks cover collapsed source details by default, chip-selected source/focus,
Sources list, Escape/close/backdrop, return focus, scroll lock/restoration, keyboard
focus containment, mobile panel dimensions, native noJS and unsupported-dialog
fallback, and a new reply arriving while an older source panel is open. Desktop and
mobile panel screenshots were inspected. Native close-event checks wait for cleanup
rather than assuming synchronous delivery of the dialog close event.

Fresh review found a collapsed-outer-disclosure fallback defect. The regression was
observed failing, fixed by reopening the outer disclosure before the card, and now
passes. Keyboard focus wrap was likewise exercised and corrected for predictable
DOM focus containment. No deferred findings. Final server suite 77 discovered,
75 passed and 2 optional tests skipped; explicit Chrome integrations 2/2 passed.
Django system check, JS syntax and diff checks passed. Provider/auth/history unchanged.

## Independent chat scrolling and message motion

Added a viewport-bounded chat shell with a keyboard-focusable conversation scroll
region, keeping header/composer stationary. Compact chrome supports short windows.
The scroll container is positioned so absolute offscreen accessibility labels do
not escape and extend the root document; flow-root contains shell margins. No body
height growth remains with 9+ turns in the browser regression.

Pending questions use a 160ms entrance; validated replies/source control use a
220ms opacity/6px-rise entrance. Own submissions reveal their pending turn in the
log. Reply/error completion follows only when within 64px of the latest message
and no evidence panel is open; otherwise it preserves the older reading position.
Reduced motion disables entrance animation and smooth scrolling.

TDD: new browser regression failed because the composer moved as history grew;
then diagnosed root overflow from margin collapse and escaping hidden labels.
Checks cover stable composer/document height, internal log overflow and keyboard
focusability, delayed reply while reading older content (3px pixel-rounding tolerance),
normal/reduced motion, mobile320x560/short700x400 viewports with usable log/Send,
and existing citation/modal/noJS/chat behavior. All three explicit Chrome browser
integrations pass. Rendered fixed-chat screenshot visually inspected.


Fresh source review found the compact-only display:none heading removed screen-reader
heading navigation. Its regression was observed failing and fixed with visual-only
clipping, then passed. The bottom-follow threshold now includes exactly64px. Final
suite78 discovered:75 passed and3 optional skips; explicit Chrome integrations3/3
passed. System check, JS syntax and whitespace checks are clean. Long arbitrary
profile names/validation-error combinations beyond the existing fixtures were not
exhaustively tested; no further concrete defect was found in review.
