import unittest
from hashlib import sha256

from app.services.notion_retrieval import (
    FixtureNotionRetriever,
    HttpxNotionTransport,
    NotionKnowledgeChunk,
    NotionHttpProvider,
    NotionPageRecord,
    sync_notion_pages,
)


class FakeNotionTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def request(self, method, url, *, headers, json_body=None, params=None):
        self.calls.append((method, url, headers, json_body, params))
        return self.handler(method, url, json_body, params)


def page_payload(page_id, title, last_edited_time="2026-07-19T00:00:00Z"):
    return {
        "id": page_id,
        "url": f"https://notion.so/{page_id}",
        "last_edited_time": last_edited_time,
        "properties": {
            "Name": {
                "type": "title",
                "title": [{"plain_text": title}],
            }
        },
    }


def paragraph_block(content):
    return {
        "type": "paragraph",
        "paragraph": {"rich_text": [{"plain_text": content}]},
    }


class NotionHttpProviderTests(unittest.TestCase):
    def test_paginates_database_and_block_children(self):
        def handler(method, url, json_body, params):
            if method == "POST" and url.endswith("/databases/db-private/query"):
                if json_body.get("start_cursor") == "page-cursor":
                    return {"results": [page_payload("page-2", "实习经历")], "has_more": False, "next_cursor": None}
                return {
                    "results": [page_payload("page-1", "消息平台")],
                    "has_more": True,
                    "next_cursor": "page-cursor",
                }
            if method == "GET" and url.endswith("/blocks/page-1/children"):
                if params.get("start_cursor") == "block-cursor":
                    return {"results": [paragraph_block("失败补偿")], "has_more": False, "next_cursor": None}
                return {
                    "results": [paragraph_block("Go 幂等")],
                    "has_more": True,
                    "next_cursor": "block-cursor",
                }
            if method == "GET" and url.endswith("/blocks/page-2/children"):
                return {"results": [paragraph_block("接口开发")], "has_more": False, "next_cursor": None}
            raise AssertionError(f"unexpected request: {method} {url} {json_body} {params}")

        transport = FakeNotionTransport(handler)
        provider = NotionHttpProvider(token="secret", transport=transport, base_url="https://notion.test")
        result = provider.fetch_pages(owner_id=1, notion_database_id="db-private")

        self.assertEqual(result.status, "available")
        self.assertEqual([page.page_id for page in result.pages], ["page-1", "page-2"])
        self.assertEqual(result.pages[0].title, "消息平台")
        self.assertEqual(result.pages[0].content, "Go 幂等\n失败补偿")
        self.assertEqual(
            result.pages[0].content_hash,
            sha256("Go 幂等\n失败补偿".encode("utf-8")).hexdigest(),
        )
        self.assertEqual(transport.calls[0][2]["Authorization"], "Bearer secret")
        self.assertEqual(transport.calls[1][3], {"page_size": 100, "start_cursor": "page-cursor"})
        self.assertEqual(transport.calls[2][4], {"page_size": "100"})
        self.assertEqual(transport.calls[3][4], {"page_size": "100", "start_cursor": "block-cursor"})

    def test_accepts_an_untitled_notion_page(self):
        page = page_payload("page-untitled", "")

        def handler(method, url, json_body, params):
            if method == "POST" and url.endswith("/databases/db-private/query"):
                return {"results": [page], "has_more": False, "next_cursor": None}
            if method == "GET" and url.endswith("/blocks/page-untitled/children"):
                return {"results": [paragraph_block("有正文")], "has_more": False, "next_cursor": None}
            raise AssertionError(f"unexpected request: {method} {url} {json_body} {params}")

        result = NotionHttpProvider(
            token="secret",
            transport=FakeNotionTransport(handler),
            base_url="https://notion.test",
        ).fetch_pages(owner_id=1, notion_database_id="db-private")

        self.assertEqual(result.status, "available")
        self.assertEqual(result.pages[0].title, "Untitled")

    def test_invalid_cursor_and_missing_page_id_fail_closed(self):
        def repeated_cursor(method, url, json_body, params):
            return {"results": [], "has_more": True, "next_cursor": "same"}

        repeated = NotionHttpProvider(
            token="secret",
            transport=FakeNotionTransport(repeated_cursor),
            base_url="https://notion.test",
        ).fetch_pages(owner_id=1, notion_database_id="db-private")
        self.assertEqual(repeated.status, "unavailable")
        self.assertEqual(repeated.reason, "repeated_notion_cursor")

        missing_id = NotionHttpProvider(
            token="secret",
            transport=FakeNotionTransport(
                lambda method, url, json_body, params: {
                    "results": [{"url": "https://notion.so/missing", "properties": {}}],
                    "has_more": False,
                }
            ),
            base_url="https://notion.test",
        ).fetch_pages(owner_id=1, notion_database_id="db-private")
        self.assertEqual(missing_id.status, "unavailable")
        self.assertEqual(missing_id.reason, "missing_page_id")

    def test_httpx_transport_is_injectable_without_real_network(self):
        import httpx

        def handler(request):
            self.assertEqual(request.headers["Authorization"], "Bearer secret")
            return httpx.Response(200, json={"results": [], "has_more": False})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        transport = HttpxNotionTransport(client)
        payload = transport.request(
            "POST",
            "https://notion.test/v1/databases/db/query",
            headers={"Authorization": "Bearer secret"},
            json_body={"page_size": 100},
        )
        self.assertEqual(payload["results"], [])
        client.close()


