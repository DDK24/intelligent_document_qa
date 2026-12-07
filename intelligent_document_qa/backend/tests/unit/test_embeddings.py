import math
import unittest

from app.ai.embeddings import EmbeddingError, HashEmbedding, OllamaEmbedding, OpenAIEmbedding


def cos(a, b):
    return sum(x * y for x, y in zip(a, b))


class HashEmbeddingTests(unittest.TestCase):
    def setUp(self):
        self.emb = HashEmbedding("hash", 128, batch_size=2)

    def test_deterministic_unit_norm_and_dim(self):
        v1 = self.emb.embed_documents(["向量检索与知识库"])[0]
        v2 = self.emb.embed_documents(["向量检索与知识库"])[0]
        self.assertEqual(v1, v2)
        self.assertEqual(len(v1), 128)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in v1)), 1.0, places=6)

    def test_batching_preserves_order(self):
        texts = [f"文本{i}" for i in range(5)]
        batched = self.emb.embed_documents(texts)
        singles = [self.emb.embed_documents([t])[0] for t in texts]
        self.assertEqual(batched, singles)

    def test_related_text_scores_higher_than_unrelated(self):
        docs = self.emb.embed_documents(["PostgreSQL 数据库支持向量检索扩展", "今天天气晴朗适合郊游野餐"])
        q = self.emb.embed_query("数据库向量检索")
        self.assertGreater(cos(q, docs[0]), cos(q, docs[1]) + 0.1)

    def test_empty_text_does_not_crash(self):
        v = self.emb.embed_query("")
        self.assertEqual(len(v), 128)


class FakeResp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status_code, payload, text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return self.responses.pop(0)


class OllamaProviderTests(unittest.TestCase):
    def test_embed_success_and_dim_check(self):
        client = FakeClient([FakeResp(200, {"embeddings": [[3.0, 4.0], [0.0, 2.0]]})])
        p = OllamaEmbedding("bge-m3", 2, "http://x:11434/", client=client)
        vecs = p.embed_documents(["a", "b"])
        self.assertEqual(client.calls[0][0], "http://x:11434/api/embed")
        self.assertAlmostEqual(vecs[0][0], 0.6)
        self.assertAlmostEqual(vecs[1][1], 1.0)

    def test_dimension_mismatch_is_actionable(self):
        client = FakeClient([FakeResp(200, {"embeddings": [[1.0, 0.0, 0.0]]})])
        p = OllamaEmbedding("bge-m3", 1024, "http://x", client=client)
        with self.assertRaises(EmbeddingError) as ctx:
            p.embed_documents(["a"])
        self.assertIn("EMBEDDING_DIM", str(ctx.exception))

    def test_model_not_found_message(self):
        client = FakeClient([FakeResp(404, {"error": 'model "bge-m3" not found, try pulling it first'})])
        p = OllamaEmbedding("bge-m3", 2, "http://x", client=client)
        with self.assertRaises(EmbeddingError) as ctx:
            p.embed_documents(["a"])
        self.assertIn("ollama pull bge-m3", str(ctx.exception))

    def test_falls_back_to_legacy_endpoint(self):
        client = FakeClient([FakeResp(404, None, "404 page not found"),
                             FakeResp(200, {"embedding": [1.0, 0.0]}),
                             FakeResp(200, {"embedding": [0.0, 1.0]})])
        p = OllamaEmbedding("m", 2, "http://x", client=client)
        vecs = p.embed_documents(["a", "b"])
        self.assertEqual(vecs, [[1.0, 0.0], [0.0, 1.0]])
        self.assertTrue(client.calls[1][0].endswith("/api/embeddings"))

    def test_server_error(self):
        client = FakeClient([FakeResp(500, {"error": "boom"})])
        with self.assertRaises(EmbeddingError):
            OllamaEmbedding("m", 2, "http://x", client=client).embed_documents(["a"])


class OpenAIProviderTests(unittest.TestCase):
    def test_sorts_by_index_and_sends_key(self):
        payload = {"data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}]}
        client = FakeClient([FakeResp(200, payload)])
        p = OpenAIEmbedding("text-embedding-3-small", 2, "https://api.example.com/v1/", "sk-test", client=client)
        vecs = p.embed_documents(["a", "b"])
        self.assertEqual(vecs, [[1.0, 0.0], [0.0, 1.0]])
        url, kw = client.calls[0]
        self.assertEqual(url, "https://api.example.com/v1/embeddings")
        self.assertEqual(kw["headers"]["Authorization"], "Bearer sk-test")

    def test_http_error_does_not_leak_key(self):
        client = FakeClient([FakeResp(401, None, "invalid key")])
        p = OpenAIEmbedding("m", 2, "https://x/v1", "sk-secret", client=client)
        with self.assertRaises(EmbeddingError) as ctx:
            p.embed_documents(["a"])
        self.assertNotIn("sk-secret", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
