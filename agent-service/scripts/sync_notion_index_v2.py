#!/usr/bin/env python3
"""Incrementally synchronize the production private Notion v2 index."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import os
import time
from numbers import Real
from typing import Any

import httpx

from app.config import get_settings
from app.services.embedding import TextEmbeddingProvider, build_embedding_provider
from app.services.elasticsearch_notion import (
    ElasticsearchTransport,
    ElasticsearchNotionChunkSnapshotReader,
    HttpxElasticsearchTransport,
)
from app.services.elasticsearch_notion_index import (
    DEFAULT_INDEX_V2,
    ElasticsearchNotionIndexWriter,
    PARENT_CHILD_CHUNKING_VERSION,
)
from app.services.notion_index_rebuild import (
    NotionIndexRebuildError,
    verify_private_notion_index_v2,
)
from app.services.notion_index_sync import (
    NotionIndexSyncResult,
    NotionPageSource,
    sync_private_notion_index,
)
from app.services.notion_retrieval import HttpxNotionTransport, NotionHttpProvider


DEFAULT_INTERVAL_HOURS = 36.0
MIN_INTERVAL_HOURS = 24.0
MAX_INTERVAL_HOURS = 48.0


class PeriodicNotionSyncError(RuntimeError):
    """A safe aggregate reason for a failed sync cycle."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class NotionSyncSummary:
    """Aggregate sync evidence that does not expose private page content."""

    fetched_page_count: int
    created_page_count: int
    updated_page_count: int
    skipped_page_count: int
    deleted_page_count: int
    indexed_document_count: int
    parent_count: int
    child_count: int

    def as_dict(self, *, interval_hours: float | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": "synced",
            "fetchedPageCount": self.fetched_page_count,
            "createdPageCount": self.created_page_count,
            "updatedPageCount": self.updated_page_count,
            "skippedPageCount": self.skipped_page_count,
            "deletedPageCount": self.deleted_page_count,
            "indexedDocumentCount": self.indexed_document_count,
            "parentCount": self.parent_count,
            "childCount": self.child_count,
        }
        if interval_hours is not None:
            payload["intervalHours"] = interval_hours
        return payload


def validate_interval_hours(value: Real) -> float:
    """Accept only the operationally supported 24-48 hour range."""

    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("interval_hours_must_be_between_24_and_48")
    normalized = float(value)
    if not math.isfinite(normalized) or not MIN_INTERVAL_HOURS <= normalized <= MAX_INTERVAL_HOURS:
        raise ValueError("interval_hours_must_be_between_24_and_48")
    return normalized


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--once", action="store_true", help="run one sync cycle")
    modes.add_argument("--loop", action="store_true", help="run immediately and repeat")
    parser.add_argument("--interval-hours", type=float, default=None)
    parser.add_argument("--owner-id", type=int, default=None)
    parser.add_argument("--database-id", default=None)
    parser.add_argument("--notion-token", default=None)
    parser.add_argument("--es-url", default=None)
    parser.add_argument("--es-api-key", default=None)
    parser.add_argument("--embedding-provider", default=None)
    return parser


def _resolve_interval(args: argparse.Namespace) -> float:
    raw_value = args.interval_hours
    if raw_value is None:
        raw_value = os.getenv("NOTION_SYNC_INTERVAL_HOURS", str(DEFAULT_INTERVAL_HOURS))
    try:
        return validate_interval_hours(float(raw_value))
    except (TypeError, ValueError, OverflowError) as exc:
        raise PeriodicNotionSyncError("interval_hours_must_be_between_24_and_48") from exc


