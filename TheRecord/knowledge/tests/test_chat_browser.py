import os
from pathlib import Path
import subprocess
from unittest import skipUnless
from unittest.mock import patch

from django.test import override_settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from knowledge.models import CareProfile
from knowledge.rag.contracts import AnswerClaim, AnswerResult


@skipUnless(os.environ.get('RUN_BROWSER_TESTS') == '1', 'Optional Playwright integration; see README')
class ChatBrowserTests(StaticLiveServerTestCase):
    @override_settings(DEMO_CARE_PROFILE_ID="")
    def test_conversation(self):
        profile = CareProfile.objects.create(display_name='[DEMO] Margaret — synthetic care profile')
        staff = get_user_model().objects.create_user('browser-staff', is_staff=True)
        self.client.force_login(staff)
        environment = dict(os.environ, CHAT_TEST_SESSION=self.client.cookies['sessionid'].value,
                           CHAT_TEST_URL=f'{self.live_server_url}/care-profiles/{profile.pk}/chat/')
        with patch('knowledge.chat_views.answer_question', return_value=AnswerResult(
                'answered', claims=(AnswerClaim('The appointment is on November 12 at 10 am.', (1,)),))):
            result = subprocess.run(['node', str(Path(__file__).parent / 'browser/conversation.cjs')],
                                    env=environment, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
