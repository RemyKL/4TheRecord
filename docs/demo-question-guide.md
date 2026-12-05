# Synthetic demo question guide

All people, places and medicines are fictional software-test data, not care advice
or prescriptions. The seed command creates text records; PDF/TXT names are labels.

Local profiles: Margaret **1**, Jordan **2**, Avery **3**, Taylor **4**. IDs may differ
in other databases; seed_demo_records prints them. Sign in as staff and open
`/care-profiles/<id>/chat/`. DEMO_CARE_PROFILE_ID in the root .env changes the home
page default after restarting Django; direct links always use their route ID.

## Margaret — profile 1

| Ask | Expected evidence / behavior |
| --- | --- |
| What do you know about Margaret? | *Overview* label; at most five distinct supported claims, not a complete biography. |
| When and where is Margaret's follow-up? | November 18, 2026 at 10 AM; Dr. Rowan; Cedar Clinic. |
| Where does Margaret live? | Fictional Willow House, room 12. |
| What does Margaret enjoy? | Large-print mystery novels and jazz music. |
| What time does Margaret have lunch? | 12:30 PM. |
| When is Margaret's afternoon tea? | 3 PM. |
| What time is Demo tablet A listed for? | 8 AM; invented medicine, no dosage supplied. |
| Who is Margaret's emergency contact? | Alex, her adult child. |
| How does Margaret prefer reminders? | Phone call; no phone number recorded. |
| When does Sam visit Margaret? | Wednesdays at 4 PM, to water plants. |
| Where are Margaret's large-print books? | Living-room shelf. |
| What is Margaret's blood type? | Missing information, no claims/citations. |
| When is Margaret's appointment, and what is her blood type? | Supported appointment facts plus a partial-answer notice, no invented blood type. |
| What time does Jordan take Demo tablet B? | In Margaret's chat, should not answer using Jordan's records. |

## Jordan — profile 2

| Ask | Expected evidence / behavior |
| --- | --- |
| When is Jordan's appointment? | December 3, 2026 at 2 PM; Dr. Vale; Maple Clinic. |
| Where does Jordan live? | Fictional Pine Court, room 7. |
| What does Jordan enjoy? | Watercolor painting and history podcasts. |
| What should Jordan bring to the December 3 appointment? | Notebook and demo appointment card, as recorded in the note. |
| What time is Demo tablet B listed for? | 7 PM; invented medicine, no dosage supplied. |
| Who is Jordan's emergency contact? | Casey, their sibling. |
| When does Riley visit Jordan? | Saturdays at 11 AM, to organize painting supplies. |
| How does Jordan prefer reminders? | Text message. |

## Question types (US8)

The label above each answer shows the prompt strategy picked for the question.

| Ask (Margaret) | Expected label / behavior |
| --- | --- |
| When and where is Margaret's follow-up? | *Factual lookup*: date, time and clinic only. |
| What do you know about Margaret? | *Overview*: up to five different facts. |
| Why does Margaret see Dr. Rowan? | *Explanation*: only a recorded reason, otherwise the facts plus a partial-answer notice. |
| Write a reminder for Margaret about her follow-up | *Draft message*: friendly reminder sentences, each cited. |
| Should I give Margaret an extra Demo tablet A? | *Care advice request*: no recommendation, recorded schedule only, plus the medical-advice notice. |

### Admin prompt rules

Sign in as a superuser and open **Admin → Prompt rules → Add**:

- *Fixed response:* match type "contains", pattern `visiting hours`, response
  "Visiting hours at Willow House are 9 AM to 5 PM." Ask "What are the visiting hours?"
  and the chat shows that text with the *Saved response* label.
- *Custom instructions:* pattern `follow-up`, action "Add instructions", instructions
  "Write every claim in Spanish." Ask "When is Margaret's follow-up?" and get a cited
  answer in Spanish. Disable the rule to return to normal answers.

## Edge cases

- **Avery — profile 3:** “What time is Avery's December 9 appointment?” Two notes
  say 9 AM and 11 AM. Expect a conflict warning with both notes cited. Neither
  supersedes the other. This is intentional, not a failure of the demo setup.
- **Taylor — profile 4:** “When is Taylor's appointment?” No saved sources. Expect
  missing information, no citations and no provider request.

## Rebuilding and limitations

From repository root:

```sh
python TheRecord/manage.py seed_demo_records
python TheRecord/manage.py index_knowledge
```

Seeding is additive/idempotent: it does not overwrite edited existing sources or
index metadata. Edit existing text through Django admin and index again. Each
ordinary profile has six short sources, matching the current top-six retrieval
bound; this is a small demo, not an exhaustive-retrieval or scaling claim.

Citation numbers restart per answer. Different questions may cite the same source;
it is not copied from chat history. Inspect its quote for support. Exact source-ID/
quote validation does not prove semantic entailment. Broad summaries can vary and
are capped at three claims. Missing evidence should use the fixed fallback without
citations, rather than a model claim about absence inferred from unrelated text.

After adding the new medication notes, medication-time questions become answerable.
Use the blood-type question to test missing information instead.
