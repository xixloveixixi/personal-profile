import unittest

from app.services.elasticsearch_notion_index import IndexWriteResult
from app.services.notion_index_sync import sync_private_notion_index
from app.services.notion_retrieval import (
    NotionBlock,
    NotionKnowledgeChunk,
    NotionPageFetchResult,
    NotionPageRecord,
)


def page(page_id="page-1", content="消息平台", owner_id=1, database_id="db-private", content_hash="hash-1", blocks=()):
    return NotionPageRecord(
        owner_id=owner_id,
        notion_database_id=database_id,
        page_id=page_id,
        title=f"Title {page_id}",
        url=f"https://notion.so/{page_id}",
        last_edited_time="2026-07-20T00:00:00Z",
        content=content,
        content_hash=content_hash,
        blocks=tuple(blocks),
    )


def chunk(page_id="page-1", content="消息平台", owner_id=1, database_id="db-private", content_hash="hash-1"):
    return NotionKnowledgeChunk(
        owner_id=owner_id,
        notion_database_id=database_id,
        page_id=page_id,
        title=f"Title {page_id}",
        url=f"https://notion.so/{page_id}",
        last_edited_time="2026-07-20T00:00:00Z",
        content_hash=content_hash,
        chunk_index=0,
        content=content,
    )


class FakeSource:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def fetch_pages(self, *, owner_id, notion_database_id):
        self.calls.append((owner_id, notion_database_id))
        return self.result


class FakeWriter:
    def __init__(self, result=None, error=None):
        self.result = result or IndexWriteResult()
        self.error = error
        self.calls = []

    def write(self, chunks, *, parents=(), embeddings=None, deleted_page_ids=()):
        self.calls.append((tuple(chunks), embeddings, tuple(deleted_page_ids), tuple(parents)))
        if self.error:
            raise self.error
        return self.result


class FakeSnapshotReader:
    def __init__(self, chunks=None, error=None):
        self.chunks = tuple(chunks or ())
        self.error = error
        self.calls = []

    def load_chunks(self, *, owner_id, notion_database_id):
        self.calls.append((owner_id, notion_database_id))
        if self.error:
            raise self.error
        return self.chunks


class FakeEmbedder:
    def __init__(self, result=None, error=None):
        self.result = result or [[0.0] * 1536]
        self.error = error
        self.calls = []

    def embed(self, texts):
        self.calls.append(tuple(texts))
        if self.error:
            raise self.error
        return self.result


