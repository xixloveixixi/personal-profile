"""Private Notion retrieval contracts and a deterministic local fixture.

The fixture keeps the analyze pipeline testable without coupling it to Notion,
Supabase, or an embedding provider. A production retriever can implement the
same protocol and return the same page-level metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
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
    heading_path: tuple[str, ...] = ()
    heading_path_text: str = ""
    section_title: str = ""
    heading_level: int = 0
    segment_index: int = 0
    chunking_version: str = "char-v1"
    parent_id: str | None = None
    parent_index: int = 0
    parent_segment_index: int = 0


@dataclass(frozen=True)
class NotionBlock:
    """Normalized Notion block data retained for the heading-aware chunker."""

    block_id: str
    block_type: str
    text: str = ""
    children: tuple["NotionBlock", ...] = ()


@dataclass(frozen=True)
class NotionKnowledgeParent:
    """A full-context parent section used to hydrate a matching child."""

    owner_id: int
    notion_database_id: str
    page_id: str
    title: str
    url: str
    last_edited_time: str
    content_hash: str
    parent_id: str
    parent_index: int
    parent_segment_index: int
    content: str
    heading_path: tuple[str, ...]
    heading_path_text: str
    section_title: str
    heading_level: int
    chunking_version: str = "parent-child-v1"


def notion_chunk_embedding_text(chunk: NotionKnowledgeChunk) -> str:
    """Build the indexed embedding text without changing citation content."""

    if chunk.chunking_version == "parent-child-v1" and chunk.heading_path_text.strip():
        return f"{chunk.heading_path_text}\n{chunk.content}"
    return chunk.content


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
    blocks: tuple[NotionBlock, ...] = ()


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
    parents: tuple[NotionKnowledgeParent, ...] = ()
    created_page_ids: tuple[str, ...] = ()
    updated_page_ids: tuple[str, ...] = ()
    skipped_page_ids: tuple[str, ...] = ()
    planned_parent_count: int = 0
    planned_child_count: int = 0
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


_MAX_BLOCK_DEPTH = 24
_HEADING_TYPES = {"heading_1", "heading_2", "heading_3"}
_RICH_TEXT_BLOCK_TYPES = {
    "paragraph",
    "heading_1",
    "heading_2",
    "heading_3",
    "bulleted_list_item",
    "numbered_list_item",
    "quote",
    "code",
    "to_do",
    "callout",
    "toggle",
}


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

                blocks = self._fetch_block_tree(page_id)
                content = _extract_block_text(blocks)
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
                        content_hash=_page_content_hash(title, blocks),
                        blocks=blocks,
                    )
                )
            return NotionPageFetchResult.available(pages)
        except _NotionProviderError as exc:
            return NotionPageFetchResult.unavailable(exc.reason)
        except Exception:
            return NotionPageFetchResult.unavailable("notion_transport_unavailable")

    def _fetch_block_tree(self, page_id: str) -> tuple[NotionBlock, ...]:
        seen_block_ids: set[str] = set()

        def fetch_children(block_id: str) -> tuple[Mapping[str, Any], ...]:
            return self._paginate(f"/v1/blocks/{block_id}/children", method="GET")

        root_payloads = fetch_children(page_id)
        return tuple(
            _normalize_block(
                payload,
                depth=0,
                seen_block_ids=seen_block_ids,
                fetch_children=fetch_children,
            )
            for payload in root_payloads
        )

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
    """Keep the legacy content-only hash helper for old callers."""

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


def _normalize_text(value: str) -> str:
    return " ".join(value.split())


def _extract_rich_text_list(value: object, reason: str) -> str:
    if not isinstance(value, list):
        raise _NotionProviderError(reason)
    return _normalize_text("".join(_extract_rich_text(fragment) for fragment in value))


def _extract_block_own_text(block_type: str, payload: Mapping[str, Any]) -> str:
    if block_type in _RICH_TEXT_BLOCK_TYPES:
        return _extract_rich_text_list(payload.get("rich_text"), "invalid_block_rich_text")
    if block_type == "table_row":
        cells = payload.get("cells")
        if not isinstance(cells, list):
            raise _NotionProviderError("invalid_table_row_cells")
        cell_texts: list[str] = []
        for cell in cells:
            cell_texts.append(_extract_rich_text_list(cell, "invalid_table_row_cell"))
        return _normalize_text(" | ".join(cell_texts))
    return ""


def _normalize_block(
    block: Mapping[str, Any],
    *,
    depth: int,
    seen_block_ids: set[str],
    fetch_children: Any,
) -> NotionBlock:
    if depth > _MAX_BLOCK_DEPTH:
        raise _NotionProviderError("notion_block_depth_exceeded")
    block_id = _required_string(block.get("id"), "block_id")
    if block_id in seen_block_ids:
        raise _NotionProviderError("duplicate_block_id")
    seen_block_ids.add(block_id)

    block_type = block.get("type")
    if not isinstance(block_type, str) or not block_type.strip():
        raise _NotionProviderError("invalid_block_type")
    payload = block.get(block_type)
    if not isinstance(payload, Mapping):
        raise _NotionProviderError("invalid_block_payload")
    has_children = block.get("has_children", False)
    if not isinstance(has_children, bool):
        raise _NotionProviderError("invalid_block_children_flag")

    text = _extract_block_own_text(block_type, payload)
    children: tuple[NotionBlock, ...] = ()
    if has_children:
        child_payloads = fetch_children(block_id)
        children = tuple(
            _normalize_block(
                child,
                depth=depth + 1,
                seen_block_ids=seen_block_ids,
                fetch_children=fetch_children,
            )
            for child in child_payloads
        )
    return NotionBlock(block_id=block_id, block_type=block_type, text=text, children=children)


def _iter_blocks_depth_first(blocks: Sequence[NotionBlock]):
    for block in blocks:
        yield block
        yield from _iter_blocks_depth_first(block.children)


def _extract_block_text(blocks: Sequence[NotionBlock]) -> str:
    lines: list[str] = []
    for block in _iter_blocks_depth_first(blocks):
        if block.block_type in _HEADING_TYPES:
            continue
        if block.text:
            lines.append(block.text)
    return "\n".join(lines)


def _normalized_block_structure(blocks: Sequence[NotionBlock]) -> list[dict[str, Any]]:
    return [
        {
            "type": block.block_type,
            "text": block.text,
            "children": _normalized_block_structure(block.children),
        }
        for block in blocks
    ]


def _hash_payload(payload: Mapping[str, Any]) -> str:
    normalized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _page_content_hash(title: str, blocks: Sequence[NotionBlock]) -> str:
    return _hash_payload(
        {
            "title": title,
            "blocks": _normalized_block_structure(blocks),
        }
    )


@dataclass(frozen=True)
class _BodyPart:
    block_type: str
    text: str


@dataclass(frozen=True)
class _LogicalSection:
    heading_path: tuple[str, ...]
    heading_level: int
    body_parts: tuple[_BodyPart, ...]


def _chunk_content(content: str, chunk_size: int) -> tuple[str, ...]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    return tuple(content[index : index + chunk_size] for index in range(0, len(content), chunk_size))


def _join_body_parts(parts: Sequence[_BodyPart]) -> str:
    return "\n".join(part.text for part in parts if part.text)


def _body_parts_from_blocks(blocks: Sequence[NotionBlock]) -> tuple[_BodyPart, ...]:
    parts: list[_BodyPart] = []
    for block in _iter_blocks_depth_first(blocks):
        if block.block_type in _HEADING_TYPES or not block.text:
            continue
        parts.append(_BodyPart(block.block_type, block.text))
    return tuple(parts)


def _page_sections(page: NotionPageRecord) -> tuple[bool, tuple[_LogicalSection, ...]]:
    page_title = page.title.strip() or "Untitled"
    if not page.blocks:
        if not page.content.strip():
            return False, ()
        return (
            False,
            (
                _LogicalSection(
                    heading_path=(page_title,),
                    heading_level=0,
                    body_parts=(_BodyPart("legacy", _normalize_text(page.content)),),
                ),
            ),
        )

    has_heading = any(
        block.block_type in _HEADING_TYPES and bool(block.text)
        for block in _iter_blocks_depth_first(page.blocks)
    )
    if not has_heading:
        body_parts = _body_parts_from_blocks(page.blocks)
        return (
            False,
            (
                _LogicalSection(
                    heading_path=(page_title,),
                    heading_level=0,
                    body_parts=body_parts,
                ),
            )
            if body_parts
            else (),
        )

    sections: list[_LogicalSection] = []
    heading_stack: list[tuple[int, str]] = []
    current_parts: list[_BodyPart] = []

    def flush() -> None:
        if not current_parts:
            return
        sections.append(
            _LogicalSection(
                heading_path=(page_title,) + tuple(title for _, title in heading_stack),
                heading_level=heading_stack[-1][0] if heading_stack else 0,
                body_parts=tuple(current_parts),
            )
        )
        current_parts.clear()

    for block in _iter_blocks_depth_first(page.blocks):
        if block.block_type in _HEADING_TYPES and block.text:
            flush()
            level = int(block.block_type[-1])
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, block.text))
            continue
        if block.block_type not in _HEADING_TYPES and block.text:
            current_parts.append(_BodyPart(block.block_type, block.text))
    flush()
    return True, tuple(sections)


def _split_body_parts(
    parts: Sequence[_BodyPart],
    max_chars: int,
) -> tuple[tuple[_BodyPart, ...], ...]:
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    segments: list[tuple[_BodyPart, ...]] = []
    current: list[_BodyPart] = []
    current_chars = 0

    def flush() -> None:
        nonlocal current, current_chars
        if current:
            segments.append(tuple(current))
            current = []
            current_chars = 0

    for part in parts:
        if not part.text:
            continue
        if len(part.text) > max_chars:
            flush()
            segments.extend(
                (_BodyPart(part.block_type, fragment),)
                for fragment in _chunk_content(part.text, max_chars)
            )
            continue
        extra_chars = len(part.text) + (1 if current else 0)
        if current and current_chars + extra_chars > max_chars:
            flush()
        current.append(part)
        current_chars += len(part.text) + (1 if len(current) > 1 else 0)
    flush()
    return tuple(segments)


def _source_structure(page: NotionPageRecord) -> list[dict[str, Any]]:
    if page.blocks:
        return _normalized_block_structure(page.blocks)
    return [{"type": "legacy", "text": _normalize_text(page.content), "children": []}]


def _chunk_hash(
    page: NotionPageRecord,
    *,
    doc_kind: str,
    content: str,
    heading_path: tuple[str, ...],
    heading_level: int,
    parent_id: str,
    parent_index: int,
    parent_segment_index: int,
    segment_index: int,
    chunking_version: str,
) -> str:
    if not page.blocks:
        # Keep incremental sync compatible with pre-parent-child snapshots.
        return page.content_hash
    return _hash_payload(
        {
            "doc_kind": doc_kind,
            "page_title": page.title.strip() or "Untitled",
            "blocks": _source_structure(page),
            "heading_path": heading_path,
            "heading_level": heading_level,
            "parent_id": parent_id,
            "parent_index": parent_index,
            "parent_segment_index": parent_segment_index,
            "segment_index": segment_index,
            "content": content,
            "chunking_version": chunking_version,
        }
    )


def _parent_id(
    page: NotionPageRecord,
    parent_index: int,
    parent_segment_index: int,
) -> str:
    return (
        f"interview-notion-parent:{page.owner_id}:{page.notion_database_id}:"
        f"{page.page_id}:{parent_index}:{parent_segment_index}"
    )


def _build_page_chunks(
    page: NotionPageRecord,
    *,
    parent_max_chars: int,
    child_max_chars: int,
) -> tuple[tuple[NotionKnowledgeParent, ...], tuple[NotionKnowledgeChunk, ...]]:
    _, sections = _page_sections(page)
    parents: list[NotionKnowledgeParent] = []
    children: list[NotionKnowledgeChunk] = []
    for parent_index, section in enumerate(sections):
        parent_segments = _split_body_parts(section.body_parts, parent_max_chars)
        for parent_segment_index, parent_parts in enumerate(parent_segments):
            parent_content = _join_body_parts(parent_parts)
            if not parent_content:
                continue
            parent_id = _parent_id(page, parent_index, parent_segment_index)
            path_text = " > ".join(section.heading_path)
            parent_version = "parent-child-v1"
            parents.append(
                NotionKnowledgeParent(
                    owner_id=page.owner_id,
                    notion_database_id=page.notion_database_id,
                    page_id=page.page_id,
                    title=page.title,
                    url=page.url,
                    last_edited_time=page.last_edited_time,
                    content_hash=_chunk_hash(
                        page,
                        doc_kind="parent",
                        content=parent_content,
                        heading_path=section.heading_path,
                        heading_level=section.heading_level,
                        parent_id=parent_id,
                        parent_index=parent_index,
                        parent_segment_index=parent_segment_index,
                        segment_index=0,
                        chunking_version=parent_version,
                    ),
                    parent_id=parent_id,
                    parent_index=parent_index,
                    parent_segment_index=parent_segment_index,
                    content=parent_content,
                    heading_path=section.heading_path,
                    heading_path_text=path_text,
                    section_title=section.heading_path[-1],
                    heading_level=section.heading_level,
                    chunking_version=parent_version,
                )
            )

            # Parent-child mode must remain writeable to the strict v2 mapping
            # even when a page has no heading; the page title is its logical path.
            child_segments = _split_body_parts(parent_parts, child_max_chars)
            child_version = "parent-child-v1"
            for segment_index, child_parts in enumerate(child_segments):
                child_content = _join_body_parts(child_parts)
                children.append(
                    NotionKnowledgeChunk(
                        owner_id=page.owner_id,
                        notion_database_id=page.notion_database_id,
                        page_id=page.page_id,
                        title=page.title,
                        url=page.url,
                        last_edited_time=page.last_edited_time,
                        content_hash=_chunk_hash(
                            page,
                            doc_kind="child",
                            content=child_content,
                            heading_path=section.heading_path,
                            heading_level=section.heading_level,
                            parent_id=parent_id,
                            parent_index=parent_index,
                            parent_segment_index=parent_segment_index,
                            segment_index=segment_index,
                            chunking_version=child_version,
                        ),
                        chunk_index=len(children),
                        content=child_content,
                        heading_path=section.heading_path,
                        heading_path_text=path_text,
                        section_title=section.heading_path[-1],
                        heading_level=section.heading_level,
                        segment_index=segment_index,
                        chunking_version=child_version,
                        parent_id=parent_id,
                        parent_index=parent_index,
                        parent_segment_index=parent_segment_index,
                    )
                )
    return tuple(parents), tuple(children)


def _build_legacy_page_chunks(
    page: NotionPageRecord,
    *,
    chunk_size: int,
) -> tuple[NotionKnowledgeChunk, ...]:
    legacy_content = page.content or _extract_block_text(page.blocks)
    return tuple(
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
            chunking_version="char-v1",
        )
        for index, content in enumerate(_chunk_content(legacy_content, chunk_size))
    )


def _chunks_match(
    previous: Sequence[NotionKnowledgeChunk],
    current: Sequence[NotionKnowledgeChunk],
) -> bool:
    previous_sorted = tuple(sorted(previous, key=lambda chunk: chunk.chunk_index))
    if previous_sorted == tuple(current):
        return True
    if not previous_sorted or not current:
        return False
    if not all(chunk.chunking_version == "char-v1" for chunk in previous_sorted + tuple(current)):
        return False
    if len(previous_sorted) != len(current):
        return False
    return all(
        old.owner_id == new.owner_id
        and old.notion_database_id == new.notion_database_id
        and old.page_id == new.page_id
        and old.title == new.title
        and old.url == new.url
        and old.last_edited_time == new.last_edited_time
        and old.content_hash == new.content_hash
        and old.chunk_index == new.chunk_index
        and old.content == new.content
        for old, new in zip(previous_sorted, current)
    )


def sync_notion_pages(
    pages: Sequence[NotionPageRecord],
    *,
    owner_id: int,
    notion_database_id: str,
    existing_chunks: Sequence[NotionKnowledgeChunk] = (),
    chunk_size: int = 1200,
    parent_max_chars: int = 4000,
    child_chunk_size: int | None = None,
    chunking_version: Literal["char-v1", "parent-child-v1"] = "parent-child-v1",
) -> NotionSyncResult:
    """Filter and incrementally rebuild the requested private index scope."""

    if owner_id <= 0 or not notion_database_id.strip():
        return NotionSyncResult.unavailable("invalid_private_index_scope")
    if chunking_version not in {"char-v1", "parent-child-v1"}:
        return NotionSyncResult.unavailable("invalid_chunking_version")
    child_max_chars = chunk_size if child_chunk_size is None else child_chunk_size
    if chunk_size <= 0 or parent_max_chars <= 0 or child_max_chars <= 0:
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
    parents_by_page: dict[str, tuple[NotionKnowledgeParent, ...]] = {}

    for page in scoped_pages:
        if chunking_version == "char-v1":
            page_parents = ()
            page_chunks = _build_legacy_page_chunks(page, chunk_size=chunk_size)
        else:
            page_parents, page_chunks = _build_page_chunks(
                page,
                parent_max_chars=parent_max_chars,
                child_max_chars=child_max_chars,
            )
        parents_by_page[page.page_id] = page_parents
        previous = output_by_page.get(page.page_id)
        unchanged = bool(previous) and _chunks_match(previous, page_chunks)
        if unchanged:
            skipped.append(page.page_id)
            continue

        output_by_page[page.page_id] = page_chunks
        (updated if previous else created).append(page.page_id)

    chunks = tuple(
        chunk
        for page_id in sorted(output_by_page)
        for chunk in output_by_page[page_id]
    )
    parents = tuple(
        parent
        for page_id in sorted(parents_by_page)
        for parent in parents_by_page[page_id]
    )
    return NotionSyncResult(
        status="synced",
        chunks=chunks,
        parents=parents,
        created_page_ids=tuple(created),
        updated_page_ids=tuple(updated),
        skipped_page_ids=tuple(skipped),
        planned_parent_count=len(parents),
        planned_child_count=len(chunks),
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
    heading_path: tuple[str, ...] = ()
    heading_path_text: str = ""
    section_title: str = ""
    heading_level: int = 0
    segment_index: int = 0
    chunking_version: str = "char-v1"
    parent_id: str | None = None
    parent_index: int = 0
    parent_segment_index: int = 0
    parent_content: str | None = None

    @property
    def source_key(self) -> str:
        """Return the stable key used by the citation allowlist."""

        return f"notion:{self.page_id}:{self.chunk_index}"

    @property
    def context_content(self) -> str:
        """Return hydrated parent context while keeping child content for citation."""

        return self.parent_content if self.parent_content is not None else self.content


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
            document_tokens = _tokens(
                f"{chunk.title} {chunk.heading_path_text} {chunk.section_title} {chunk.content}"
            )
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
                    heading_path=chunk.heading_path,
                    heading_path_text=chunk.heading_path_text,
                    section_title=chunk.section_title,
                    heading_level=chunk.heading_level,
                    segment_index=chunk.segment_index,
                    chunking_version=chunk.chunking_version,
                    parent_id=chunk.parent_id,
                    parent_index=chunk.parent_index,
                    parent_segment_index=chunk.parent_segment_index,
                )
            )

        if not scored:
            return NotionRetrievalResult.no_match()

        scored.sort(key=lambda hit: (-hit.score, hit.page_id, hit.chunk_index))
        return NotionRetrievalResult.hit(dedupe_notion_hits(scored, limit=top_k))
