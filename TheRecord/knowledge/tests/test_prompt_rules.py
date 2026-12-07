from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from knowledge.models import CareProfile, KnowledgeSource, PromptRule
from knowledge.rag.indexing import index_source
from knowledge.rag.prompts import GROUNDING_POLICY
from knowledge.rag.rules import find_rule
from knowledge.tests.helpers import FakeEmbedder


def rule(**fields):
    defaults = {"name": "Hours", "pattern": "visiting hours", "response_text": "Visiting hours are 9 to 5."}
    return PromptRule.objects.create(**{**defaults, **fields})


class Provider:
    def __init__(self, output=None):
        self.prompts, self.output = [], output

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.output


class PromptRuleModelTests(TestCase):
    def test_validation(self):
        cases = (
            ({"pattern": "  "}, "pattern"),
            ({"match_type": "regex", "pattern": "visit(ing"}, "pattern"),
            ({"response_text": " "}, "response_text"),
            ({"action": "custom_instructions", "instructions": ""}, "instructions"),
            ({"base_intent": "made_up"}, "base_intent"),
        )
        for fields, field in cases:
            with self.subTest(fields=fields), self.assertRaises(ValidationError) as error:
                PromptRule(**{"name": "x", "pattern": "p", "response_text": "r", **fields}).full_clean()
            self.assertIn(field, error.exception.message_dict)
        PromptRule(name="ok", pattern="p", response_text="r").full_clean()

    def test_match_types_ignore_case_spacing_and_end_punctuation(self):
        contains = PromptRule(pattern="Visiting  Hours")
        self.assertTrue(contains.matches("What are the visiting hours today?"))
        self.assertFalse(contains.matches("When is the visit?"))
        exact = PromptRule(match_type="exact", pattern="who made this app?")
        self.assertTrue(exact.matches("  Who made this APP "))
        self.assertFalse(exact.matches("Who made this app and why?"))
        regex = PromptRule(match_type="regex", pattern=r"\b(wifi|wi-fi)\b")
        self.assertTrue(regex.matches("What is the WiFi password?"))
        self.assertFalse(PromptRule(match_type="regex", pattern="(").matches("anything"))


class FindRuleTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name="A")
        self.other = CareProfile.objects.create(display_name="B")

    def test_priority_scope_and_enabled(self):
        rule(name="Disabled", priority=1, enabled=False)
        rule(name="Other profile", priority=2, care_profile=self.other)
        rule(name="Later", priority=50)
        first = rule(name="First", priority=10)
        self.assertEqual(find_rule(self.profile.pk, "Visiting hours?"), first)
        self.assertEqual(find_rule(self.other.pk, "Visiting hours?").name, "Other profile")
        self.assertIsNone(find_rule(self.profile.pk, "When is lunch?"))

    def test_records_usage(self):
        hours = rule()
        find_rule(self.profile.pk, "visiting hours")
        find_rule(self.profile.pk, "visiting hours")
        hours.refresh_from_db()
        self.assertEqual(hours.match_count, 2)
        self.assertIsNotNone(hours.last_matched_at)


class ServiceRuleTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name="A")
        source = KnowledgeSource.objects.create(care_profile=self.profile, title="Visit",
                                                content="Follow-up: November 18 at 10 AM.")
        self.embedder = FakeEmbedder()
        index_source(source.pk, self.embedder)
        self.valid = {"status": "answered", "partial": False, "claims": [{
            "text": "The follow-up is November 18 at 10 AM.",
            "evidence": [{"evidence_id": f"s{source.pk}-p0", "quote": "November 18 at 10 AM"}],
        }]}

    def ask(self, question, provider):
        from knowledge.rag.service import answer_question
        return answer_question(self.profile.pk, question, embedder=self.embedder, provider=provider)

    def test_fixed_response_skips_retrieval_and_provider(self):
        rule(response_text="  Visiting hours are 9 to 5.\n")
        provider = Provider()
        with patch("knowledge.rag.service.retrieve", side_effect=AssertionError("retrieval ran")):
            result = self.ask("What are visiting hours?", provider)
        self.assertEqual(provider.prompts, [])
        self.assertEqual((result.status, result.intent, result.rule), ("answered", "custom_response", "Hours"))
        self.assertEqual(result.answer, "Visiting hours are 9 to 5.")
        self.assertEqual(result.claims, ())

    def test_custom_instructions_extend_the_prompt_but_keep_grounding(self):
        rule(name="Formal", pattern="follow-up", action="custom_instructions",
             response_text="", instructions="Use the person's full name and a formal tone.")
        provider = Provider(self.valid)
        result = self.ask("When is the follow-up?", provider)
        prompt = provider.prompts[0]
        self.assertIn("Use the person's full name and a formal tone.", prompt.system)
        self.assertIn(GROUNDING_POLICY, prompt.system)
        self.assertLess(prompt.system.index("formal tone"), prompt.system.index("EVERY claim must have"))
        self.assertEqual((result.status, result.intent, result.rule), ("answered", "factual", "Formal"))
        self.assertEqual(result.citations[0].title, "Visit")

    def test_base_intent_overrides_detection_and_invalid_answers_still_fail(self):
        rule(name="As overview", pattern="follow-up", action="custom_instructions",
             response_text="", instructions="Be brief.", base_intent="summary")
        provider = Provider({**self.valid, "claims": self.valid["claims"] * 6})
        result = self.ask("When is the follow-up?", provider)
        self.assertEqual(provider.prompts[0].intent, "summary")
        self.assertEqual((result.status, result.rule), ("invalid_response", "As overview"))

    def test_no_rule_keeps_built_in_behavior(self):
        result = self.ask("When is the follow-up?", Provider(self.valid))
        self.assertEqual((result.intent, result.rule), ("factual", ""))


class RuleChatAndAdminTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name="A")
        self.admin = get_user_model().objects.create_superuser("admin", password="pw-for-tests")
        self.client.force_login(self.admin)

    def test_chat_shows_fixed_response_escaped(self):
        rule(response_text="Hours: 9–5 <b>daily</b>")
        response = self.client.post(f"/care-profiles/{self.profile.pk}/chat/",
                                    {"question": "Visiting hours?"}, headers={"X-Record-Fragment": "turn"})
        self.assertContains(response, "Saved response")
        self.assertContains(response, "Hours: 9–5 &lt;b&gt;daily&lt;/b&gt;")
        self.assertContains(response, 'data-intent="custom_response"')

    def test_admin_can_create_list_and_test_rules(self):
        response = self.client.post("/admin/knowledge/promptrule/add/", {
            "name": "Hours", "enabled": "on", "priority": "5", "match_type": "contains",
            "pattern": "visiting hours", "action": "fixed_response",
            "response_text": "Visiting hours are 9 to 5.", "instructions": "", "base_intent": "",
        })
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and
                         response.context["adminform"].form.errors)
        self.assertEqual(PromptRule.objects.get().priority, 5)
        page = self.client.get("/admin/knowledge/promptrule/", {"test_question": "Visiting hours?"})
        self.assertContains(page, "matches “Hours”")
        page = self.client.get("/admin/knowledge/promptrule/", {"test_question": "When is lunch?"})
        self.assertContains(page, "No enabled rule matches")
        self.assertContains(self.client.get(f"/admin/knowledge/promptrule/{PromptRule.objects.get().pk}/change/"), "Detect automatically")

    def test_admin_rejects_invalid_regex(self):
        response = self.client.post("/admin/knowledge/promptrule/add/", {
            "name": "Bad", "priority": "5", "match_type": "regex", "pattern": "(",
            "action": "fixed_response", "response_text": "x", "instructions": "", "base_intent": "",
        })
        self.assertContains(response, "Invalid regular expression")
        self.assertFalse(PromptRule.objects.exists())

    def test_non_staff_cannot_manage_rules(self):
        user = get_user_model().objects.create_user("caregiver", password="pw-for-tests")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/admin/knowledge/promptrule/").status_code, 302)
