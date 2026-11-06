from unittest.mock import patch

from django.test import TestCase, SimpleTestCase

from knowledge import models
from knowledge.tests.helpers import FakeEmbedder


class ChunkingTests(SimpleTestCase):
    def split(self, text, **kwargs):
        from knowledge.rag.indexing import split_text
        return split_text(text, FakeEmbedder.tokenizer, **kwargs)

    def test_chunking_covers_source_and_respects_token_budget(self):
        text = " ".join(f"word{n}" for n in range(700))
        chunks = self.split(text)
        self.assertGreater(len(chunks), 2)
        for chunk in chunks:
            self.assertIn(chunk, text)
            self.assertLessEqual(len(FakeEmbedder.tokenizer(chunk)["input_ids"]), 240)
        self.assertEqual(set(" ".join(chunks).split()), set(text.split()))

    def test_preserves_unicode_numbers_and_negation(self):
        text = "Zoë’s care note: do NOT take 25 mg.\nNext visit: 18 November."
        self.assertEqual(self.split(text), [text])

    def test_blank_text_has_no_chunks(self):
        self.assertEqual(self.split(" \n\t"), [])

    def test_tokenizer_ignored_combining_marks_are_preserved(self):
        from knowledge.rag.indexing import split_text
        class AccentTokenizer:
            def num_special_tokens_to_add(self, pair=False):
                return 2
            def __call__(self, text, **kwargs):
                return {"input_ids": [1, 2, 3], "offset_mapping": [(0, 4)]}
        self.assertEqual(split_text("Cafe\u0301", AccentTokenizer()), ["Cafe\u0301"])


class IndexingTests(TestCase):
    def setUp(self):
        self.profile = models.CareProfile.objects.create(display_name="Synthetic care")
        self.source = models.KnowledgeSource.objects.create(
            care_profile=self.profile, title="Note", content="Follow-up on November 18."
        )

    def index(self, embedder=None):
        from knowledge.rag.indexing import index_source
        return index_source(self.source.pk, embedder or FakeEmbedder())

    def test_persists_chunks_without_altering_canonical_text(self):
        self.assertEqual(self.index(), 1)
        self.source.refresh_from_db()
        self.assertEqual(self.source.content, "Follow-up on November 18.")
        self.assertEqual(self.source.chunks.get().text, self.source.content)
        self.assertEqual(self.source.chunks.get().embedding[0], 1.0)
        self.assertEqual(self.source.indexed_chunk_count, 1)

    def test_unchanged_source_skips_expensive_embedding(self):
        self.index()
        with patch.object(FakeEmbedder, "encode_documents", side_effect=AssertionError("re-embedded")):
            self.assertEqual(self.index(), 1)

    def test_content_edit_replaces_derived_passages(self):
        self.index()
        self.source.content = "Follow-up moved to December 3."
        self.source.save()
        self.index()
        self.assertEqual(list(self.source.chunks.values_list("text", flat=True)), [self.source.content])

    def test_invalid_vectors_do_not_destroy_previous_index(self):
        from knowledge.rag.errors import RAGError
        self.index()
        original = self.source.chunks.get().pk
        self.source.content = "Changed note"
        self.source.save()
        for invalid in ([1.0], [float("nan")] * 384, [0.0] * 384, [10 ** 400] + [0.0] * 383):
            with self.subTest(vector=invalid[:1]), patch.object(FakeEmbedder, "encode_documents", return_value=[invalid]):
                with self.assertRaises(RAGError):
                    self.index()
                self.assertEqual(self.source.chunks.get().pk, original)

    def test_failed_publication_rolls_back_chunks_and_metadata(self):
        self.index()
        original = self.source.chunks.get().pk
        self.source.content = "Changed text"
        self.source.save()
        with patch.object(models.KnowledgeChunk.objects, "bulk_create", side_effect=RuntimeError("disk")):
            with self.assertRaises(RuntimeError):
                self.index()
        self.assertEqual(self.source.chunks.get().pk, original)

    def test_source_edit_during_embedding_is_not_published(self):
        from knowledge.rag.errors import RAGError
        def changed(texts):
            models.KnowledgeSource.objects.filter(pk=self.source.pk).update(content="New content")
            return FakeEmbedder().encode_documents(texts)
        embedder = FakeEmbedder()
        embedder.encode_documents = changed
        with self.assertRaises(RAGError):
            self.index(embedder)
        self.assertFalse(self.source.chunks.exists())

    def test_deleting_source_removes_chunks(self):
        self.index()
        self.source.delete()
        self.assertEqual(models.KnowledgeChunk.objects.count(), 0)