class NotionIndexSyncTests(unittest.TestCase):
    def test_incremental_sync_writes_changed_pages_and_deletes_missing_pages(self):
        source = FakeSource(NotionPageFetchResult.available([page("page-new"), page("page-stable")]))
        writer = FakeWriter(IndexWriteResult(indexed_count=1))
        embedder = FakeEmbedder()

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=[chunk("page-stale"), chunk("page-stable")],
            embedding_provider=embedder,
        )

        self.assertEqual(result.status, "synced")
        self.assertEqual(result.created_page_ids, ("page-new",))
        self.assertEqual(result.skipped_page_ids, ("page-stable",))
        self.assertEqual(result.deleted_page_ids, ("page-stale",))
        self.assertEqual([item.page_id for item in writer.calls[0][0]], ["page-new"])
        self.assertEqual(len(writer.calls[0][1]), 1)
        self.assertEqual(writer.calls[0][2], ("page-stale",))
        self.assertEqual(embedder.calls, [("消息平台",)])

    def test_provider_scope_mismatch_fails_closed_without_writing(self):
        source = FakeSource(NotionPageFetchResult.available([page(owner_id=2)]))
        writer = FakeWriter()

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=[chunk("page-existing")],
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "notion_provider_scope_mismatch")
        self.assertEqual(writer.calls, [])

    def test_unavailable_source_and_embedding_do_not_write(self):
        writer = FakeWriter()
        unavailable = sync_private_notion_index(
            source=FakeSource(NotionPageFetchResult.unavailable("notion_down")),
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
        )
        self.assertEqual(unavailable.reason, "notion_down")
        self.assertEqual(writer.calls, [])

        source = FakeSource(NotionPageFetchResult.available([page("page-new")]))
        embedding_failed = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            embedding_provider=FakeEmbedder(error=RuntimeError("embedding down")),
        )
        self.assertEqual(embedding_failed.reason, "embedding_unavailable")
        self.assertEqual(writer.calls, [])

    def test_writer_failure_is_reported_as_unavailable(self):
        source = FakeSource(NotionPageFetchResult.available([page("page-new")]))
        writer = FakeWriter(error=RuntimeError("es down"))

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "private_notion_index_unavailable")

    def test_malformed_page_response_fails_closed(self):
        source = FakeSource(NotionPageFetchResult.available([object()]))
        writer = FakeWriter()

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "notion_provider_invalid_response")
        self.assertEqual(writer.calls, [])

    def test_no_change_does_not_call_writer(self):
        source = FakeSource(NotionPageFetchResult.available([page("page-stable")]))
        writer = FakeWriter()

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunks=[chunk("page-stable")],
        )

        self.assertEqual(result.status, "synced")
        self.assertEqual(result.skipped_page_ids, ("page-stable",))
        self.assertEqual(writer.calls, [])

    def test_snapshot_reader_drives_cross_process_skip_and_delete(self):
        source = FakeSource(NotionPageFetchResult.available([page("page-stable")]))
        writer = FakeWriter(IndexWriteResult(indexed_count=0))
        reader = FakeSnapshotReader([chunk("page-stable"), chunk("page-stale")])

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunk_reader=reader,
        )

        self.assertEqual(result.status, "synced")
        self.assertEqual(result.skipped_page_ids, ("page-stable",))
        self.assertEqual(result.deleted_page_ids, ("page-stale",))
        self.assertEqual(reader.calls, [(1, "db-private")])
        self.assertEqual(writer.calls[0][0], ())
        self.assertEqual(writer.calls[0][2], ("page-stale",))

    def test_snapshot_reader_failure_does_not_fetch_or_write(self):
        source = FakeSource(NotionPageFetchResult.available([page("page-stable")]))
        writer = FakeWriter()
        reader = FakeSnapshotReader(error=RuntimeError("snapshot down"))

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunk_reader=reader,
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "notion_snapshot_unavailable")
        self.assertEqual(source.calls, [])
        self.assertEqual(writer.calls, [])

    def test_snapshot_reader_scope_mismatch_fails_closed(self):
        source = FakeSource(NotionPageFetchResult.available([page("page-stable")]))
        writer = FakeWriter()
        reader = FakeSnapshotReader([chunk("page-stable", owner_id=2)])

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunk_reader=reader,
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "notion_snapshot_scope_mismatch")
        self.assertEqual(source.calls, [])
        self.assertEqual(writer.calls, [])

    def test_changed_existing_page_with_empty_content_deletes_old_chunks(self):
        source = FakeSource(
            NotionPageFetchResult.available([page("page-stable", content="", content_hash="empty-hash")])
        )
        writer = FakeWriter(IndexWriteResult(indexed_count=0))
        reader = FakeSnapshotReader([chunk("page-stable")])

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            existing_chunk_reader=reader,
        )

        self.assertEqual(result.status, "synced")
        self.assertEqual(result.deleted_page_ids, ("page-stable",))
        self.assertEqual(writer.calls[0][0], ())
        self.assertEqual(writer.calls[0][2], ("page-stable",))

    def test_parent_child_sync_passes_parents_and_heading_enhanced_embeddings(self):
        source = FakeSource(
            NotionPageFetchResult.available(
                [
                    page(
                        content="架构设计正文",
                        blocks=(
                            NotionBlock("heading", "heading_1", "消息平台重构"),
                            NotionBlock("section", "heading_2", "架构设计"),
                            NotionBlock("body", "paragraph", "幂等和失败补偿"),
                        ),
                    )
                ]
            )
        )
        writer = FakeWriter(IndexWriteResult(indexed_count=2))
        embedder = FakeEmbedder()

        result = sync_private_notion_index(
            source=source,
            writer=writer,
            owner_id=1,
            notion_database_id="db-private",
            embedding_provider=embedder,
            chunking_version="parent-child-v1",
        )

        self.assertEqual(result.status, "synced")
        self.assertEqual(len(writer.calls[0][0]), 1)
        self.assertEqual(len(writer.calls[0][3]), 1)
        self.assertEqual(
            embedder.calls,
            [("Title page-1 > 消息平台重构 > 架构设计\n幂等和失败补偿",)],
        )
        self.assertEqual(
            writer.calls[0][0][0].parent_id,
            writer.calls[0][3][0].parent_id,
        )
