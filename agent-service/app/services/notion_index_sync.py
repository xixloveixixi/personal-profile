"""Orchestrate private Notion page fetch, chunking, embedding, and ES writes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, Sequence

from app.services.embedding import TextEmbeddingProvider
from app.services.elasticsearch_notion_index import IndexWriteResult
from app.services.notion_retrieval import (
    NotionKnowledgeChunk,
    NotionKnowledgeParent,
    NotionPageFetchResult,
    NotionPageRecord,
    notion_chunk_embedding_text,
    sync_notion_pages,
)


class NotionPageSource(Protocol):
    def fetch_pages(self, *, owner_id: int, notion_database_id: str) -> NotionPageFetchResult:
        ...


class NotionIndexWriter(Protocol):
    def write(
        self,
        chunks: Sequence[NotionKnowledgeChunk],
        *,
        parents: Sequence[NotionKnowledgeParent] = (),
        embeddings: Sequence[Sequence[float]] | None = None,
        deleted_page_ids: Sequence[str] = (),
    ) -> IndexWriteResult:
        ...


class NotionChunkSnapshotReader(Protocol):
    def load_chunks(self, *, owner_id: int, notion_database_id: str) -> Sequence[NotionKnowledgeChunk]:
        ...


@dataclass(frozen=True)
class NotionIndexSyncResult:
    status: Literal["synced", "unavailable"]
    indexed_count: int = 0
    created_page_ids: tuple[str, ...] = ()
    updated_page_ids: tuple[str, ...] = ()
    skipped_page_ids: tuple[str, ...] = ()
    deleted_page_ids: tuple[str, ...] = ()
    planned_parent_count: int = 0
    planned_child_count: int = 0
    reason: str | None = None

    @classmethod
    def unavailable(cls, reason: str) -> "NotionIndexSyncResult":
        return cls(status="unavailable", reason=reason)


def sync_private_notion_index(
    *,
    source: NotionPageSource,
    writer: NotionIndexWriter,
    owner_id: int,
    notion_database_id: str,
    existing_chunks: Sequence[NotionKnowledgeChunk] = (),
    existing_chunk_reader: NotionChunkSnapshotReader | None = None,
    embedding_provider: TextEmbeddingProvider | None = None,
    chunk_size: int = 1200,
    chunking_version: Literal["char-v1", "parent-child-v1"] = "char-v1",
) -> NotionIndexSyncResult:
    """Synchronize one owner/database scope into the private ES cache.

    Existing chunks can be supplied directly or loaded through a private
    Elasticsearch snapshot reader; the source remains authoritative for
    current Notion pages.
    """

    if isinstance(owner_id, bool) or not isinstance(owner_id, int) or owner_id <= 0:
        return NotionIndexSyncResult.unavailable("invalid_private_index_scope")
    if not isinstance(notion_database_id, str) or not notion_database_id.strip():
        return NotionIndexSyncResult.unavailable("invalid_private_index_scope")

    if existing_chunk_reader is not None:
        if existing_chunks:
            return NotionIndexSyncResult.unavailable("ambiguous_existing_chunk_source")
        try:
            existing_chunks = tuple(
                existing_chunk_reader.load_chunks(
                    owner_id=owner_id,
                    notion_database_id=notion_database_id,
                )
            )
            if any(not isinstance(chunk, NotionKnowledgeChunk) for chunk in existing_chunks):
                return NotionIndexSyncResult.unavailable("notion_snapshot_invalid_response")
            if any(
                chunk.owner_id != owner_id or chunk.notion_database_id != notion_database_id
                for chunk in existing_chunks
            ):
                return NotionIndexSyncResult.unavailable("notion_snapshot_scope_mismatch")
        except Exception:
            return NotionIndexSyncResult.unavailable("notion_snapshot_unavailable")

    try:
        fetched = source.fetch_pages(owner_id=owner_id, notion_database_id=notion_database_id)
    except Exception:
        return NotionIndexSyncResult.unavailable("notion_provider_unavailable")
    if not isinstance(fetched, NotionPageFetchResult) or fetched.status != "available":
        return NotionIndexSyncResult.unavailable(fetched.reason if isinstance(fetched, NotionPageFetchResult) and fetched.reason else "notion_provider_unavailable")

    try:
        pages = tuple(fetched.pages)
        if any(
            page.owner_id != owner_id or page.notion_database_id != notion_database_id
            for page in pages
        ):
            return NotionIndexSyncResult.unavailable("notion_provider_scope_mismatch")
        chunked = sync_notion_pages(
            pages,
            owner_id=owner_id,
            notion_database_id=notion_database_id,
            existing_chunks=existing_chunks,
            chunk_size=chunk_size,
            chunking_version=chunking_version,
        )
    except Exception:
        return NotionIndexSyncResult.unavailable("notion_provider_invalid_response")
    if chunked.status != "synced":
        return NotionIndexSyncResult.unavailable(chunked.reason or "notion_chunking_unavailable")

    current_page_ids = {page.page_id for page in pages}
    previous_page_ids = {
        chunk.page_id
        for chunk in existing_chunks
        if chunk.owner_id == owner_id and chunk.notion_database_id == notion_database_id
    }
    deleted_page_ids = tuple(sorted(previous_page_ids - current_page_ids))
    changed_page_ids = set(chunked.created_page_ids) | set(chunked.updated_page_ids)
    chunks_to_write = tuple(chunk for chunk in chunked.chunks if chunk.page_id in changed_page_ids)
    parents_to_write = tuple(parent for parent in chunked.parents if parent.page_id in changed_page_ids)
    written_page_ids = {chunk.page_id for chunk in chunks_to_write}
    empty_changed_page_ids = (previous_page_ids & changed_page_ids) - written_page_ids
    deleted_page_ids = tuple(sorted(set(deleted_page_ids) | empty_changed_page_ids))

    embeddings: Sequence[Sequence[float]] | None = None
    if embedding_provider is not None and chunks_to_write:
        try:
            embedding_texts = tuple(
                notion_chunk_embedding_text(chunk) for chunk in chunks_to_write
            )
            embeddings = embedding_provider.embed(embedding_texts)
            if len(embeddings) != len(chunks_to_write):
                return NotionIndexSyncResult.unavailable("embedding_count_mismatch")
        except Exception:
            return NotionIndexSyncResult.unavailable("embedding_unavailable")

    if not chunks_to_write and not deleted_page_ids:
        return NotionIndexSyncResult(
            status="synced",
            skipped_page_ids=tuple(chunked.skipped_page_ids),
            planned_parent_count=len(chunked.parents),
            planned_child_count=len(chunked.chunks),
        )

    try:
        write_kwargs = {
            "embeddings": embeddings,
            "deleted_page_ids": deleted_page_ids,
        }
        if chunking_version == "parent-child-v1":
            write_kwargs["parents"] = parents_to_write
        write_result = writer.write(chunks_to_write, **write_kwargs)
    except Exception:
        return NotionIndexSyncResult.unavailable("private_notion_index_unavailable")
    if not isinstance(write_result, IndexWriteResult):
        return NotionIndexSyncResult.unavailable("invalid_private_index_response")

    return NotionIndexSyncResult(
        status="synced",
        indexed_count=write_result.indexed_count,
        created_page_ids=tuple(chunked.created_page_ids),
        updated_page_ids=tuple(chunked.updated_page_ids),
        skipped_page_ids=tuple(chunked.skipped_page_ids),
        deleted_page_ids=deleted_page_ids,
        planned_parent_count=len(chunked.parents),
        planned_child_count=len(chunked.chunks),
    )
