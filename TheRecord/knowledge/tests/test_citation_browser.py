import os
from pathlib import Path
import subprocess
from unittest import skipUnless
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from knowledge.models import CareProfile
from knowledge.rag.contracts import AnswerClaim, AnswerResult, CitationExcerpt, CitationSnapshot


@skipUnless(os.environ.get('RUN_BROWSER_TESTS') == '1', 'Optional Playwright integration; see README')
class CitationBrowserTests(StaticLiveServerTestCase):
    def test_source_inspection(self):
        profile = CareProfile.objects.create(display_name='[DEMO] Source inspection')
        self.client.force_login(get_user_model().objects.create_user('source-staff', is_staff=True))
        environment = dict(os.environ, CHAT_TEST_SESSION=self.client.cookies['sessionid'].value,
                           CHAT_TEST_URL=f'{self.live_server_url}/care-profiles/{profile.pk}/chat/')
        def answer(*args):
            citations = (
                CitationSnapshot(1, 1, 'digest1', 'Care <b>note</b>', 'https://example.invalid/source.pdf',
                                 (CitationExcerpt('Appointment: 10 am.', 'Full saved context. Appointment: 10 am. <b>Literal text</b>'),)),
                CitationSnapshot(2, 2, 'digest2', 'Care <b>note</b>', 'second-note.pdf',
                                 (CitationExcerpt('Cedar Clinic.', 'Full saved context. Cedar Clinic.'),)),
            )
            return AnswerResult('answered', claims=(AnswerClaim('The appointment is at 10 am.', (1,)),
                                                    AnswerClaim('It is at Cedar Clinic.', (1, 2))), citations=citations)
        with patch('knowledge.chat_views.answer_question', side_effect=answer):
            result = subprocess.run(['node', str(Path(__file__).parent / 'browser/citations.cjs')],
                                    env=environment, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
