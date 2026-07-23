"""Private Elasticsearch index and retrieval boundary for cross-review memory."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from numbers import Real
from typing import Any, Mapping, Sequence

from app.services.elasticsearch_notion import ElasticsearchTransport
from app.services.embedding import EMBEDDING_DIMS


MEMORY_INDEX_VERSION = "v1"
MEMORY_INDEX_ALIAS = "private_interview_memory_current"
MEMORY_INDEX_NAME = "private_interview_memory_v1"
MEMORY_RETRIEVAL_STATUSES = {"active", "improved", "regressed"}


@dataclass(frozen=True)
class InterviewMemoryFact:
    owner_id: int
    event_id: int
    fact_index: int
    subject_type: str
    canonical_fingerprint: str
    aliases: tuple[str, ...]
    topic_key: str
    title: str
    observation: str
    status: str
    event_status: str
    created_at: str
    content: str
    embedding: tuple[float, ...] | None = None


@dataclass(frozen=True)
class MemoryIndexWriteResult:
    indexed_count: int = 0
    invalidated_event_ids: tuple[int, ...] = ()
    document_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class MemorySearchHit:
    document_id: str
    owner_id: int
    event_id: int
    fact_index: int
    subject_type: str
    canonical_fingerprint: str
    topic_key: str
    title: str
    observation: str
    status: str
    created_at: str
    score: float


@dataclass(frozen=True)
class MemoryRetrieveResult:
    status: str
    hits: tuple[MemorySearchHit, ...] = ()
    reason: str | None = None
    fallback_required: bool = False


def memory_index_mapping() -> dict[str, Any]:
    """Return the private, versioned mapping without any public-index fields."""

    return {
        "settings": {"index": {"similarity": {"default": {"type": "BM25"}}}},
        "mappings": {
            "dynamic": "strict",
            "properties": {
                "owner_id": {"type": "long"},
                "event_id": {"type": "long"},
                "fact_index": {"type": "integer"},
                "subject_type": {"type": "keyword"},
                "canonical_fingerprint": {"type": "keyword"},
                "aliases": {"type": "keyword"},
                "topic_key": {"type": "keyword"},
                "title": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
                "observation": {"type": "text"},
                "content": {"type": "text"},
                "status": {"type": "keyword"},
                "event_status": {"type": "keyword"},
                "created_at": {"type": "date"},
                "embedding": {"type": "dense_vector", "dims": EMBEDDING_DIMS, "index": True, "similarity": "cosine"},
                "index_version": {"type": "keyword"},
            },
        },
    }


def stable_memory_document_id(owner_id: int, event_id: int, fact_index: int) -> str:
    _validate_identity(owner_id, event_id, fact_index)
    return f"memory:{owner_id}:{event_id}:{fact_index}"


def _validate_identity(owner_id: int, event_id: int, fact_index: int) -> None:
    if isinstance(owner_id, bool) or not isinstance(owner_id, int) or owner_id <= 0:
        raise ValueError("owner_id must be a positive integer")
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id <= 0:
        raise ValueError("event_id must be a positive integer")
    if isinstance(fact_index, bool) or not isinstance(fact_index, int) or fact_index < 0:
        raise ValueError("fact_index must be a non-negative integer")


def _validate_embedding(value: Sequence[float] | None) -> list[float] | None:
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != EMBEDDING_DIMS:
        raise ValueError(f"embedding must contain exactly {EMBEDDING_DIMS} values")
    result: list[float] = []
    for item in value:
        if not isinstance(item, Real) or isinstance(item, bool) or not math.isfinite(float(item)):
            raise ValueError("embedding must contain only finite numbers")
        result.append(float(item))
    return result


def _validate_fact(fact: InterviewMemoryFact) -> list[float] | None:
    _validate_identity(fact.owner_id, fact.event_id, fact.fact_index)
    if not fact.subject_type.strip() or not fact.canonical_fingerprint.strip() or not fact.topic_key.strip():
        raise ValueError("memory fact identity fields must not be empty")
    if fact.status not in MEMORY_RETRIEVAL_STATUSES | {"archived", "invalid", "merged"}:
        raise ValueError("memory fact status is invalid")
    if fact.event_status not in {"effective", "superseded", "invalidated"}:
        raise ValueError("memory event status is invalid")
    if not fact.created_at.strip():
        raise ValueError("created_at must not be empty")
    return _validate_embedding(fact.embedding)


def _scope_filters(owner_id: int) -> list[dict[str, Any]]:
    return [
        {"term": {"owner_id": owner_id}},
        {"terms": {"status": sorted(MEMORY_RETRIEVAL_STATUSES)}},
        {"term": {"event_status": "effective"}},
    ]


class InterviewMemoryIndexWriter:
    """Idempotent bulk writer for one private owner scope."""

    def __init__(self, *, owner_id: int, transport: ElasticsearchTransport, index_alias: str = MEMORY_INDEX_ALIAS):
        _validate_identity(owner_id, 1, 0)
        if index_alias != MEMORY_INDEX_ALIAS or index_alias.startswith("public_") or "/" in index_alias or " " in index_alias:
            raise ValueError("private interview memory index alias is invalid")
        self._owner_id = owner_id
        self._transport = transport
        self._index_alias = index_alias

    def write(self, facts: Sequence[InterviewMemoryFact]) -> MemoryIndexWriteResult:
        facts = tuple(facts)
        document_ids: list[str] = []
        documents: list[dict[str, Any]] = []
        for fact in facts:
            embedding = _validate_fact(fact)
            if fact.owner_id != self._owner_id:
                raise ValueError("memory fact is outside the writer owner scope")
            document_id = stable_memory_document_id(fact.owner_id, fact.event_id, fact.fact_index)
            if document_id in document_ids:
                raise ValueError("duplicate memory document ID")
            document_ids.append(document_id)
            document: dict[str, Any] = {
                "owner_id": fact.owner_id,
                "event_id": fact.event_id,
                "fact_index": fact.fact_index,
                "subject_type": fact.subject_type,
                "canonical_fingerprint": fact.canonical_fingerprint,
                "aliases": list(fact.aliases),
                "topic_key": fact.topic_key,
                "title": fact.title,
                "observation": fact.observation,
                "status": fact.status,
                "event_status": fact.event_status,
                "created_at": fact.created_at,
                "content": fact.content,
                "index_version": MEMORY_INDEX_VERSION,
            }
            if embedding is not None:
                document["embedding"] = embedding
            documents.append(document)

        if not documents:
            return MemoryIndexWriteResult()
        response = self._transport.bulk(
            index=self._index_alias,
            body=_bulk_body(self._index_alias, document_ids, documents),
            headers={"Content-Type": "application/x-ndjson"},
        )
        _ensure_bulk_success(response, len(documents))
        return MemoryIndexWriteResult(indexed_count=len(documents), document_ids=tuple(document_ids))

    def invalidate_events(self, event_ids: Sequence[int]) -> MemoryIndexWriteResult:
        normalized = sorted(set(event_ids))
        if any(isinstance(event_id, bool) or not isinstance(event_id, int) or event_id <= 0 for event_id in normalized):
            raise ValueError("event_ids must contain positive integers")
        if not normalized:
            return MemoryIndexWriteResult()
        response = self._transport.delete_by_query(
            index=self._index_alias,
            body={"query": {"bool": {"filter": _scope_filters(self._owner_id)[:1] + [{"terms": {"event_id": normalized}}]}}},
            headers={"Content-Type": "application/json"},
        )
        if not isinstance(response, Mapping) or response.get("timed_out") is True or response.get("failures"):
            raise RuntimeError("Elasticsearch memory invalidation failed")
        return MemoryIndexWriteResult(invalidated_event_ids=tuple(normalized))


def _bulk_body(index_alias: str, document_ids: Sequence[str], documents: Sequence[Mapping[str, Any]]) -> str:
    lines: list[str] = []
    for document_id, document in zip(document_ids, documents):
        lines.append(json.dumps({"index": {"_index": index_alias, "_id": document_id}}, ensure_ascii=False))
        lines.append(json.dumps(dict(document), ensure_ascii=False))
    return "\n".join(lines) + "\n"


def _ensure_bulk_success(response: Mapping[str, Any], expected_count: int) -> None:
    if not isinstance(response, Mapping) or response.get("errors") is True:
        raise RuntimeError("Elasticsearch memory bulk response reported errors")
    items = response.get("items")
    if not isinstance(items, list) or len(items) != expected_count:
        raise RuntimeError("Elasticsearch memory bulk response is incomplete")
    for item in items:
        if not isinstance(item, Mapping) or not isinstance(item.get("index"), Mapping) or item["index"].get("error") is not None:
            raise RuntimeError("Elasticsearch memory bulk response contains an item error")


def build_memory_search_body(*, owner_id: int, query: str, top_k: int = 5, query_embedding: Sequence[float] | None = None) -> dict[str, Any]:
    _validate_identity(owner_id, 1, 0)
    if not query.strip() and query_embedding is None:
        raise ValueError("query or query_embedding is required")
    if top_k < 1 or top_k > 50:
        raise ValueError("top_k must be between 1 and 50")
    filters = _scope_filters(owner_id)
    retrievers: list[dict[str, Any]] = []
    exact_should = [{"term": {"canonical_fingerprint": query.strip()}}]
    exact_should.extend({"term": {"aliases": query.strip()}} for _ in [0])
    retrievers.append({"standard": {"query": {"bool": {"filter": filters, "should": exact_should, "minimum_should_match": 1}}}})
    if query.strip():
        retrievers.append({"standard": {"query": {"bool": {"filter": filters, "must": [{"multi_match": {"query": query, "fields": ["title^2", "observation", "content", "topic_key"], "minimum_should_match": "30%"}}]}}}})
    if query_embedding is not None:
        embedding = _validate_embedding(query_embedding)
        retrievers.append({"knn": {"field": "embedding", "query_vector": embedding, "k": max(top_k * 4, 20), "num_candidates": max(top_k * 10, 100), "filter": filters}})
    return {"size": top_k, "retriever": {"rrf": {"retrievers": retrievers, "rank_window_size": max(top_k * 5, 50), "rank_constant": 20}}}


class InterviewMemoryRetriever:
    def __init__(self, *, transport: ElasticsearchTransport, index_alias: str = MEMORY_INDEX_ALIAS):
        if index_alias != MEMORY_INDEX_ALIAS:
            raise ValueError("private interview memory index alias is invalid")
        self._transport = transport
        self._index_alias = index_alias

    def retrieve(self, *, owner_id: int, query: str, top_k: int = 5, query_embedding: Sequence[float] | None = None) -> MemoryRetrieveResult:
        try:
            body = build_memory_search_body(owner_id=owner_id, query=query, top_k=top_k, query_embedding=query_embedding)
            response = self._transport.search(index=self._index_alias, body=body, headers={"Content-Type": "application/json"})
            hits = response.get("hits", {}).get("hits", []) if isinstance(response, Mapping) else []
            if not isinstance(hits, list):
                return MemoryRetrieveResult(status="unavailable", reason="invalid_response", fallback_required=True)
            parsed: list[MemorySearchHit] = []
            seen: set[str] = set()
            for hit in hits:
                parsed_hit = _parse_memory_hit(hit, owner_id)
                if parsed_hit is None or parsed_hit.document_id in seen:
                    continue
                seen.add(parsed_hit.document_id)
                parsed.append(parsed_hit)
            if not parsed:
                return MemoryRetrieveResult(status="no_match")
            return MemoryRetrieveResult(status="hit", hits=tuple(parsed[:top_k]))
        except Exception as exc:
            return MemoryRetrieveResult(status="unavailable", reason=type(exc).__name__, fallback_required=True)


def _parse_memory_hit(raw_hit: object, owner_id: int) -> MemorySearchHit | None:
    if not isinstance(raw_hit, Mapping):
        return None
    source = raw_hit.get("_source")
    if not isinstance(source, Mapping) or source.get("owner_id") != owner_id:
        return None
    if source.get("status") not in MEMORY_RETRIEVAL_STATUSES or source.get("event_status") != "effective":
        return None
    score = raw_hit.get("_score", 0.0)
    if not isinstance(score, Real) or isinstance(score, bool) or not math.isfinite(float(score)):
        return None
    document_id = raw_hit.get("_id")
    try:
        event_id = int(source["event_id"])
        fact_index = int(source["fact_index"])
    except (KeyError, TypeError, ValueError):
        return None
    if document_id != stable_memory_document_id(owner_id, event_id, fact_index):
        return None
    return MemorySearchHit(document_id=document_id, owner_id=owner_id, event_id=event_id, fact_index=fact_index, subject_type=str(source.get("subject_type", "")), canonical_fingerprint=str(source.get("canonical_fingerprint", "")), topic_key=str(source.get("topic_key", "")), title=str(source.get("title", "")), observation=str(source.get("observation", "")), status=str(source.get("status", "")), created_at=str(source.get("created_at", "")), score=float(score))


def time_decay_score(score: float, created_at: str, *, now: datetime | None = None, half_life_days: float = 90.0) -> float:
    if not math.isfinite(score) or half_life_days <= 0:
        raise ValueError("score and half_life_days must be valid")
    parsed = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    current = now or datetime.now(timezone.utc)
    age_days = max(0.0, (current - parsed.astimezone(timezone.utc)).total_seconds() / 86400.0)
    return score * math.pow(0.5, age_days / half_life_days)
