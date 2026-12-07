from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone

from knowledge.models import CareProfile, KnowledgeChunk, KnowledgeSource
from knowledge.rag.errors import RAGError
from knowledge.rag.indexing import index_source

from .helpers import FakeEmbedder
from .test_uploads import synthetic_pdf


class InlineIndexingTests(TestCase):
    def setUp(self):
        credentials = {
            "username": "grader",
            "display_name": "Test grader",
            "password1": "Synthetic!Grading-4762",
            "password2": "Synthetic!Grading-4762",
        }
        self.assertEqual(self.client.post("/accounts/register/patient/", credentials).status_code, 302)
        self.profile = CareProfile.objects.get(owner__username="grader")
        self.embedder = FakeEmbedder()
        self.embedder.signature = "test-inline-format"

    def upload(self):
        document = SimpleUploadedFile("appointment.pdf", synthetic_pdf(), content_type="application/pdf")
        return self.client.post("/upload/", {"care_profile": self.profile.pk, "document": document}, follow=True)

    def test_default_upload_is_immediately_ready_and_cited(self):
        with patch("knowledge.rag.embedding.INDEX_SIGNATURE", self.embedder.signature), patch(
            "knowledge.rag.embedding.get_embedder", return_value=self.embedder
        ):
            self.assertContains(self.upload(), "Ready to search")
        source = KnowledgeSource.objects.get()
        self.assertIsNone(source.index_due_at)
        self.assertTrue(source.chunks.exists())
        with patch("knowledge.rag.retrieval.get_embedder", return_value=self.embedder), patch(
            "knowledge.rag.service.GeminiProvider"
        ) as provider:
            provider.return_value.generate.return_value = {
                "status": "answered", "partial": False,
                "claims": [{
                    "text": "November 18 at 10 AM.",
                    "evidence": [{"evidence_id": f"s{source.pk}-p0", "quote": "November 18 at 10 AM"}],
                }],
            }
            response = self.client.post(f"/care-profiles/{self.profile.pk}/chat/", {"question": "When is my appointment?"})
        self.assertContains(response, "November 18 at 10 AM.")
        self.assertEqual(response.context["result"].citations[0].source_id, source.pk)

    def test_unavailable_model_does_not_leave_an_unindexed_upload(self):
        with patch(
            "knowledge.rag.embedding.get_embedder",
            side_effect=RAGError("unavailable", "embedding_http_429"),
        ), self.assertLogs("knowledge.views", level="WARNING"):
            self.assertContains(self.upload(), "Search is temporarily unavailable", status_code=503)
        self.assertFalse(KnowledgeSource.objects.exists())

    def test_failed_chunk_insert_rolls_back_upload(self):
        with patch("knowledge.rag.embedding.get_embedder", return_value=self.embedder), patch(
            "knowledge.rag.indexing.KnowledgeChunk.objects.bulk_create", side_effect=DatabaseError
        ), self.assertLogs("knowledge.views", level="ERROR"):
            self.assertContains(self.upload(), "The document could not be saved", status_code=503)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertFalse(KnowledgeChunk.objects.exists())

    def test_owner_can_replace_a_minilm_index_without_uploading_again(self):
        source = KnowledgeSource.objects.create(
            care_profile=self.profile, title="Pending PDF", content="Appointment at noon", index_due_at=timezone.now(),
        )
        old_chunk = KnowledgeChunk.objects.create(
            source=source, ordinal=0, text=source.content, embedding=[1.0] + [0.0] * 383,
        )
        source.index_signature = "sentence-transformers/multi-qa-MiniLM-L6-cos-v1:legacy"
        source.indexed_chunk_count = 1
        source.save()
        self.assertContains(self.client.get("/documents/"), "Index now")
        with patch("knowledge.rag.embedding.INDEX_SIGNATURE", self.embedder.signature), patch(
            "knowledge.rag.embedding.get_embedder", return_value=self.embedder
        ):
            response = self.client.post(f"/documents/{source.pk}/retry-index/", follow=True)
            self.assertContains(response, "Ready to search")
        source.refresh_from_db()
        self.assertIsNone(source.index_due_at)
        self.assertEqual(source.content, "Appointment at noon")
        self.assertEqual(len(source.chunks.get().embedding), self.embedder.dimension)
        self.assertFalse(KnowledgeChunk.objects.filter(pk=old_chunk.pk).exists())

    def test_failed_retry_preserves_previous_index(self):
        source = KnowledgeSource.objects.create(
            care_profile=self.profile, title="Older PDF", content="Appointment at noon",
            index_due_at=timezone.now(),
        )
        index_source(source.pk, self.embedder)
        old_chunks = list(source.chunks.values())
        self.embedder.signature = "test-inline-format-v2"
        with patch("knowledge.rag.embedding.get_embedder", return_value=self.embedder), patch(
            "knowledge.rag.indexing.KnowledgeChunk.objects.bulk_create", side_effect=DatabaseError
        ), self.assertLogs("knowledge.views", level="ERROR"):
            response = self.client.post(f"/documents/{source.pk}/retry-index/", follow=True)
        self.assertContains(response, "The document index could not be saved.")
        self.assertEqual(list(source.chunks.values()), old_chunks)
        source.refresh_from_db()
        self.assertIsNotNone(source.index_due_at)

    def test_inline_retry_hides_documents_from_other_accounts(self):
        source = KnowledgeSource.objects.create(
            care_profile=self.profile, title="Pending PDF", content="Appointment at noon",
        )
        self.client.force_login(get_user_model().objects.create_user("other-grader"))
        response = self.client.post(f"/documents/{source.pk}/retry-index/")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(source.chunks.exists())
