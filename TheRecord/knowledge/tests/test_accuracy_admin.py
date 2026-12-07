import sys
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from knowledge.management.commands.evaluate_rag import run_isolated


@override_settings(GEMINI_API_KEY="test-key")
class AccuracyAdminTests(TestCase):
    def setUp(self):
        self.url = reverse("admin_response_accuracy")
        users = get_user_model().objects
        self.member = users.create_user("member")
        self.staff = users.create_user("staff", is_staff=True)
        self.superuser = users.create_superuser("superuser")

    @patch("knowledge.management.commands.evaluate_rag.subprocess.run")
    def test_worker_uses_virtualenv_python_under_uwsgi(self, run):
        with patch.object(sys, "executable", "/usr/local/bin/uwsgi"):
            run_isolated(Path("report.json"), suite="regression", case_ids=(), live=True)

        self.assertEqual(run.call_args.args[0][0], str(Path(sys.prefix) / "bin" / "python"))

    @patch("knowledge.accuracy_admin.run_isolated")
    def test_regular_users_cannot_run_cases(self, run):
        for user in (None, self.member):
            client = Client()
            if user:
                client.force_login(user)
            self.assertEqual(client.get(self.url).status_code, 302)
            self.assertEqual(client.post(self.url, {"case": "regression:appointment-location"}).status_code, 302)
        run.assert_not_called()

    def test_admins_can_open_the_page_from_admin_home(self):
        for user in (self.staff, self.superuser):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse("admin:index")), self.url)
            self.assertContains(self.client.get(self.url), "Run live test")

    @patch("knowledge.accuracy_admin.run_isolated")
    def test_invalid_case_does_not_call_gemini(self, run):
        self.client.force_login(self.staff)
        self.assertContains(self.client.post(self.url, {"case": "regression:unknown"}),
                            "Select a valid choice")
        run.assert_not_called()

    @patch("knowledge.accuracy_admin.run_isolated")
    def test_staff_can_see_failed_checks_and_evidence(self, run):
        import json
        from subprocess import CompletedProcess

        def write_report(path, **options):
            self.assertEqual(options["case_ids"], ("appointment-location",))
            path.write_text(json.dumps({"results": [{
                "retrieval_support": True, "profile_isolation": True, "answer_check": False,
                "answer": {"status": "answered"}, "answer_text": "Cedar Clinic",
                "expected_evidence": [{"quote": "14 Birch Road"}],
                "retrieved_passages": [{"title": "Visit summary", "text": "Cedar Clinic, 14 Birch Road"}],
            }]}))
            return CompletedProcess([], 1)

        run.side_effect = write_report
        self.client.force_login(self.staff)
        response = self.client.post(self.url, {"case": "regression:appointment-location"})
        self.assertContains(response, "Retrieval passed")
        self.assertContains(response, "Answer failed")
        self.assertContains(response, "Cedar Clinic, 14 Birch Road")

    @patch("knowledge.accuracy_admin.run_isolated")
    def test_post_requires_csrf(self, run):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post(self.url, {"case": "regression:appointment-location"}).status_code, 403)
        run.assert_not_called()

    @patch("knowledge.accuracy_admin.run_isolated")
    def test_timeout_is_shown_as_an_execution_error(self, run):
        from subprocess import TimeoutExpired

        run.side_effect = TimeoutExpired("evaluate_rag", 25)
        self.client.force_login(self.superuser)
        response = self.client.post(self.url, {"case": "regression:appointment-location"})
        self.assertContains(response, "The evaluation timed out.")
        self.assertNotContains(response, "Answer failed")

    @patch("knowledge.accuracy_admin.run_isolated")
    def test_missing_report_logs_worker_failure_without_exposing_api_key(self, run):
        from subprocess import CompletedProcess

        run.return_value = CompletedProcess([], 2, stderr=b"worker startup failed: test-key")
        self.client.force_login(self.staff)
        with self.assertLogs("django.4therecord.accuracy", level="WARNING") as logs:
            response = self.client.post(self.url, {"case": "regression:appointment-location"})

        self.assertContains(response, "The evaluation worker exited with code 2 without producing a report.")
        self.assertNotContains(response, "worker startup failed")
        self.assertContains(response, "Worker diagnostics")
        self.assertNotContains(response, "test-key")
        self.assertIn("exit=2", logs.output[0])
        self.assertIn("worker startup failed", logs.output[0])
        self.assertNotIn("test-key", logs.output[0])