def _resolve_owner_id(args: argparse.Namespace) -> int:
    raw_value = args.owner_id
    if raw_value is None:
        raw_value = os.getenv("OWNER_ID", "1")
    try:
        owner_id = int(raw_value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PeriodicNotionSyncError("invalid_private_index_scope") from exc
    if owner_id <= 0:
        raise PeriodicNotionSyncError("invalid_private_index_scope")
    return owner_id


def _resolve_runtime_config(args: argparse.Namespace, settings: Any) -> dict[str, Any]:
    owner_id = _resolve_owner_id(args)
    database_id = args.database_id or settings.notion_interview_knowledge_database_id
    notion_token = args.notion_token or settings.notion_token
    es_url = args.es_url or settings.elasticsearch_url
    es_api_key = args.es_api_key if args.es_api_key is not None else settings.elasticsearch_api_key
    embedding_provider = args.embedding_provider or settings.embedding_provider
    if not isinstance(database_id, str) or not database_id.strip():
        raise PeriodicNotionSyncError("missing_notion_database_id")
    if not isinstance(notion_token, str) or not notion_token.strip():
        raise PeriodicNotionSyncError("missing_notion_token")
    if not isinstance(es_url, str) or not es_url.strip():
        raise PeriodicNotionSyncError("missing_elasticsearch_url")
    if not isinstance(embedding_provider, str) or not embedding_provider.strip():
        raise PeriodicNotionSyncError("missing_embedding_provider")
    return {
        "owner_id": owner_id,
        "database_id": database_id,
        "notion_token": notion_token,
        "es_url": es_url,
        "es_api_key": es_api_key or "",
        "embedding_provider": embedding_provider,
    }


def sync_once(
    *,
    source: NotionPageSource,
    transport: ElasticsearchTransport,
    embedding_provider: TextEmbeddingProvider,
    owner_id: int,
    notion_database_id: str,
) -> NotionSyncSummary:
    """Run one dependency-injected incremental v2 sync and verify its scope."""

    snapshot_reader = ElasticsearchNotionChunkSnapshotReader(
        index_alias=DEFAULT_INDEX_V2,
        transport=transport,
        index_version="v2",
    )
    result = sync_private_notion_index(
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
        existing_chunk_reader=snapshot_reader,
        embedding_provider=embedding_provider,
        chunking_version=PARENT_CHILD_CHUNKING_VERSION,
    )
    if not isinstance(result, NotionIndexSyncResult) or result.status != "synced":
        reason = result.reason if isinstance(result, NotionIndexSyncResult) and result.reason else "notion_sync_unavailable"
        raise PeriodicNotionSyncError(reason)

    parent_count = child_count = 0
    for attempt in range(5):
        parent_count, child_count, _ = verify_private_notion_index_v2(
            transport=transport,
            owner_id=owner_id,
            notion_database_id=notion_database_id,
        )
        if (
            parent_count == result.planned_parent_count
            and child_count == result.planned_child_count
        ):
            break
        if attempt == 4:
            raise PeriodicNotionSyncError("v2_scope_count_mismatch")
        time.sleep(1)
    return NotionSyncSummary(
        fetched_page_count=(
            len(result.created_page_ids)
            + len(result.updated_page_ids)
            + len(result.skipped_page_ids)
        ),
        created_page_count=len(result.created_page_ids),
        updated_page_count=len(result.updated_page_ids),
        skipped_page_count=len(result.skipped_page_ids),
        deleted_page_count=len(result.deleted_page_ids),
        indexed_document_count=result.indexed_count,
        parent_count=parent_count,
        child_count=child_count,
    )


def _run_configured_once(config: dict[str, Any]) -> NotionSyncSummary:
    with httpx.Client(timeout=60.0) as client:
        source = NotionHttpProvider(
            token=config["notion_token"],
            transport=HttpxNotionTransport(client=client),
        )
        transport = HttpxElasticsearchTransport(
            base_url=config["es_url"],
            api_key=config["es_api_key"],
            client=client,
        )
        return sync_once(
            source=source,
            transport=transport,
            embedding_provider=build_embedding_provider(config["embedding_provider"]),
            owner_id=config["owner_id"],
            notion_database_id=config["database_id"],
        )


def _safe_failure_reason(exc: Exception) -> str:
    if isinstance(exc, (PeriodicNotionSyncError, NotionIndexRebuildError)):
        return exc.reason
    return "notion_sync_runtime_error"


def _run_and_report(config: dict[str, Any], *, interval_hours: float) -> int:
    try:
        summary = _run_configured_once(config)
    except Exception as exc:
        print(json.dumps({"status": "failed", "reason": _safe_failure_reason(exc)}), flush=True)
        return 1
    print(json.dumps(summary.as_dict(interval_hours=interval_hours)), flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        interval_hours = _resolve_interval(args)
        settings = get_settings()
        config = _resolve_runtime_config(args, settings)
    except Exception as exc:
        print(json.dumps({"status": "failed", "reason": _safe_failure_reason(exc)}), flush=True)
        return 2

    if args.once:
        return _run_and_report(config, interval_hours=interval_hours)

    while True:
        _run_and_report(config, interval_hours=interval_hours)
        try:
            time.sleep(interval_hours * 60 * 60)
        except KeyboardInterrupt:
            print(json.dumps({"status": "stopped"}), flush=True)
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
