from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from knowledge.document_indexing import PROCESSING, index_status, process_next_index
from knowledge.models import CareProfile, KnowledgeChunk, KnowledgeSource
from knowledge.rag.indexing import index_source

from .helpers import FakeEmbedder


class KnowledgeBaseAdminTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.staff = users.create_user("knowledge-admin", is_staff=True)
        self.member = users.create_user("knowledge-member")
        self.profile = CareProfile.objects.create(display_name="[DEMO] Admin test")
        self.url = reverse("knowledge_base_reset")
        self.embedder = FakeEmbedder()

    def create_indexed_source(self):
        source = KnowledgeSource.objects.create(
            care_profile=self.profile, title="Test document", content="Appointment is at noon.",
        )
        index_source(source.pk, self.embedder)
        return source

    def test_staff_can_open_admin_controls_but_other_users_cannot(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action": "clear", "confirmation": "DELETE"}).status_code, 403)
        self.assertFalse(KnowledgeSource.objects.exists())

        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        self.assertContains(response, "Rebuild all search indexes")
        self.assertContains(response, "Delete all documents")
        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, "icons.svg?v=2#brain")

    def test_rebuild_reindexes_sources_and_keeps_documents(self):
        source = self.create_indexed_source()
        self.client.force_login(self.staff)

        with patch("knowledge.knowledge_base_admin.embedding.get_embedder", return_value=self.embedder), patch.object(
            self.embedder, "encode_documents", wraps=self.embedder.encode_documents,
        ) as encode_documents:
            response = self.client.post(self.url, {"action": "rebuild"}, follow=True)

        self.assertContains(response, "Rebuilt search indexes for 1 saved documents.")
        encode_documents.assert_called_once()
        source.refresh_from_db()
        self.assertEqual(source.content, "Appointment is at noon.")
        self.assertTrue(source.chunks.exists())

    def test_queued_rebuild_keeps_current_index_until_worker_rebuilds_it(self):
        source = self.create_indexed_source()
        KnowledgeSource.objects.filter(pk=source.pk).update(index_attempts=2)
        self.client.force_login(self.staff)

        with override_settings(DOCUMENT_INDEXING_MODE="queued"):
            response = self.client.post(self.url, {"action": "rebuild"}, follow=True)
            source.refresh_from_db()
            self.assertContains(response, "Queued a search-index rebuild for 1 saved documents.")
            self.assertTrue(source.chunks.exists())
            self.assertEqual(source.index_attempts, 0)
            self.assertIsNotNone(source.index_due_at)
            self.assertEqual(index_status(source), PROCESSING)

            with patch.object(
                self.embedder, "encode_documents", wraps=self.embedder.encode_documents,
            ) as encode_documents:
                self.assertTrue(process_next_index(self.embedder))

        encode_documents.assert_called_once()
        source.refresh_from_db()
        self.assertIsNone(source.index_due_at)
        self.assertTrue(source.chunks.exists())

    def test_clear_requires_typed_confirmation_and_deletes_sources_and_chunks(self):
        source = self.create_indexed_source()
        self.client.force_login(self.staff)

        response = self.client.post(self.url, {"action": "clear", "confirmation": "delete"}, follow=True)
        self.assertContains(response, "Type DELETE exactly to confirm")
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())
        self.assertTrue(KnowledgeChunk.objects.filter(source=source).exists())

        response = self.client.post(self.url, {"action": "clear", "confirmation": "DELETE"}, follow=True)
        self.assertContains(response, "Deleted 1 saved documents and their search indexes.")
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertFalse(KnowledgeChunk.objects.exists())

    def test_clear_requires_csrf_protection(self):
        source = self.create_indexed_source()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)

        response = client.post(self.url, {"action": "clear", "confirmation": "DELETE"})

        self.assertEqual(response.status_code, 403)
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())

    def test_staff_can_delete_one_document_without_affecting_others(self):
        source_to_delete = self.create_indexed_source()
        source_to_keep = KnowledgeSource.objects.create(
            care_profile=self.profile, title="Keep this document", content="A different note.",
        )
        index_source(source_to_keep.pk, self.embedder)
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("knowledge_base_delete_document", args=[source_to_delete.pk]), follow=True,
        )

        self.assertContains(response, "and its search index.")
        self.assertFalse(KnowledgeSource.objects.filter(pk=source_to_delete.pk).exists())
        self.assertFalse(KnowledgeChunk.objects.filter(source_id=source_to_delete.pk).exists())
        self.assertTrue(KnowledgeSource.objects.filter(pk=source_to_keep.pk).exists())
        self.assertTrue(KnowledgeChunk.objects.filter(source_id=source_to_keep.pk).exists())

    def test_non_staff_cannot_delete_a_document(self):
        source = self.create_indexed_source()
        self.client.force_login(self.member)

        response = self.client.post(reverse("knowledge_base_delete_document", args=[source.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())
