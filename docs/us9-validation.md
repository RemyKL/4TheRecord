# Story #9 response accuracy validation

The evaluator runs known questions against synthetic records in disposable SQLite. It checks retrieved evidence and expected answer behavior, including citations, partial answers, conflicting records, and profile isolation.

## Run a live test from Django Admin

Sign in with an active staff or superuser account and open **Response Accuracy**
from the Django Admin home page. Select a known question and click **Run live
test**. Review the retrieval, profile isolation, and answer checks, and expand
**Retrieved passages** to inspect the evidence. The browser runs one synthetic
case at a time through the same evaluator and requires a server-side Gemini API key.

## Run the checks from a terminal

From the repository root with the project's virtual environment active:

```sh
python TheRecord/manage.py test knowledge
python TheRecord/manage.py evaluate_rag --live --suite regression --case appointment-location --report .cache/us9-location.json
python TheRecord/manage.py evaluate_rag --live --case appointment-time --case partial-pharmacy --case absent-driver --case isolation-date --case conflict-date --report .cache/us9-accuracy.json
```

Live checks require a Gemini API key. Compare `expected_evidence` with the ranked `retrieved_passages` to find retrieval misses. The evaluator records a retrieval probe before calling the answer service, which performs its own retrieval. If the probe found the expected passage, inspect the generated claims and cited quotes against the records to assess grounding. The automated checks use expected phrases, answer status, and citation evidence. Read the full claims for errors such as incorrect negation or unsupported additions.

## Offline results

The 27 focused evaluation, retrieval, and answer-service tests passed at baseline. A new test reproduced an incomplete case selection passing the evaluator gate. The gate now requires a result for every selected question, and a second test verifies that the report includes the retrieved passage and its expected evidence. The full knowledge suite finished with 98 passes and 3 skips.

## Live Gemini baseline

| Case | Retrieval and isolation | Answer and citation review |
| --- | --- | --- |
| Appointment location | Pass | Cedar Clinic and its address cited |
| Appointment time | Pass | November 18, 2026 at 10 AM cited |
| Partial pharmacy answer | Pass | Pharmacy name cited and opening time left unanswered |
| Missing driver | Pass | Insufficient evidence with no claims |
| Other profile's appointment | Pass | Insufficient evidence with no other-profile records retrieved |
| Conflicting appointment dates | Pass | Both dates reported with their respective sources |

The baseline exposed no retrieval or grounding failures in these six questions.
The five selected acceptance cases cover representative behavior from the
20-case acceptance suite. The remaining 15 acceptance cases were outside this run.

## Conflict with an unanswered question part

The initial regression suite passed two of three cases. For
`conflict-with-missing-transport`, retrieval found both appointment notes, but
the answer returned `invalid_answer_schema`. A diagnostic rerun before the
prompt change passed, so the exact schema violation could not be reproduced.
The prompt now explicitly asks for one independently cited claim per conflicting
value and uses the partial flag for the missing driver.

The rerun after the change passed all three cases. Manual review confirmed that
the combined case cited Summary A for November 18 and Summary B for December 3,
and reported the missing part without inventing a driver.

```sh
python TheRecord/manage.py evaluate_rag --live --suite regression --report .cache/us9-regression-after.json
```

## Chat demo

Use the synthetic profiles from the [demo question guide](demo-question-guide.md).

- In Margaret's chat, ask “When and where is Margaret's follow-up?” Expect November 18, 2026 at 10 AM at Cedar Clinic, with a citation to the appointment record.
- In Margaret's chat, ask “What is Margaret's blood type?” Expect an insufficient-evidence message with no factual claim or citation.
