"""Bulk indexing boundary for the private Notion Elasticsearch cache."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from numbers import Real
from typing import Any, Mapping, Sequence

from app.services.elasticsearch_notion import ElasticsearchTransport
from app.services.embedding import EMBEDDING_DIMS
from app.services.notion_retrieval import NotionKnowledgeChunk


EMBEDDING_DIMS = 1536
DEFAULT_INDEX_VERSION = "v1"
DEFAULT_INDEX_ALIAS = "private_notion_chunks_current"


@dataclass(frozen=True)
class IndexWriteResult:
    """Counts and stable IDs returned after a successful write."""

    indexed_count: int = 0
    deleted_page_ids: tuple[str, ...] = ()
    document_ids: tuple[str, ...] = ()


def stable_document_id(chunk: NotionKnowledgeChunk) -> str:
    """Build the deterministic ID frozen by the Stage 13 index contract."""

    _validate_chunk_identity(chunk)
    return (
        f"interview-notion:{chunk.owner_id}:{chunk.notion_database_id}:"
        f"{chunk.page_id}:{chunk.chunk_index}"
    )


def _validate_scope(owner_id: int, notion_database_id: str) -> None:
    if isinstance(owner_id, bool) or not isinstance(owner_id, int) or owner_id <= 0:
        raise ValueError("owner_id must be a positive integer")
    if not isinstance(notion_database_id, str) or not notion_database_id.strip():
        raise ValueError("notion_database_id must not be empty")


def _validate_chunk_identity(chunk: NotionKnowledgeChunk) -> None:
    _validate_scope(chunk.owner_id, chunk.notion_database_id)
    if not isinstance(chunk.page_id, str) or not chunk.page_id.strip():
        raise ValueError("page_id must not be empty")
    if isinstance(chunk.chunk_index, bool) or not isinstance(chunk.chunk_index, int) or chunk.chunk_index < 0:
        raise ValueError("chunk_index must be a non-negative integer")


def _validate_embedding(embedding: Sequence[float]) -> list[float]:
    if (
        not isinstance(embedding, Sequence)
        or isinstance(embedding, (str, bytes))
        or len(embedding) != EMBEDDING_DIMS
    ):
        raise ValueError(f"embedding must contain exactly {EMBEDDING_DIMS} values")
    values: list[float] = []
    for value in embedding:
        if not isinstance(value, Real) or isinstance(value, bool) or not math.isfinite(float(value)):
            raise ValueError("embedding must contain only finite numbers")
        values.append(float(value))
    return values


def _private_alias(index_alias: str) -> str:
    if (
        index_alias != DEFAULT_INDEX_ALIAS
        or "/" in index_alias
        or " " in index_alias
        or index_alias.startswith("public_")
    ):
        raise ValueError("private Elasticsearch index alias is invalid")
    return index_alias


class ElasticsearchNotionIndexWriter:
    """Write one owner/database scope to the private ES alias."""

    def __init__(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
        transport: ElasticsearchTransport,
        index_alias: str = DEFAULT_INDEX_ALIAS,
        index_version: str = DEFAULT_INDEX_VERSION,
    ):
        _validate_scope(owner_id, notion_database_id)
        if not isinstance(index_version, str) or not index_version.strip():
            raise ValueError("index_version must not be empty")
        self._owner_id = owner_id
        self._notion_database_id = notion_database_id
        self._transport = transport
        self._index_alias = _private_alias(index_alias)
        self._index_version = index_version

    def write(
        self,
        chunks: Sequence[NotionKnowledgeChunk] = (),
        *,
        embeddings: Sequence[Sequence[float]] | None = None,
        deleted_page_ids: Sequence[str] = (),
    ) -> IndexWriteResult:
        chunks = tuple(chunks)
        deleted_page_ids = self._validate_deleted_pages(deleted_page_ids)
        if embeddings is not None and len(embeddings) != len(chunks):
            raise ValueError("embeddings must have one vector per chunk")
        normalized_embeddings = None
        if embeddings is not None:
            normalized_embeddings = tuple(_validate_embedding(embedding) for embedding in embeddings)

        document_ids: list[str] = []
        for chunk in chunks:
            _validate_chunk_identity(chunk)
            if chunk.owner_id != self._owner_id or chunk.notion_database_id != self._notion_database_id:
                raise ValueError("chunk is outside the writer owner/database scope")
            document_id = stable_document_id(chunk)
            if document_id in document_ids:
                raise ValueError("duplicate chunk document ID")
            document_ids.append(document_id)

        page_ids = set(deleted_page_ids)
        page_ids.update(chunk.page_id for chunk in chunks)
        if page_ids:
            self._delete_pages(tuple(sorted(page_ids)))

        if not chunks:
            return IndexWriteResult(deleted_page_ids=tuple(sorted(page_ids)))

        body = self._bulk_body(chunks, normalized_embeddings)
        try:
            response = self._transport.bulk(
                index=self._index_alias,
                body=body,
                headers={"Content-Type": "application/x-ndjson"},
            )
        except Exception as exc:
            raise RuntimeError("Elasticsearch bulk request failed") from exc
        self._ensure_bulk_success(response, len(chunks))
        return IndexWriteResult(
            indexed_count=len(chunks),
            deleted_page_ids=tuple(sorted(page_ids)),
            document_ids=tuple(document_ids),
        )

    def _validate_deleted_pages(self, page_ids: Sequence[str]) -> tuple[str, ...]:
        normalized = []
        for page_id in page_ids:
            if not isinstance(page_id, str) or not page_id.strip():
                raise ValueError("deleted_page_ids must contain non-empty strings")
            normalized.append(page_id)
        return tuple(sorted(set(normalized)))

    def _delete_pages(self, page_ids: tuple[str, ...]) -> None:
        body = {
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"owner_id": str(self._owner_id)}},
                        {"term": {"notion_database_id": self._notion_database_id}},
                        {"terms": {"notion_page_id": list(page_ids)}},
                    ]
                }
            }
        }
        try:
            response = self._transport.delete_by_query(
                index=self._index_alias,
                body=body,
                headers={"Content-Type": "application/json"},
            )
        except Exception as exc:
            raise RuntimeError("Elasticsearch delete-by-query request failed") from exc
        if not isinstance(response, Mapping) or response.get("timed_out") is True:
            raise RuntimeError("Elasticsearch delete-by-query response is invalid")
        failures = response.get("failures", [])
        if not isinstance(failures, list) or failures:
            raise RuntimeError("Elasticsearch delete-by-query reported failures")

    def _bulk_body(
        self,
        chunks: tuple[NotionKnowledgeChunk, ...],
        embeddings: Sequence[Sequence[float]] | None,
    ) -> str:
        lines: list[str] = []
        for index, chunk in enumerate(chunks):
            document_id = stable_document_id(chunk)
            document: dict[str, Any] = {
                "owner_id": str(chunk.owner_id),
                "notion_database_id": chunk.notion_database_id,
                "notion_page_id": chunk.page_id,
                "page_id": chunk.page_id,
                "page_title": chunk.title,
                "page_url": chunk.url,
                "title": chunk.title,
                "url": chunk.url,
                "last_edited_time": chunk.last_edited_time,
                "content_hash": chunk.content_hash,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "text": chunk.content,
                "index_version": self._index_version,
            }
            if embeddings is not None:
                document["embedding"] = list(embeddings[index])
            lines.append(json.dumps({"index": {"_index": self._index_alias, "_id": document_id}}, ensure_ascii=False))
            lines.append(json.dumps(document, ensure_ascii=False))
        return "\n".join(lines) + "\n"

    @staticmethod
    def _ensure_bulk_success(response: Mapping[str, Any], expected_count: int) -> None:
        if not isinstance(response, Mapping) or response.get("errors") is True:
            raise RuntimeError("Elasticsearch bulk response reported errors")
        items = response.get("items")
        if not isinstance(items, list) or len(items) != expected_count:
            raise RuntimeError("Elasticsearch bulk response is incomplete")
        for item in items:
            if not isinstance(item, Mapping):
                raise RuntimeError("Elasticsearch bulk response contains an invalid item")
            operation = item.get("index")
            if not isinstance(operation, Mapping) or operation.get("error") is not None:
                raise RuntimeError("Elasticsearch bulk response contains an item error")
