from datetime import datetime, timezone

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from knowledge.models import CareProfile
from .models import QueryLog


class UsageLogTests(TestCase):
    def setUp(self):
        self.url = reverse("log.index")
        self.staff = get_user_model().objects.create_user("log-staff", is_staff=True)

    def test_staff_can_view_usage_summary_and_recent_entries(self):
        profile = CareProfile.objects.create(display_name="[DEMO] Test profile")
        entry = QueryLog.objects.create(
            response_time_ms=125, status="answered", care_profile_id=42, sources_cited=2,
        )
        QueryLog.objects.filter(pk=entry.pk).update(
            created_at=datetime(2026, 11, 9, 22, 28, tzinfo=timezone.utc),
        )
        QueryLog.objects.create(response_time_ms=275, status="unavailable", sources_cited=0)
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["query_count"], 2)
        self.assertEqual(response.context["average_response_time_ms"], 200)
        self.assertEqual(response.context["p95_response_time_ms"], 275)
        self.assertEqual(response.context["failure_rate_percent"], 50)
        self.assertEqual(response.context["status_answered"], 1)
        self.assertEqual(response.context["status_unavailable"], 1)
        self.assertEqual(response.context["error_count"], 1)
        self.assertContains(self.client.get("/", follow=True), "Usage logs")
        self.assertContains(response, "Total queries")
        self.assertContains(response, "125 ms")
        self.assertContains(response, "95th percentile response time")
        self.assertContains(response, "Failure rate")
        self.assertContains(response, "50.0%")
        self.assertContains(response, "Answered")
        self.assertContains(response, "<time datetime=")
        self.assertContains(response, "Care profile ID")
        self.assertContains(response, ">42</td>")
        self.assertContains(response, ">2</td>")
        self.assertContains(response, "Sources cited")
        self.assertContains(response, "Answered: 1")
        self.assertContains(response, "Errors: 1")
        self.assertContains(response, "5:28")
        self.assertContains(response, "EST")
        self.assertContains(response, reverse("profile_chat", args=[profile.pk]))
        self.assertContains(response, "Usage logs")
        self.assertIn("no-store", response["Cache-Control"])

    def test_non_staff_users_cannot_view_usage_logs_or_see_navigation(self):
        for user in (None, get_user_model().objects.create_user("ordinary"),
                     get_user_model().objects.create_user("inactive", is_staff=True, is_active=False)):
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.assertNotContains(self.client.get("/", follow=True), "Usage logs")
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 403)
            self.assertNotContains(response, "Usage logs", status_code=403)

    def test_performance_metrics_are_empty_without_recorded_queries(self):
        self.client.force_login(self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["p95_response_time_ms"])
        self.assertIsNone(response.context["failure_rate_percent"])
        self.assertContains(response, "95th percentile response time")
        self.assertContains(response, "Failure rate")
