"""Private Notion retrieval contracts and a deterministic local fixture.

The fixture keeps the analyze pipeline testable without coupling it to Notion,
Supabase, or an embedding provider. A production retriever can implement the
same protocol and return the same page-level metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal, Protocol, Sequence


RetrievalStatus = Literal["hit", "no_match", "unavailable"]


@dataclass(frozen=True)
class NotionKnowledgeChunk:
    """A private, indexed Notion chunk with immutable page metadata."""

    owner_id: int
    notion_database_id: str
    page_id: str
    title: str
    url: str
    last_edited_time: str
    content_hash: str
    chunk_index: int
    content: str


@dataclass(frozen=True)
class NotionSearchHit:
    """A chunk returned to the analysis layer after scope filtering."""

    page_id: str
    title: str
    url: str
    last_edited_time: str
    content_hash: str
    chunk_index: int
    content: str
    score: float

    @property
    def source_key(self) -> str:
        """Return the stable key used by the citation allowlist."""

        return f"notion:{self.page_id}:{self.chunk_index}"


@dataclass(frozen=True)
class NotionRetrievalResult:
    status: RetrievalStatus
    hits: tuple[NotionSearchHit, ...] = ()
    reason: str | None = None

    @classmethod
    def hit(cls, hits: Sequence[NotionSearchHit]) -> "NotionRetrievalResult":
        return cls(status="hit", hits=tuple(hits))

    @classmethod
    def no_match(cls, reason: str = "no_match") -> "NotionRetrievalResult":
        return cls(status="no_match", reason=reason)

    @classmethod
    def unavailable(cls, reason: str = "private_notion_index_unavailable") -> "NotionRetrievalResult":
        return cls(status="unavailable", reason=reason)


class NotionRetriever(Protocol):
    """Replaceable contract for private Notion RAG retrieval."""

    def search(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
        query: str,
        top_k: int = 5,
    ) -> NotionRetrievalResult:
        ...


_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]", re.IGNORECASE)


def _tokens(value: str) -> set[str]:
    return {token.casefold() for token in _TOKEN_PATTERN.findall(value)}


class FixtureNotionRetriever:
    """Deterministic lexical fixture matching the production scope contract."""

    def __init__(self, chunks: Sequence[NotionKnowledgeChunk], *, available: bool = True):
        self._chunks = tuple(chunks)
        self._available = available

    def search(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
        query: str,
        top_k: int = 5,
    ) -> NotionRetrievalResult:
        if not self._available:
            return NotionRetrievalResult.unavailable()
        if top_k <= 0:
            return NotionRetrievalResult.no_match("invalid_top_k")

        query_tokens = _tokens(query)
        if not query_tokens:
            return NotionRetrievalResult.no_match("empty_query")

        scoped_chunks = (
            chunk
            for chunk in self._chunks
            if chunk.owner_id == owner_id
            and chunk.notion_database_id == notion_database_id
        )
        scored: list[NotionSearchHit] = []
        for chunk in scoped_chunks:
            document_tokens = _tokens(f"{chunk.title} {chunk.content}")
            overlap = query_tokens & document_tokens
            if not overlap:
                continue
            score = len(overlap) / len(query_tokens)
            scored.append(
                NotionSearchHit(
                    page_id=chunk.page_id,
                    title=chunk.title,
                    url=chunk.url,
                    last_edited_time=chunk.last_edited_time,
                    content_hash=chunk.content_hash,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    score=score,
                )
            )

        if not scored:
            return NotionRetrievalResult.no_match()

        scored.sort(key=lambda hit: (-hit.score, hit.page_id, hit.chunk_index))
        return NotionRetrievalResult.hit(scored[:top_k])