class NotionSyncTests(unittest.TestCase):
    def record(self, *, page_id="page-1", owner_id=1, database_id="db-private", content="old", edited="t1"):
        return NotionPageRecord(
            owner_id=owner_id,
            notion_database_id=database_id,
            page_id=page_id,
            title=page_id,
            url=f"https://notion.so/{page_id}",
            last_edited_time=edited,
            content=content,
            content_hash=sha256(content.encode("utf-8")).hexdigest(),
        )

    def test_skips_unchanged_page_and_rebuilds_changed_page(self):
        first = sync_notion_pages([self.record(content="old")], owner_id=1, notion_database_id="db-private")
        self.assertEqual(first.created_page_ids, ("page-1",))

        skipped = sync_notion_pages(
            [self.record(content="old")],
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=first.chunks,
        )
        self.assertEqual(skipped.skipped_page_ids, ("page-1",))
        self.assertEqual(skipped.chunks, first.chunks)

        rebuilt = sync_notion_pages(
            [self.record(content="new content", edited="t2")],
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=first.chunks,
            chunk_size=3,
        )
        self.assertEqual(rebuilt.updated_page_ids, ("page-1",))
        self.assertEqual([chunk.content for chunk in rebuilt.chunks], ["new", " co", "nte", "nt"])
        self.assertTrue(all(chunk.last_edited_time == "t2" for chunk in rebuilt.chunks))

    def test_filters_provider_pages_and_existing_chunks_to_requested_scope(self):
        pages = [
            self.record(page_id="allowed"),
            self.record(page_id="other-owner", owner_id=2),
            self.record(page_id="other-database", database_id="db-public"),
        ]
        existing = [
            NotionKnowledgeChunk(
                owner_id=2,
                notion_database_id="db-private",
                page_id="leaked-owner",
                title="leaked",
                url="https://notion.so/leaked-owner",
                last_edited_time="t1",
                content_hash="hash",
                chunk_index=0,
                content="must not leak",
            )
        ]
        result = sync_notion_pages(
            pages,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=existing,
        )
        self.assertEqual(result.status, "synced")
        self.assertEqual([chunk.page_id for chunk in result.chunks], ["allowed"])

    def test_duplicate_scoped_page_is_unavailable(self):
        result = sync_notion_pages(
            [self.record(), self.record()],
            owner_id=1,
            notion_database_id="db-private",
        )
        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "duplicate_page_id")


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
