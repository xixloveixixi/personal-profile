import unittest
from hashlib import sha256

from app.services.notion_retrieval import (
    FixtureNotionRetriever,
    HttpxNotionTransport,
    NotionBlock,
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


def paragraph_block(content, block_id="block-1", *, has_children=False):
    return {
        "id": block_id,
        "type": "paragraph",
        "paragraph": {"rich_text": [{"plain_text": content}]},
        "has_children": has_children,
    }


def text_block(block_id, block_type, content, *, has_children=False):
    return {
        "id": block_id,
        "type": block_type,
        block_type: {"rich_text": [{"plain_text": content}]},
        "has_children": has_children,
    }


def table_row_block(block_id, *cells):
    return {
        "id": block_id,
        "type": "table_row",
        "table_row": {
            "cells": [[{"plain_text": cell}] for cell in cells],
        },
        "has_children": False,
    }


def structured_page(page_id, title, blocks, *, edited="t1"):
    return NotionPageRecord(
        owner_id=1,
        notion_database_id="db-private",
        page_id=page_id,
        title=title,
        url=f"https://notion.so/{page_id}",
        last_edited_time=edited,
        content="",
        content_hash=f"source-{page_id}-{edited}",
        blocks=tuple(blocks),
    )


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
                    return {"results": [paragraph_block("失败补偿", "page-1-block-2")], "has_more": False, "next_cursor": None}
                return {
                    "results": [paragraph_block("Go 幂等", "page-1-block-1")],
                    "has_more": True,
                    "next_cursor": "block-cursor",
                }
            if method == "GET" and url.endswith("/blocks/page-2/children"):
                return {"results": [paragraph_block("接口开发", "page-2-block-1")], "has_more": False, "next_cursor": None}
            raise AssertionError(f"unexpected request: {method} {url} {json_body} {params}")

        transport = FakeNotionTransport(handler)
        provider = NotionHttpProvider(token="secret", transport=transport, base_url="https://notion.test")
        result = provider.fetch_pages(owner_id=1, notion_database_id="db-private")

        self.assertEqual(result.status, "available")
        self.assertEqual([page.page_id for page in result.pages], ["page-1", "page-2"])
        self.assertEqual(result.pages[0].title, "消息平台")
        self.assertEqual(result.pages[0].content, "Go 幂等\n失败补偿")
        self.assertNotEqual(result.pages[0].content_hash, sha256("Go 幂等\n失败补偿".encode("utf-8")).hexdigest())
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
                return {"results": [paragraph_block("有正文", "untitled-block")], "has_more": False, "next_cursor": None}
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


class HeadingParentChildTests(unittest.TestCase):
    def test_heading_stack_leaf_sections_duplicate_titles_and_parent_id(self):
        page = structured_page(
            "page-heading",
            "Page",
            [
                NotionBlock("pre", "paragraph", "before heading"),
                NotionBlock("h1", "heading_1", "Top"),
                NotionBlock("h2", "heading_2", "No direct body"),
                NotionBlock("h3", "heading_3", "Jump"),
                NotionBlock("jump-body", "paragraph", "jump body"),
                NotionBlock("repeat-1", "heading_2", "Repeat"),
                NotionBlock("repeat-body-1", "paragraph", "first repeat"),
                NotionBlock("repeat-2", "heading_2", "Repeat"),
                NotionBlock("repeat-body-2", "paragraph", "second repeat"),
            ],
        )

        result = sync_notion_pages([page], owner_id=1, notion_database_id="db-private")

        self.assertEqual(
            [parent.heading_path for parent in result.parents],
            [
                ("Page",),
                ("Page", "Top", "No direct body", "Jump"),
                ("Page", "Top", "Repeat"),
                ("Page", "Top", "Repeat"),
            ],
        )
        self.assertEqual([parent.content for parent in result.parents], [
            "before heading", "jump body", "first repeat", "second repeat"
        ])
        self.assertEqual(result.parents[1].heading_level, 3)
        self.assertEqual(result.parents[1].heading_path_text, "Page > Top > No direct body > Jump")
        self.assertEqual(len(result.chunks), 4)
        self.assertEqual([chunk.chunk_index for chunk in result.chunks], [0, 1, 2, 3])
        self.assertEqual(
            [chunk.parent_id for chunk in result.chunks],
            [parent.parent_id for parent in result.parents],
        )
        self.assertTrue(all(chunk.chunking_version == "parent-child-v1" for chunk in result.chunks))

    def test_no_heading_uses_title_parent_and_parent_child_children(self):
        page = NotionPageRecord(
            owner_id=1,
            notion_database_id="db-private",
            page_id="page-plain",
            title="Plain page",
            url="https://notion.so/page-plain",
            last_edited_time="t1",
            content="abcdef",
            content_hash="legacy-source-hash",
        )

        result = sync_notion_pages(
            [page], owner_id=1, notion_database_id="db-private", chunk_size=3
        )

        self.assertEqual(len(result.parents), 1)
        self.assertEqual(result.parents[0].heading_path, ("Plain page",))
        self.assertEqual([chunk.content for chunk in result.chunks], ["abc", "def"])
        self.assertTrue(all(chunk.chunking_version == "parent-child-v1" for chunk in result.chunks))
        self.assertTrue(all(chunk.parent_id == result.parents[0].parent_id for chunk in result.chunks))

    def test_long_parent_splits_at_body_boundaries_then_child_segments(self):
        page = structured_page(
            "page-long",
            "Long page",
            [
                NotionBlock("h1", "heading_1", "Section"),
                NotionBlock("p1", "paragraph", "abcdefgh"),
                NotionBlock("p2", "paragraph", "ijklmnop"),
            ],
        )

        result = sync_notion_pages(
            [page],
            owner_id=1,
            notion_database_id="db-private",
            parent_max_chars=10,
            child_chunk_size=4,
        )

        self.assertEqual([parent.parent_segment_index for parent in result.parents], [0, 1])
        self.assertTrue(all(len(parent.content) <= 10 for parent in result.parents))
        self.assertTrue(all(len(chunk.content) <= 4 for chunk in result.chunks))
        self.assertEqual([chunk.chunk_index for chunk in result.chunks], list(range(len(result.chunks))))
        self.assertEqual(
            [chunk.segment_index for chunk in result.chunks], [0, 1, 0, 1]
        )
        self.assertEqual(
            [chunk.parent_segment_index for chunk in result.chunks], [0, 0, 1, 1]
        )

    def test_heading_level_changes_hash_and_version(self):
        first_page = structured_page(
            "page-hash",
            "Hash page",
            [NotionBlock("h", "heading_1", "Section"), NotionBlock("p", "paragraph", "body")],
        )
        second_page = structured_page(
            "page-hash",
            "Hash page",
            [NotionBlock("h", "heading_2", "Section"), NotionBlock("p", "paragraph", "body")],
            edited="t2",
        )

        first = sync_notion_pages([first_page], owner_id=1, notion_database_id="db-private")
        second = sync_notion_pages(
            [second_page],
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=first.chunks,
        )

        self.assertNotEqual(first.chunks[0].content_hash, second.chunks[0].content_hash)
        self.assertEqual(first.chunks[0].chunking_version, "parent-child-v1")
        self.assertEqual(second.chunks[0].heading_level, 2)
        self.assertEqual(second.updated_page_ids, ("page-hash",))

    def test_legacy_version_does_not_emit_parent_documents(self):
        page = structured_page(
            "page-legacy",
            "Legacy page",
            [
                NotionBlock("h", "heading_1", "Section"),
                NotionBlock("p", "paragraph", "body"),
            ],
        )

        result = sync_notion_pages(
            [page],
            owner_id=1,
            notion_database_id="db-private",
            chunk_size=3,
            chunking_version="char-v1",
        )

        self.assertEqual(result.parents, ())
        self.assertEqual([chunk.content for chunk in result.chunks], ["bod", "y"])
        self.assertTrue(all(chunk.chunking_version == "char-v1" for chunk in result.chunks))


class RecursiveProviderTests(unittest.TestCase):
    def test_nested_children_and_supported_block_text_are_normalized(self):
        page = page_payload("page-nested", "Nested")

        def handler(method, url, json_body, params):
            if method == "POST":
                return {"results": [page], "has_more": False, "next_cursor": None}
            if url.endswith("/blocks/page-nested/children"):
                return {
                    "results": [
                        text_block("h", "heading_1", "Heading"),
                        paragraph_block("Paragraph", "p"),
                        text_block("list", "bulleted_list_item", "List", has_children=True),
                        table_row_block("row", "cell one", "cell two"),
                    ],
                    "has_more": False,
                    "next_cursor": None,
                }
            if url.endswith("/blocks/list/children"):
                return {
                    "results": [paragraph_block("Nested child", "nested")],
                    "has_more": False,
                    "next_cursor": None,
                }
            raise AssertionError(f"unexpected request: {method} {url}")

        result = NotionHttpProvider(
            token="secret",
            transport=FakeNotionTransport(handler),
            base_url="https://notion.test",
        ).fetch_pages(owner_id=1, notion_database_id="db-private")

        self.assertEqual(result.status, "available")
        self.assertEqual(result.pages[0].content, "Paragraph\nList\nNested child\ncell one | cell two")
        self.assertEqual(result.pages[0].blocks[2].children[0].text, "Nested child")

    def test_duplicate_block_and_depth_overflow_fail_closed(self):
        def duplicate_handler(method, url, json_body, params):
            if method == "POST":
                return {"results": [page_payload("page-duplicate", "Duplicate")], "has_more": False}
            return {
                "results": [paragraph_block("same", "duplicate-id"), paragraph_block("again", "duplicate-id")],
                "has_more": False,
            }

        duplicate = NotionHttpProvider(
            token="secret",
            transport=FakeNotionTransport(duplicate_handler),
            base_url="https://notion.test",
        ).fetch_pages(owner_id=1, notion_database_id="db-private")
        self.assertEqual(duplicate.status, "unavailable")
        self.assertEqual(duplicate.reason, "duplicate_block_id")

        def deep_handler(method, url, json_body, params):
            if method == "POST":
                return {"results": [page_payload("page-deep", "Deep")], "has_more": False}
            block_id = url.rsplit("/", 2)[-2]
            if block_id == "page-deep":
                return {"results": [paragraph_block("0", "depth-0", has_children=True)], "has_more": False}
            depth = int(block_id.rsplit("-", 1)[1])
            return {
                "results": [paragraph_block(str(depth + 1), f"depth-{depth + 1}", has_children=True)],
                "has_more": False,
            }

        deep = NotionHttpProvider(
            token="secret",
            transport=FakeNotionTransport(deep_handler),
            base_url="https://notion.test",
        ).fetch_pages(owner_id=1, notion_database_id="db-private")
        self.assertEqual(deep.status, "unavailable")
        self.assertEqual(deep.reason, "notion_block_depth_exceeded")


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
