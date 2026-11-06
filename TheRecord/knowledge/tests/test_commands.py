import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase

from knowledge.models import CareProfile, KnowledgeSource
from knowledge.tests.helpers import FakeEmbedder


class CommandTests(TestCase):
    def run_command(self, command, *args, **kwargs):
        output = StringIO()
        call_command(command, *args, stdout=output, **kwargs)
        return output.getvalue()

    def test_demo_seed_is_idempotent_and_does_not_change_existing_records(self):
        profile = CareProfile.objects.create(display_name="Existing profile")
        source = KnowledgeSource.objects.create(care_profile=profile, title="Keep", content="Unchanged")
        self.run_command("seed_demo_records")
        count = KnowledgeSource.objects.count()
        self.run_command("seed_demo_records")
        self.assertEqual(KnowledgeSource.objects.count(), count)
        source.refresh_from_db()
        self.assertEqual(source.content, "Unchanged")
        self.assertGreater(count, 1)

    def test_index_command_indexes_only_requested_source(self):
        profile = CareProfile.objects.create(display_name="Synthetic")
        one = KnowledgeSource.objects.create(care_profile=profile, title="One", content="Note one")
        two = KnowledgeSource.objects.create(care_profile=profile, title="Two", content="Note two")
        with patch("knowledge.management.commands.index_knowledge.get_embedder", return_value=FakeEmbedder()):
            self.run_command("index_knowledge", source_id=one.pk)
        self.assertTrue(one.chunks.exists())
        self.assertFalse(two.chunks.exists())

    def test_ask_empty_profile_returns_json_without_loading_models(self):
        profile = CareProfile.objects.create(display_name="Synthetic empty")
        result = json.loads(self.run_command("ask_knowledge", profile_id=profile.pk, question="When?"))
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["citations"], [])

    def test_ask_invalid_profile_exits_with_controlled_error(self):
        with self.assertRaises(CommandError):
            self.run_command("ask_knowledge", profile_id=9999, question="When?")

    def test_admin_does_not_allow_editing_index_ownership_metadata(self):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from knowledge.admin import KnowledgeSourceAdmin
        admin = KnowledgeSourceAdmin(KnowledgeSource, AdminSite())
        form = admin.get_form(RequestFactory().get("/"))
        self.assertIn("content", form.base_fields)
        for name in ("indexed_digest", "index_signature", "indexed_chunk_count"):
            self.assertNotIn(name, form.base_fields)
