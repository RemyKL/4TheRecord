"""Deterministic doubles at the expensive embedding/provider boundaries."""
from knowledge.rag.embedding import DIMENSION


def vector(axis=0):
    return [1.0 if index == axis else 0.0 for index in range(DIMENSION)]


class FakeEmbedder:
    signature = "test-model@revision:chunker-v1:240:32"
    dimension = DIMENSION

    def encode_documents(self, texts):
        return [vector(1 if "transport" in text.lower() else 0) for text in texts]

    def encode_query(self, text):
        return vector(1 if "transport" in text.lower() else 0)
