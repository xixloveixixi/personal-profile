import json
import unittest

from app.services.elasticsearch_notion_index import (
    EMBEDDING_DIMS,
    ElasticsearchNotionIndexWriter,
    notion_index_mapping,
    stable_document_id,
    stable_parent_document_id,
)
from app.services.notion_retrieval import NotionKnowledgeChunk, NotionKnowledgeParent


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


def parent(page_id="page-1", owner_id=1, database_id="db-private"):
    return NotionKnowledgeParent(
        owner_id=owner_id,
        notion_database_id=database_id,
        page_id=page_id,
        title="消息平台重构",
        url="https://notion.so/page-1",
        last_edited_time="2026-07-20T00:00:00Z",
        content_hash="hash-1",
        parent_id=f"interview-notion-parent:{owner_id}:{database_id}:{page_id}:0:0",
        parent_index=0,
        parent_segment_index=0,
        content="完整的消息平台重构章节上下文",
        heading_path=("消息平台重构", "架构设计"),
        heading_path_text="消息平台重构 > 架构设计",
        section_title="架构设计",
        heading_level=2,
    )


def parent_child_chunk(parent_value=None):
    parent_value = parent_value or parent()
    return NotionKnowledgeChunk(
        owner_id=parent_value.owner_id,
        notion_database_id=parent_value.notion_database_id,
        page_id=parent_value.page_id,
        title=parent_value.title,
        url=parent_value.url,
        last_edited_time=parent_value.last_edited_time,
        content_hash=parent_value.content_hash,
        chunk_index=0,
        content="幂等和失败补偿",
        heading_path=parent_value.heading_path,
        heading_path_text=parent_value.heading_path_text,
        section_title=parent_value.section_title,
        heading_level=parent_value.heading_level,
        segment_index=0,
        chunking_version="parent-child-v1",
        parent_id=parent_value.parent_id,
        parent_index=parent_value.parent_index,
        parent_segment_index=parent_value.parent_segment_index,
    )


