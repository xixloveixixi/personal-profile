"""Safe full rebuild boundary for the private Notion parent-child index."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Mapping, Sequence

from app.services.elasticsearch_notion import ElasticsearchTransport
from app.services.embedding import TextEmbeddingProvider
from app.services.elasticsearch_notion_index import (
    DEFAULT_INDEX_V1_EVAL,
    DEFAULT_INDEX_V2,
    ElasticsearchNotionIndexWriter,
    PARENT_CHILD_CHUNKING_VERSION,
)
from app.services.notion_index_sync import NotionPageSource, sync_private_notion_index


CURRENT_ALIAS = "private_notion_chunks_current"


class NotionIndexRebuildError(RuntimeError):
    """A safe, user-facing reason for refusing or failing a rebuild."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class NotionIndexRebuildResult:
    """Aggregate rebuild evidence without returning private document content."""

    status: str
    fetched_page_count: int
    indexed_document_count: int
    parent_count: int
    child_count: int
    hydrated_parent_count: int


def _scope_filters(owner_id: int, notion_database_id: str) -> list[dict[str, dict[str, str]]]:
    return [
        {"term": {"owner_id": str(owner_id)}},
        {"term": {"notion_database_id": notion_database_id}},
    ]


def _query(filters: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"bool": {"filter": [dict(item) for item in filters]}}


def _total_hits(payload: Mapping[str, Any]) -> int:
    hits = payload.get("hits")
    total = hits.get("total") if isinstance(hits, Mapping) else None
    if isinstance(total, int) and not isinstance(total, bool):
        return total
    if isinstance(total, Mapping):
        value = total.get("value")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    raise NotionIndexRebuildError("invalid_elasticsearch_count_response")


def _count(
    transport: ElasticsearchTransport,
    *,
    index: str = DEFAULT_INDEX_V2,
    filters: Sequence[Mapping[str, Any]],
) -> int:
    try:
        payload = transport.search(
            index=index,
            body={
                "size": 0,
                "track_total_hits": True,
                "query": _query(filters),
            },
            headers={},
        )
    except Exception as exc:
        raise NotionIndexRebuildError("v2_target_unavailable") from exc
    if not isinstance(payload, Mapping):
        raise NotionIndexRebuildError("invalid_elasticsearch_count_response")
    return _total_hits(payload)


def _delete_scope(
    transport: ElasticsearchTransport,
    *,
    index: str = DEFAULT_INDEX_V2,
    owner_id: int,
    notion_database_id: str,
) -> None:
    try:
        response = transport.delete_by_query(
            index=index,
            body={"query": _query(_scope_filters(owner_id, notion_database_id))},
            headers={"Content-Type": "application/json"},
        )
    except Exception as exc:
        raise NotionIndexRebuildError("v2_target_reset_failed") from exc
    if not isinstance(response, Mapping) or response.get("timed_out") is True:
        raise NotionIndexRebuildError("v2_target_reset_failed")
    failures = response.get("failures", [])
    if not isinstance(failures, list) or failures:
        raise NotionIndexRebuildError("v2_target_reset_failed")


def _search_documents(
    transport: ElasticsearchTransport,
    *,
    index: str = DEFAULT_INDEX_V2,
    filters: Sequence[Mapping[str, Any]],
    source_fields: Sequence[str],
    size: int = 10000,
) -> tuple[int, tuple[Mapping[str, Any], ...]]:
    try:
        payload = transport.search(
            index=index,
            body={
                "size": size,
                "track_total_hits": True,
                "_source": list(source_fields),
                "query": _query(filters),
            },
            headers={},
        )
    except Exception as exc:
        raise NotionIndexRebuildError("v2_verification_unavailable") from exc
    if not isinstance(payload, Mapping):
        raise NotionIndexRebuildError("invalid_elasticsearch_search_response")
    total = _total_hits(payload)
    hits_container = payload.get("hits")
    raw_hits = hits_container.get("hits") if isinstance(hits_container, Mapping) else None
    if not isinstance(raw_hits, list) or any(not isinstance(hit, Mapping) for hit in raw_hits):
        raise NotionIndexRebuildError("invalid_elasticsearch_search_response")
    if total > size or len(raw_hits) != total:
        raise NotionIndexRebuildError("v2_verification_limit_exceeded")
    sources: list[Mapping[str, Any]] = []
    for hit in raw_hits:
        source = hit.get("_source")
        if not isinstance(source, Mapping):
            raise NotionIndexRebuildError("invalid_elasticsearch_source")
        sources.append(source)
    return total, tuple(sources)


def _require_scope(source: Mapping[str, Any], owner_id: int, notion_database_id: str) -> None:
    if str(source.get("owner_id")) != str(owner_id):
        raise NotionIndexRebuildError("v2_scope_mismatch")
    if source.get("notion_database_id") != notion_database_id:
        raise NotionIndexRebuildError("v2_scope_mismatch")


