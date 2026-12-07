import importlib.util
import tempfile
import unittest
from pathlib import Path

from app.ai.parsers import ParseError, parse_file
from app.services.storage import UploadRejected, check_magic, get_extension, sanitize_filename
from tests.unit.helpers import make_docx, make_docx_with_table, make_pdf, make_zip_bytes

HAS_DOCX = importlib.util.find_spec("docx") is not None
HAS_PDF = importlib.util.find_spec("pypdf") is not None or importlib.util.find_spec("fitz") is not None


class ParserBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name: str, data: bytes) -> Path:
        path = self.dir / name
        path.write_bytes(data)
        return path


class TextParserTests(ParserBase):
    def test_txt_utf8_and_bom(self):
        p = self.write("a.txt", "\ufeff你好，世界".encode("utf-8"))
        doc = parse_file(p, ".txt")
        self.assertEqual(doc.segments[0].text, "你好，世界")

    def test_txt_gbk(self):
        p = self.write("a.txt", "中文编码测试内容".encode("gb18030"))
        self.assertEqual(parse_file(p, ".txt").segments[0].text, "中文编码测试内容")

    def test_txt_binary_rejected(self):
        p = self.write("a.txt", b"abc\x00\x01\x02def")
        with self.assertRaises(ParseError):
            parse_file(p, ".txt")

    def test_empty_content_rejected(self):
        p = self.write("a.txt", b"   \n\n  ")
        with self.assertRaises(ParseError) as ctx:
            parse_file(p, ".txt")
        self.assertIn("为空", str(ctx.exception))

    def test_markdown_sections_and_fence(self):
        md = "# 总览\n介绍文字\n## 安装\n步骤一\n```\n# 这不是标题\n```\n## 使用\n用法说明\n"
        doc = parse_file(self.write("a.md", md.encode()), ".md")
        headings = [s.heading for s in doc.segments]
        self.assertEqual(headings, ["总览", "安装", "使用"])
        self.assertIn("# 这不是标题", doc.segments[1].text)

    def test_unsupported_extension(self):
        with self.assertRaises(ParseError):
            parse_file(self.write("a.exe", b"x"), ".exe")


@unittest.skipUnless(HAS_DOCX, "需要 python-docx")
class DocxParserTests(ParserBase):
    def test_headings_become_sections(self):
        data = make_docx([("Heading 1", "第一章"), ("Normal", "第一章正文"), ("Heading 1", "第二章"), ("Normal", "第二章正文")])
        doc = parse_file(self.write("a.docx", data), ".docx")
        self.assertEqual([s.heading for s in doc.segments], ["第一章", "第二章"])
        self.assertIn("第一章正文", doc.segments[0].text)

    def test_tables_extracted_in_order(self):
        doc = parse_file(self.write("t.docx", make_docx_with_table()), ".docx")
        self.assertEqual(len(doc.segments), 2)
        self.assertIn("吞吐量 | 120", doc.segments[0].text)
        self.assertIn("概述段落", doc.segments[0].text)
        self.assertIn("设计段落", doc.segments[1].text)

    def test_corrupt_docx_gives_parse_error(self):
        with self.assertRaises(ParseError):
            parse_file(self.write("bad.docx", b"PK\x03\x04garbage"), ".docx")


@unittest.skipUnless(HAS_PDF, "需要 pypdf 或 PyMuPDF")
class PdfParserTests(ParserBase):
    def test_pages_and_text(self):
        data = make_pdf(["Hello first page", "Second page here"])
        doc = parse_file(self.write("a.pdf", data), ".pdf")
        self.assertEqual(doc.page_count, 2)
        self.assertEqual([s.page for s in doc.segments], [1, 2])
        self.assertIn("Hello first page", doc.segments[0].text)
        self.assertIn("Second page here", doc.segments[1].text)

    def test_corrupt_pdf_gives_parse_error(self):
        with self.assertRaises(ParseError):
            parse_file(self.write("bad.pdf", b"%PDF-1.4\nthis is not a real pdf"), ".pdf")

    def test_pdf_without_text_mentions_ocr(self):
        data = make_pdf([""])
        with self.assertRaises(ParseError) as ctx:
            parse_file(self.write("blank.pdf", data), ".pdf")
        self.assertIn("OCR", str(ctx.exception))


class StorageHelperTests(ParserBase):
    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename("../../etc/passwd"), "passwd")
        self.assertEqual(sanitize_filename("C:\\Users\\x\\报告.docx"), "报告.docx")
        self.assertEqual(sanitize_filename("a\x00b\n.txt"), "ab.txt")
        self.assertEqual(sanitize_filename(""), "unnamed")
        self.assertEqual(sanitize_filename(None), "unnamed")
        self.assertEqual(sanitize_filename("..."), "unnamed")
        self.assertLessEqual(len(sanitize_filename("a" * 400 + ".pdf")), 255)
        self.assertTrue(sanitize_filename("a" * 400 + ".pdf").endswith(".pdf"))

    def test_get_extension(self):
        self.assertEqual(get_extension("A.PDF"), ".pdf")
        self.assertEqual(get_extension("noext"), "")
        self.assertEqual(get_extension("a.tar.gz"), ".gz")

    def test_magic_checks(self):
        pdf = self.write("a.pdf", make_pdf(["x"]))
        check_magic(pdf, ".pdf")
        with self.assertRaises(UploadRejected):
            check_magic(self.write("fake.pdf", b"MZ\x90\x00 executable"), ".pdf")
        with self.assertRaises(UploadRejected):
            check_magic(self.write("fake.docx", b"just text"), ".docx")
        check_magic(self.write("ok.docx", make_zip_bytes()), ".docx")
        with self.assertRaises(UploadRejected):
            check_magic(self.write("bin.txt", b"abc\x00def"), ".txt")


if __name__ == "__main__":
    unittest.main()
