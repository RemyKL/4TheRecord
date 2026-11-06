import json

from django.conf import settings

from .errors import RAGError
from .prompts import GroundedOutput


class GeminiProvider:
    """One bounded SDK attempt. Never exposes provider payloads to the application."""

    def __init__(self, *, http_client=None):
        if not settings.GEMINI_API_KEY or not settings.GEMINI_MODEL:
            raise RAGError("unavailable", "gemini_not_configured")
        from google import genai
        from google.genai import types
        self.model = settings.GEMINI_MODEL
        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY, vertexai=False,
            http_options=types.HttpOptions(
                timeout=20000, retry_options=types.HttpRetryOptions(attempts=1),
                httpx_client=http_client,
            ),
        )

    def generate(self, prompt):
        from google.genai import errors, types
        import httpx
        try:
            response = self.client.models.generate_content(
                model=self.model, contents=prompt.user,
                config=types.GenerateContentConfig(
                    system_instruction=prompt.system, temperature=0,
                    candidate_count=1, max_output_tokens=2048,
                    response_mime_type="application/json",
                    response_json_schema=GroundedOutput.model_json_schema(),
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    thinking_config=(types.ThinkingConfig(thinking_budget=0)
                                     if self.model in {"gemini-2.5-flash", "gemini-2.5-flash-lite"} else None),
                ),
            )
        except (errors.APIError, httpx.HTTPError, OSError, TimeoutError) as exc:
            # SDK may wrap a transport error; only a safe category leaves this boundary.
            raise RAGError("unavailable", "gemini_request_failed") from exc
        finally:
            self.client.close()
        if not response.candidates or len(response.candidates) != 1:
            raise RAGError("invalid_response", "gemini_no_answer")
        candidate = response.candidates[0]
        if candidate.finish_reason != types.FinishReason.STOP:
            raise RAGError("invalid_response", "gemini_incomplete_or_blocked")
        try:
            parts = candidate.content.parts if candidate.content else []
            text = "".join(part.text for part in (parts or []) if part.text and not part.thought)
            return json.loads(text)
        except (ValueError, TypeError) as exc:
            raise RAGError("invalid_response", "gemini_invalid_json") from exc
