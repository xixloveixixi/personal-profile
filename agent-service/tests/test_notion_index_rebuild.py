import json
import unittest

from app.services.embedding import LocalDeterministicEmbeddingProvider
from app.services.notion_index_rebuild import (
    NotionIndexRebuildError,
    rebuild_private_notion_index_v1_eval,
    rebuild_private_notion_index_v2,
)
from app.services.notion_retrieval import (
    NotionBlock,
    NotionPageFetchResult,
    NotionPageRecord,
)


def page(*, owner_id=1, database_id="db-private", page_id="page-1"):
    return NotionPageRecord(
        owner_id=owner_id,
        notion_database_id=database_id,
        page_id=page_id,
        title="产品手册",
        url=f"https://notion.so/{page_id}",
        last_edited_time="2026-07-26T00:00:00Z",
        content="退款申请需要工作日",
        content_hash="hash-1",
        blocks=(
            NotionBlock("heading", "heading_1", "退款政策"),
            NotionBlock("paragraph", "paragraph", "退款申请需要工作日"),
        ),
    )


class FakeSource:
    def __init__(self, pages):
        self.pages = tuple(pages)
        self.calls = 0

    def fetch_pages(self, *, owner_id, notion_database_id):
        self.calls += 1
        return NotionPageFetchResult.available(self.pages)


class FakeTransport:
    def __init__(self, documents=()):
        self.documents = {document["_id"]: dict(document["_source"]) for document in documents}
        self.deleted_queries = []

    @staticmethod
    def _filters(body):
        query = body.get("query", {})
        bool_query = query.get("bool", {}) if isinstance(query, dict) else {}
        return bool_query.get("filter", [])

    def _matches(self, source, filters):
        for item in filters:
            if "term" in item:
                field, expected = next(iter(item["term"].items()))
                if str(source.get(field)) != str(expected):
                    return False
            if "exists" in item and item["exists"]["field"] not in source:
                return False
        return True

    def search(self, *, index, body, headers):
        filters = self._filters(body)
        matched = [source for source in self.documents.values() if self._matches(source, filters)]
        total = len(matched)
        if body.get("size") == 0:
            return {"hits": {"total": {"value": total, "relation": "eq"}, "hits": []}}
        fields = body.get("_source", [])
        hits = []
        for index, source in enumerate(sorted(matched, key=lambda item: str(item.get("parent_id", "")))):
            selected = {field: source[field] for field in fields if field in source}
            hits.append({"_id": str(index), "_source": selected})
        return {"hits": {"total": {"value": total, "relation": "eq"}, "hits": hits}}

    def delete_by_query(self, *, index, body, headers):
        filters = self._filters(body)
        bool_query = body.get("query", {}).get("bool", {})
        must_not = bool_query.get("must_not", []) if isinstance(bool_query, dict) else []
        excluded_ids = {
            value
            for item in must_not
            if isinstance(item, dict) and isinstance(item.get("ids"), dict)
            for value in item["ids"].get("values", [])
        }
        self.deleted_queries.append(body)
        self.documents = {
            document_id: source
            for document_id, source in self.documents.items()
            if document_id in excluded_ids or not self._matches(source, filters)
        }
        return {"timed_out": False, "failures": []}

    def bulk(self, *, index, body, headers):
        lines = [json.loads(line) for line in body.splitlines() if line.strip()]
        items = []
        for position in range(0, len(lines), 2):
            action = lines[position]["index"]
            source = lines[position + 1]
            self.documents[action["_id"]] = source
            items.append({"index": {"_id": action["_id"], "status": 201}})
        return {"errors": False, "items": items}

    def mget(self, *, index, body, headers):
        return {"docs": []}


