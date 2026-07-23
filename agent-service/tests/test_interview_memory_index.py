import json
import unittest

from app.services.embedding import EMBEDDING_DIMS
from app.services.interview_memory_index import (
    InterviewMemoryFact,
    InterviewMemoryIndexWriter,
    InterviewMemoryRetriever,
    MEMORY_INDEX_ALIAS,
    build_memory_search_body,
    memory_index_mapping,
    stable_memory_document_id,
    time_decay_score,
)


def fact(owner_id=1, event_id=12, fact_index=0, status="active"):
    return InterviewMemoryFact(
        owner_id=owner_id,
        event_id=event_id,
        fact_index=fact_index,
        subject_type="finding",
        canonical_fingerprint="failure-boundary",
        aliases=("失败边界",),
        topic_key="go-concurrency",
        title="失败边界不完整",
        observation="没有说明失败后的恢复方案",
        status=status,
        event_status="effective",
        created_at="2026-07-23T00:00:00Z",
        content="失败边界不完整，没有说明恢复方案",
    )


class FakeTransport:
    def __init__(self):
        self.bulk_calls = []
        self.delete_calls = []
        self.search_calls = []

    def bulk(self, *, index, body, headers):
        self.bulk_calls.append((index, body, headers))
        count = len(body.splitlines()) // 2
        return {"errors": False, "items": [{"index": {}} for _ in range(count)]}

    def delete_by_query(self, *, index, body, headers):
        self.delete_calls.append((index, body, headers))
        return {"failures": []}

    def search(self, *, index, body, headers):
        self.search_calls.append((index, body, headers))
        return {"hits": {"hits": [{"_id": stable_memory_document_id(1, 12, 0), "_score": 2.0, "_source": {**fact().__dict__}}]}}


class InterviewMemoryIndexTests(unittest.TestCase):
    def test_mapping_is_private_and_has_vector_contract(self):
        properties = memory_index_mapping()["mappings"]["properties"]
        self.assertEqual(properties["embedding"]["dims"], EMBEDDING_DIMS)
        self.assertEqual(properties["owner_id"]["type"], "long")
        self.assertEqual(properties["canonical_fingerprint"]["type"], "keyword")
        self.assertNotIn("notion_database_id", properties)

    def test_stable_id_and_idempotent_bulk_write(self):
        transport = FakeTransport()
        result = InterviewMemoryIndexWriter(owner_id=1, transport=transport).write([fact()])
        self.assertEqual(result.document_ids, ("memory:1:12:0",))
        self.assertEqual(json.loads(transport.bulk_calls[0][1].splitlines()[0])["index"]["_id"], "memory:1:12:0")
        self.assertEqual(json.loads(transport.bulk_calls[0][1].splitlines()[1])["owner_id"], 1)
        self.assertEqual(stable_memory_document_id(1, 12, 0), "memory:1:12:0")

    def test_writer_and_retriever_keep_owner_and_status_scope(self):
        transport = FakeTransport()
        with self.assertRaises(ValueError):
            InterviewMemoryIndexWriter(owner_id=1, transport=transport).write([fact(owner_id=2)])
        result = InterviewMemoryRetriever(transport=transport).retrieve(owner_id=1, query="failure")
        self.assertEqual(result.status, "hit")
        self.assertEqual(result.hits[0].owner_id, 1)
        filters = transport.search_calls[0][1]["retriever"]["rrf"]["retrievers"][0]["standard"]["query"]["bool"]["filter"]
        self.assertIn({"term": {"owner_id": 1}}, filters)
        self.assertIn({"term": {"event_status": "effective"}}, filters)

    def test_invalidation_is_owner_scoped_and_time_decay_is_deterministic(self):
        transport = FakeTransport()
        result = InterviewMemoryIndexWriter(owner_id=1, transport=transport).invalidate_events([12, 12])
        self.assertEqual(result.invalidated_event_ids, (12,))
        filters = transport.delete_calls[0][1]["query"]["bool"]["filter"]
        self.assertIn({"term": {"owner_id": 1}}, filters)
        self.assertLess(time_decay_score(1.0, "2026-07-22T00:00:00Z", now=__import__("datetime").datetime.fromisoformat("2026-07-23T00:00:00+00:00")), 1.0)

    def test_rrf_body_contains_exact_lexical_and_knn_retrievers(self):
        body = build_memory_search_body(owner_id=1, query="failure-boundary", query_embedding=[0.0] * EMBEDDING_DIMS)
        retrievers = body["retriever"]["rrf"]["retrievers"]
        self.assertEqual(len(retrievers), 3)
        self.assertIn("knn", retrievers[2])


if __name__ == "__main__":
    unittest.main()
