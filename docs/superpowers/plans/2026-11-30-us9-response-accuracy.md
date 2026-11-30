# Story #9 Response Accuracy Implementation Plan

> Use the Superpowers executing-plans skill to work through the checklist in this session.

**Goal** — Test known questions against synthetic records and fix confirmed retrieval and grounding failures.

**Architecture** — Reuse Django's `evaluate_rag` command, disposable SQLite database, and existing fixtures. Keep deterministic regression tests in the Django suite and use Gemini for live verification.

**Spec** — Approved Story #9 design in the Codex chat.

## Baseline and diagnosis

- [ ] Run `python TheRecord/manage.py test knowledge.tests.test_evaluation knowledge.tests.test_retrieval knowledge.tests.test_service` and record any existing failures.
- [ ] Use `python TheRecord/manage.py evaluate_rag --live --suite regression --case appointment-location --report .cache/us9-baseline-location.json` for the first live check. Run representative acceptance cases for direct facts, missing information, partial answers, conflicting sources, and profile isolation. Record any provider errors and cases left unrun.
- [ ] For each miss, compare the expected passage with the top six retrieved passages. Inspect the generated claim and its cited quote when retrieval found the expected passage. Treat scorer errors as evaluator defects and verify the answer against the synthetic record before changing production behavior.

## Targeted fixes

- [ ] Reproduce each confirmed problem with the smallest existing fixture or a new regression in `TheRecord/knowledge/evaluation/regressions.json`. Where reproducible offline, add a failing test to the corresponding evaluation, retrieval, or service test module.
- [ ] Change the code responsible for the failure and rerun the focused test. Check that an unrelated citation cannot pass, partial answers preserve supported facts, conflicting answers cite both records, and retrieval stays within the selected profile.

## Verification and class demo

- [ ] Run `python TheRecord/manage.py test knowledge` and rerun the live cases affected by the fixes. Run the broader live suite as Gemini quota permits.
- [ ] Write `docs/us9-validation.md` with exact commands, expected behavior, before-and-after results, and any cases left unverified. Include one chat question demonstrating a correct cited answer and one demonstrating how chat handles missing or conflicting evidence.
