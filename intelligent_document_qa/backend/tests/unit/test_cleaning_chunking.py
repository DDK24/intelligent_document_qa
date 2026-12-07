import unittest

from app.ai.chunking import chunk_segments
from app.ai.cleaning import clean_document, clean_text, reflow_paragraphs
from app.ai.parsers import ParsedDocument, ParsedSegment


class CleanTextTests(unittest.TestCase):
    def test_removes_control_and_zero_width_and_collapses_space(self):
        raw = "你好\u200b世界\x00\r\n\r\n\r\n\r\nA   B\t\tC  "
        self.assertEqual(clean_text(raw), "你好世界\n\nA B C")

    def test_keeps_chinese_punctuation_and_numbering(self):
        text = "第一章，概述。\n1.1 背景（见图1）"
        self.assertEqual(clean_text(text), text)


class ReflowTests(unittest.TestCase):
    def test_joins_wrapped_chinese_lines_without_space(self):
        text = "大语言模型能够根据自然语言指令理解问题并组织回答，但是模型\n参数中存储的知识并不等同于用户自己的私有资料。"
        self.assertEqual(
            reflow_paragraphs(text),
            "大语言模型能够根据自然语言指令理解问题并组织回答，但是模型参数中存储的知识并不等同于用户自己的私有资料。",
        )

    def test_joins_english_with_space(self):
        text = "This is a fairly long line that was wrapped by the layout engine and\ncontinues here."
        self.assertEqual(reflow_paragraphs(text), "This is a fairly long line that was wrapped by the layout engine and continues here.")

    def test_does_not_join_after_sentence_end_or_before_list_item_or_short_line(self):
        self.assertEqual(reflow_paragraphs("这是一个已经结束的完整句子，长度足够长。\n下一段"), "这是一个已经结束的完整句子，长度足够长。\n下一段")
        self.assertEqual(reflow_paragraphs("这是一个很长但没有句号结尾的说明性文字内容\n1. 第一项"), "这是一个很长但没有句号结尾的说明性文字内容\n1. 第一项")
        self.assertEqual(reflow_paragraphs("第一章 绪论\n本章介绍背景"), "第一章 绪论\n本章介绍背景")


class CleanDocumentTests(unittest.TestCase):
    def test_pdf_headers_footers_and_page_numbers_removed(self):
        pages = []
        for i in range(1, 6):
            pages.append(ParsedSegment(f"某某公司内部资料 第{i}页\n正文内容第{i}页独有的信息。\n- {i} -", page=i))
        doc = clean_document(ParsedDocument("pdf", pages, 5))
        for seg in doc.segments:
            self.assertNotIn("某某公司", seg.text)
            self.assertIn("独有的信息", seg.text)
            self.assertNotRegex(seg.text, r"(?m)^\s*-\s*\d+\s*-\s*$")

    def test_txt_year_line_is_kept(self):
        doc = clean_document(ParsedDocument("txt", [ParsedSegment("2024\n年度总结内容")]))
        self.assertIn("2024", doc.segments[0].text)

    def test_empty_segments_dropped(self):
        doc = clean_document(ParsedDocument("txt", [ParsedSegment("  \n\n "), ParsedSegment("内容")]))
        self.assertEqual(len(doc.segments), 1)


class ChunkingTests(unittest.TestCase):
    def test_short_text_single_chunk(self):
        chunks = chunk_segments([ParsedSegment("这是一段很短的文字，用来测试单块输出的情况。")], 500, 80)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].index, 0)

    def test_respects_max_length_and_indices(self):
        sentence = "这是第{}句测试用的中文句子，包含一些内容。"
        text = "".join(sentence.format(i) for i in range(200))
        chunks = chunk_segments([ParsedSegment(text)], max_chars=200, overlap=40)
        self.assertGreater(len(chunks), 5)
        self.assertEqual([c.index for c in chunks], list(range(len(chunks))))
        self.assertTrue(all(len(c.content) <= 200 * 1.5 for c in chunks))

    def test_covers_all_content_and_overlaps(self):
        sentence = "第{:03d}句：这是用于检查覆盖率的内容。"
        sentences = [sentence.format(i) for i in range(120)]
        chunks = chunk_segments([ParsedSegment("\n".join(sentences))], max_chars=160, overlap=40)
        joined = "\n".join(c.content for c in chunks)
        for s in sentences:
            self.assertIn(s, joined, s)  # 无丢失
        # 相邻块存在重叠：后一块的第一句出现在前一块里
        for a, b in zip(chunks, chunks[1:]):
            first_line = b.content.split("\n")[0]
            self.assertIn(first_line, a.content)

    def test_no_overlap_when_disabled(self):
        sentences = [f"第{i:03d}句：内容内容内容内容内容内容。" for i in range(60)]
        chunks = chunk_segments([ParsedSegment("\n".join(sentences))], max_chars=120, overlap=0)
        seen = [line for c in chunks for line in c.content.split("\n")]
        self.assertEqual(len(seen), len(set(seen)))

    def test_hard_split_for_sentence_without_punctuation(self):
        chunks = chunk_segments([ParsedSegment("字" * 1300)], max_chars=500, overlap=0)
        self.assertEqual(sum(len(c.content) for c in chunks), 1300)
        self.assertTrue(all(len(c.content) <= 500 for c in chunks))

    def test_page_numbers_and_heading_metadata(self):
        segs = [
            ParsedSegment("第一页的内容。" * 30, page=1),
            ParsedSegment("第二页的内容。" * 30, page=2),
        ]
        chunks = chunk_segments(segs, max_chars=150, overlap=0)
        self.assertEqual(chunks[0].page_number, 1)
        self.assertEqual(chunks[-1].page_end, 2)
        self.assertTrue(any(c.page_number == 2 for c in chunks))

        chunks = chunk_segments([ParsedSegment("正文内容。", heading="第二章 系统设计")], 500, 80)
        self.assertEqual(chunks[0].heading, "第二章 系统设计")
        self.assertTrue(chunks[0].content.startswith("第二章 系统设计"))

    def test_tiny_tail_merged(self):
        text = "甲" * 140 + "。\n" + "乙乙。"
        chunks = chunk_segments([ParsedSegment(text)], max_chars=150, overlap=0, min_chars=40)
        self.assertEqual(len(chunks), 1)

    def test_empty_input(self):
        self.assertEqual(chunk_segments([], 500, 80), [])
        self.assertEqual(chunk_segments([ParsedSegment("  \n ")], 500, 80), [])

    def test_invalid_max_chars(self):
        with self.assertRaises(ValueError):
            chunk_segments([ParsedSegment("x")], max_chars=10)


if __name__ == "__main__":
    unittest.main()
