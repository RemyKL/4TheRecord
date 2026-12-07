from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Account, CaregiverAccess
from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.errors import RAGError
from knowledge.rag.indexing import index_source

from .helpers import FakeEmbedder
from .test_uploads import synthetic_pdf


@override_settings(DOCUMENT_INDEXING_MODE="queued")
class AutomaticIndexingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("document-owner")
        self.profile = CareProfile.objects.create(owner=self.user, display_name="My records")
        self.chat = f"/care-profiles/{self.profile.pk}/chat/"
        self.client.force_login(self.user)
        self.embedder = FakeEmbedder()

    def upload(self):
        document = SimpleUploadedFile("appointment.pdf", synthetic_pdf(), content_type="application/pdf")
        response = self.client.post("/upload/", {"care_profile": self.profile.pk, "document": document}, follow=True)
        self.assertContains(response, "Processing")
        return KnowledgeSource.objects.get(care_profile=self.profile, title="appointment")

    def work(self, **options):
        with patch("knowledge.rag.embedding.INDEX_SIGNATURE", self.embedder.signature), patch(
            "knowledge.management.commands.process_document_indexes.get_embedder", return_value=self.embedder
        ):
            call_command("process_document_indexes", once=True, **options)

    def test_new_account_can_cite_uploaded_pdf_after_worker_runs(self):
        ready = KnowledgeSource.objects.create(care_profile=self.profile, title="Previous note", content="A note.")
        index_source(ready.pk, self.embedder)
        source = self.upload()
        with patch("knowledge.rag.retrieval.get_embedder", return_value=self.embedder), patch(
            "knowledge.rag.service.GeminiProvider"
        ) as provider:
            provider.return_value.generate.return_value = {
                "status": "answered",
                "partial": False,
                "claims": [{
                    "text": "November 18 at 10 AM.",
                    "evidence": [{"evidence_id": f"s{source.pk}-p0", "quote": "November 18 at 10 AM"}],
                }],
            }
            pending = self.client.post(self.chat, {"question": "When is my appointment?"})
            self.assertContains(pending, "appointment", status_code=409)
            self.assertContains(pending, "still processing", status_code=409)
            provider.assert_not_called()
            self.work()
            with patch("knowledge.rag.embedding.INDEX_SIGNATURE", self.embedder.signature):
                self.assertContains(self.client.get("/documents/"), "Ready to search")
            response = self.client.post(self.chat, {"question": "When is my appointment?"})
            self.assertContains(response, "November 18 at 10 AM.")
            self.assertEqual(response.context["result"].citations[0].source_id, source.pk)

    def test_worker_resumes_an_expired_claim(self):
        source = self.upload()
        KnowledgeSource.objects.filter(pk=source.pk).update(
            index_attempts=1, index_due_at=timezone.now() - timedelta(minutes=1),
        )
        self.work()
        source.refresh_from_db()
        self.assertTrue(source.chunks.exists())
        self.assertIsNone(source.index_due_at)

    def test_failed_job_can_be_retried_by_owner_only(self):
        source = self.upload()
        with self.assertLogs("knowledge.document_indexing", level="WARNING"), patch.object(
            self.embedder, "encode_documents", side_effect=RAGError("unavailable", "embedding_failed"),
        ):
            for _ in range(3):
                KnowledgeSource.objects.filter(pk=source.pk).update(index_due_at=timezone.now())
                self.work()
        self.assertContains(self.client.get("/documents/"), "Indexing failed")
        path = f"/documents/{source.pk}/retry-index/"
        outsider = get_user_model().objects.create_user("outsider")
        Account.objects.create(user=outsider, account_type=Account.CAREGIVER)
        self.client.force_login(outsider)
        self.assertEqual(self.client.post(path).status_code, 404)
        CaregiverAccess.objects.create(care_profile=self.profile, caregiver=outsider)
        self.assertContains(self.client.get("/documents/"), "Indexing failed")
        self.assertEqual(self.client.post(path).status_code, 404)
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(path), "/documents/")
        self.work()
        self.assertTrue(source.chunks.exists())

    def test_backfill_indexes_existing_uploads_and_is_rerunnable(self):
        source = KnowledgeSource.objects.create(care_profile=self.profile, title="Old PDF", content="Appointment at noon")
        self.work()
        self.assertFalse(source.chunks.exists())
        self.work(backfill=True)
        self.assertTrue(source.chunks.exists())
        with patch.object(self.embedder, "encode_documents", side_effect=AssertionError("already indexed")):
            self.work(backfill=True)

    def test_superseded_worker_cannot_publish_chunks(self):
        source = self.upload()
        stale_lease = source.index_due_at
        KnowledgeSource.objects.filter(pk=source.pk).update(index_due_at=stale_lease + timedelta(minutes=1))
        with self.assertRaises(RAGError) as error:
            index_source(source.pk, self.embedder, lease_deadline=stale_lease)
        self.assertEqual(error.exception.reason, "source_changed")
        self.assertFalse(source.chunks.exists())

    def test_expired_final_attempt_is_shown_as_failed(self):
        source = self.upload()
        KnowledgeSource.objects.filter(pk=source.pk).update(
            index_due_at=timezone.now() - timedelta(minutes=1), index_attempts=3,
        )
        self.work()
        self.assertContains(self.client.get("/documents/"), "Indexing failed")
        self.assertFalse(source.chunks.exists())
