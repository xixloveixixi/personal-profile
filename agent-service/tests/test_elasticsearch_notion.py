import unittest

import httpx

from app.services.elasticsearch_notion import (
    ElasticsearchNotionChunkSnapshotReader,
    ElasticsearchNotionRetriever,
    SNAPSHOT_PAGE_SIZE,
)
from app.services.embedding import EMBEDDING_DIMS


class FakeTransport:
    def __init__(self, payload=None, error=None):
        self.payload = payload or {"hits": {"hits": []}}
        self.error = error
        self.calls = []

    def search(self, *, index, body, headers):
        self.calls.append((index, body, headers))
        if self.error:
            raise self.error
        return self.payload


class RrfLicenseFallbackTransport:
    def __init__(self):
        self.calls = []

    def search(self, *, index, body, headers):
        self.calls.append((index, body, headers))
        if "retriever" in body:
            request = httpx.Request("POST", "https://es.test/search")
            response = httpx.Response(
                403,
                request=request,
                json={
                    "error": {
                        "reason": "current license is non-compliant for [Reciprocal Rank Fusion (RRF)]",
                        "license.expired.feature": "Reciprocal Rank Fusion (RRF)",
                    }
                },
            )
            raise httpx.HTTPStatusError("RRF disabled", request=request, response=response)
        return payload()


class ParentHydrationTransport(FakeTransport):
    def __init__(self, parent_documents, **kwargs):
        super().__init__(**kwargs)
        self.parent_documents = parent_documents
        self.mget_calls = []

    def mget(self, *, index, body, headers):
        self.mget_calls.append((index, body, headers))
        return {"docs": self.parent_documents}


class SnapshotTransport:
    def __init__(self, payloads=None, error=None):
        self.payloads = list(payloads or [{"hits": {"hits": []}}])
        self.error = error
        self.calls = []

    def search(self, *, index, body, headers):
        self.calls.append((index, body, headers))
        if self.error:
            raise self.error
        return self.payloads.pop(0)


def source(**overrides):
    value = {
        "owner_id": "1",
        "notion_database_id": "db-private",
        "page_id": "page-1",
        "page_title": "消息平台重构",
        "page_url": "https://notion.so/page-1",
        "last_edited_time": "2026-07-19T00:00:00Z",
        "content_hash": "hash-1",
        "chunk_index": 0,
        "content": "Go 幂等和失败补偿",
    }
    value.update(overrides)
    return value


def v2_child_source(**overrides):
    value = source(
        doc_kind="child",
        chunking_version="parent-child-v1",
        heading_path=["消息平台重构", "架构设计"],
        heading_path_text="消息平台重构 > 架构设计",
        section_title="架构设计",
        heading_level=2,
        segment_index=0,
        parent_id="interview-notion-parent:1:db-private:page-1:0:0",
        parent_index=0,
        parent_segment_index=0,
        search_text="消息平台重构 > 架构设计\nGo 幂等和失败补偿",
        index_version="v2",
    )
    value.update(overrides)
    return value


def v2_parent_source(**overrides):
    value = source(
        doc_kind="parent",
        chunking_version="parent-child-v1",
        parent_id="interview-notion-parent:1:db-private:page-1:0:0",
        parent_index=0,
        parent_segment_index=0,
        heading_path=["消息平台重构", "架构设计"],
        heading_path_text="消息平台重构 > 架构设计",
        section_title="架构设计",
        heading_level=2,
        content="完整的消息平台重构章节上下文",
        index_version="v2",
    )
    value.update(overrides)
    return value


def payload(source_value=None, score=0.9):
    return {"hits": {"hits": [{"_score": score, "_source": source_value or source()}]}}


def multi_hit_payload():
    return {
        "hits": {
            "hits": [
                {"_score": 0.95, "_source": source(page_id="page-1", chunk_index=0)},
                {"_score": 0.94, "_source": source(page_id="page-1", chunk_index=1)},
                {"_score": 0.93, "_source": source(page_id="page-2", chunk_index=0)},
            ]
        }
    }


def filters(node):
    return node.get("filter", []) if isinstance(node, dict) else []