def _verify_scope(
    transport: ElasticsearchTransport,
    *,
    owner_id: int,
    notion_database_id: str,
) -> tuple[int, int, int]:
    scope = _scope_filters(owner_id, notion_database_id)
    parent_count, parents = _search_documents(
        transport,
        filters=[*scope, {"term": {"doc_kind": "parent"}}],
        source_fields=[
            "owner_id", "notion_database_id", "doc_kind", "parent_id",
            "chunking_version", "index_version", "content", "embedding",
        ],
    )
    child_count, children = _search_documents(
        transport,
        filters=[*scope, {"term": {"doc_kind": "child"}}],
        source_fields=[
            "owner_id", "notion_database_id", "doc_kind", "parent_id",
            "chunking_version", "index_version", "search_text",
        ],
    )
    vector_count = _count(
        transport,
        filters=[
            *scope,
            {"term": {"doc_kind": "child"}},
            {"exists": {"field": "embedding"}},
        ],
    )
    if vector_count != child_count:
        raise NotionIndexRebuildError("v2_child_embedding_missing")

    parent_by_id: dict[str, Mapping[str, Any]] = {}
    for source in parents:
        _require_scope(source, owner_id, notion_database_id)
        if source.get("doc_kind") != "parent":
            raise NotionIndexRebuildError("v2_parent_kind_invalid")
        if source.get("chunking_version") != PARENT_CHILD_CHUNKING_VERSION:
            raise NotionIndexRebuildError("v2_parent_version_invalid")
        if source.get("index_version") != "v2":
            raise NotionIndexRebuildError("v2_parent_version_invalid")
        parent_id = source.get("parent_id")
        if not isinstance(parent_id, str) or not parent_id.strip() or parent_id in parent_by_id:
            raise NotionIndexRebuildError("v2_parent_id_invalid")
        content = source.get("content")
        if not isinstance(content, str) or not content.strip():
            raise NotionIndexRebuildError("v2_parent_content_missing")
        if "embedding" in source:
            raise NotionIndexRebuildError("v2_parent_embedding_present")
        parent_by_id[parent_id] = source

    child_parent_ids: set[str] = set()
    for source in children:
        _require_scope(source, owner_id, notion_database_id)
        if source.get("doc_kind") != "child":
            raise NotionIndexRebuildError("v2_child_kind_invalid")
        if source.get("chunking_version") != PARENT_CHILD_CHUNKING_VERSION:
            raise NotionIndexRebuildError("v2_child_version_invalid")
        if source.get("index_version") != "v2":
            raise NotionIndexRebuildError("v2_child_version_invalid")
        parent_id = source.get("parent_id")
        if not isinstance(parent_id, str) or not parent_id.strip():
            raise NotionIndexRebuildError("v2_child_parent_missing")
        search_text = source.get("search_text")
        if not isinstance(search_text, str) or not search_text.strip():
            raise NotionIndexRebuildError("v2_child_search_text_missing")
        child_parent_ids.add(parent_id)

    if child_parent_ids != set(parent_by_id):
        raise NotionIndexRebuildError("v2_parent_child_scope_mismatch")
    return parent_count, child_count, len(child_parent_ids)


def verify_private_notion_index_v2(
    *,
    transport: ElasticsearchTransport,
    owner_id: int,
    notion_database_id: str,
) -> tuple[int, int, int]:
    """Verify the live v2 scope without changing its documents or alias."""

    return _verify_scope(
        transport,
        owner_id=owner_id,
        notion_database_id=notion_database_id,
    )


def _verify_v1_eval_scope(
    transport: ElasticsearchTransport,
    *,
    owner_id: int,
    notion_database_id: str,
    expected_count: int,
) -> int:
    """Verify the isolated v1 baseline without inspecting private text."""

    scope = _scope_filters(owner_id, notion_database_id)
    count, documents = _search_documents(
        transport,
        index=DEFAULT_INDEX_V1_EVAL,
        filters=scope,
        source_fields=[
            "owner_id",
            "notion_database_id",
            "content",
            "index_version",
            "embedding",
        ],
    )
    if count != expected_count:
        raise NotionIndexRebuildError("v1_eval_count_mismatch")
    vector_count = _count(
        transport,
        index=DEFAULT_INDEX_V1_EVAL,
        filters=[*scope, {"exists": {"field": "embedding"}}],
    )
    if vector_count != count:
        raise NotionIndexRebuildError("v1_eval_embedding_missing")
    for source in documents:
        _require_scope(source, owner_id, notion_database_id)
        if source.get("index_version") != "v1":
            raise NotionIndexRebuildError("v1_eval_version_invalid")
        content = source.get("content")
        if not isinstance(content, str) or not content.strip():
            raise NotionIndexRebuildError("v1_eval_content_missing")
        if "embedding" not in source:
            raise NotionIndexRebuildError("v1_eval_embedding_missing")
    return count


