# US2 natural-language conversation

Approved in chat; execute inline on feature/us2-natural-language-chat from 618f3a1.
Spec: docs/superpowers/specs/2026-11-05-us2-us3-us4-design.md.

Global constraints: Django templates and progressively enhanced form; staff-only
synthetic testing via centralized authorization; route fixes profile; no stored
history or conversational model memory; no citation controls until US4. Escape
all question/model output. Never expose provider details or secrets.

## Task 1: Guarded form and result transport
Write failing Django tests for access before lookup, validation, profile isolation,
status mapping, escaping, no-store, CSRF and marked fragments. Run RED, implement
form/view/access seam and shared templates, run GREEN. Interfaces: QuestionForm,
profile_chat, answer_question(profile_id, question), marked turn fragment.
Expected: knowledge.tests.test_chat passes without provider/model calls.

## Task 2: Conversation UI and enhancement
Add warm archival conversation layout, accessible responsive CSS and progressive
JS using same form/partial. One pending request; immutable submitted question;
retain edits and failures; clear unchanged input on semantic success only; reject
unexpected responses. Add meaningful JS interaction tests before JS implementation.
Expected: Node interaction tests pass and Django tests remain green.

## Task 3: Integration and verification
Add upload-preview entry link, document staff access and local setup. Verify full
suite, system check, JS syntax and browser desktop/mobile and fallback where tooling
allows. Review whole branch with fresh reviewer; fix material findings with tests.
Commit implementation after verification; do not push or create PR without request.

Review Focus: access denial precedes profile lookup; CSRF remains enforced; unmarked
HTML never inserted; edited pending text survives; no accidental shared history;
operational errors differ from absent evidence; long profile names and 320px reflow.