class ElasticsearchNotionRetrieverTests(unittest.TestCase):
    def test_rrf_request_contains_bm25_knn_and_scope_filters(self):
        transport = FakeTransport(payload())
        retriever = ElasticsearchNotionRetriever(index_alias="private_notion_chunks_current", transport=transport)

        result = retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="幂等失败补偿",
            top_k=3,
            query_embedding=[0.1] * EMBEDDING_DIMS,
        )

        self.assertEqual(result.status, "hit")
        index, body, _ = transport.calls[0]
        self.assertEqual(index, "private_notion_chunks_current")
        retrievers = body["retriever"]["rrf"]["retrievers"]
        self.assertIn("standard", retrievers[0])
        self.assertIn("knn", retrievers[1])
        standard_filters = retrievers[0]["standard"]["query"]["bool"]["filter"]
        knn_filters = retrievers[1]["knn"]["filter"]
        self.assertEqual(standard_filters, knn_filters)
        self.assertIn({"term": {"owner_id": "1"}}, standard_filters)
        self.assertIn({"term": {"notion_database_id": "db-private"}}, standard_filters)
        self.assertEqual(
            retrievers[0]["standard"]["query"]["bool"]["must"][0]["multi_match"]["minimum_should_match"],
            "30%",
        )

    def test_without_embedding_only_sends_bm25(self):
        transport = FakeTransport(payload())
        retriever = ElasticsearchNotionRetriever(index_alias="private_notion_chunks_current", transport=transport)

        result = retriever.search(owner_id=1, notion_database_id="db-private", query="幂等")

        self.assertEqual(result.status, "hit")
        body = transport.calls[0][1]
        self.assertNotIn("retriever", body)
        self.assertIn("multi_match", body["query"]["bool"]["must"][0])
        self.assertEqual(
            body["query"]["bool"]["filter"],
            [
                {"term": {"owner_id": "1"}},
                {"term": {"notion_database_id": "db-private"}},
            ],
        )

    def test_parses_private_hit_metadata(self):
        transport = FakeTransport(payload())
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current", transport=transport
        ).search(owner_id=1, notion_database_id="db-private", query="消息")

        hit = result.hits[0]
        self.assertEqual(hit.page_id, "page-1")
        self.assertEqual(hit.title, "消息平台重构")
        self.assertEqual(hit.source_key, "notion:page-1:0")
        self.assertEqual(hit.score, 0.9)

    def test_keeps_one_highest_ranked_chunk_per_notion_page(self):
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current",
            transport=FakeTransport(multi_hit_payload()),
        ).search(
            owner_id=1,
            notion_database_id="db-private",
            query="消息",
            top_k=3,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual([hit.source_key for hit in result.hits], ["notion:page-1:0", "notion:page-2:0"])

    def test_empty_or_invalid_input_returns_explicit_no_match(self):
        transport = FakeTransport(payload())
        retriever = ElasticsearchNotionRetriever(index_alias="private_notion_chunks_current", transport=transport)
        self.assertEqual(
            retriever.search(owner_id=1, notion_database_id="db-private", query="  " ).reason,
            "empty_query",
        )
        self.assertEqual(
            retriever.search(owner_id=1, notion_database_id="db-private", query="消息", top_k=0).reason,
            "invalid_top_k",
        )
        self.assertEqual(len(transport.calls), 0)

    def test_no_match_and_fail_closed_responses(self):
        no_match = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current",
            transport=FakeTransport({"hits": {"hits": []}}),
        ).search(owner_id=1, notion_database_id="db-private", query="Kafka")
        self.assertEqual(no_match.status, "no_match")

        invalid = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current",
            transport=FakeTransport(payload(source_value={"page_id": "page-1"})),
        ).search(owner_id=1, notion_database_id="db-private", query="消息")
        self.assertEqual(invalid.status, "unavailable")
        self.assertEqual(invalid.reason, "missing_source_field:title")

    def test_dense_retrieval_is_not_blocked_by_lexical_gate(self):
        transport = FakeTransport(payload())
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current", transport=transport
        ).search(
            owner_id=1,
            notion_database_id="db-private",
            query="量子纠缠实验室测量误差校准",
            query_embedding=[0.1] * EMBEDDING_DIMS,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual(len(transport.calls), 1)
        self.assertIn("retriever", transport.calls[0][1])

    def test_transport_exception_and_scope_mismatch_do_not_leak(self):
        failed = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current",
            transport=FakeTransport(error=RuntimeError("down")),
        ).search(owner_id=1, notion_database_id="db-private", query="消息")
        self.assertEqual(failed.status, "unavailable")

        leaked = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current",
            transport=FakeTransport(payload(source_value=source(owner_id=2))),
        ).search(owner_id=1, notion_database_id="db-private", query="消息")
        self.assertEqual(leaked.status, "unavailable")
        self.assertEqual(leaked.reason, "owner_scope_mismatch")

    def test_rejects_public_or_path_like_alias(self):
        with self.assertRaises(ValueError):
            ElasticsearchNotionRetriever(index_alias="knowledge_vectors", transport=FakeTransport())
        with self.assertRaises(ValueError):
            ElasticsearchNotionRetriever(index_alias="private/public", transport=FakeTransport())

    def test_rejects_wrong_dimension_and_zero_query_embeddings(self):
        retriever = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current", transport=FakeTransport(payload())
        )
        wrong_dimension = retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="消息",
            query_embedding=[0.1],
        )
        zero_vector = retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="消息",
            query_embedding=[0.0] * EMBEDDING_DIMS,
        )
        self.assertEqual(wrong_dimension.status, "unavailable")
        self.assertEqual(zero_vector.status, "unavailable")

    def test_falls_back_to_top_level_hybrid_query_when_rrf_license_is_unavailable(self):
        transport = RrfLicenseFallbackTransport()
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_current", transport=transport
        ).search(
            owner_id=1,
            notion_database_id="db-private",
            query="幂等失败补偿",
            top_k=3,
            query_embedding=[0.1] * EMBEDDING_DIMS,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual(len(transport.calls), 2)
        fallback_body = transport.calls[1][1]
        self.assertIn("query", fallback_body)
        self.assertIn("knn", fallback_body)
        self.assertEqual(
            fallback_body["knn"]["filter"],
            [
                {"term": {"owner_id": "1"}},
                {"term": {"notion_database_id": "db-private"}},
            ],
        )

    def test_v2_search_is_child_only_and_hydrates_parent_context(self):
        parent_id = "interview-notion-parent:1:db-private:page-1:0:0"
        transport = ParentHydrationTransport(
            parent_documents=[
                {
                    "_id": parent_id,
                    "found": True,
                    "_source": v2_parent_source(),
                }
            ],
            payload=payload(v2_child_source()),
        )
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_v2",
            index_version="v2",
            transport=transport,
        ).search(
            owner_id=1,
            notion_database_id="db-private",
            query="幂等失败补偿",
            top_k=3,
            query_embedding=[0.1] * EMBEDDING_DIMS,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual(result.hits[0].parent_id, parent_id)
        self.assertEqual(result.hits[0].content, "Go 幂等和失败补偿")
        self.assertEqual(result.hits[0].context_content, "完整的消息平台重构章节上下文")
        search_body = transport.calls[0][1]
        retrievers = search_body["retriever"]["rrf"]["retrievers"]
        standard_filters = retrievers[0]["standard"]["query"]["bool"]["filter"]
        knn_filters = retrievers[1]["knn"]["filter"]
        self.assertIn({"term": {"doc_kind": "child"}}, standard_filters)
        self.assertEqual(standard_filters, knn_filters)
        self.assertIn(
            "search_text",
            retrievers[0]["standard"]["query"]["bool"]["must"][0]["multi_match"]["fields"],
        )
        self.assertEqual(transport.mget_calls[0][1]["docs"][0]["_id"], parent_id)

    def test_v2_parent_hydration_failure_is_unavailable(self):
        transport = ParentHydrationTransport(
            parent_documents=[
                {
                    "_id": "interview-notion-parent:1:db-private:page-1:0:0",
                    "found": False,
                }
            ],
            payload=payload(v2_child_source()),
        )
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_v2",
            index_version="v2",
            transport=transport,
        ).search(owner_id=1, notion_database_id="db-private", query="幂等")

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "parent_hydration_missing")

    def test_v2_parent_scope_mismatch_is_unavailable(self):
        transport = ParentHydrationTransport(
            parent_documents=[
                {
                    "_id": "interview-notion-parent:1:db-private:page-1:0:0",
                    "found": True,
                    "_source": v2_parent_source(owner_id="2"),
                }
            ],
            payload=payload(v2_child_source()),
        )
        result = ElasticsearchNotionRetriever(
            index_alias="private_notion_chunks_v2",
            index_version="v2",
            transport=transport,
        ).search(owner_id=1, notion_database_id="db-private", query="幂等")

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "owner_scope_mismatch")