def rebuild_private_notion_index_v1_eval(
    *,
    source: NotionPageSource,
    transport: ElasticsearchTransport,
    owner_id: int,
    notion_database_id: str,
    embedding_provider: TextEmbeddingProvider,
    reset_target: bool = False,
    target_is_live: bool = False,
    chunk_size: int = 1200,
) -> NotionIndexRebuildResult:
    """Rebuild the fixed, unaliased v1 baseline used by paired evaluation."""

    if target_is_live:
        raise NotionIndexRebuildError("v1_eval_target_is_live")
    scope_count = _count(
        transport,
        index=DEFAULT_INDEX_V1_EVAL,
        filters=_scope_filters(owner_id, notion_database_id),
    )
    if scope_count and not reset_target:
        raise NotionIndexRebuildError("v1_eval_target_not_empty_use_reset")
    if reset_target:
        _delete_scope(
            transport,
            index=DEFAULT_INDEX_V1_EVAL,
            owner_id=owner_id,
            notion_database_id=notion_database_id,
        )

    try:
        sync_result = sync_private_notion_index(
            source=source,
            writer=ElasticsearchNotionIndexWriter(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                transport=transport,
                index_alias=DEFAULT_INDEX_V1_EVAL,
                index_version="v1",
            ),
            owner_id=owner_id,
            notion_database_id=notion_database_id,
            embedding_provider=embedding_provider,
            chunk_size=chunk_size,
            chunking_version="char-v1",
        )
    except Exception as exc:
        raise NotionIndexRebuildError("v1_eval_rebuild_failed") from exc
    if sync_result.status != "synced":
        raise NotionIndexRebuildError(sync_result.reason or "v1_eval_rebuild_unavailable")

    verification_error: NotionIndexRebuildError | None = None
    for attempt in range(5):
        try:
            child_count = _verify_v1_eval_scope(
                transport,
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                expected_count=sync_result.indexed_count,
            )
            break
        except NotionIndexRebuildError as exc:
            verification_error = exc
            if exc.reason not in {
                "v1_eval_verification_unavailable",
                "v1_eval_embedding_missing",
                "v1_eval_count_mismatch",
            } or attempt == 4:
                raise
            time.sleep(1)
    else:
        raise verification_error or NotionIndexRebuildError("v1_eval_verification_unavailable")

    return NotionIndexRebuildResult(
        status="rebuilt",
        fetched_page_count=(
            len(sync_result.created_page_ids)
            + len(sync_result.updated_page_ids)
            + len(sync_result.skipped_page_ids)
        ),
        indexed_document_count=sync_result.indexed_count,
        parent_count=0,
        child_count=child_count,
        hydrated_parent_count=0,
    )


def rebuild_private_notion_index_v2(
    *,
    source: NotionPageSource,
    transport: ElasticsearchTransport,
    owner_id: int,
    notion_database_id: str,
    embedding_provider: TextEmbeddingProvider,
    reset_target: bool = False,
    target_is_live: bool = False,
    chunk_size: int = 1200,
) -> NotionIndexRebuildResult:
    """Rebuild one private scope while keeping the production alias untouched."""

    if target_is_live:
        raise NotionIndexRebuildError("v2_target_is_live")
    scope_count = _count(
        transport,
        filters=_scope_filters(owner_id, notion_database_id),
    )
    if scope_count and not reset_target:
        raise NotionIndexRebuildError("v2_target_not_empty_use_reset")
    if reset_target:
        _delete_scope(
            transport,
            owner_id=owner_id,
            notion_database_id=notion_database_id,
        )

    try:
        sync_result = sync_private_notion_index(
            source=source,
            writer=ElasticsearchNotionIndexWriter(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                transport=transport,
                index_alias=DEFAULT_INDEX_V2,
                index_version="v2",
            ),
            owner_id=owner_id,
            notion_database_id=notion_database_id,
            embedding_provider=embedding_provider,
            chunk_size=chunk_size,
            chunking_version=PARENT_CHILD_CHUNKING_VERSION,
        )
    except Exception as exc:
        raise NotionIndexRebuildError("v2_rebuild_failed") from exc
    if sync_result.status != "synced":
        raise NotionIndexRebuildError(sync_result.reason or "v2_rebuild_unavailable")

    verification_error: NotionIndexRebuildError | None = None
    for attempt in range(5):
        try:
            parent_count, child_count, hydrated_parent_count = _verify_scope(
                transport,
                owner_id=owner_id,
                notion_database_id=notion_database_id,
            )
            break
        except NotionIndexRebuildError as exc:
            verification_error = exc
            if exc.reason not in {
                "v2_parent_child_scope_mismatch",
                "v2_child_embedding_missing",
                "v2_verification_unavailable",
            } or attempt == 4:
                raise
            time.sleep(1)
    else:
        raise verification_error or NotionIndexRebuildError("v2_verification_unavailable")
    return NotionIndexRebuildResult(
        status="rebuilt",
        fetched_page_count=(
            len(sync_result.created_page_ids)
            + len(sync_result.updated_page_ids)
            + len(sync_result.skipped_page_ids)
        ),
        indexed_document_count=sync_result.indexed_count,
        parent_count=parent_count,
        child_count=child_count,
        hydrated_parent_count=hydrated_parent_count,
    )
