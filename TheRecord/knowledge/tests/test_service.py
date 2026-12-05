from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase

from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.errors import RAGError
from knowledge.rag.indexing import index_source
from knowledge.tests.helpers import FakeEmbedder


class Provider:
    def __init__(self, callback):
        self.callback = callback

    def generate(self, prompt):
        return self.callback(prompt)


class ServiceTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name="Synthetic A")
        self.source = KnowledgeSource.objects.create(
            care_profile=self.profile, title="Visit", content="Follow-up: November 18 at 10 AM.",
            source_reference="visit.pdf",
        )
        self.embedder = FakeEmbedder()
        index_source(self.source.pk, self.embedder)
        self.valid = {"status": "answered", "partial": False, "claims": [
            {"text": "Your saved follow-up is November 18 at 10 AM.", "evidence": [
                {"evidence_id": f"s{self.source.pk}-p0", "quote": "November 18 at 10 AM"}
            ]}
        ]}

    def answer(self, output=None, callback=None, question="When is my follow-up?"):
        from knowledge.rag.service import answer_question
        return answer_question(self.profile.pk, question, embedder=self.embedder,
                               provider=Provider(callback or (lambda prompt: output or self.valid)))

    def test_returns_claims_with_server_owned_citation_snapshots(self):
        result = self.answer()
        self.assertEqual(result.status, "answered")
        self.assertEqual(result.claims[0].citation_numbers, (1,))
        self.assertEqual(result.citations[0].source_id, self.source.pk)
        self.assertEqual(result.citations[0].title, "Visit")
        self.assertEqual(result.citations[0].excerpts[0].quote, "November 18 at 10 AM")
        self.source.content = "Changed later"
        self.source.save()
        self.assertEqual(result.citations[0].excerpts[0].passage, "Follow-up: November 18 at 10 AM.")

    def test_invalid_references_quotes_fields_and_statuses_reject_whole_answer(self):
        invalid = []
        for key, value in (("evidence_id", "other-profile-source"), ("quote", "December 3"), ("quote", "  ")):
            output = deepcopy(self.valid)
            output["claims"][0]["evidence"][0][key] = value
            invalid.append(output)
        for extra in ({"url": "https://invented.example"}, {"status": "invented"}, {"partial": "false"}, {"claims": []}):
            invalid.append({**deepcopy(self.valid), **extra})
        invalid.append({**deepcopy(self.valid), "claims": self.valid["claims"] * 4})
        output = deepcopy(self.valid)
        output["claims"][0]["text"] = "x" * 241
        invalid.append(output)
        for output in invalid:
            with self.subTest(output=output):
                result = self.answer(output)
                self.assertEqual(result.status, "invalid_response")
                self.assertEqual(result.claims, ())
                self.assertEqual(result.citations, ())

    def test_missing_information_and_partial_answers_have_fixed_wording(self):
        result = self.answer({"status": "insufficient_evidence", "partial": False, "claims": []})
        self.assertEqual(result.citations, ())
        self.assertIn("couldn't find", result.answer)
        result = self.answer({**self.valid, "partial": True})
        self.assertTrue(result.partial)
        self.assertIn("Some parts", result.answer)

    def test_conflict_requires_evidence_on_both_claims(self):
        output = {**deepcopy(self.valid), "status": "conflicting_evidence"}
        self.assertEqual(self.answer(output).status, "invalid_response")
        other = KnowledgeSource.objects.create(care_profile=self.profile, title="Update", content="Follow-up: December 3.")
        index_source(other.pk, self.embedder)
        output["claims"].append({"text": "The other saved note says December 3.", "evidence": [
            {"evidence_id": f"s{other.pk}-p0", "quote": "December 3"}
        ]})
        result = self.answer(output)
        self.assertEqual(result.status, "conflicting_evidence")
        self.assertEqual(len(result.citations), 2)

    def test_same_source_claims_share_citation_and_turn_ids_are_unique(self):
        output = deepcopy(self.valid)
        output["claims"].append({"text": "The time is 10 AM.", "evidence": [
            {"evidence_id": f"s{self.source.pk}-p0", "quote": "10 AM"}
        ]})
        result = self.answer(output)
        self.assertEqual(len(result.citations), 1)
        self.assertEqual(len(result.citations[0].excerpts), 2)
        self.assertNotEqual(result.turn_id, self.answer(output).turn_id)

    def test_invalid_question_and_stale_index_do_not_call_provider(self):
        def forbidden(prompt):
            self.fail("Provider must not run")
        self.assertEqual(self.answer(callback=forbidden, question="").status, "invalid_input")
        self.source.content = "Updated"
        self.source.save()
        self.assertEqual(self.answer(callback=forbidden).status, "knowledge_not_ready")

    def test_empty_profile_does_not_load_model_or_provider(self):
        from knowledge.rag.service import answer_question
        self.source.delete()
        with patch("knowledge.rag.retrieval.get_embedder", side_effect=AssertionError("model loaded")):
            self.assertEqual(answer_question(self.profile.pk, "When?").reason_code, "empty_profile")

    def test_added_or_renamed_source_during_generation_discards_answer(self):
        actions = [
            lambda: KnowledgeSource.objects.create(care_profile=self.profile, title="New", content="New note"),
            lambda: KnowledgeSource.objects.filter(pk=self.source.pk).update(title="Renamed"),
        ]
        for action in actions:
            def callback(prompt):
                action()
                return self.valid
            self.assertEqual(self.answer(callback=callback).status, "knowledge_not_ready")
            # Remove added unindexed sources before checking the next race.
            KnowledgeSource.objects.exclude(pk=self.source.pk).delete()

    def test_moving_source_during_generation_discards_answer(self):
        other = CareProfile.objects.create(display_name="Synthetic other")
        def moved(prompt):
            KnowledgeSource.objects.filter(pk=self.source.pk).update(care_profile=other)
            return self.valid
        self.assertEqual(self.answer(callback=moved).status, "knowledge_not_ready")

    def test_deleting_source_during_generation_discards_answer(self):
        def deleted(prompt):
            KnowledgeSource.objects.filter(pk=self.source.pk).delete()
            return self.valid
        self.assertEqual(self.answer(callback=deleted).status, "knowledge_not_ready")

    def test_change_during_query_embedding_is_caught_before_generation(self):
        def query(text):
            KnowledgeSource.objects.filter(pk=self.source.pk).update(source_reference="renamed.pdf")
            return FakeEmbedder().encode_query(text)
        self.embedder.encode_query = query
        self.assertEqual(self.answer(callback=lambda prompt: self.fail("stale evidence sent")).status, "knowledge_not_ready")

    def test_provider_failure_is_not_missing_evidence(self):
        def callback(prompt):
            raise RAGError("unavailable", "provider_timeout")
        result = self.answer(callback=callback)
        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason_code, "provider_timeout")
        self.assertNotIn("couldn't find", result.answer)

    def test_question_intent_selects_prompt_schema_and_result_metadata(self):
        sent = []

        def provider(prompt):
            sent.append(prompt)
            return {**self.valid, "claims": self.valid["claims"] * 4}

        summary = self.answer(callback=provider, question="Summarize my follow-up records")
        self.assertEqual(sent[0].intent, "summary")
        self.assertIn("INTENT: overview", sent[0].system)
        # Four claims fit the overview schema but not the factual one.
        self.assertEqual((summary.status, summary.intent, len(summary.claims)), ("answered", "summary", 4))
        factual = self.answer(callback=provider)
        self.assertEqual(sent[1].intent, "factual")
        self.assertEqual((factual.status, factual.reason_code), ("invalid_response", "invalid_answer_schema"))
        self.assertEqual(factual.intent, "factual")

    def test_advice_requests_carry_the_application_notice(self):
        result = self.answer(question="Should I stop the medication before my follow-up?")
        self.assertEqual(result.intent, "care_advice")
        self.assertIn("cannot give medical advice", result.notice)
        self.assertTrue(result.answer.endswith(result.notice))
        insufficient = self.answer({"status": "insufficient_evidence", "partial": False, "claims": []},
                                   question="Is it safe to skip my follow-up?")
        self.assertIn("cannot give medical advice", insufficient.answer)
        self.assertEqual(self.answer().notice, "")

    def test_context_overflow_never_calls_provider(self):
        from knowledge.rag.prompts import build_prompt
        from knowledge.rag.contracts import EvidencePassage
        passage = EvidencePassage("p0", 1, 0, "x" * 16001, "Title", "x.pdf", "digest", 1.0)
        with self.assertRaises(RAGError) as error:
            build_prompt("When?", (passage,))
        self.assertEqual(error.exception.status, "context_limit_exceeded")
