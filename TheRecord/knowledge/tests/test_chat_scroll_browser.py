import os
from pathlib import Path
import subprocess
from unittest import skipUnless
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from knowledge.models import CareProfile
from knowledge.rag.contracts import AnswerClaim, AnswerResult


@skipUnless(os.environ.get('RUN_BROWSER_TESTS') == '1', 'Optional Playwright integration; see README')
class ChatScrollBrowserTests(StaticLiveServerTestCase):
    def test_bounded_chat(self):
        profile = CareProfile.objects.create(display_name='[DEMO] Scrolling')
        self.client.force_login(get_user_model().objects.create_user('scroll-staff', is_staff=True))
        environment = dict(os.environ, CHAT_TEST_SESSION=self.client.cookies['sessionid'].value,
                           CHAT_TEST_URL=f'{self.live_server_url}/care-profiles/{profile.pk}/chat/')
        def answer(*args):
            return AnswerResult('answered', claims=(AnswerClaim('The saved note lists an appointment on November 18 at 10 am. Transportation arrangements are not recorded.', ()),))
        with patch('knowledge.chat_views.answer_question', side_effect=answer):
            result = subprocess.run(['node', str(Path(__file__).parent / 'browser/chat_scroll.cjs')],
                                    env=environment, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
