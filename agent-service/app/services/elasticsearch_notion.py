"""Private Elasticsearch retrieval for the Stage 13 Notion index."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from numbers import Real
from typing import Any, Mapping, Protocol, Sequence

import httpx

from app.services.embedding import EMBEDDING_DIMS
from app.services.notion_retrieval import (
    NotionKnowledgeChunk,
    NotionSearchHit,
    NotionRetrievalResult,
    dedupe_notion_hits,
)


PARENT_CHILD_CHUNKING_VERSION = "parent-child-v1"
SUPPORTED_INDEX_VERSIONS = frozenset({"v1", "v2"})


class ElasticsearchTransport(Protocol):
    """Transport seam for deterministic tests and a replaceable ES client."""

    def search(
        self,
        *,
        index: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...

    def bulk(
        self,
        *,
        index: str,
        body: str,
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...

    def delete_by_query(
        self,
        *,
        index: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...

    def mget(
        self,
        *,
        index: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...


class HttpxElasticsearchTransport:
    """Minimal Elasticsearch HTTP transport using an injected httpx client."""

    def __init__(self, *, base_url: str, api_key: str = "", client: httpx.Client | None = None):
        if not base_url.strip():
            raise ValueError("Elasticsearch base_url must not be empty")
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.Client()
        self._headers = {"Content-Type": "application/json"}
        if api_key.strip():
            self._headers["Authorization"] = f"ApiKey {api_key}"

    def search(
        self,
        *,
        index: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        request_headers = {**self._headers, **dict(headers)}
        response = self._client.post(
            f"{self._base_url}/{index}/_search",
            headers=request_headers,
            json=dict(body),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ValueError("Elasticsearch response must be an object")
        return payload

    def bulk(
        self,
        *,
        index: str,
        body: str,
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        request_headers = {**self._headers, **dict(headers)}
        request_headers["Content-Type"] = "application/x-ndjson"
        response = self._client.post(
            f"{self._base_url}/{index}/_bulk",
            headers=request_headers,
            content=body,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ValueError("Elasticsearch bulk response must be an object")
        return payload

    def delete_by_query(
        self,
        *,
        index: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        request_headers = {**self._headers, **dict(headers)}
        request_headers["Content-Type"] = "application/json"
        response = self._client.post(
            f"{self._base_url}/{index}/_delete_by_query",
            params={"conflicts": "proceed", "refresh": "true"},
            headers=request_headers,
            json=dict(body),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ValueError("Elasticsearch delete-by-query response must be an object")
        return payload

    def mget(
        self,
        *,
        index: str,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        request_headers = {**self._headers, **dict(headers)}
        request_headers["Content-Type"] = "application/json"
        response = self._client.post(
            f"{self._base_url}/{index}/_mget",
            headers=request_headers,
            json=dict(body),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ValueError("Elasticsearch mget response must be an object")
        return payload


class _ElasticsearchProviderError(RuntimeError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


SNAPSHOT_PAGE_SIZE = 1000
LEXICAL_MINIMUM_SHOULD_MATCH = "30%"


def _validate_private_index_alias(index_alias: str) -> None:
    public_aliases = {"knowledge_vectors", "public_knowledge_vectors", "public_knowledge"}
    if (
        not index_alias.strip()
        or "/" in index_alias
        or " " in index_alias
        or index_alias in public_aliases
        or index_alias.startswith("public_")
    ):
        raise ValueError("private Elasticsearch index alias is invalid")


def _scope_filters(
    owner_id: int,
    notion_database_id: str,
    *,
    doc_kind: str | None = None,
) -> list[dict[str, dict[str, str]]]:
    filters = [
        {"term": {"owner_id": str(owner_id)}},
        {"term": {"notion_database_id": notion_database_id}},
    ]
    if doc_kind is not None:
        filters.append({"term": {"doc_kind": doc_kind}})
    return filters


def _standard_retriever(
    query: str,
    filters: Sequence[Mapping[str, Any]],
    *,
    index_version: str,
) -> dict[str, Any]:
    fields = (
        ["page_title^2", "heading_path_text^2", "section_title^2", "search_text"]
        if index_version == "v2"
        else ["page_title^2", "content"]
    )
    return {
        "standard": {
            "query": {
                "bool": {
                    "filter": list(filters),
                    "must": [
                        {
                            "multi_match": {
                                "query": query,
                                "fields": fields,
                                "type": "best_fields",
                                "minimum_should_match": LEXICAL_MINIMUM_SHOULD_MATCH,
                            }
                        }
                    ],
                }
            }
        }
    }


def _knn_retriever(
    query_embedding: Sequence[float],
    filters: Sequence[Mapping[str, Any]],
    top_k: int,
) -> dict[str, Any]:
    return {
        "knn": {
            "field": "embedding",
            "query_vector": list(query_embedding),
            "k": max(top_k * 4, 20),
            "num_candidates": max(top_k * 10, 100),
            "filter": list(filters),
        }
    }


def _search_body(
    *,
    owner_id: int,
    notion_database_id: str,
    query: str,
    top_k: int,
    query_embedding: Sequence[float] | None,
    index_version: str,
) -> dict[str, Any]:
    filters = _scope_filters(
        owner_id,
        notion_database_id,
        doc_kind="child" if index_version == "v2" else None,
    )
    if query_embedding is None:
        return {
            "size": top_k,
            "query": _standard_retriever(
                query,
                filters,
                index_version=index_version,
            )["standard"]["query"],
        }

    return {
        "size": top_k,
        "retriever": {
            "rrf": {
                "retrievers": [
                    _standard_retriever(query, filters, index_version=index_version),
                    _knn_retriever(query_embedding, filters, top_k),
                ],
                "rank_window_size": max(top_k * 5, 50),
                "rank_constant": 20,
            }
        },
    }


def _hybrid_search_body(
    *,
    owner_id: int,
    notion_database_id: str,
    query: str,
    top_k: int,
    query_embedding: Sequence[float],
    index_version: str,
) -> dict[str, Any]:
    filters = _scope_filters(
        owner_id,
        notion_database_id,
        doc_kind="child" if index_version == "v2" else None,
    )
    return {
        "size": top_k,
        "query": _standard_retriever(
            query,
            filters,
            index_version=index_version,
        )["standard"]["query"],
        "knn": _knn_retriever(query_embedding, filters, top_k)["knn"],
    }


def _is_rrf_license_error(error: Exception) -> bool:
    if not isinstance(error, httpx.HTTPStatusError) or error.response.status_code != 403:
        return False
    try:
        payload = error.response.json()
    except ValueError:
        return False
    error_payload = payload.get("error") if isinstance(payload, Mapping) else None
    if not isinstance(error_payload, Mapping):
        return False
    feature = error_payload.get("license.expired.feature")
    reason = error_payload.get("reason")
    return feature == "Reciprocal Rank Fusion (RRF)" or (
        isinstance(reason, str) and "Reciprocal Rank Fusion" in reason
    )


def _required_source_value(source: Mapping[str, Any], names: Sequence[str], field: str) -> Any:
    for name in names:
        value = source.get(name)
        if isinstance(value, str) and value.strip():
            return value
        if name == "chunk_index" and isinstance(value, int) and not isinstance(value, bool):
            return value
    raise _ElasticsearchProviderError(f"missing_source_field:{field}")


def _required_int(source: Mapping[str, Any], field: str) -> int:
    value = source.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _ElasticsearchProviderError(f"invalid_source_field:{field}")
    return value


def _required_heading_path(source: Mapping[str, Any]) -> tuple[str, ...]:
    value = source.get("heading_path")
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise _ElasticsearchProviderError("invalid_source_field:heading_path")
    return tuple(value)


def _parse_hit(
    raw_hit: object,
    owner_id: int,
    notion_database_id: str,
    *,
    require_parent: bool = False,
) -> NotionSearchHit:
    if not isinstance(raw_hit, Mapping):
        raise _ElasticsearchProviderError("invalid_hit")
    source = raw_hit.get("_source")
    if not isinstance(source, Mapping):
        raise _ElasticsearchProviderError("missing_source")

    source_owner = source.get("owner_id")
    if source_owner is None and require_parent:
        raise _ElasticsearchProviderError("owner_scope_mismatch")
    if source_owner is not None and str(source_owner) != str(owner_id):
        raise _ElasticsearchProviderError("owner_scope_mismatch")
    source_database = source.get("notion_database_id")
    if source_database is None and require_parent:
        raise _ElasticsearchProviderError("database_scope_mismatch")
    if source_database is not None and source_database != notion_database_id:
        raise _ElasticsearchProviderError("database_scope_mismatch")

    score = raw_hit.get("_score")
    if not isinstance(score, Real) or isinstance(score, bool) or not math.isfinite(float(score)):
        raise _ElasticsearchProviderError("invalid_score")

    page_id = _required_source_value(source, ("notion_page_id", "page_id"), "page_id")
    title = _required_source_value(source, ("page_title", "title"), "title")
    url = _required_source_value(source, ("page_url", "url"), "url")
    last_edited_time = _required_source_value(source, ("last_edited_time",), "last_edited_time")
    content_hash = _required_source_value(source, ("content_hash",), "content_hash")
    chunk_index = _required_source_value(source, ("chunk_index",), "chunk_index")
    content = _required_source_value(source, ("content",), "content")
    if isinstance(chunk_index, bool) or not isinstance(chunk_index, int) or chunk_index < 0:
        raise _ElasticsearchProviderError("invalid_source_field:chunk_index")

    heading_path: tuple[str, ...] = ()
    heading_path_text = ""
    section_title = ""
    heading_level = 0
    segment_index = 0
    chunking_version = "char-v1"
    parent_id: str | None = None
    parent_index = 0
    parent_segment_index = 0
    if require_parent:
        if source.get("index_version") != "v2":
            raise _ElasticsearchProviderError("stale_index_version")
        if source.get("doc_kind") != "child":
            raise _ElasticsearchProviderError("invalid_source_field:doc_kind")
        if source.get("chunking_version") != PARENT_CHILD_CHUNKING_VERSION:
            raise _ElasticsearchProviderError("stale_chunking_version")
        parent_id = _required_source_value(source, ("parent_id",), "parent_id")
        heading_path = _required_heading_path(source)
        heading_path_text = _required_source_value(source, ("heading_path_text",), "heading_path_text")
        section_title = _required_source_value(source, ("section_title",), "section_title")
        heading_level = _required_int(source, "heading_level")
        segment_index = _required_int(source, "segment_index")
        parent_index = _required_int(source, "parent_index")
        parent_segment_index = _required_int(source, "parent_segment_index")
        chunking_version = PARENT_CHILD_CHUNKING_VERSION
    return NotionSearchHit(
        page_id=page_id,
        title=title,
        url=url,
        last_edited_time=last_edited_time,
        content_hash=content_hash,
        chunk_index=chunk_index,
        content=content,
        score=float(score),
        heading_path=heading_path,
        heading_path_text=heading_path_text,
        section_title=section_title,
        heading_level=heading_level,
        segment_index=segment_index,
        chunking_version=chunking_version,
        parent_id=parent_id,
        parent_index=parent_index,
        parent_segment_index=parent_segment_index,
    )


def _parse_parent_document(
    raw_document: object,
    owner_id: int,
    notion_database_id: str,
    expected_parent_id: str,
) -> str:
    if not isinstance(raw_document, Mapping):
        raise _ElasticsearchProviderError("invalid_parent_document")
    if raw_document.get("found") is not True:
        raise _ElasticsearchProviderError("parent_hydration_missing")
    document_id = raw_document.get("_id")
    if document_id != expected_parent_id:
        raise _ElasticsearchProviderError("parent_id_mismatch")
    source = raw_document.get("_source")
    if not isinstance(source, Mapping):
        raise _ElasticsearchProviderError("missing_parent_source")
    if str(source.get("owner_id")) != str(owner_id):
        raise _ElasticsearchProviderError("owner_scope_mismatch")
    if source.get("notion_database_id") != notion_database_id:
        raise _ElasticsearchProviderError("database_scope_mismatch")
    if source.get("doc_kind") != "parent":
        raise _ElasticsearchProviderError("invalid_source_field:doc_kind")
    if source.get("parent_id") != expected_parent_id:
        raise _ElasticsearchProviderError("parent_id_mismatch")
    if source.get("chunking_version") != PARENT_CHILD_CHUNKING_VERSION:
        raise _ElasticsearchProviderError("stale_chunking_version")
    if source.get("index_version") != "v2":
        raise _ElasticsearchProviderError("stale_index_version")
    _required_heading_path(source)
    _required_source_value(source, ("heading_path_text",), "heading_path_text")
    _required_source_value(source, ("section_title",), "section_title")
    _required_int(source, "heading_level")
    _required_int(source, "parent_index")
    _required_int(source, "parent_segment_index")
    return _required_source_value(source, ("content",), "content")


def _parse_chunk_snapshot(
    raw_hit: object,
    owner_id: int,
    notion_database_id: str,
    *,
    index_version: str,
) -> NotionKnowledgeChunk:
    if not isinstance(raw_hit, Mapping):
        raise _ElasticsearchProviderError("invalid_snapshot_hit")
    source = raw_hit.get("_source")
    if not isinstance(source, Mapping):
        raise _ElasticsearchProviderError("missing_snapshot_source")

    source_owner = source.get("owner_id")
    if source_owner is None or str(source_owner) != str(owner_id):
        raise _ElasticsearchProviderError("owner_scope_mismatch")
    source_database = source.get("notion_database_id")
    if source_database != notion_database_id:
        raise _ElasticsearchProviderError("database_scope_mismatch")

    page_id = _required_source_value(source, ("notion_page_id", "page_id"), "page_id")
    title = _required_source_value(source, ("page_title", "title"), "title")
    url = _required_source_value(source, ("page_url", "url"), "url")
    last_edited_time = _required_source_value(source, ("last_edited_time",), "last_edited_time")
    content_hash = _required_source_value(source, ("content_hash",), "content_hash")
    chunk_index = _required_source_value(source, ("chunk_index",), "chunk_index")
    content = _required_source_value(source, ("content", "text"), "content")
    if not isinstance(chunk_index, int) or isinstance(chunk_index, bool) or chunk_index < 0:
        raise _ElasticsearchProviderError("invalid_snapshot_chunk_index")
    heading_path: tuple[str, ...] = ()
    heading_path_text = ""
    section_title = ""
    heading_level = 0
    segment_index = 0
    parent_id: str | None = None
    parent_index = 0
    parent_segment_index = 0
    chunking_version = "char-v1"
    if index_version == "v2":
        if source.get("index_version") != "v2":
            raise _ElasticsearchProviderError("stale_index_version")
        if source.get("doc_kind") != "child":
            raise _ElasticsearchProviderError("invalid_snapshot_doc_kind")
        if source.get("chunking_version") != PARENT_CHILD_CHUNKING_VERSION:
            raise _ElasticsearchProviderError("stale_chunking_version")
        parent_id = _required_source_value(source, ("parent_id",), "parent_id")
        heading_path = _required_heading_path(source)
        heading_path_text = _required_source_value(source, ("heading_path_text",), "heading_path_text")
        section_title = _required_source_value(source, ("section_title",), "section_title")
        heading_level = _required_int(source, "heading_level")
        segment_index = _required_int(source, "segment_index")
        parent_index = _required_int(source, "parent_index")
        parent_segment_index = _required_int(source, "parent_segment_index")
        chunking_version = PARENT_CHILD_CHUNKING_VERSION
    return NotionKnowledgeChunk(
        owner_id=owner_id,
        notion_database_id=notion_database_id,
        page_id=page_id,
        title=title,
        url=url,
        last_edited_time=last_edited_time,
        content_hash=content_hash,
        chunk_index=chunk_index,
        content=content,
        heading_path=heading_path,
        heading_path_text=heading_path_text,
        section_title=section_title,
        heading_level=heading_level,
        segment_index=segment_index,
        chunking_version=chunking_version,
        parent_id=parent_id,
        parent_index=parent_index,
        parent_segment_index=parent_segment_index,
    )


class ElasticsearchNotionChunkSnapshotReader:
    """Read one private owner/database chunk snapshot from Elasticsearch."""

    def __init__(
        self,
        *,
        index_alias: str,
        transport: ElasticsearchTransport,
        index_version: str = "v1",
    ):
        _validate_private_index_alias(index_alias)
        if index_version not in SUPPORTED_INDEX_VERSIONS:
            raise ValueError("unsupported private index version")
        self._index_alias = index_alias
        self._transport = transport
        self._index_version = index_version

    def load_chunks(self, *, owner_id: int, notion_database_id: str) -> tuple[NotionKnowledgeChunk, ...]:
        if owner_id <= 0 or not notion_database_id.strip():
            raise ValueError("invalid_private_index_scope")

        chunks: list[NotionKnowledgeChunk] = []
        seen_chunk_keys: set[tuple[str, int]] = set()
        search_after: list[Any] | None = None
        while True:
            body: dict[str, Any] = {
                "size": SNAPSHOT_PAGE_SIZE,
                "track_total_hits": False,
                "_source": [
                    "owner_id",
                    "notion_database_id",
                    "notion_page_id",
                    "page_id",
                    "page_title",
                    "title",
                    "page_url",
                    "url",
                    "last_edited_time",
                    "content_hash",
                    "chunk_index",
                    "content",
                    "text",
                ],
                "sort": [
                    {"notion_page_id": "asc"},
                    {"chunk_index": "asc"},
                ],
                "query": {
                    "bool": {
                        "filter": _scope_filters(
                            owner_id,
                            notion_database_id,
                            doc_kind="child" if self._index_version == "v2" else None,
                        )
                    }
                },
            }
            if self._index_version == "v2":
                body["_source"].extend([
                    "heading_path",
                    "heading_path_text",
                    "section_title",
                    "heading_level",
                    "segment_index",
                    "doc_kind",
                    "parent_id",
                    "parent_index",
                    "parent_segment_index",
                    "chunking_version",
                    "index_version",
                ])
            if search_after is not None:
                body["search_after"] = search_after
            payload = self._transport.search(index=self._index_alias, body=body, headers={})
            hits_container = payload.get("hits") if isinstance(payload, Mapping) else None
            raw_hits = hits_container.get("hits") if isinstance(hits_container, Mapping) else None
            if not isinstance(raw_hits, list):
                raise RuntimeError("invalid_elasticsearch_snapshot_response")
            for raw_hit in raw_hits:
                chunk = _parse_chunk_snapshot(
                    raw_hit,
                    owner_id,
                    notion_database_id,
                    index_version=self._index_version,
                )
                chunk_key = (chunk.page_id, chunk.chunk_index)
                if chunk_key in seen_chunk_keys:
                    raise RuntimeError("duplicate_elasticsearch_snapshot_chunk")
                seen_chunk_keys.add(chunk_key)
                chunks.append(chunk)
            if len(raw_hits) < SNAPSHOT_PAGE_SIZE:
                return tuple(chunks)
            last_hit = raw_hits[-1]
            sort_values = last_hit.get("sort") if isinstance(last_hit, Mapping) else None
            if not isinstance(sort_values, list) or len(sort_values) != 2:
                raise RuntimeError("missing_elasticsearch_snapshot_sort")
            if search_after is not None and tuple(sort_values) <= tuple(search_after):
                raise RuntimeError("elasticsearch_snapshot_search_after_not_advanced")
            search_after = sort_values


class ElasticsearchNotionRetriever:
    """Private RRF retriever with mandatory owner and database filtering."""

    def __init__(
        self,
        *,
        index_alias: str,
        transport: ElasticsearchTransport,
        index_version: str = "v1",
    ):
        _validate_private_index_alias(index_alias)
        if index_version not in SUPPORTED_INDEX_VERSIONS:
            raise ValueError("unsupported private index version")
        self._index_alias = index_alias
        self._transport = transport
        self._index_version = index_version

    def search(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
        query: str,
        top_k: int = 5,
        query_embedding: Sequence[float] | None = None,
    ) -> NotionRetrievalResult:
        if not query.strip():
            return NotionRetrievalResult.no_match("empty_query")
        if top_k <= 0:
            return NotionRetrievalResult.no_match("invalid_top_k")
        if owner_id <= 0 or not notion_database_id.strip():
            return NotionRetrievalResult.unavailable("invalid_private_index_scope")

        try:
            normalized_embedding = self._validate_embedding(query_embedding)
            body = _search_body(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                query=query,
                top_k=top_k,
                query_embedding=normalized_embedding,
                index_version=self._index_version,
            )
            try:
                payload = self._transport.search(
                    index=self._index_alias,
                    body=body,
                    headers={},
                )
            except Exception as error:
                if normalized_embedding is None or not _is_rrf_license_error(error):
                    raise
                payload = self._transport.search(
                    index=self._index_alias,
                    body=_hybrid_search_body(
                        owner_id=owner_id,
                        notion_database_id=notion_database_id,
                        query=query,
                        top_k=top_k,
                        query_embedding=normalized_embedding,
                        index_version=self._index_version,
                    ),
                    headers={},
                )
            hits_container = payload.get("hits") if isinstance(payload, Mapping) else None
            if not isinstance(hits_container, Mapping):
                raise _ElasticsearchProviderError("invalid_hits_response")
            raw_hits = hits_container.get("hits")
            if not isinstance(raw_hits, list):
                raise _ElasticsearchProviderError("invalid_hits_response")
            if not raw_hits:
                return NotionRetrievalResult.no_match()
            hits = tuple(
                _parse_hit(
                    raw_hit,
                    owner_id,
                    notion_database_id,
                    require_parent=self._index_version == "v2",
                )
                for raw_hit in raw_hits[:top_k]
            )
            hits = dedupe_notion_hits(hits, limit=top_k)
            if self._index_version == "v2":
                hits = self._hydrate_parent_context(
                    hits,
                    owner_id=owner_id,
                    notion_database_id=notion_database_id,
                )
            return NotionRetrievalResult.hit(hits)
        except _ElasticsearchProviderError as exc:
            return NotionRetrievalResult.unavailable(exc.reason)
        except Exception:
            return NotionRetrievalResult.unavailable("elasticsearch_unavailable")

    def _hydrate_parent_context(
        self,
        hits: Sequence[NotionSearchHit],
        *,
        owner_id: int,
        notion_database_id: str,
    ) -> tuple[NotionSearchHit, ...]:
        parent_ids = tuple(dict.fromkeys(hit.parent_id for hit in hits))
        if any(parent_id is None or not parent_id.strip() for parent_id in parent_ids):
            raise _ElasticsearchProviderError("parent_hydration_missing_id")
        requested_ids = tuple(parent_id for parent_id in parent_ids if parent_id is not None)
        try:
            payload = self._transport.mget(
                index=self._index_alias,
                body={
                    "docs": [
                        {
                            "_id": parent_id,
                            "_source": [
                                "owner_id",
                                "notion_database_id",
                                "notion_page_id",
                                "page_id",
                                "page_title",
                                "page_url",
                                "title",
                                "url",
                                "last_edited_time",
                                "content_hash",
                                "content",
                                "heading_path",
                                "heading_path_text",
                                "section_title",
                                "heading_level",
                                "doc_kind",
                                "parent_id",
                                "parent_index",
                                "parent_segment_index",
                                "chunking_version",
                                "index_version",
                            ],
                        }
                        for parent_id in requested_ids
                    ]
                },
                headers={},
            )
        except Exception as exc:
            raise _ElasticsearchProviderError("parent_hydration_unavailable") from exc

        raw_documents = payload.get("docs") if isinstance(payload, Mapping) else None
        if not isinstance(raw_documents, list) or len(raw_documents) != len(requested_ids):
            raise _ElasticsearchProviderError("parent_hydration_invalid_response")
        parent_content_by_id: dict[str, str] = {}
        for raw_document in raw_documents:
            document_id = raw_document.get("_id") if isinstance(raw_document, Mapping) else None
            if document_id not in requested_ids or document_id in parent_content_by_id:
                raise _ElasticsearchProviderError("parent_hydration_invalid_response")
            parent_content_by_id[document_id] = _parse_parent_document(
                raw_document,
                owner_id,
                notion_database_id,
                document_id,
            )
        if set(parent_content_by_id) != set(requested_ids):
            raise _ElasticsearchProviderError("parent_hydration_missing")
        return tuple(
            replace(hit, parent_content=parent_content_by_id[hit.parent_id])
            for hit in hits
            if hit.parent_id is not None
        )

    @staticmethod
    def _validate_embedding(query_embedding: Sequence[float] | None) -> tuple[float, ...] | None:
        if query_embedding is None:
            return None
        if not isinstance(query_embedding, Sequence) or isinstance(query_embedding, (str, bytes)):
            raise _ElasticsearchProviderError("invalid_query_embedding")
        normalized: list[float] = []
        for value in query_embedding:
            if not isinstance(value, Real) or isinstance(value, bool) or not math.isfinite(float(value)):
                raise _ElasticsearchProviderError("invalid_query_embedding")
            normalized.append(float(value))
        if len(normalized) != EMBEDDING_DIMS:
            raise _ElasticsearchProviderError("invalid_query_embedding")
        norm = math.sqrt(sum(value * value for value in normalized))
        if not math.isfinite(norm) or norm == 0.0:
            raise _ElasticsearchProviderError("invalid_query_embedding")
        return tuple(normalized)
