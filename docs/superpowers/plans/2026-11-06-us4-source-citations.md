# US4 Source Citations Implementation Plan

> Execute inline with superpowers:executing-plans. Implementation authorized in chat.

**Goal:** Inspect the exact evidence used for each grounded claim in the chat.
**Architecture:** Render immutable AnswerResult claims/citations in the existing
server turn partial. Native details provide source/quote/context inspection;
delegated enhancement opens and focuses a marker's source summary. No additional
provider request, source lookup endpoint, persistence or migrations.
**Tech Stack:** Django templates, existing JS/CSS, unittest and optional Playwright.
**Spec:** docs/superpowers/specs/2026-11-05-us2-us3-us4-design.md, US4 section.
**Branch base:** main / 825aaac (US2 PR #4 merged).

## Global Constraints

Escape all strings. Source references are plain text, never links. No original
PDF retention, page numbers or fabricated downloads. Keep staff gate, route profile,
no-store responses, optimistic pending turns, input retention, keyboard and no-JS
fallback. Chat history remains page-local. Preserve established vintage styling.

## Review Focus

Same-source/multiple-claim references must share one card per turn; identical titles
from distinct sources must not merge. Old rendered snapshots must survive source
edits/deletion. Conflict and partial-result explanations must remain visible. Dynamic
fragment markers must target the correct turn. No-JS links must target a visible
summary without assuming browser auto-opens collapsed details.

## Task 1: Server-rendered evidence

- [x] Write failing tests in knowledge/tests/test_citations.py for markers/cards,
  exact quotes/context, shared/duplicate-title sources, unique IDs across turns,
  escaping including malicious source references, fixed partial/conflict messages,
  absent/error states without citations, and snapshots after source deletion.
- [x] Run targeted tests RED; implement chat_turn.html + citation partial with
  status/claims, native details, generated timestamp and extracted-text caveat.
- [x] Run targeted tests GREEN, then server suite.

## Task 2: Progressive citation interaction

- [x] Add browser fixture with actual immutable citations and delayed unique turns.
  Test marker opens correct card/focuses summary, independent second-turn anchors,
  native no-JS marker/details and narrow layout. Run RED before JS interaction.
- [x] Add delegated interaction to transcript; operate only within clicked turn.
  Style small numbered links and quiet source cards with readable wrapping.
- [x] Run browser integration and complete server suite GREEN.

## Task 3: Review and finish

- [x] Update README/validation doc; inspect screenshots.
- [x] Fresh read-only whole-change review; fix material findings with regression tests.
- [x] Verify system/JS/diff checks and commit locally. No push or merge requested.
