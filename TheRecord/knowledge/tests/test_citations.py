from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.contracts import AnswerClaim, AnswerResult, CitationExcerpt, CitationSnapshot


class CitationViewTests(TestCase):
    def setUp(self):
        self.profile = CareProfile.objects.create(display_name='[DEMO] Citations')
        self.client.force_login(get_user_model().objects.create_user('citation-staff', is_staff=True))
        self.url = f'/care-profiles/{self.profile.pk}/chat/'
        self.source = KnowledgeSource.objects.create(care_profile=self.profile, title='Appointment', content='Original passage')
        self.citation = CitationSnapshot(1, self.source.pk, 'digest', '<b>Appointment</b>',
                                         'javascript:alert(1)', (CitationExcerpt('<script>quote</script>', 'Original <script>quote</script> passage'),))

    def render_result(self, result, fragment=True):
        with patch('knowledge.chat_views.answer_question', return_value=result):
            return self.client.post(self.url, {'question': 'When?'},
                                    **({'HTTP_X_RECORD_FRAGMENT': 'turn'} if fragment else {}))

    def test_claim_markers_share_a_snapshot_card_and_escape_all_content(self):
        result = AnswerResult('answered', claims=(AnswerClaim('<img src=x onerror=alert(1)>', (1,)),
                                                  AnswerClaim('Second statement', (1,))), citations=(self.citation,))
        response = self.render_result(result)
        self.assertContains(response, f'href="#citation-{result.turn_id}-1"', count=2)
        self.assertContains(response, f'id="citation-{result.turn_id}-1"', count=1)
        self.assertContains(response, '&lt;b&gt;Appointment&lt;/b&gt;')
        self.assertContains(response, '&lt;script&gt;quote&lt;/script&gt;')
        self.assertContains(response, 'Original &lt;script&gt;quote&lt;/script&gt; passage')
        self.assertNotContains(response, '<img src=x')
        self.assertNotContains(response, 'href="javascript:')
        self.assertContains(response, 'javascript:alert(1)')
        self.assertContains(response, 'Answer generated')
        self.assertContains(response, result.generated_at)

    def test_distinct_sources_with_same_title_and_distinct_turns(self):
        other = CitationSnapshot(2, 999, 'other', self.citation.title, 'other.pdf', (CitationExcerpt('Other', 'Other passage'),))
        first = AnswerResult('answered', claims=(AnswerClaim('A statement', (1, 2)),), citations=(self.citation, other))
        second = AnswerResult('answered', claims=first.claims, citations=first.citations)
        for result in (first, second):
            response = self.render_result(result)
            for number in (1, 2):
                self.assertContains(response, f'id="citation-{result.turn_id}-{number}"', count=1)
            self.assertNotContains(response, f'citation-{second.turn_id if result is first else first.turn_id}-')

    def test_partial_explanation_is_preserved(self):
        result = AnswerResult('answered', claims=(AnswerClaim('A statement', (1,)),),
                              citations=(self.citation,), partial=True)
        response = self.render_result(result, fragment=False)
        self.assertContains(response, f'citation-{result.turn_id}-1')
        self.assertContains(response, 'Some parts of your question could not be answered from the saved records.')

    def test_error_and_absent_results_have_no_source_controls(self):
        for status in ('insufficient_evidence', 'unavailable', 'knowledge_not_ready', 'invalid_response'):
            response = self.render_result(AnswerResult(status))
            self.assertNotIn(b'class="citation-link"', response.content)
            self.assertNotIn(b'class="source-card"', response.content)

    def test_result_uses_snapshot_after_source_deleted(self):
        result = AnswerResult('answered', claims=(AnswerClaim('A statement', (1,)),), citations=(self.citation,))
        self.source.delete()
        response = self.render_result(result)
        self.assertContains(response, '&lt;b&gt;Appointment&lt;/b&gt;')
        self.assertContains(response, 'Original &lt;script&gt;quote&lt;/script&gt; passage')

    def test_multiple_excerpts_remain_distinct_within_one_source(self):
        citation = CitationSnapshot(1, self.source.pk, 'digest', 'Saved note', 'note.pdf',
                                    (CitationExcerpt('First quote', 'First quote with context'),
                                     CitationExcerpt('Second quote', 'Second quote with different context')))
        result = AnswerResult('answered', claims=(AnswerClaim('Two supported facts', (1,)),), citations=(citation,))
        response = self.render_result(result)
        self.assertContains(response, 'class="source-card"', count=1)
        self.assertContains(response, '<blockquote>', count=2)
        self.assertContains(response, 'First quote with context')
        self.assertContains(response, 'Second quote with different context')

    def test_conflicting_answer_exposes_both_opposing_sources(self):
        first = CitationSnapshot(1, self.source.pk, 'first', 'Appointment note', 'first.pdf',
                                 (CitationExcerpt('Appointment: 10 am.', 'Appointment: 10 am.'),))
        other = CitationSnapshot(2, 22, 'later', 'Other appointment note', 'other.pdf',
                                 (CitationExcerpt('Appointment: 2 pm.', 'Appointment: 2 pm.'),))
        result = AnswerResult('conflicting_evidence', claims=(AnswerClaim('One note says 10 am.', (1,)),
                                                             AnswerClaim('Another says 2 pm.', (2,))),
                              citations=(first, other), partial=True)
        response = self.render_result(result)
        self.assertContains(response, 'The saved records contain conflicting information.')
        self.assertContains(response, 'One note says 10 am.')
        self.assertContains(response, 'Another says 2 pm.')
        self.assertContains(response, 'Some parts of your question could not be answered from the saved records.')
        self.assertContains(response, 'Appointment: 10 am.')
        self.assertContains(response, 'Appointment: 2 pm.')
        for number in (1, 2):
            self.assertContains(response, f'href="#citation-{result.turn_id}-{number}"')
            self.assertContains(response, f'id="citation-{result.turn_id}-{number}"')
