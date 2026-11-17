import math
from time import monotonic

import httpx
from django.conf import settings
from google import genai
from google.genai import errors, types

from .errors import RAGError

MODEL_ID = "gemini-embedding-2"
DIMENSION = 768
PASSAGE_CHAR_LIMIT = 1100
PASSAGE_OVERLAP = 120
INDEX_SIGNATURE = f"{MODEL_ID}:{DIMENSION}:qa-char-v1:{PASSAGE_CHAR_LIMIT}:{PASSAGE_OVERLAP}"
DOCUMENT_BATCH_SIZE = 32
EMBEDDING_TIMEOUT_SECONDS = 20


def validate_vector(vector, dimension=DIMENSION):
    if not isinstance(vector, (list, tuple)) or len(vector) != dimension:
        raise RAGError("knowledge_not_ready", "invalid_embedding")
    if any(type(value) not in (int, float) or abs(value) > 1.002 or not math.isfinite(value) for value in vector):
        raise RAGError("knowledge_not_ready", "invalid_embedding")
    if not math.isclose(sum(value * value for value in vector), 1.0, abs_tol=0.002):
        raise RAGError("knowledge_not_ready", "invalid_embedding")


class GeminiEmbedder:
    dimension = DIMENSION
    signature = INDEX_SIGNATURE

    def __init__(self, api_key, *, http_client=None):
        if not api_key:
            raise RAGError("unavailable", "embedding_not_configured")
        self.api_key = api_key
        self.http_client = http_client

    def encode_documents(self, texts):
        return self._encode([f"title: none | text: {text}" for text in texts])

    def encode_query(self, text):
        return self._encode([f"task: question answering | query: {text}"])[0]

    def _encode(self, inputs):
        if not inputs:
            return []

        deadline = monotonic() + EMBEDDING_TIMEOUT_SECONDS
        vectors = []
        try:
            with genai.Client(
                api_key=self.api_key,
                vertexai=False,
                http_options=types.HttpOptions(
                    timeout=EMBEDDING_TIMEOUT_SECONDS * 1000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                    httpx_client=self.http_client,
                ),
            ) as client:
                for offset in range(0, len(inputs), DOCUMENT_BATCH_SIZE):
                    remaining_ms = int((deadline - monotonic()) * 1000)
                    if remaining_ms <= 0:
                        raise RAGError("unavailable", "embedding_timeout")

                    batch = inputs[offset:offset + DOCUMENT_BATCH_SIZE]
                    # A Content object per passage keeps Gemini from aggregating them.
                    response = client.models.embed_content(
                        model=MODEL_ID,
                        contents=[types.Content(parts=[types.Part.from_text(text=text)]) for text in batch],
                        config=types.EmbedContentConfig(
                            output_dimensionality=self.dimension,
                            http_options=types.HttpOptions(timeout=remaining_ms),
                        ),
                    )
                    if monotonic() >= deadline:
                        raise RAGError("unavailable", "embedding_timeout")
                    embeddings = response.embeddings or []
                    if len(embeddings) != len(batch):
                        raise RAGError("unavailable", "invalid_embedding_count")
                    for item in embeddings:
                        try:
                            validate_vector(item.values, self.dimension)
                        except RAGError:
                            raise RAGError("unavailable", "invalid_embedding_response") from None
                        vectors.append(item.values)
        except errors.APIError as exc:
            raise RAGError("unavailable", f"embedding_http_{exc.code}") from None
        except httpx.TimeoutException:
            raise RAGError("unavailable", "embedding_timeout") from None
        except (httpx.HTTPError, OSError):
            raise RAGError("unavailable", "embedding_request_failed") from None
        except (ValueError, TypeError, AttributeError):
            raise RAGError("unavailable", "invalid_embedding_response") from None

        return vectors


def get_embedder():
    return GeminiEmbedder(settings.GEMINI_API_KEY)
