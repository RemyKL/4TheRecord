import os
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings

from accounts.models import CaregiverAccess
from knowledge.models import CareProfile
from knowledge.rag.contracts import AnswerClaim, AnswerResult
from knowledge.tests.test_uploads import synthetic_pdf

SCRIPT = Path(__file__).resolve().parents[2] / "knowledge/tests/browser/caregivers.cjs"


@skipUnless(os.environ.get("RUN_BROWSER_TESTS") == "1", "Optional Playwright integration; see README")
@override_settings(DOCUMENT_INDEXING_MODE="queued")
class CaregiverBrowserTests(StaticLiveServerTestCase):
    """Register → grant → caregiver chats/uploads → revoke → caregiver blocked, in a real browser."""

    def test_grant_access_revoke(self):
        with tempfile.TemporaryDirectory() as directory:
            document = Path(directory) / "visit-note.pdf"
            document.write_bytes(synthetic_pdf())
            shots = os.environ.get("CAREGIVER_SCREENSHOTS") or directory
            environment = dict(os.environ, BASE_URL=self.live_server_url,
                               UPLOAD_PDF=str(document), SCREENSHOT_DIR=shots)
            answer = AnswerResult("answered", claims=(AnswerClaim("The follow-up is November 18 at 10 AM.", ()),))
            with patch("knowledge.chat_views.answer_question", return_value=answer) as service:
                result = subprocess.run(["node", str(SCRIPT)], env=environment,
                                        capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        owned = CareProfile.objects.get(owner__username="rosa-owner")
        # Exactly one question reached the chatbot: the one asked before revocation.
        service.assert_called_once_with(owned.pk, "When is the follow-up?")
        self.assertFalse(CaregiverAccess.objects.exists())
        self.assertEqual(owned.sources.count(), 1)
