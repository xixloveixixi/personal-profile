import unittest
from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services.resume_processor import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    MAX_RESUME_SIZE,
    ResumeProcessorError,
    chunk_resume_text,
    process_resume_pdf,
)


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


class ResumeProcessorTests(unittest.TestCase):
    def test_rejects_non_pdf_extension(self) -> None:
        with self.assertRaisesRegex(ResumeProcessorError, "PDF"):
            process_resume_pdf(b"%PDF-1.7", "resume.txt")

    def test_rejects_oversized_file(self) -> None:
        with self.assertRaisesRegex(ResumeProcessorError, "20 MB"):
            process_resume_pdf(b"%PDF-" + b"x" * MAX_RESUME_SIZE, "resume.pdf")

    def test_rejects_fake_pdf_signature(self) -> None:
        with self.assertRaisesRegex(ResumeProcessorError, "文件头"):
            process_resume_pdf(b"not a pdf", "resume.pdf")

    def test_rejects_pdf_without_text_layer(self) -> None:
        with self.assertRaisesRegex(ResumeProcessorError, "扫描"):
            process_resume_pdf(make_pdf(), "resume.pdf")

    def test_extracts_pdf_and_returns_metadata(self) -> None:
        data = make_pdf("Go MySQL", "Message platform")
        result = process_resume_pdf(data, "resume.PDF")
        self.assertEqual(result["filename"], "resume.PDF")
        self.assertEqual(result["sizeBytes"], len(data))
        self.assertIn("Message platform", result["text"])
        self.assertEqual(result["chunks"][0]["chunkIndex"], 0)

    def test_chunk_size_and_overlap_are_stable(self) -> None:
        text = "".join(f"段落 {index}：" + ("甲" * 120) + "\n" for index in range(20))
        chunks = chunk_resume_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= DEFAULT_CHUNK_SIZE for chunk in chunks))
        self.assertTrue(
            any(
                chunks[index][-DEFAULT_CHUNK_OVERLAP:] in chunks[index + 1]
                for index in range(len(chunks) - 1)
            )
        )

    def test_supports_unicode_text(self) -> None:
        chunks = chunk_resume_text("后端工程师\nGo、MySQL、Notion", chunk_size=12, overlap=3)
        self.assertTrue(chunks)
        self.assertIn("后端", "".join(chunks))


if __name__ == "__main__":
    unittest.main()
