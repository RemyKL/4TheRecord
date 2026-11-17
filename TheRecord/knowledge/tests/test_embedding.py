import json

import httpx
from django.test import SimpleTestCase

from knowledge.rag import embedding
from knowledge.rag.errors import RAGError


class GeminiEmbeddingTests(SimpleTestCase):
    def client_for(self, handler):
        transport = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(transport.close)
        return embedding.GeminiEmbedder("synthetic-api-key", http_client=transport)

    def test_document_batches_keep_one_vector_per_passage_in_order(self):
        requests = []

        def respond(request):
            self.assertTrue(request.url.path.endswith(":batchEmbedContents"))
            batch = json.loads(request.content)["requests"]
            requests.append(batch)
            return httpx.Response(200, json={"embeddings": [
                {"values": [1.0] + [0.0] * (embedding.DIMENSION - 1)}
                for _ in batch
            ]})

        model = self.client_for(respond)
        texts = [f"Passage {i}" for i in range(embedding.DOCUMENT_BATCH_SIZE + 1)]
        self.assertEqual(len(model.encode_documents(texts)), len(texts))
        self.assertEqual([len(batch) for batch in requests], [embedding.DOCUMENT_BATCH_SIZE, 1])
        self.assertEqual([
            item["content"]["parts"][0]["text"] for batch in requests for item in batch
        ], [f"title: none | text: {text}" for text in texts])
        self.assertTrue(all(item["outputDimensionality"] == 768 for batch in requests for item in batch))

    def test_query_uses_question_answering_format(self):
        def respond(request):
            item, = json.loads(request.content)["requests"]
            self.assertEqual(item["content"]["parts"][0]["text"], "task: question answering | query: When?")
            return httpx.Response(200, json={"embeddings": [
                {"values": [1.0] + [0.0] * (embedding.DIMENSION - 1)},
            ]})

        self.assertEqual(self.client_for(respond).encode_query("When?")[0], 1.0)

    def test_rejects_aggregated_or_malformed_vectors(self):
        for vectors in ([], [{"values": [1.0]}] * 2):
            with self.subTest(vectors=vectors), self.assertRaises(RAGError) as error:
                self.client_for(lambda request: httpx.Response(
                    200, json={"embeddings": vectors}
                )).encode_documents(["One", "Two"])
            self.assertEqual(error.exception.status, "unavailable")

    def test_quota_error_has_a_safe_reason_and_no_automatic_retry(self):
        calls = []

        def respond(request):
            calls.append(request)
            return httpx.Response(429, json={"error": {
                "code": 429, "status": "RESOURCE_EXHAUSTED", "message": "private payload",
            }})

        with self.assertRaisesMessage(RAGError, "embedding_http_429"):
            self.client_for(respond).encode_query("Synthetic question")
        self.assertEqual(len(calls), 1)

    def test_failed_later_batch_fails_the_whole_embedding_request(self):
        calls = 0

        def respond(request):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise httpx.ReadTimeout("request payload is private")
            count = len(json.loads(request.content)["requests"])
            return httpx.Response(200, json={"embeddings": [
                {"values": [1.0] + [0.0] * (embedding.DIMENSION - 1)}
                for _ in range(count)
            ]})

        with self.assertRaisesMessage(RAGError, "embedding_timeout"):
            self.client_for(respond).encode_documents(["Passage"] * (embedding.DOCUMENT_BATCH_SIZE + 1))
        self.assertEqual(calls, 2)
