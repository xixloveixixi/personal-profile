import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services.interview_parser import (
    InterviewParserError,
    MAX_FILE_SIZE,
    parse_interview_material,
    parse_uploaded_material,
    temporary_material,
)
from app.services.interview_llm import DeepSeekInterviewLLMParser, try_llm_parse


def make_docx(*paragraphs: str) -> bytes:
    body = "".join(
        f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>" for paragraph in paragraphs
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    ).encode()
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    ).encode()
    output = BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("word/document.xml", document_xml)
    return output.getvalue()


def make_pdf(*lines: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    content = "BT\n/F1 12 Tf\n72 720 Td\n"
    for index, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if index:
            content += "0 -20 Td\n"
        content += f"({escaped}) Tj\n"
    content += "ET\n"
    stream = DecodedStreamObject()
    stream.set_data(content.encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class InterviewParserTests(unittest.TestCase):
    def setUp(self) -> None:
        class OfflineParser:
            def parse(self, text):
                raise RuntimeError("offline parser test")

        self._llm_patch = patch(
            "app.services.interview_llm.build_interview_llm_parser",
            return_value=OfflineParser(),
        )
        self._llm_patch.start()

    def tearDown(self) -> None:
        self._llm_patch.stop()

    def test_parse_txt_question_answer(self) -> None:
        result = parse_interview_material(
            b"Question: What is idempotency?\nAnswer: It prevents duplicate effects.",
            "answers.txt",
            "text/plain",
        )
        self.assertEqual(
            result["questions"],
            [
                {
                    "question": "What is idempotency?",
                    "answer": "It prevents duplicate effects.",
                    "sortOrder": 1,
                }
            ],
        )

    def test_parse_markdown_headings_and_chinese_labels(self) -> None:
        result = parse_interview_material(
            "## 1. 如何处理重复消费？\n通过业务唯一键幂等。\n问题：如何验证？\n回答：用重复消息测试。".encode(),
            "answers.md",
            "text/markdown; charset=utf-8",
        )
        self.assertEqual(len(result["questions"]), 2)
        self.assertEqual(result["questions"][0]["sortOrder"], 1)

    def test_parse_docx_paragraphs(self) -> None:
        result = parse_interview_material(
            make_docx("Q: Why?", "A: Because it is testable."),
            "answers.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.assertEqual(result["questions"][0]["question"], "Why?")

    def test_parse_pdf_question_answer(self) -> None:
        result = parse_interview_material(
            make_pdf("Question: What is idempotency?", "Answer: It prevents duplicate effects."),
            "answers.PDF",
            "application/pdf",
        )
        self.assertEqual(result["questions"][0]["question"], "What is idempotency?")
        self.assertEqual(result["questions"][0]["answer"], "It prevents duplicate effects.")

    def test_reject_unsupported_extensions(self) -> None:
        for filename in ("answers.doc", "answers.docm"):
            with self.subTest(filename=filename):
                with self.assertRaises(InterviewParserError):
                    parse_interview_material(b"Question: x\nAnswer: y", filename)

    def test_reject_fake_or_malformed_pdf(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "签名"):
            parse_interview_material(b"not a pdf", "answers.pdf", "application/pdf")
        with self.assertRaisesRegex(InterviewParserError, "无法解析"):
            parse_interview_material(b"%PDF-1.7\nnot a complete PDF", "answers.pdf", "application/pdf")

    def test_reject_pdf_without_text_layer(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "可复制文字"):
            parse_interview_material(make_pdf(), "scan.pdf", "application/pdf")

    def test_reject_fake_docx_signature(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "签名"):
            parse_interview_material(b"Question: x\nAnswer: y", "answers.docx")

    def test_reject_mismatched_mime_and_oversized_file(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "MIME"):
            parse_interview_material(b"Question: x\nAnswer: y", "answers.txt", "application/pdf")
        with self.assertRaisesRegex(InterviewParserError, "10 MB"):
            parse_interview_material(b"x" * (MAX_FILE_SIZE + 1), "answers.txt")
        with self.assertRaisesRegex(InterviewParserError, "MIME"):
            parse_interview_material(make_pdf("Question: x", "Answer: y"), "answers.pdf", "text/plain")
        with self.assertRaisesRegex(InterviewParserError, "10 MB"):
            parse_interview_material(b"x" * (MAX_FILE_SIZE + 1), "answers.pdf", "application/pdf")

    def test_reject_empty_questions(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "未识别"):
            parse_interview_material(
                "这是一段没有问答结构的文本".encode(), "answers.txt"
            )

    def test_temporary_material_is_removed_on_exception(self) -> None:
        captured: list[Path] = []
        with self.assertRaises(RuntimeError):
            with temporary_material(b"data", "answers.txt") as path:
                captured.append(path)
                self.assertTrue(path.exists())
                raise RuntimeError("synthetic failure")
        self.assertTrue(captured)
        self.assertFalse(captured[0].exists())

    def test_uploaded_material_uses_cleanup_boundary(self) -> None:
        result = parse_uploaded_material(b"Q: x\nA: y", "answers.txt")
        self.assertEqual(result["questions"][0]["answer"], "y")

    def test_llm_parser_accepts_structured_json(self) -> None:
        class FakeResponse:
            content = '{"questions":[{"sortOrder":1,"question":"为什么用幂等键？","answer":"避免重复副作用。"}]}'

        class FakeLLM:
            def invoke(self, messages):
                self.messages = messages
                return FakeResponse()

        parser = DeepSeekInterviewLLMParser(llm=FakeLLM())
        result = parser.parse("面试官：为什么用幂等键？候选人：避免重复副作用。")
        self.assertEqual(result[0]["question"], "为什么用幂等键？")

    def test_llm_parser_failure_returns_none_for_fallback(self) -> None:
        class FailingParser:
            def parse(self, text):
                raise ValueError("invalid json")

        self.assertIsNone(try_llm_parse("free text", FailingParser()))

    def test_upload_parser_uses_llm_result_before_deterministic_parser(self) -> None:
        class FakeParser:
            def parse(self, text):
                return [{"sortOrder": 1, "question": "自由问题", "answer": "自由回答"}]

        result = parse_interview_material(
            b"Q: deterministic\nA: fallback",
            "answers.txt",
            llm_parser=FakeParser(),
        )
        self.assertEqual(result["questions"][0]["question"], "自由问题")


if __name__ == "__main__":
    unittest.main()
