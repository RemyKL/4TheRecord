from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from knowledge.models import CareProfile
from knowledge.rag.contracts import AnswerClaim, AnswerResult, CitationSnapshot
from log.models import QueryLog


class ChatTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name='Margaret <private>')
        self.url = f'/care-profiles/{self.profile.pk}/chat/'
        self.staff = get_user_model().objects.create_user('staff', is_staff=True)
        self.client.force_login(self.staff)

    def test_get_form(self):
        response = self.client.get(self.url)
        self.assertEqual(reverse('profile_chat', args=[self.profile.pk]), self.url)
        self.assertContains(response, 'Margaret &lt;private&gt;')
        self.assertContains(response, 'name="question"')
        self.assertIn('no-store', response['Cache-Control'])

    @patch('knowledge.chat_views.answer_question')
    def test_denied_before_lookup_or_service(self, service):
        for user in (None, get_user_model().objects.create_user('ordinary'),
                     get_user_model().objects.create_user('inactive', is_staff=True, is_active=False)):
            self.client.logout()
            if user:
                self.client.force_login(user)
            for method in (self.client.get, self.client.post):
                for url in (self.url, '/care-profiles/999999/chat/'):
                    response = method(url, {'question': 'When?'})
                    self.assertEqual(response.status_code, 403)
                    self.assertNotContains(response, 'Margaret', status_code=403)
                    self.assertIn('no-store', response['Cache-Control'])
        service.assert_not_called()

    @patch('knowledge.chat_views.answer_question')
    def test_validation_retains_input_without_service(self, service):
        for question in ('   ', 'x' * 2001):
            response = self.client.post(self.url, {'question': question})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.context['form']['question'].value(), question)
        service.assert_not_called()

    @patch('knowledge.chat_views.answer_question')
    def test_route_profile_and_literal_text(self, service):
        service.return_value = AnswerResult(
            'answered',
            claims=(AnswerClaim('<script>alert(1)</script>', (1,)),),
            citations=(CitationSnapshot(1, 5, "digest", "Source", "records.pdf", ()),),
        )
        response = self.client.post(self.url, {'question': '  <b>When?</b>  ', 'profile_id': 999})
        service.assert_called_once_with(self.profile.pk, '<b>When?</b>')
        self.assertContains(response, '&lt;b&gt;When?&lt;/b&gt;')
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')
        self.assertNotContains(response, '<script>alert(1)</script>')
        usage = QueryLog.objects.get()
        self.assertEqual(usage.status, "answered")
        self.assertEqual(usage.care_profile_id, self.profile.pk)
        self.assertEqual(usage.sources_cited, 1)
        self.assertGreaterEqual(usage.response_time_ms, 0)
        self.assertIsNotNone(usage.created_at)
        self.assertNotIn("question", {field.name for field in QueryLog._meta.fields})

    @patch('knowledge.chat_views.answer_question')
    def test_shows_selected_intent_and_notice(self, service):
        service.return_value = AnswerResult(
            'answered', claims=(AnswerClaim('The saved note lists Demo tablet A at 8 AM.', (1,)),),
            citations=(CitationSnapshot(1, 5, "digest", "Source", "records.pdf", ()),),
            intent='care_advice', notice='Check with the care team before changing care.',
        )
        response = self.client.post(self.url, {'question': 'Should I skip tablet A?'},
                                    headers={'X-Record-Fragment': 'turn'})
        self.assertContains(response, 'data-intent="care_advice"')
        self.assertContains(response, '<small class="answer-intent">Care advice request</small>', html=True)
        self.assertContains(response, 'Check with the care team before changing care.')

    @patch('knowledge.chat_views.answer_question')
    def test_failed_turn_hides_intent_label(self, service):
        service.return_value = AnswerResult('unavailable', reason_code='gemini_http_503', intent='summary')
        response = self.client.post(self.url, {'question': 'Summarize her records'})
        self.assertNotContains(response, 'answer-intent', status_code=503)

    @patch('knowledge.chat_views.answer_question', side_effect=RuntimeError("service failed"))
    def test_failed_answer_attempt_is_logged_and_error_is_not_swallowed(self, service):
        with self.assertRaisesMessage(RuntimeError, "service failed"):
            self.client.post(self.url, {'question': 'When?'})

        usage = QueryLog.objects.get()
        self.assertEqual(usage.status, "error")
        self.assertEqual(usage.care_profile_id, self.profile.pk)
        self.assertEqual(usage.sources_cited, 0)
        self.assertGreaterEqual(usage.response_time_ms, 0)

    @patch('knowledge.chat_views.answer_question')
    def test_statuses_and_fragment_contract(self, service):
        for status, code in [('answered', 200), ('insufficient_evidence', 200),
                             ('conflicting_evidence', 200), ('invalid_input', 400),
                             ('knowledge_not_ready', 409), ('context_limit_exceeded', 422),
                             ('unavailable', 503), ('invalid_response', 502)]:
            service.return_value = AnswerResult(status)
            response = self.client.post(self.url, {'question': 'When?'}, HTTP_X_RECORD_FRAGMENT='turn')
            self.assertEqual(response.status_code, code)
            self.assertEqual(response['X-Record-Fragment'], 'turn')
            self.assertContains(response, 'data-turn-id=', status_code=code)
            self.assertNotContains(response, '<html', status_code=code)
            self.assertIn('no-store', response['Cache-Control'])

    def test_missing_profile_method_and_csrf(self):
        self.assertEqual(self.client.get('/care-profiles/999999/chat/').status_code, 404)
        self.assertEqual(self.client.put(self.url).status_code, 405)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.staff)
        with patch('knowledge.chat_views.answer_question') as service:
            self.assertEqual(protected.post(self.url, {'question': 'When?'}).status_code, 403)
            service.assert_not_called()

    def test_upload_preview_links_to_fixed_profile_for_staff(self):
        from knowledge.models import KnowledgeSource
        source = KnowledgeSource.objects.create(care_profile=self.profile, title="Demo", content="Synthetic")
        session = self.client.session
        session["uploaded_source_id"] = source.pk
        session.save()
        self.assertContains(self.client.get("/documents/"), self.url)
        self.client.logout()
        self.assertRedirects(self.client.get("/documents/"), "/accounts/login/?next=/documents/")

    @patch('knowledge.chat_views.answer_question')
    def test_token_limit_is_associated_with_question_field(self, service):
        service.return_value = AnswerResult('invalid_input', reason_code='question_token_limit')
        response = self.client.post(self.url, {'question': 'A long token-heavy question'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('question', response.context['form'].errors)
        self.assertContains(response, 'aria-invalid="true"', status_code=400)
