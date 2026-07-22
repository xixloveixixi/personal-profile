import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services.embedding import EMBEDDING_DIMS
from app.services.resume_store import ResumeStore, ResumeStoreError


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


class ResumeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.store = ResumeStore(root / "resumes", root / "vectors.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_saves_owner_scoped_file_and_vectors_without_returning_text(self):
        data = make_pdf("Go MySQL", "Message platform", "Failure compensation")

        saved = self.store.save(7, data, "candidate.pdf", chunk_size=35, overlap=5)

        current_path = Path(self.temp_dir.name) / "resumes" / "7" / "current.pdf"
        self.assertEqual(saved.storage_key, "resume/7/current.pdf")
        self.assertEqual(current_path.read_bytes(), data)
        self.assertNotIn("text", saved.as_dict())
        vectors = self.store.list_vectors(7, source_id=saved.source_id)
        self.assertGreater(len(vectors), 1)
        self.assertTrue(all(row["source_type"] == "resume_chunk" for row in vectors))
        self.assertTrue(all(len(json.loads(row["embedding_json"])) == EMBEDDING_DIMS for row in vectors))

    def test_replacement_removes_all_old_owner_vectors_and_preserves_other_owner(self):
        first = self.store.save(7, make_pdf("Old project", "Old skill"), "old.pdf")
        other = self.store.save(8, make_pdf("Other owner"), "other.pdf")

        replacement_data = make_pdf("New project", "New skill")
        replacement = self.store.save(7, replacement_data, "new.pdf")

        owner_vectors = self.store.list_vectors(7)
        other_vectors = self.store.list_vectors(8, source_id=other.source_id)
        self.assertTrue(owner_vectors)
        self.assertTrue(all(row["source_id"] == replacement.source_id for row in owner_vectors))
        self.assertFalse(self.store.list_vectors(7, source_id=first.source_id))
        self.assertTrue(other_vectors)
        self.assertEqual(
            (Path(self.temp_dir.name) / "resumes" / "7" / "current.pdf").read_bytes(),
            replacement_data,
        )
        self.assertEqual(
            (Path(self.temp_dir.name) / "resumes" / "8" / "current.pdf").read_bytes(),
            make_pdf("Other owner"),
        )

    def test_invalid_resume_does_not_replace_existing_state(self):
        original = make_pdf("Keep this resume")
        saved = self.store.save(7, original, "original.pdf")

        with self.assertRaises((ResumeStoreError, ValueError)):
            self.store.save(7, b"not a pdf", "replacement.pdf")

        self.assertEqual(
            (Path(self.temp_dir.name) / "resumes" / "7" / "current.pdf").read_bytes(),
            original,
        )
        self.assertTrue(self.store.list_vectors(7, source_id=saved.source_id))

    def test_vector_write_failure_restores_previous_file_and_vectors(self):
        original = make_pdf("Keep this resume")
        saved = self.store.save(7, original, "original.pdf")
        connection = self.store._connect()
        try:
            connection.execute(
                """
                CREATE TRIGGER fail_resume_vector_insert
                BEFORE INSERT ON memory_vectors
                BEGIN
                    SELECT RAISE(ABORT, 'forced vector failure');
                END
                """
            )
            connection.commit()
        finally:
            connection.close()

        with self.assertRaisesRegex(ResumeStoreError, "恢复旧文件"):
            self.store.save(7, make_pdf("Replacement resume"), "replacement.pdf")

        self.assertEqual(
            (Path(self.temp_dir.name) / "resumes" / "7" / "current.pdf").read_bytes(),
            original,
        )
        self.assertTrue(self.store.list_vectors(7, source_id=saved.source_id))


if __name__ == "__main__":
    unittest.main()
