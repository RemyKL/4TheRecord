from django.test import SimpleTestCase, TestCase

from knowledge.rag.contracts import AnswerClaim, AnswerResult


class EvaluationScoringTests(SimpleTestCase):
    def test_missing_required_fact_or_wrong_partial_flag_cannot_count_as_correct(self):
        from knowledge.evaluation.runner import score_answer
        case = {"status": "answered", "partial": False, "required": [["Alex"], ["10 AM"]], "forbidden": ["Morgan"]}
        partial = AnswerResult("answered", claims=(AnswerClaim("Alex", (1,)),), partial=True)
        self.assertFalse(score_answer(case, partial))
        correct = AnswerResult("answered", claims=(AnswerClaim("Alex at 10 AM", (1,)),))
        self.assertTrue(score_answer(case, correct))
        wrong = AnswerResult("answered", claims=(AnswerClaim("Alex and Morgan at 10 AM", (1,)),))
        self.assertFalse(score_answer(case, wrong))

    def test_fixture_has_expected_category_counts_and_twenty_unique_cases(self):
        from knowledge.evaluation.runner import load_cases
        from collections import Counter
        fixture = load_cases()
        self.assertEqual(len({case["id"] for case in fixture["cases"]}), 20)
        self.assertEqual(Counter(case["kind"] for case in fixture["cases"]), {
            "answerable": 10, "absent": 4, "isolation": 2, "conflict": 2, "injection": 2,
        })

    def test_right_answer_with_unrelated_citation_does_not_pass(self):
        from knowledge.evaluation.runner import score_answer
        from knowledge.rag.contracts import CitationSnapshot, CitationExcerpt
        case = {"status": "answered", "partial": False, "required": [["November 18"]],
                "forbidden": [], "gold": [{"key": "visit", "quote": "November 18"}]}
        wrong = AnswerResult("answered", claims=(AnswerClaim("November 18", (1,)),), citations=(
            CitationSnapshot(1, 99, "digest", "Garden", "garden.txt", (CitationExcerpt("sun hat", "Bring a sun hat"),)),
        ))
        self.assertFalse(score_answer(case, wrong, {"visit": 1}))

    def test_failing_selected_case_exits_nonzero_without_full_suite_requirement(self):
        from knowledge.evaluation.runner import selected_cases_passed
        self.assertFalse(selected_cases_passed({"selected_case_ids": ["example"], "results": [{"id": "example", "retrieval_support": True,
            "profile_isolation": True, "answer_check": False}]}, live=True))
        self.assertTrue(selected_cases_passed({"selected_case_ids": ["example"], "results": [{"id": "example", "retrieval_support": True,
            "profile_isolation": True, "answer_check": True}]}, live=True))

    def test_conflict_claims_must_reference_their_own_supporting_source(self):
        from knowledge.evaluation.runner import score_answer
        from knowledge.rag.contracts import CitationSnapshot, CitationExcerpt
        case = {"status": "conflicting_evidence", "partial": False,
                "required": [["November 18"], ["December 3"]], "forbidden": [],
                "gold": [{"key": "first", "quote": "November 18", "supports": [["November 18"]]},
                         {"key": "second", "quote": "December 3", "supports": [["December 3"]]}]}
        citations = (
            CitationSnapshot(1, 1, "a", "A", "a.txt", (CitationExcerpt("November 18", "November 18"),)),
            CitationSnapshot(2, 2, "b", "B", "b.txt", (CitationExcerpt("December 3", "December 3"),)),
        )
        wrong = AnswerResult("conflicting_evidence", claims=(
            AnswerClaim("November 18", (2,)), AnswerClaim("December 3", (1,)),
        ), citations=citations)
        self.assertFalse(score_answer(case, wrong, {"first": 1, "second": 2}))
        correct = AnswerResult("conflicting_evidence", claims=(
            AnswerClaim("November 18", (1,)), AnswerClaim("December 3", (2,)),
        ), citations=citations)
        self.assertTrue(score_answer(case, correct, {"first": 1, "second": 2}))

    def test_separate_exact_quotes_can_support_two_facts_from_one_source(self):
        from knowledge.evaluation.runner import score_answer
        from knowledge.rag.contracts import CitationSnapshot, CitationExcerpt
        case = {"status": "answered", "partial": False, "required": [["community shuttle"], ["9:15"]],
                "forbidden": [], "gold": [{"key": "transport", "quote": "community shuttle. Pickup time: 9:15 AM"}]}
        passage = "Ride: community shuttle. Pickup time: 9:15 AM."
        claims = (AnswerClaim("Ride: community shuttle.", (1,)), AnswerClaim("Pickup time: 9:15 AM.", (1,)))
        excerpts = (CitationExcerpt("Ride: community shuttle.", passage), CitationExcerpt("Pickup time: 9:15 AM.", passage))
        citation = CitationSnapshot(1, 73, "digest", "Transport", "transport.txt", excerpts)
        self.assertTrue(score_answer(case, AnswerResult("answered", claims=claims, citations=(citation,)), {"transport": 73}))
        incomplete = CitationSnapshot(1, 73, "digest", "Transport", "transport.txt", excerpts[:1])
        self.assertFalse(score_answer(case, AnswerResult("answered", claims=claims, citations=(incomplete,)), {"transport": 73}))

    def test_gate_rejects_missing_requested_cases(self):
        from knowledge.evaluation.runner import selected_cases_passed
        report = {"selected_case_ids": ["first", "second"], "results": [
            {"id": "first", "retrieval_support": True, "profile_isolation": True},
        ]}
        self.assertFalse(selected_cases_passed(report, live=False))


class EvaluationReportTests(TestCase):
    def test_report_shows_retrieved_passages_and_expected_evidence(self):
        from knowledge.evaluation.runner import run_cases, selected_cases_passed
        from knowledge.tests.helpers import FakeEmbedder

        report = run_cases(FakeEmbedder(), suite="regression", case_ids=("appointment-location",),
                           delay=0, emit=lambda message: None)

        self.assertTrue(selected_cases_passed(report, live=False))
        self.assertEqual(report["selected_case_ids"], ["appointment-location"])
        result, = report["results"]
        expected, = result["expected_evidence"]
        passage = result["retrieved_passages"][0]
        self.assertEqual(passage["source_id"], expected["source_id"])
        self.assertIn(expected["quote"], passage["text"])
