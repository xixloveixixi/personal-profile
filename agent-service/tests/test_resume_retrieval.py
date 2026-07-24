import json
import tempfile
import unittest
from pathlib import Path

from app.services.embedding import EMBEDDING_DIMS
from app.services.resume_retrieval import ResumeRetriever
from app.services.resume_store import ResumeStore


def vector(index: int, value: float = 1.0) -> list[float]:
    values = [0.0] * EMBEDDING_DIMS
    values[index] = value
    return values


class ResumeRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.store = ResumeStore(root / "resumes", root / "vectors.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def insert_row(self, *, owner_id, source_id, chunk_index, content, embedding):
        connection = self.store._connect()
        try:
            connection.execute(
                """
                INSERT INTO memory_vectors
                (id, owner_id, source_type, source_id, chunk_index, content,
                 embedding_json, metadata_json, created_at, updated_at)
                VALUES (?, ?, 'resume_chunk', ?, ?, ?, ?, '{}', ?, ?)
                """,
                (
                    f"{owner_id}:{source_id}:{chunk_index}",
                    owner_id,
                    source_id,
                    chunk_index,
                    content,
                    json.dumps(embedding),
                    f"2026-07-21T00:00:{chunk_index:02d}Z",
                    f"2026-07-21T00:00:{chunk_index:02d}Z",
                ),
            )
            connection.commit()
        finally:
            connection.close()

    def test_search_is_owner_scoped_and_returns_top_k_in_stable_order(self):
        self.insert_row(
            owner_id=7,
            source_id="current",
            chunk_index=1,
            content="项目 B",
            embedding=vector(1),
        )
        self.insert_row(
            owner_id=7,
            source_id="current",
            chunk_index=0,
            content="项目 A",
            embedding=vector(0),
        )
        self.insert_row(
            owner_id=8,
            source_id="other",
            chunk_index=0,
            content="其他用户的简历",
            embedding=vector(0),
        )

        retriever = ResumeRetriever(self.store)
        result = retriever.search(
            owner_id=7,
            query="消息系统",
            query_embedding=vector(0),
            top_k=1,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual(len(result.chunks), 1)
        self.assertEqual(result.chunks[0].content, "项目 A")
        self.assertEqual(result.chunks[0].source_key, "resume:current:0")
        self.assertEqual(result.chunks[0].metadata, {"sourceKey": "resume:current:0"})
        self.assertNotIn("其他用户", result.chunks[0].content)

        wrong_owner = retriever.search(
            owner_id=9,
            query="消息系统",
            query_embedding=vector(0),
        )
        self.assertEqual(wrong_owner.status, "no_match")

    def test_current_source_selection_does_not_mix_legacy_source(self):
        self.insert_row(
            owner_id=7,
            source_id="old",
            chunk_index=0,
            content="旧简历内容",
            embedding=vector(0),
        )
        self.insert_row(
            owner_id=7,
            source_id="new",
            chunk_index=0,
            content="新简历内容",
            embedding=vector(1),
        )
        connection = self.store._connect()
        try:
            connection.execute(
                "UPDATE memory_vectors SET updated_at = ? WHERE source_id = 'new'",
                ("2026-07-21T01:00:00Z",),
            )
            connection.commit()
        finally:
            connection.close()

        result = ResumeRetriever(self.store).search(
            owner_id=7,
            query="最新经历",
            query_embedding=vector(0),
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual({chunk.source_id for chunk in result.chunks}, {"new"})
        self.assertEqual(result.chunks[0].content, "新简历内容")

    def test_lexical_and_vector_candidates_are_fused_by_rank(self):
        self.insert_row(
            owner_id=7,
            source_id="current",
            chunk_index=0,
            content="Kafka 消息平台项目",
            embedding=vector(0),
        )
        self.insert_row(
            owner_id=7,
            source_id="current",
            chunk_index=1,
            content="数据库事务治理",
            embedding=vector(1),
        )

        result = ResumeRetriever(self.store).search(
            owner_id=7,
            query="Kafka 消息",
            query_embedding=vector(1),
            top_k=2,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual([chunk.chunk_index for chunk in result.chunks], [0, 1])
        self.assertGreater(result.chunks[0].score, result.chunks[1].score)
        self.assertGreater(result.chunks[1].score, 0)

    def test_empty_store_and_invalid_vectors_fail_closed(self):
        retriever = ResumeRetriever(self.store)
        empty = retriever.search(
            owner_id=7,
            query="任何问题",
            query_embedding=vector(0),
        )
        self.assertEqual(empty.status, "no_match")
        self.assertEqual(empty.reason, "resume_not_uploaded")

        self.insert_row(
            owner_id=7,
            source_id="broken",
            chunk_index=0,
            content="坏向量",
            embedding=[0.0] * EMBEDDING_DIMS,
        )
        invalid = retriever.search(
            owner_id=7,
            query="任何问题",
            query_embedding=vector(0),
        )
        self.assertEqual(invalid.status, "unavailable")
        self.assertEqual(invalid.reason, "invalid_resume_vector")


if __name__ == "__main__":
    unittest.main()