class NotionIndexRebuildTests(unittest.TestCase):
    def test_rebuild_v1_eval_writes_only_legacy_chunks(self):
        source = FakeSource([page()])
        transport = FakeTransport()

        result = rebuild_private_notion_index_v1_eval(
            source=source,
            transport=transport,
            owner_id=1,
            notion_database_id="db-private",
            embedding_provider=LocalDeterministicEmbeddingProvider(),
        )

        self.assertEqual(result.status, "rebuilt")
        self.assertEqual(result.fetched_page_count, 1)
        self.assertEqual(result.indexed_document_count, 1)
        self.assertEqual(result.parent_count, 0)
        self.assertEqual(result.child_count, 1)
        self.assertEqual(result.hydrated_parent_count, 0)
        document = next(iter(transport.documents.values()))
        self.assertEqual(document["index_version"], "v1")
        self.assertNotIn("doc_kind", document)
        self.assertEqual(len(document["embedding"]), 1536)

    def test_rebuild_v1_eval_requires_explicit_reset(self):
        transport = FakeTransport([{"_id": "old", "_source": {"owner_id": "1", "notion_database_id": "db-private"}}])
        source = FakeSource([page()])

        with self.assertRaisesRegex(NotionIndexRebuildError, "v1_eval_target_not_empty_use_reset"):
            rebuild_private_notion_index_v1_eval(
                source=source,
                transport=transport,
                owner_id=1,
                notion_database_id="db-private",
                embedding_provider=LocalDeterministicEmbeddingProvider(),
            )
        self.assertEqual(source.calls, 0)

    def test_rebuild_writes_parent_child_and_verifies_scope(self):
        source = FakeSource([page()])
        transport = FakeTransport()

        result = rebuild_private_notion_index_v2(
            source=source,
            transport=transport,
            owner_id=1,
            notion_database_id="db-private",
            embedding_provider=LocalDeterministicEmbeddingProvider(),
        )

        self.assertEqual(result.status, "rebuilt")
        self.assertEqual(result.fetched_page_count, 1)
        self.assertEqual(result.indexed_document_count, 2)
        self.assertEqual(result.parent_count, 1)
        self.assertEqual(result.child_count, 1)
        self.assertEqual(result.hydrated_parent_count, 1)
        self.assertEqual(source.calls, 1)
        self.assertEqual(sum(source.get("doc_kind") == "parent" for source in transport.documents.values()), 1)
        self.assertEqual(sum(source.get("doc_kind") == "child" for source in transport.documents.values()), 1)
        self.assertNotIn("embedding", next(source for source in transport.documents.values() if source["doc_kind"] == "parent"))
        self.assertEqual(len(next(source for source in transport.documents.values() if source["doc_kind"] == "child")["embedding"]), 1536)

    def test_non_empty_target_requires_explicit_reset(self):
        transport = FakeTransport([{"_id": "old", "_source": {"owner_id": "1", "notion_database_id": "db-private"}}])
        source = FakeSource([page()])

        with self.assertRaisesRegex(NotionIndexRebuildError, "v2_target_not_empty_use_reset"):
            rebuild_private_notion_index_v2(
                source=source,
                transport=transport,
                owner_id=1,
                notion_database_id="db-private",
                embedding_provider=LocalDeterministicEmbeddingProvider(),
            )
        self.assertEqual(source.calls, 0)

    def test_reset_is_scope_limited_and_live_target_is_refused(self):
        transport = FakeTransport([
            {"_id": "same", "_source": {"owner_id": "1", "notion_database_id": "db-private"}},
            {"_id": "other", "_source": {"owner_id": "2", "notion_database_id": "db-private"}},
        ])
        source = FakeSource([page()])

        with self.assertRaisesRegex(NotionIndexRebuildError, "v2_target_is_live"):
            rebuild_private_notion_index_v2(
                source=source,
                transport=transport,
                owner_id=1,
                notion_database_id="db-private",
                embedding_provider=LocalDeterministicEmbeddingProvider(),
                reset_target=True,
                target_is_live=True,
            )
        self.assertIn("same", transport.documents)

        rebuild_private_notion_index_v2(
            source=source,
            transport=transport,
            owner_id=1,
            notion_database_id="db-private",
            embedding_provider=LocalDeterministicEmbeddingProvider(),
            reset_target=True,
        )
        self.assertTrue(any(source.get("owner_id") == "2" for source in transport.documents.values()))


if __name__ == "__main__":
    unittest.main()
