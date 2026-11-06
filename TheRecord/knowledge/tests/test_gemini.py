import json

import httpx
from django.test import SimpleTestCase, override_settings

from knowledge.rag.errors import RAGError
from knowledge.rag.prompts import Prompt


@override_settings(GEMINI_API_KEY="synthetic-test-key", GEMINI_MODEL="gemini-2.5-flash")
class GeminiTests(SimpleTestCase):
    def generate(self, handler):
        from knowledge.rag.gemini import GeminiProvider
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return GeminiProvider(http_client=client).generate(Prompt("Use evidence only", "Synthetic question"))

    def test_sdk_sends_bounded_structured_request_and_parses_json(self):
        def handler(request):
            data = json.loads(request.content)
            self.assertEqual(data["generationConfig"]["maxOutputTokens"], 2048)
            self.assertEqual(data["generationConfig"]["responseMimeType"], "application/json")
            self.assertEqual(data["generationConfig"]["candidateCount"], 1)
            thinking = data["generationConfig"]["thinkingConfig"]
            self.assertEqual(thinking.get("thinkingBudget", thinking.get("thinking_budget")), 0)
            self.assertEqual(data["systemInstruction"]["parts"][0]["text"], "Use evidence only")
            self.assertIn("status", data["generationConfig"]["responseJsonSchema"]["properties"])
            self.assertEqual(request.extensions["timeout"]["read"], 20.0)
            return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
                "role": "model", "parts": [{"text": '{"status":"insufficient_evidence","claims":[],"partial":false}'}]
            }}]})
        self.assertEqual(self.generate(handler)["status"], "insufficient_evidence")

    def test_rate_limit_is_one_attempt_and_safe_failure(self):
        attempts = []
        def handler(request):
            attempts.append(request)
            return httpx.Response(429, json={"error": {"code": 429, "message": "PRIVATE DETAIL", "status": "RESOURCE_EXHAUSTED"}})
        with self.assertRaises(RAGError) as error:
            self.generate(handler)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(error.exception.status, "unavailable")
        self.assertNotIn("PRIVATE", str(error.exception))

    def test_timeout_becomes_controlled_error(self):
        def handler(request):
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        with self.assertRaises(RAGError) as error:
            self.generate(handler)
        self.assertEqual(error.exception.status, "unavailable")

    def test_blocked_truncated_or_malformed_output_is_not_an_answer(self):
        for data in (
            {"candidates": []},
            {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{}"}]}}]},
            {"candidates": [{"finishReason": "SAFETY"}]},
            {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "not json"}]}}]},
        ):
            with self.subTest(data=data), self.assertRaises(RAGError) as error:
                self.generate(lambda request: httpx.Response(200, json=data))
            self.assertEqual(error.exception.status, "invalid_response")

    @override_settings(GEMINI_API_KEY="")
    def test_missing_key_does_not_fabricate_a_response(self):
        from knowledge.rag.gemini import GeminiProvider
        with self.assertRaises(RAGError) as error:
            GeminiProvider()
        self.assertEqual(error.exception.reason, "gemini_not_configured")