class ElasticsearchNotionChunkSnapshotReaderTests(unittest.TestCase):
    def test_v2_snapshot_reads_children_only_and_preserves_parent_metadata(self):
        transport = SnapshotTransport(
            payloads=[
                {
                    "hits": {
                        "hits": [
                            {
                                "sort": ["page-1", 0],
                                "_source": v2_child_source(),
                            }
                        ]
                    }
                }
            ]
        )
        chunks = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_v2",
            index_version="v2",
            transport=transport,
        ).load_chunks(owner_id=1, notion_database_id="db-private")

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].chunking_version, "parent-child-v1")
        self.assertEqual(chunks[0].parent_id, "interview-notion-parent:1:db-private:page-1:0:0")
        self.assertIn(
            {"term": {"doc_kind": "child"}},
            transport.calls[0][1]["query"]["bool"]["filter"],
        )

    def test_reads_scoped_chunks_and_paginates_with_search_after(self):
        first_hits = [
            {
                "sort": ["page-1", index],
                "_source": source(chunk_index=index),
            }
            for index in range(SNAPSHOT_PAGE_SIZE)
        ]
        second_source = source(page_id="page-2")
        second_hit = {
            "sort": ["page-2", 0],
            "_source": second_source,
        }
        first_page = {"hits": {"hits": first_hits}}
        transport = SnapshotTransport(
            payloads=[
                first_page,
                {"hits": {"hits": [second_hit]}},
            ]
        )

        chunks = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_current",
            transport=transport,
        ).load_chunks(owner_id=1, notion_database_id="db-private")

        self.assertEqual(len(chunks), SNAPSHOT_PAGE_SIZE + 1)
        self.assertEqual(chunks[0].page_id, "page-1")
        self.assertEqual(chunks[-1].page_id, "page-2")
        self.assertEqual(
            transport.calls[0][1]["query"]["bool"]["filter"],
            [
                {"term": {"owner_id": "1"}},
                {"term": {"notion_database_id": "db-private"}},
            ],
        )
        self.assertEqual(transport.calls[1][1]["search_after"], ["page-1", SNAPSHOT_PAGE_SIZE - 1])

    def test_empty_scope_returns_empty_and_malformed_hits_fail_closed(self):
        empty = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_current",
            transport=SnapshotTransport(),
        ).load_chunks(owner_id=1, notion_database_id="db-private")
        self.assertEqual(empty, ())

        malformed = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_current",
            transport=SnapshotTransport(payloads=[{"hits": {"hits": [{"_source": source(owner_id=2)}]}}]),
        )
        with self.assertRaisesRegex(RuntimeError, "owner_scope_mismatch"):
            malformed.load_chunks(owner_id=1, notion_database_id="db-private")

        duplicate = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_current",
            transport=SnapshotTransport(
                payloads=[
                    {"hits": {"hits": [{"_source": source()}, {"_source": source()}]}}
                ]
            ),
        )
        with self.assertRaisesRegex(RuntimeError, "duplicate_elasticsearch_snapshot_chunk"):
            duplicate.load_chunks(owner_id=1, notion_database_id="db-private")

    def test_rejects_non_advancing_search_after(self):
        first_hits = [
            {"sort": ["page-1", index], "_source": source(chunk_index=index)}
            for index in range(SNAPSHOT_PAGE_SIZE)
        ]
        second_hits = [
            {
                "sort": ["page-2", index],
                "_source": source(page_id="page-2", chunk_index=index + SNAPSHOT_PAGE_SIZE),
            }
            for index in range(SNAPSHOT_PAGE_SIZE)
        ]
        second_hits[-1]["sort"] = ["page-1", SNAPSHOT_PAGE_SIZE - 1]
        first_page = {"hits": {"hits": first_hits}}
        second_page = {"hits": {"hits": second_hits}}
        reader = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_current",
            transport=SnapshotTransport(payloads=[first_page, second_page]),
        )
        with self.assertRaisesRegex(RuntimeError, "search_after_not_advanced"):
            reader.load_chunks(owner_id=1, notion_database_id="db-private")

    def test_transport_and_alias_fail_closed(self):
        with self.assertRaises(ValueError):
            ElasticsearchNotionChunkSnapshotReader(index_alias="public_knowledge", transport=SnapshotTransport())
        reader = ElasticsearchNotionChunkSnapshotReader(
            index_alias="private_notion_chunks_current",
            transport=SnapshotTransport(error=RuntimeError("down")),
        )
        with self.assertRaises(RuntimeError):
            reader.load_chunks(owner_id=1, notion_database_id="db-private")


if __name__ == "__main__":
    unittest.main()
