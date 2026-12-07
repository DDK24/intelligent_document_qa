import unittest

from app.ai.fusion import rrf_fuse
from app.ai.tokenize import coverage, encode_token, query_terms, search_text_for, to_tsquery_string, tokenize


class TokenizeTests(unittest.TestCase):
    def test_chinese_bigrams_and_english_words(self):
        self.assertEqual(tokenize("向量检索"), ["向量", "量检", "检索"])
        self.assertEqual(tokenize("PostgreSQL 16 与 pgvector"), ["postgresql", "16", "pgvector"])
        self.assertEqual(tokenize("错误码 ERR-40417"), ["错误", "误码", "err", "40417"])

    def test_single_char_runs_and_symbols(self):
        self.assertEqual(tokenize("我 a b"), [])  # 单个汉字、单个英文字母都被忽略
        self.assertEqual(tokenize("，。！？"), [])
        self.assertEqual(tokenize(""), [])

    def test_encoding_is_pure_ascii_and_safe_for_tsquery(self):
        text = "向量检索'; DROP TABLE users; -- & | ! ( ) :*"
        encoded = search_text_for(text)
        self.assertTrue(encoded.isascii())
        for token in encoded.split():
            self.assertRegex(token, r"^[a-z0-9]+$")
        q = to_tsquery_string(query_terms(text))
        self.assertRegex(q, r"^[a-z0-9 |]+$")  # 只含字母数字、空格与 OR 符号

    def test_encode_is_injective_for_cjk(self):
        self.assertNotEqual(encode_token("向量"), encode_token("量向"))
        self.assertEqual(encode_token("abc"), "abc")
        self.assertTrue(encode_token("向量").startswith("x"))

    def test_query_terms_dedup_order_limit(self):
        self.assertEqual(query_terms("向量向量检索"), ["向量", "量向", "量检", "检索"])
        self.assertEqual(len(query_terms("甲乙丙丁戊己庚辛壬癸" * 10, limit=5)), 5)

    def test_coverage(self):
        terms = query_terms("向量检索")
        self.assertEqual(coverage(terms, "这里讲向量检索原理"), 1.0)
        self.assertAlmostEqual(coverage(terms, "只讲向量"), 1 / 3)
        self.assertEqual(coverage(terms, "完全无关的天气内容"), 0.0)
        self.assertEqual(coverage([], "任何"), 0.0)


class RrfTests(unittest.TestCase):
    def test_agreement_beats_single_list(self):
        fused = rrf_fuse([["a", "b", "c"], ["b", "d"]], k=60)
        self.assertEqual(fused[0][0], "b")  # 两路都命中
        self.assertEqual({k for k, _ in fused}, {"a", "b", "c", "d"})

    def test_scores_formula(self):
        fused = dict(rrf_fuse([["x"], ["x"]], k=60))
        self.assertAlmostEqual(fused["x"], 2 / 61)

    def test_empty_and_single(self):
        self.assertEqual(rrf_fuse([]), [])
        self.assertEqual(rrf_fuse([[], []]), [])
        self.assertEqual([k for k, _ in rrf_fuse([["a", "b"]])], ["a", "b"])

    def test_rank_order_inside_list_matters(self):
        fused = [k for k, _ in rrf_fuse([["a", "b"], ["c", "d"]])]
        self.assertEqual(fused[:2], ["a", "c"])  # 各自第一名并列时保持稳定顺序


if __name__ == "__main__":
    unittest.main()
