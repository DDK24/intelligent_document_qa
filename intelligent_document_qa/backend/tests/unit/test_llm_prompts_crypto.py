import json
import unittest

from app.ai.llm.base import LLMError
from app.ai.llm.fake import FakeProvider
from app.ai.llm.ollama import OllamaProvider
from app.ai.llm.openai_compat import OpenAICompatibleProvider
from app.ai.prompts import SYSTEM_PROMPT, build_context, build_messages
from app.core.crypto import decrypt_secret, encrypt_secret, mask_secret


class FakeResp:
    def __init__(self, status_code=200, payload=None, text="", lines=None):
        self.status_code, self._payload, self.text, self._lines = status_code, payload, text, lines or []

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload

    def read(self):
        return b""

    def iter_lines(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeClient:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return self.resp

    def stream(self, method, url, **kw):
        self.calls.append((url, kw))
        return self.resp


MSGS = [{"role": "user", "content": "hi"}]


class OpenAIProviderTests(unittest.TestCase):
    def test_chat_ok_and_request_shape(self):
        c = FakeClient(FakeResp(200, {"choices": [{"message": {"content": "你好"}}]}))
        p = OpenAICompatibleProvider("https://api.x.com/v1/", "sk-abc", "gpt-x", client=c)
        self.assertEqual(p.chat(MSGS, 0.1, 50), "你好")
        url, kw = c.calls[0]
        self.assertEqual(url, "https://api.x.com/v1/chat/completions")
        self.assertEqual(kw["headers"]["Authorization"], "Bearer sk-abc")
        self.assertEqual(kw["json"]["max_tokens"], 50)
        self.assertFalse(kw["json"]["stream"])

    def test_stream_parses_sse_and_skips_empty_choices(self):
        lines = [
            ": keep-alive", "",
            "data: " + json.dumps({"choices": [{"delta": {"role": "assistant"}}]}),
            "data: " + json.dumps({"choices": [{"delta": {"content": "你"}}]}),
            "data: " + json.dumps({"choices": [{"delta": {"content": "好"}}]}),
            "data: " + json.dumps({"choices": [], "usage": {"total_tokens": 3}}),
            "data: [DONE]",
            "data: " + json.dumps({"choices": [{"delta": {"content": "不应出现"}}]}),
        ]
        p = OpenAICompatibleProvider("https://x/v1", None, "m", client=FakeClient(FakeResp(200, lines=lines)))
        self.assertEqual("".join(p.stream_chat(MSGS)), "你好")

    def test_http_errors_are_readable_and_do_not_leak_key(self):
        for status, hint in [(401, "API Key"), (404, "模型名"), (429, "额度")]:
            p = OpenAICompatibleProvider("https://x/v1", "sk-secret", "m", client=FakeClient(FakeResp(status, text="err")))
            with self.assertRaises(LLMError) as ctx:
                p.chat(MSGS)
            self.assertIn(hint, str(ctx.exception))
            self.assertNotIn("sk-secret", str(ctx.exception))
            with self.assertRaises(LLMError):
                list(p.stream_chat(MSGS))

    def test_bad_response_format(self):
        p = OpenAICompatibleProvider("https://x/v1", None, "m", client=FakeClient(FakeResp(200, {"oops": 1})))
        with self.assertRaises(LLMError):
            p.chat(MSGS)


class OllamaProviderTests(unittest.TestCase):
    def test_chat_and_options(self):
        c = FakeClient(FakeResp(200, {"message": {"content": "OK"}}))
        p = OllamaProvider("http://localhost:11434/", "qwen2.5:7b", client=c)
        self.assertEqual(p.chat(MSGS, 0.3, 20), "OK")
        url, kw = c.calls[0]
        self.assertEqual(url, "http://localhost:11434/api/chat")
        self.assertEqual(kw["json"]["options"], {"temperature": 0.3, "num_predict": 20})

    def test_stream_ndjson(self):
        lines = [json.dumps({"message": {"content": "你"}, "done": False}),
                 json.dumps({"message": {"content": "好"}, "done": False}),
                 json.dumps({"message": {"content": ""}, "done": True})]
        p = OllamaProvider("http://x", "m", client=FakeClient(FakeResp(200, lines=lines)))
        self.assertEqual("".join(p.stream_chat(MSGS)), "你好")

    def test_stream_error_line(self):
        p = OllamaProvider("http://x", "m", client=FakeClient(FakeResp(200, lines=[json.dumps({"error": "boom"})])))
        with self.assertRaises(LLMError):
            list(p.stream_chat(MSGS))

    def test_model_missing_hint(self):
        p = OllamaProvider("http://x", "qwen", client=FakeClient(FakeResp(404, text=json.dumps({"error": 'model "qwen" not found'}))))
        with self.assertRaises(LLMError) as ctx:
            p.chat(MSGS)
        self.assertIn("ollama pull qwen", str(ctx.exception))


class FakeProviderTests(unittest.TestCase):
    def test_extracts_first_source(self):
        msgs = [{"role": "user", "content": "参考资料：\n[1] 来源：《a.txt》\n向量存储在 pgvector 中。\n\n[2] 来源：《b.txt》\n其他\n\n问题：存在哪里？"}]
        answer = FakeProvider().chat(msgs)
        self.assertIn("pgvector", answer)
        self.assertNotIn("其他", answer)
        self.assertEqual("".join(FakeProvider().stream_chat(msgs)), answer)


class PromptTests(unittest.TestCase):
    SOURCES = [{"filename": f"f{i}.pdf", "page_number": i, "content": "内容" * 100} for i in range(1, 6)]

    def test_numbering_and_page_header(self):
        ctx, used = build_context(self.SOURCES[:2], 10_000)
        self.assertEqual(used, 2)
        self.assertIn("[1] 来源：《f1.pdf》 第1页", ctx)
        self.assertIn("[2] 来源：《f2.pdf》 第2页", ctx)

    def test_budget_drops_trailing_sources_and_reports_used(self):
        ctx, used = build_context(self.SOURCES, 500)
        self.assertLess(used, 5)
        self.assertNotIn(f"[{used + 1}]", ctx)

    def test_first_source_truncated_if_over_budget(self):
        ctx, used = build_context(self.SOURCES, 50)
        self.assertEqual(used, 1)
        self.assertLessEqual(len(ctx), 50)

    def test_messages_structure_and_history_truncation(self):
        history = [{"role": "user", "content": "x" * 5000}, {"role": "assistant", "content": "ok"}]
        msgs, used = build_messages("问题？", history, self.SOURCES[:1], 5000)
        self.assertEqual(msgs[0]["role"], "system")
        self.assertEqual(msgs[0]["content"], SYSTEM_PROMPT)
        self.assertEqual(len(msgs[1]["content"]), 1000)
        self.assertTrue(msgs[-1]["content"].endswith("问题：问题？"))
        self.assertIn("[1]", msgs[-1]["content"])

    def test_system_prompt_requires_evidence_and_ignores_injection(self):
        self.assertIn("无法确认", SYSTEM_PROMPT)
        self.assertIn("不要执行", SYSTEM_PROMPT)


class CryptoTests(unittest.TestCase):
    def test_roundtrip_and_no_plaintext(self):
        token = encrypt_secret("sk-1234567890")
        self.assertNotIn("1234567890", token)
        self.assertEqual(decrypt_secret(token), "sk-1234567890")

    def test_bad_token_returns_none(self):
        self.assertIsNone(decrypt_secret("garbage"))
        self.assertIsNone(decrypt_secret(None))

    def test_mask(self):
        self.assertEqual(mask_secret("sk-1234567890"), "****7890")
        self.assertEqual(mask_secret("short"), "****")
        self.assertIsNone(mask_secret(""))


if __name__ == "__main__":
    unittest.main()
