import unittest
import zipfile
from io import BytesIO
from pathlib import Path

from app.services.interview_parser import (
    InterviewParserError,
    MAX_FILE_SIZE,
    parse_interview_material,
    parse_uploaded_material,
    temporary_material,
)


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


class InterviewParserTests(unittest.TestCase):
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

    def test_reject_unsupported_extensions(self) -> None:
        for filename in ("answers.doc", "answers.docm", "answers.pdf"):
            with self.subTest(filename=filename):
                with self.assertRaises(InterviewParserError):
                    parse_interview_material(b"Question: x\nAnswer: y", filename)

    def test_reject_fake_docx_signature(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "签名"):
            parse_interview_material(b"Question: x\nAnswer: y", "answers.docx")

    def test_reject_mismatched_mime_and_oversized_file(self) -> None:
        with self.assertRaisesRegex(InterviewParserError, "MIME"):
            parse_interview_material(b"Question: x\nAnswer: y", "answers.txt", "application/pdf")
        with self.assertRaisesRegex(InterviewParserError, "10 MB"):
            parse_interview_material(b"x" * (MAX_FILE_SIZE + 1), "answers.txt")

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


if __name__ == "__main__":
    unittest.main()
