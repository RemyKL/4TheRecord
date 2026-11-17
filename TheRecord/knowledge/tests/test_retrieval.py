from django.test import TestCase

from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.errors import RAGError
from knowledge.rag.indexing import index_source
from knowledge.tests.helpers import FakeEmbedder


class RetrievalTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name="Synthetic A")
        self.other = CareProfile.objects.create(display_name="Synthetic B")
        self.embedder = FakeEmbedder()

    def source(self, text, profile=None, title="Summary"):
        source = KnowledgeSource.objects.create(care_profile=profile or self.profile, title=title, content=text)
        index_source(source.pk, self.embedder)
        return source

    def retrieve(self, question="appointment"):
        from knowledge.rag.retrieval import retrieve
        return retrieve(self.profile.pk, question, self.embedder)

    def test_search_never_returns_other_profiles_passages(self):
        allowed = self.source("Appointment November 18")
        self.source("Appointment secret 12345", self.other)
        result = self.retrieve()
        self.assertEqual([p.source_id for p in result.passages], [allowed.pk])
        self.assertNotIn("secret", repr(result))

    def test_ranks_by_similarity_and_breaks_ties_by_source(self):
        first = self.source("Appointment November 18")
        second = self.source("Appointment December 3")
        transport = self.source("Transport arranged with Alice")
        self.assertEqual([p.source_id for p in self.retrieve().passages], [first.pk, second.pk, transport.pk])
        self.assertEqual(self.retrieve("transport").passages[0].source_id, transport.pk)

    def test_new_unindexed_document_blocks_partial_profile_answers(self):
        self.source("Appointment November 18")
        KnowledgeSource.objects.create(care_profile=self.profile, title="New", content="Appointment changed")
        with self.assertRaises(RAGError) as error:
            self.retrieve()
        self.assertEqual(error.exception.status, "knowledge_not_ready")

    def test_changed_content_or_signature_or_corrupt_vector_is_ineligible(self):
        source = self.source("Appointment November 18")
        for updates in ({"content": "New"}, {"index_signature": "different-model"}, {"indexed_chunk_count": 2}):
            with self.subTest(updates=updates):
                original = {key: getattr(source, key) for key in updates}
                KnowledgeSource.objects.filter(pk=source.pk).update(**updates)
                with self.assertRaises(RAGError):
                    self.retrieve()
                KnowledgeSource.objects.filter(pk=source.pk).update(**original)
        source.chunks.update(embedding=[0.0] * self.embedder.dimension)
        with self.assertRaises(RAGError):
            self.retrieve()

    def test_empty_profile_returns_no_evidence_without_embedding(self):
        self.embedder.encode_query = lambda text: self.fail("Unnecessary query embedding")
        self.assertEqual(self.retrieve().passages, ())

    def test_same_title_and_same_text_from_different_sources_keep_provenance(self):
        a = self.source("Appointment November 18")
        b = self.source("Appointment November 18")
        self.assertEqual({p.source_id for p in self.retrieve().passages}, {a.pk, b.pk})

    def test_snapshot_is_stable_after_reindex_but_profile_revision_changes_on_edits(self):
        from knowledge.rag.retrieval import capture_revision
        source = self.source("Appointment November 18")
        result = self.retrieve()
        source.chunks.all().delete()
        index_source(source.pk, self.embedder)
        self.assertEqual(capture_revision(self.profile.pk), result.revision)
        source.title = "Edited title"
        source.save()
        self.assertNotEqual(capture_revision(self.profile.pk), result.revision)
        self.assertEqual(result.passages[0].title, "Summary")
        self.assertEqual(result.passages[0].text, "Appointment November 18")

    def test_limits_results_to_six_and_rejects_invalid_questions(self):
        for n in range(8):
            self.source(f"Appointment note {n}")
        self.assertEqual(len(self.retrieve().passages), 6)
        for question in ("", " \n", None, "a" * 2001):
            with self.subTest(question=str(question)[:20]), self.assertRaises(RAGError) as error:
                self.retrieve(question)
            self.assertEqual(error.exception.status, "invalid_input")
