import json
import unittest

from app.services.elasticsearch_notion_index import (
    EMBEDDING_DIMS,
    ElasticsearchNotionIndexWriter,
    stable_document_id,
)
from app.services.notion_retrieval import NotionKnowledgeChunk


def chunk(page_id="page-1", chunk_index=0, owner_id=1, database_id="db-private", content="消息平台"):
    return NotionKnowledgeChunk(
        owner_id=owner_id,
        notion_database_id=database_id,
        page_id=page_id,
        title="消息平台重构",
        url="https://notion.so/page-1",
        last_edited_time="2026-07-20T00:00:00Z",
        content_hash="hash-1",
        chunk_index=chunk_index,
        content=content,
    )


class FakeTransport:
    def __init__(self, bulk_response=None, delete_response=None, error=None):
        self.bulk_response = bulk_response or {"errors": False, "items": []}
        self.delete_response = delete_response or {"failures": []}
        self.error = error
        self.bulk_calls = []
        self.delete_calls = []

    def bulk(self, *, index, body, headers):
        self.bulk_calls.append((index, body, headers))
        if self.error:
            raise self.error
        return self.bulk_response

    def delete_by_query(self, *, index, body, headers):
        self.delete_calls.append((index, body, headers))
        if self.error:
            raise self.error
        return self.delete_response


class ElasticsearchNotionIndexTests(unittest.TestCase):
    def writer(self, transport=None):
        return ElasticsearchNotionIndexWriter(
            owner_id=1,
            notion_database_id="db-private",
            transport=transport or FakeTransport(),
        )

    def test_stable_id_and_bulk_document_are_private_and_deterministic(self):
        item = chunk()
        transport = FakeTransport(bulk_response={"errors": False, "items": [{"index": {}}]})
        result = self.writer(transport).write([item])

        self.assertEqual(stable_document_id(item), "interview-notion:1:db-private:page-1:0")
        self.assertEqual(result.document_ids, ("interview-notion:1:db-private:page-1:0",))
        index, body, headers = transport.bulk_calls[0]
        lines = [json.loads(line) for line in body.splitlines()]
        self.assertEqual(index, "private_notion_chunks_current")
        self.assertEqual(headers["Content-Type"], "application/x-ndjson")
        self.assertEqual(lines[0]["index"]["_id"], result.document_ids[0])
        self.assertEqual(lines[0]["index"]["_index"], index)
        self.assertEqual(lines[1]["owner_id"], "1")
        self.assertEqual(lines[1]["notion_page_id"], "page-1")
        self.assertEqual(lines[1]["text"], "消息平台")

    def test_delete_scope_precedes_bulk_and_includes_owner_database_page(self):
        transport = FakeTransport(bulk_response={"errors": False, "items": [{"index": {}}]})
        self.writer(transport).write([chunk()], deleted_page_ids=["page-deleted"])

        self.assertEqual(len(transport.delete_calls), 1)
        self.assertEqual(len(transport.bulk_calls), 1)
        filters = transport.delete_calls[0][1]["query"]["bool"]["filter"]
        self.assertIn({"term": {"owner_id": "1"}}, filters)
        self.assertIn({"term": {"notion_database_id": "db-private"}}, filters)
        self.assertIn({"terms": {"notion_page_id": ["page-1", "page-deleted"]}}, filters)

    def test_embedding_is_optional_but_must_have_fixed_dimensions(self):
        transport = FakeTransport(bulk_response={"errors": False, "items": [{"index": {}}]})
        vector = [0.0] * EMBEDDING_DIMS
        self.writer(transport).write([chunk()], embeddings=[vector])
        document = json.loads(transport.bulk_calls[0][1].splitlines()[1])
        self.assertEqual(len(document["embedding"]), EMBEDDING_DIMS)

        with self.assertRaises(ValueError):
            self.writer().write([chunk()], embeddings=[[0.0]])

        invalid_transport = FakeTransport()
        with self.assertRaises(ValueError):
            self.writer(invalid_transport).write([chunk()], embeddings=[[0.0]])
        self.assertEqual(invalid_transport.delete_calls, [])

    def test_delete_only_does_not_send_empty_bulk(self):
        transport = FakeTransport()
        result = self.writer(transport).write(deleted_page_ids=["page-deleted"])

        self.assertEqual(result.indexed_count, 0)
        self.assertEqual(result.deleted_page_ids, ("page-deleted",))
        self.assertEqual(transport.bulk_calls, [])
        self.assertEqual(len(transport.delete_calls), 1)

    def test_rejects_scope_mismatch_duplicate_and_invalid_inputs(self):
        with self.assertRaises(ValueError):
            self.writer().write([chunk(owner_id=2)])
        with self.assertRaises(ValueError):
            self.writer().write([chunk(), chunk()])
        with self.assertRaises(ValueError):
            self.writer().write([chunk()], deleted_page_ids=[""])
        with self.assertRaises(ValueError):
            stable_document_id(chunk(chunk_index=-1))

    def test_delete_and_bulk_failures_are_not_reported_as_success(self):
        with self.assertRaises(RuntimeError):
            self.writer(FakeTransport(delete_response={"failures": [{"reason": "conflict"}]})).write([chunk()])
        with self.assertRaises(RuntimeError):
            self.writer(FakeTransport(bulk_response={"errors": True, "items": []})).write([chunk()])
        with self.assertRaises(RuntimeError):
            self.writer(FakeTransport(error=RuntimeError("down"))).write([chunk()])


if __name__ == "__main__":
    unittest.main()
