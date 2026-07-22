"""Private Elasticsearch retrieval for the Stage 13 Notion index."""

from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Real
from typing import Any, Mapping, Protocol, Sequence

import httpx

from app.services.embedding import EMBEDDING_DIMS
from app.services.notion_retrieval import (
    NotionKnowledgeChunk,
    NotionSearchHit,
    NotionRetrievalResult,
)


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


def _scope_filters(owner_id: int, notion_database_id: str) -> list[dict[str, dict[str, str]]]:
    return [
        {"term": {"owner_id": str(owner_id)}},
        {"term": {"notion_database_id": notion_database_id}},
    ]


def _standard_retriever(query: str, filters: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "standard": {
            "query": {
                "bool": {
                    "filter": list(filters),
                    "must": [
                        {
                            "multi_match": {
                                "query": query,
                                "fields": ["page_title^2", "content"],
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
) -> dict[str, Any]:
    filters = _scope_filters(owner_id, notion_database_id)
    if query_embedding is None:
        return {
            "size": top_k,
            "query": _standard_retriever(query, filters)["standard"]["query"],
        }

    return {
        "size": top_k,
        "retriever": {
            "rrf": {
                "retrievers": [
                    _standard_retriever(query, filters),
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
) -> dict[str, Any]:
    filters = _scope_filters(owner_id, notion_database_id)
    return {
        "size": top_k,
        "query": _standard_retriever(query, filters)["standard"]["query"],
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


def _parse_hit(raw_hit: object, owner_id: int, notion_database_id: str) -> NotionSearchHit:
    if not isinstance(raw_hit, Mapping):
        raise _ElasticsearchProviderError("invalid_hit")
    source = raw_hit.get("_source")
    if not isinstance(source, Mapping):
        raise _ElasticsearchProviderError("missing_source")

    source_owner = source.get("owner_id")
    if source_owner is not None and str(source_owner) != str(owner_id):
        raise _ElasticsearchProviderError("owner_scope_mismatch")
    source_database = source.get("notion_database_id")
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
    return NotionSearchHit(
        page_id=page_id,
        title=title,
        url=url,
        last_edited_time=last_edited_time,
        content_hash=content_hash,
        chunk_index=chunk_index,
        content=content,
        score=float(score),
    )


def _parse_chunk_snapshot(raw_hit: object, owner_id: int, notion_database_id: str) -> NotionKnowledgeChunk:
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
    )


class ElasticsearchNotionChunkSnapshotReader:
    """Read one private owner/database chunk snapshot from Elasticsearch."""

    def __init__(self, *, index_alias: str, transport: ElasticsearchTransport):
        _validate_private_index_alias(index_alias)
        self._index_alias = index_alias
        self._transport = transport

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
                "query": {"bool": {"filter": _scope_filters(owner_id, notion_database_id)}},
            }
            if search_after is not None:
                body["search_after"] = search_after
            payload = self._transport.search(index=self._index_alias, body=body, headers={})
            hits_container = payload.get("hits") if isinstance(payload, Mapping) else None
            raw_hits = hits_container.get("hits") if isinstance(hits_container, Mapping) else None
            if not isinstance(raw_hits, list):
                raise RuntimeError("invalid_elasticsearch_snapshot_response")
            for raw_hit in raw_hits:
                chunk = _parse_chunk_snapshot(raw_hit, owner_id, notion_database_id)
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

    def __init__(self, *, index_alias: str, transport: ElasticsearchTransport):
        _validate_private_index_alias(index_alias)
        self._index_alias = index_alias
        self._transport = transport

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
            if normalized_embedding is not None:
                lexical_payload = self._transport.search(
                    index=self._index_alias,
                    body={
                        "size": 1,
                        "query": _standard_retriever(
                            query,
                            _scope_filters(owner_id, notion_database_id),
                        )["standard"]["query"],
                    },
                    headers={},
                )
                lexical_hits_container = (
                    lexical_payload.get("hits")
                    if isinstance(lexical_payload, Mapping)
                    else None
                )
                lexical_hits = (
                    lexical_hits_container.get("hits")
                    if isinstance(lexical_hits_container, Mapping)
                    else None
                )
                if not isinstance(lexical_hits, list):
                    raise _ElasticsearchProviderError("invalid_lexical_gate_response")
                if not lexical_hits:
                    return NotionRetrievalResult.no_match("lexical_no_match")
                _parse_hit(lexical_hits[0], owner_id, notion_database_id)
            body = _search_body(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                query=query,
                top_k=top_k,
                query_embedding=normalized_embedding,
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
            hits = tuple(_parse_hit(raw_hit, owner_id, notion_database_id) for raw_hit in raw_hits[:top_k])
            return NotionRetrievalResult.hit(hits)
        except _ElasticsearchProviderError as exc:
            return NotionRetrievalResult.unavailable(exc.reason)
        except Exception:
            return NotionRetrievalResult.unavailable("elasticsearch_unavailable")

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
