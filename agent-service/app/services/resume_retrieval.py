"""Owner-scoped retrieval of the current resume chunk snapshot."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, Literal, Sequence

from app.services.embedding import EMBEDDING_DIMS, TextEmbeddingProvider
from app.services.resume_store import ResumeStore, ResumeStoreError


ResumeRetrievalStatus = Literal["hit", "no_match", "unavailable"]
RRF_RANK_CONSTANT = 60
_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]", re.IGNORECASE)


@dataclass(frozen=True)
class ResumeChunk:
    owner_id: int
    source_id: str
    chunk_index: int
    content: str
    embedding: tuple[float, ...]
    metadata: dict[str, Any]
    score: float

    @property
    def source_key(self) -> str:
        return f"resume:{self.source_id}:{self.chunk_index}"


@dataclass(frozen=True)
class ResumeRetrievalResult:
    status: ResumeRetrievalStatus
    chunks: tuple[ResumeChunk, ...] = ()
    reason: str | None = None

    @classmethod
    def hit(cls, chunks: Sequence[ResumeChunk]) -> "ResumeRetrievalResult":
        return cls(status="hit", chunks=tuple(chunks))

    @classmethod
    def no_match(cls, reason: str = "no_match") -> "ResumeRetrievalResult":
        return cls(status="no_match", reason=reason)

    @classmethod
    def unavailable(cls, reason: str) -> "ResumeRetrievalResult":
        return cls(status="unavailable", reason=reason)


class ResumeRetriever:
    """Retrieve only the current owner's resume chunks.

    ResumeStore remains the SQLite boundary. This service never issues SQL
    itself and strips private file metadata before returning a chunk.
    """

    def __init__(
        self,
        store: ResumeStore,
        embedding_provider: TextEmbeddingProvider | None = None,
    ) -> None:
        self.store = store
        self.embedding_provider = embedding_provider or store.embedding_provider

    @classmethod
    def from_settings(cls) -> "ResumeRetriever":
        return cls(ResumeStore.from_settings())

    def search(
        self,
        *,
        owner_id: int,
        query: str,
        top_k: int = 3,
        query_embedding: Sequence[float] | None = None,
    ) -> ResumeRetrievalResult:
        if isinstance(owner_id, bool) or not isinstance(owner_id, int) or owner_id <= 0:
            return ResumeRetrievalResult.unavailable("invalid_owner_id")
        if not isinstance(query, str) or not query.strip():
            return ResumeRetrievalResult.no_match("empty_query")
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
            return ResumeRetrievalResult.no_match("invalid_top_k")

        vector = self._query_vector(query, query_embedding)
        if vector is None:
            return ResumeRetrievalResult.unavailable("invalid_query_embedding")

        try:
            rows = self.store.list_current_vectors(owner_id)
        except ResumeStoreError as exc:
            return ResumeRetrievalResult.unavailable(str(exc))
        except Exception:
            return ResumeRetrievalResult.unavailable("resume_vector_store_unavailable")
        if not rows:
            return ResumeRetrievalResult.no_match("resume_not_uploaded")

        chunks: list[ResumeChunk] = []
        for row in rows:
            parsed = self._parse_row(row, owner_id)
            if parsed is None:
                return ResumeRetrievalResult.unavailable("invalid_resume_vector")
            embedding, _metadata = parsed
            score = _cosine_similarity(vector, embedding)
            if score is None:
                return ResumeRetrievalResult.unavailable("invalid_resume_vector")
            chunks.append(
                ResumeChunk(
                    owner_id=owner_id,
                    source_id=str(row["source_id"]),
                    chunk_index=int(row["chunk_index"]),
                    content=str(row["content"]),
                    embedding=embedding,
                    metadata={
                        "sourceKey": f"resume:{row['source_id']}:{row['chunk_index']}"
                    },
                    score=score,
                )
            )

        query_tokens = _tokens(query)
        lexical_ranked = [
            (
                chunk,
                len(query_tokens & _tokens(chunk.content)) / len(query_tokens),
            )
            for chunk in chunks
            if query_tokens and query_tokens & _tokens(chunk.content)
        ]
        lexical_ranked.sort(key=lambda item: (-item[1], item[0].chunk_index, item[0].source_id))
        vector_ranked = sorted(
            chunks,
            key=lambda chunk: (-chunk.score, chunk.chunk_index, chunk.source_id),
        )
        fused = _rank_fusion(
            lexical=[chunk for chunk, _score in lexical_ranked],
            vector=vector_ranked,
            top_k=top_k,
        )
        return ResumeRetrievalResult.hit(fused)

    def _query_vector(
        self,
        query: str,
        query_embedding: Sequence[float] | None,
    ) -> tuple[float, ...] | None:
        if query_embedding is None:
            try:
                embedded = self.embedding_provider.embed((query,))
            except Exception:
                return None
            if len(embedded) != 1:
                return None
            query_embedding = embedded[0]
        return _validated_vector(query_embedding)

    @staticmethod
    def _parse_row(
        row: dict[str, Any],
        owner_id: int,
    ) -> tuple[tuple[float, ...], dict[str, Any]] | None:
        if int(row.get("owner_id", -1)) != owner_id:
            return None
        if row.get("source_type") != "resume_chunk":
            return None
        if not isinstance(row.get("content"), str) or not row["content"].strip():
            return None
        try:
            embedding = _validated_vector(json.loads(row["embedding_json"]))
            metadata = json.loads(row.get("metadata_json") or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
        if embedding is None or not isinstance(metadata, dict):
            return None
        return embedding, metadata


def _validated_vector(value: object) -> tuple[float, ...] | None:
    if not isinstance(value, (list, tuple)) or len(value) != EMBEDDING_DIMS:
        return None
    try:
        vector = tuple(float(item) for item in value)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(item) for item in vector):
        return None
    norm = math.sqrt(sum(item * item for item in vector))
    if norm == 0.0 or not math.isfinite(norm):
        return None
    return vector


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float | None:
    if len(left) != len(right):
        return None
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return None
    score = sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)
    return score if math.isfinite(score) else None


def _tokens(value: str) -> set[str]:
    return {token.casefold() for token in _TOKEN_PATTERN.findall(value)}


def _rank_fusion(
    *,
    lexical: Sequence[ResumeChunk],
    vector: Sequence[ResumeChunk],
    top_k: int,
) -> list[ResumeChunk]:
    """Fuse independent retrieval paths using rank contributions only."""

    by_key = {chunk.source_key: chunk for chunk in (*lexical, *vector)}
    scores: dict[str, float] = {key: 0.0 for key in by_key}
    for rank, chunk in enumerate(lexical, start=1):
        scores[chunk.source_key] += 1.0 / (RRF_RANK_CONSTANT + rank)
    for rank, chunk in enumerate(vector, start=1):
        scores[chunk.source_key] += 1.0 / (RRF_RANK_CONSTANT + rank)

    ranked_keys = sorted(
        scores,
        key=lambda key: (
            -scores[key],
            by_key[key].chunk_index,
            by_key[key].source_id,
        ),
    )[:top_k]
    return [
        ResumeChunk(
            owner_id=by_key[key].owner_id,
            source_id=by_key[key].source_id,
            chunk_index=by_key[key].chunk_index,
            content=by_key[key].content,
            embedding=by_key[key].embedding,
            metadata=by_key[key].metadata,
            score=scores[key],
        )
        for key in ranked_keys
    ]
