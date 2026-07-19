"""Private Elasticsearch retrieval for the Stage 13 Notion index."""

from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Real
from typing import Any, Mapping, Protocol, Sequence

import httpx

from app.services.notion_retrieval import NotionSearchHit, NotionRetrievalResult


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


class HttpxElasticsearchTransport:
    """Minimal Elasticsearch HTTP transport using an injected httpx client."""

    def __init__(self, *, base_url: str, api_key: str, client: httpx.Client | None = None):
        if not base_url.strip():
            raise ValueError("Elasticsearch base_url must not be empty")
        if not api_key.strip():
            raise ValueError("Elasticsearch api_key must not be empty")
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.Client()
        self._headers = {
            "Authorization": f"ApiKey {api_key}",
            "Content-Type": "application/json",
        }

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


class _ElasticsearchProviderError(RuntimeError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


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


class ElasticsearchNotionRetriever:
    """Private RRF retriever with mandatory owner and database filtering."""

    def __init__(self, *, index_alias: str, transport: ElasticsearchTransport):
        public_aliases = {"knowledge_vectors", "public_knowledge_vectors", "public_knowledge"}
        if (
            not index_alias.strip()
            or "/" in index_alias
            or " " in index_alias
            or index_alias in public_aliases
            or index_alias.startswith("public_")
        ):
            raise ValueError("private Elasticsearch index alias is invalid")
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
            body = _search_body(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                query=query,
                top_k=top_k,
                query_embedding=normalized_embedding,
            )
            payload = self._transport.search(
                index=self._index_alias,
                body=body,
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
        if not normalized:
            raise _ElasticsearchProviderError("invalid_query_embedding")
        return tuple(normalized)
