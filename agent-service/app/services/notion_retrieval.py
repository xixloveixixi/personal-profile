"""Private Notion retrieval contracts and a deterministic local fixture.

The fixture keeps the analyze pipeline testable without coupling it to Notion,
Supabase, or an embedding provider. A production retriever can implement the
same protocol and return the same page-level metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any, Literal, Mapping, Protocol, Sequence

import httpx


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
class NotionPageRecord:
    """A page fetched from the private Notion database before chunking."""

    owner_id: int
    notion_database_id: str
    page_id: str
    title: str
    url: str
    last_edited_time: str
    content: str
    content_hash: str


@dataclass(frozen=True)
class NotionPageFetchResult:
    """The private provider boundary used by the index synchronizer."""

    status: Literal["available", "unavailable"]
    pages: tuple[NotionPageRecord, ...] = ()
    reason: str | None = None

    @classmethod
    def available(cls, pages: Sequence[NotionPageRecord]) -> "NotionPageFetchResult":
        return cls(status="available", pages=tuple(pages))

    @classmethod
    def unavailable(cls, reason: str) -> "NotionPageFetchResult":
        return cls(status="unavailable", reason=reason)


@dataclass(frozen=True)
class NotionSyncResult:
    """A deterministic result from an incremental private-index sync."""

    status: Literal["synced", "unavailable"]
    chunks: tuple[NotionKnowledgeChunk, ...] = ()
    created_page_ids: tuple[str, ...] = ()
    updated_page_ids: tuple[str, ...] = ()
    skipped_page_ids: tuple[str, ...] = ()
    reason: str | None = None

    @classmethod
    def unavailable(cls, reason: str) -> "NotionSyncResult":
        return cls(status="unavailable", reason=reason)


class NotionHttpTransport(Protocol):
    """Small transport seam so provider tests never make a network call."""

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        json_body: Mapping[str, Any] | None = None,
        params: Mapping[str, str] | None = None,
    ) -> Mapping[str, Any]:
        ...


class HttpxNotionTransport:
    """Production transport backed by an injected httpx client."""

    def __init__(self, client: httpx.Client | None = None):
        self._client = client or httpx.Client()

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        json_body: Mapping[str, Any] | None = None,
        params: Mapping[str, str] | None = None,
    ) -> Mapping[str, Any]:
        response = self._client.request(
            method,
            url,
            headers=dict(headers),
            json=json_body,
            params=params,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise ValueError("Notion response must be a JSON object")
        return payload


class _NotionProviderError(RuntimeError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class NotionHttpProvider:
    """Fetch pages and blocks from one private Notion database.

    The provider only returns records with the owner/database scope supplied by
    the caller. The index synchronizer applies the same scope check again before
    storing chunks, so a provider cannot accidentally widen the private index.
    """

    def __init__(
        self,
        *,
        token: str,
        transport: NotionHttpTransport,
        base_url: str = "https://api.notion.com",
        notion_version: str = "2022-06-28",
    ):
        if not token.strip():
            raise ValueError("Notion token must not be empty")
        self._token = token
        self._transport = transport
        self._base_url = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": notion_version,
            "Content-Type": "application/json",
        }

    def fetch_pages(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
    ) -> NotionPageFetchResult:
        if owner_id <= 0 or not notion_database_id.strip():
            return NotionPageFetchResult.unavailable("invalid_private_index_scope")

        try:
            page_payloads = self._paginate(
                f"/v1/databases/{notion_database_id}/query",
                method="POST",
            )
            pages: list[NotionPageRecord] = []
            seen_page_ids: set[str] = set()
            for payload in page_payloads:
                page_id = _required_string(payload.get("id"), "page_id")
                if page_id in seen_page_ids:
                    raise _NotionProviderError("duplicate_page_id")
                seen_page_ids.add(page_id)

                block_payloads = self._paginate(
                    f"/v1/blocks/{page_id}/children",
                    method="GET",
                )
                content = _extract_block_text(block_payloads)
                title = _extract_page_title(payload)
                last_edited_time = _required_string(
                    payload.get("last_edited_time"), "last_edited_time"
                )
                url = payload.get("url", "")
                if not isinstance(url, str):
                    raise _NotionProviderError("invalid_page_url")
                pages.append(
                    NotionPageRecord(
                        owner_id=owner_id,
                        notion_database_id=notion_database_id,
                        page_id=page_id,
                        title=title,
                        url=url,
                        last_edited_time=last_edited_time,
                        content=content,
                        content_hash=_content_hash(content),
                    )
                )
            return NotionPageFetchResult.available(pages)
        except _NotionProviderError as exc:
            return NotionPageFetchResult.unavailable(exc.reason)
        except Exception:
            return NotionPageFetchResult.unavailable("notion_transport_unavailable")

    def _paginate(self, path: str, *, method: str) -> tuple[Mapping[str, Any], ...]:
        cursor: str | None = None
        seen_cursors: set[str] = set()
        items: list[Mapping[str, Any]] = []
        while True:
            body = {"page_size": 100}
            if cursor is not None:
                body["start_cursor"] = cursor
            json_body = body if method == "POST" else None
            params = {key: str(value) for key, value in body.items()} if method == "GET" else None
            payload = self._transport.request(
                method,
                f"{self._base_url}{path}",
                headers=self._headers,
                json_body=json_body,
                params=params,
            )
            if not isinstance(payload, Mapping):
                raise _NotionProviderError("invalid_notion_response")
            response_items = payload.get("results")
            if not isinstance(response_items, list):
                raise _NotionProviderError("invalid_notion_results")
            for item in response_items:
                if not isinstance(item, Mapping):
                    raise _NotionProviderError("invalid_notion_result_item")
                items.append(item)

            has_more = payload.get("has_more", False)
            if not isinstance(has_more, bool):
                raise _NotionProviderError("invalid_notion_pagination")
            if not has_more:
                return tuple(items)
            next_cursor = payload.get("next_cursor")
            if not isinstance(next_cursor, str) or not next_cursor:
                raise _NotionProviderError("invalid_notion_pagination")
            if next_cursor in seen_cursors or next_cursor == cursor:
                raise _NotionProviderError("repeated_notion_cursor")
            seen_cursors.add(next_cursor)
            cursor = next_cursor


def _required_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _NotionProviderError(f"missing_{field}")
    return value


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _extract_page_title(page: Mapping[str, Any]) -> str:
    properties = page.get("properties")
    if not isinstance(properties, Mapping):
        raise _NotionProviderError("missing_page_properties")
    for property_value in properties.values():
        if not isinstance(property_value, Mapping) or property_value.get("type") != "title":
            continue
        title_fragments = property_value.get("title")
        if not isinstance(title_fragments, list):
            raise _NotionProviderError("invalid_page_title")
        title = "".join(_extract_rich_text(fragment) for fragment in title_fragments).strip()
        return title or "Untitled"
    raise _NotionProviderError("missing_page_title")


def _extract_rich_text(fragment: object) -> str:
    if not isinstance(fragment, Mapping):
        return ""
    plain_text = fragment.get("plain_text")
    if isinstance(plain_text, str):
        return plain_text
    text_value = fragment.get("text")
    if isinstance(text_value, Mapping) and isinstance(text_value.get("content"), str):
        return text_value["content"]
    return ""


def _extract_block_text(blocks: Sequence[Mapping[str, Any]]) -> str:
    lines: list[str] = []
    for block in blocks:
        block_type = block.get("type")
        if not isinstance(block_type, str):
            raise _NotionProviderError("invalid_block_type")
        block_payload = block.get(block_type)
        if not isinstance(block_payload, Mapping):
            raise _NotionProviderError("invalid_block_payload")
        rich_text = block_payload.get("rich_text", [])
        if not isinstance(rich_text, list):
            raise _NotionProviderError("invalid_block_rich_text")
        line = "".join(_extract_rich_text(fragment) for fragment in rich_text).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _chunk_content(content: str, chunk_size: int) -> tuple[str, ...]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    return tuple(content[index : index + chunk_size] for index in range(0, len(content), chunk_size))


def sync_notion_pages(
    pages: Sequence[NotionPageRecord],
    *,
    owner_id: int,
    notion_database_id: str,
    existing_chunks: Sequence[NotionKnowledgeChunk] = (),
    chunk_size: int = 1200,
) -> NotionSyncResult:
    """Filter and incrementally rebuild the requested private index scope."""

    if owner_id <= 0 or not notion_database_id.strip():
        return NotionSyncResult.unavailable("invalid_private_index_scope")
    if chunk_size <= 0:
        return NotionSyncResult.unavailable("invalid_chunk_size")

    scoped_pages = [
        page
        for page in pages
        if page.owner_id == owner_id and page.notion_database_id == notion_database_id
    ]
    if len({page.page_id for page in scoped_pages}) != len(scoped_pages):
        return NotionSyncResult.unavailable("duplicate_page_id")

    scoped_existing = [
        chunk
        for chunk in existing_chunks
        if chunk.owner_id == owner_id and chunk.notion_database_id == notion_database_id
    ]
    existing_by_page: dict[str, list[NotionKnowledgeChunk]] = {}
    for chunk in scoped_existing:
        existing_by_page.setdefault(chunk.page_id, []).append(chunk)

    output_by_page: dict[str, tuple[NotionKnowledgeChunk, ...]] = {
        page_id: tuple(sorted(chunks, key=lambda chunk: chunk.chunk_index))
        for page_id, chunks in existing_by_page.items()
    }
    created: list[str] = []
    updated: list[str] = []
    skipped: list[str] = []

    for page in scoped_pages:
        previous = output_by_page.get(page.page_id)
        unchanged = bool(previous) and all(
            chunk.last_edited_time == page.last_edited_time
            and chunk.content_hash == page.content_hash
            for chunk in previous
        )
        if unchanged:
            skipped.append(page.page_id)
            continue

        chunks = tuple(
            NotionKnowledgeChunk(
                owner_id=page.owner_id,
                notion_database_id=page.notion_database_id,
                page_id=page.page_id,
                title=page.title,
                url=page.url,
                last_edited_time=page.last_edited_time,
                content_hash=page.content_hash,
                chunk_index=index,
                content=content,
            )
            for index, content in enumerate(_chunk_content(page.content, chunk_size))
        )
        output_by_page[page.page_id] = chunks
        (updated if previous else created).append(page.page_id)

    chunks = tuple(
        chunk
        for page_id in sorted(output_by_page)
        for chunk in output_by_page[page_id]
    )
    return NotionSyncResult(
        status="synced",
        chunks=chunks,
        created_page_ids=tuple(created),
        updated_page_ids=tuple(updated),
        skipped_page_ids=tuple(skipped),
    )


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


def dedupe_notion_hits(
    hits: Sequence[NotionSearchHit],
    *,
    limit: int = 3,
) -> tuple[NotionSearchHit, ...]:
    """Keep the highest-ranked chunk from each Notion page."""

    if limit <= 0:
        return ()
    selected: list[NotionSearchHit] = []
    seen_page_ids: set[str] = set()
    for hit in hits:
        if hit.page_id in seen_page_ids:
            continue
        seen_page_ids.add(hit.page_id)
        selected.append(hit)
        if len(selected) == limit:
            break
    return tuple(selected)


class NotionRetriever(Protocol):
    """Replaceable contract for private Notion RAG retrieval."""

    def search(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
        query: str,
        top_k: int = 5,
        query_embedding: Sequence[float] | None = None,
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
        query_embedding: Sequence[float] | None = None,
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
        return NotionRetrievalResult.hit(dedupe_notion_hits(scored, limit=top_k))
