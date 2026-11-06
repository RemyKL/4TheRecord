"""Deterministic doubles at the expensive embedding/provider boundaries."""
import re


class WordTokenizer:
    def num_special_tokens_to_add(self, pair=False):
        return 2

    def __call__(self, text, add_special_tokens=True, **kwargs):
        offsets = [match.span() for match in re.finditer(r"\S+", text)]
        result = {"input_ids": list(range(len(offsets) + (2 if add_special_tokens else 0)))}
        if kwargs.get("return_offsets_mapping"):
            result["offset_mapping"] = offsets
        return result


def vector(axis=0):
    return [1.0 if index == axis else 0.0 for index in range(384)]


class FakeEmbedder:
    tokenizer = WordTokenizer()
    signature = "test-model@revision:chunker-v1:240:32"
    dimension = 384
    token_limit = 512

    def encode_documents(self, texts):
        return [vector(1 if "transport" in text.lower() else 0) for text in texts]

    def encode_query(self, text):
        return vector(1 if "transport" in text.lower() else 0)
