import math
from functools import lru_cache

from django.conf import settings

from .errors import RAGError

MODEL_ID = "sentence-transformers/multi-qa-MiniLM-L6-cos-v1"
MODEL_REVISION = "b207367332321f8e44f96e224ef15bc607f4dbf0"
INDEX_SIGNATURE = f"{MODEL_ID}@{MODEL_REVISION}:offset-v2:240:32"
DIMENSION = 384


def validate_vector(vector, dimension=DIMENSION):
    if not isinstance(vector, (list, tuple)) or len(vector) != dimension:
        raise RAGError("knowledge_not_ready", "invalid_embedding")
    if any(type(value) not in (int, float) or abs(value) > 1.002 or not math.isfinite(value) for value in vector):
        raise RAGError("knowledge_not_ready", "invalid_embedding")
    if not math.isclose(sum(value * value for value in vector), 1.0, abs_tol=0.002):
        raise RAGError("knowledge_not_ready", "invalid_embedding")


class LocalEmbedder:
    dimension = DIMENSION
    signature = INDEX_SIGNATURE

    def __init__(self, *, download=False):
        # Import the large ML stack only for commands/services which actually need it.
        try:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(
                MODEL_ID, revision=MODEL_REVISION, device="cpu",
                cache_folder=str(settings.RAG_MODEL_CACHE), local_files_only=not download,
                trust_remote_code=False, model_kwargs={"use_safetensors": True},
            )
            self.tokenizer = self.model.tokenizer
            self.token_limit = self.model.max_seq_length
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            raise RAGError("unavailable", "embedding_model_unavailable") from exc

    def encode_documents(self, texts):
        try:
            return self.model.encode_document(
                texts, normalize_embeddings=True, show_progress_bar=False,
            ).tolist()
        except (OSError, ValueError, RuntimeError) as exc:
            raise RAGError("unavailable", "embedding_failed") from exc

    def encode_query(self, text):
        try:
            return self.model.encode_query(text, normalize_embeddings=True).tolist()
        except (OSError, ValueError, RuntimeError) as exc:
            raise RAGError("unavailable", "embedding_failed") from exc


@lru_cache(maxsize=1)
def get_embedder():
    return LocalEmbedder()