class FakeTransport:
    def __init__(self, bulk_response=None, delete_response=None, error=None):
        self.bulk_response = bulk_response or {"errors": False, "items": []}
        self.delete_response = delete_response or {"failures": []}
        self.error = error
        self.bulk_calls = []
        self.delete_calls = []
        self.events = []

    def bulk(self, *, index, body, headers):
        self.events.append("bulk")
        self.bulk_calls.append((index, body, headers))
        if self.error:
            raise self.error
        return self.bulk_response

    def delete_by_query(self, *, index, body, headers):
        self.events.append("delete")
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

    def test_v2_mapping_and_parent_child_bulk_contract(self):
        properties = notion_index_mapping()["mappings"]["properties"]
        for field in (
            "doc_kind",
            "parent_id",
            "parent_index",
            "parent_segment_index",
            "heading_path",
            "heading_path_text",
            "section_title",
            "heading_level",
            "search_text",
        ):
            self.assertIn(field, properties)
        self.assertEqual(properties["embedding"]["dims"], EMBEDDING_DIMS)
        self.assertEqual(properties["embedding"]["similarity"], "cosine")

        full_parent = parent()
        child = parent_child_chunk(full_parent)
        transport = FakeTransport(
            bulk_response={"errors": False, "items": [{"index": {}}, {"index": {}}]}
        )
        writer = ElasticsearchNotionIndexWriter(
            owner_id=1,
            notion_database_id="db-private",
            transport=transport,
            index_alias="private_notion_chunks_v2",
            index_version="v2",
        )
        result = writer.write([child], parents=[full_parent], embeddings=[[0.0] * EMBEDDING_DIMS])

        self.assertEqual(result.indexed_count, 2)
        self.assertEqual(stable_parent_document_id(full_parent), full_parent.parent_id)
        lines = [json.loads(line) for line in transport.bulk_calls[0][1].splitlines()]
        parent_document = lines[1]
        child_document = lines[3]
        self.assertEqual(parent_document["doc_kind"], "parent")
        self.assertNotIn("embedding", parent_document)
        self.assertEqual(child_document["doc_kind"], "child")
        self.assertEqual(child_document["search_text"], "消息平台重构 > 架构设计\n幂等和失败补偿")
        self.assertEqual(len(child_document["embedding"]), EMBEDDING_DIMS)

    def test_bulk_precedes_stale_cleanup_and_excludes_new_documents(self):
        transport = FakeTransport(bulk_response={"errors": False, "items": [{"index": {}}]})
        self.writer(transport).write([chunk()], deleted_page_ids=["page-deleted"])

        self.assertEqual(len(transport.delete_calls), 1)
        self.assertEqual(len(transport.bulk_calls), 1)
        self.assertEqual(transport.events, ["bulk", "delete"])
        filters = transport.delete_calls[0][1]["query"]["bool"]["filter"]
        self.assertIn({"term": {"owner_id": "1"}}, filters)
        self.assertIn({"term": {"notion_database_id": "db-private"}}, filters)
        self.assertIn({"terms": {"notion_page_id": ["page-1", "page-deleted"]}}, filters)
        self.assertEqual(
            transport.delete_calls[0][1]["query"]["bool"]["must_not"],
            [{"ids": {"values": ["interview-notion:1:db-private:page-1:0"]}}],
        )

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
        delete_after_bulk_failure = FakeTransport(
            bulk_response={"errors": True, "items": []}
        )
        with self.assertRaises(RuntimeError):
            self.writer(delete_after_bulk_failure).write([chunk()])
        self.assertEqual(delete_after_bulk_failure.delete_calls, [])
        with self.assertRaises(RuntimeError):
            self.writer(FakeTransport(error=RuntimeError("down"))).write([chunk()])

    def test_v2_bulk_writes_parent_and_child_without_parent_embedding(self):
        parent_value = parent()
        child = parent_child_chunk(parent_value)
        transport = FakeTransport(
            bulk_response={"errors": False, "items": [{"index": {}}, {"index": {}}]}
        )
        writer = ElasticsearchNotionIndexWriter(
            owner_id=1,
            notion_database_id="db-private",
            transport=transport,
            index_alias="private_notion_chunks_v2",
            index_version="v2",
        )

        result = writer.write(
            [child],
            parents=[parent_value],
            embeddings=[[0.0] * EMBEDDING_DIMS],
        )

        parent_id = stable_parent_document_id(parent_value)
        child_id = stable_document_id(child)
        self.assertEqual(result.indexed_count, 2)
        self.assertEqual(result.document_ids, (parent_id, child_id))
        index, body, _ = transport.bulk_calls[0]
        self.assertEqual(index, "private_notion_chunks_v2")
        lines = [json.loads(line) for line in body.splitlines()]
        parent_document = lines[1]
        child_document = lines[3]
        self.assertEqual(parent_document["doc_kind"], "parent")
        self.assertNotIn("embedding", parent_document)
        self.assertEqual(parent_document["parent_id"], parent_id)
        self.assertEqual(child_document["doc_kind"], "child")
        self.assertEqual(child_document["parent_id"], parent_id)
        self.assertEqual(child_document["search_text"], "消息平台重构 > 架构设计\n幂等和失败补偿")
        self.assertEqual(len(child_document["embedding"]), EMBEDDING_DIMS)

    def test_parent_child_documents_cannot_be_written_to_v1(self):
        with self.assertRaisesRegex(ValueError, "index_version=v2"):
            self.writer().write([parent_child_chunk()], parents=[parent()])

        with self.assertRaisesRegex(ValueError, "parent_id is missing"):
            ElasticsearchNotionIndexWriter(
                owner_id=1,
                notion_database_id="db-private",
                transport=FakeTransport(),
                index_alias="private_notion_chunks_v2",
                index_version="v2",
            ).write(
                [parent_child_chunk(parent())],
                parents=[parent(page_id="other-page")],
            )


if __name__ == "__main__":
    unittest.main()
