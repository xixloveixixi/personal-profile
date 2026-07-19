import unittest

from app.services.notion_retrieval import (
    FixtureNotionRetriever,
    NotionKnowledgeChunk,
)


class FixtureNotionRetrieverTests(unittest.TestCase):
    def setUp(self):
        self.retriever = FixtureNotionRetriever(
            [
                NotionKnowledgeChunk(
                    owner_id=1,
                    notion_database_id="db-private",
                    page_id="page-project",
                    title="消息平台重构",
                    url="https://notion.so/page-project",
                    last_edited_time="2026-07-18T10:00:00Z",
                    content_hash="hash-project",
                    chunk_index=0,
                    content="Go 消息幂等、失败补偿和 MySQL 事务边界。",
                ),
                NotionKnowledgeChunk(
                    owner_id=1,
                    notion_database_id="db-private",
                    page_id="page-internship",
                    title="后端实习经历",
                    url="https://notion.so/page-internship",
                    last_edited_time="2026-07-17T10:00:00Z",
                    content_hash="hash-internship",
                    chunk_index=0,
                    content="负责接口开发和日志排查。",
                ),
                NotionKnowledgeChunk(
                    owner_id=2,
                    notion_database_id="db-private",
                    page_id="page-other-owner",
                    title="消息平台重构",
                    url="https://notion.so/page-other-owner",
                    last_edited_time="2026-07-18T10:00:00Z",
                    content_hash="hash-other",
                    chunk_index=0,
                    content="Go 幂等实现。",
                ),
                NotionKnowledgeChunk(
                    owner_id=1,
                    notion_database_id="db-public",
                    page_id="page-public",
                    title="公开知识",
                    url="https://notion.so/page-public",
                    last_edited_time="2026-07-18T10:00:00Z",
                    content_hash="hash-public",
                    chunk_index=0,
                    content="Go 幂等实现。",
                ),
            ]
        )

    def test_filters_owner_and_database_before_matching(self):
        result = self.retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="Go 幂等",
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual([hit.page_id for hit in result.hits], ["page-project"])
        self.assertEqual(result.hits[0].source_key, "notion:page-project:0")

    def test_orders_by_score_and_applies_top_k(self):
        result = self.retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="Go 消息 幂等 失败补偿",
            top_k=1,
        )

        self.assertEqual(result.status, "hit")
        self.assertEqual(len(result.hits), 1)
        self.assertEqual(result.hits[0].page_id, "page-project")
        self.assertAlmostEqual(result.hits[0].score, 1.0)

    def test_empty_query_and_invalid_top_k_have_explicit_reasons(self):
        self.assertEqual(
            self.retriever.search(
                owner_id=1,
                notion_database_id="db-private",
                query="   ",
            ).reason,
            "empty_query",
        )
        self.assertEqual(
            self.retriever.search(
                owner_id=1,
                notion_database_id="db-private",
                query="Go",
                top_k=0,
            ).reason,
            "invalid_top_k",
        )

    def test_no_match_is_not_an_unavailable_error(self):
        result = self.retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="Kafka",
        )

        self.assertEqual(result.status, "no_match")
        self.assertEqual(result.reason, "no_match")
        self.assertEqual(result.hits, ())

    def test_unavailable_result_does_not_leak_fixture_content(self):
        retriever = FixtureNotionRetriever((), available=False)
        result = retriever.search(
            owner_id=1,
            notion_database_id="db-private",
            query="Go",
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "private_notion_index_unavailable")
        self.assertEqual(result.hits, ())


if __name__ == "__main__":
    unittest.main()
