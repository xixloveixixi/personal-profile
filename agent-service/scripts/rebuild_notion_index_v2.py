#!/usr/bin/env python3
"""Rebuild the isolated private Notion parent-child Elasticsearch index."""

from __future__ import annotations

import argparse
import json
import os

import httpx

from app.config import get_settings
from app.services.elasticsearch_notion import HttpxElasticsearchTransport
from app.services.embedding import build_embedding_provider
from app.services.notion_index_rebuild import (
    CURRENT_ALIAS,
    NotionIndexRebuildError,
    rebuild_private_notion_index_v2,
)
from app.services.notion_retrieval import HttpxNotionTransport, NotionHttpProvider


def _alias_targets(client: httpx.Client, *, base_url: str, api_key: str) -> set[str]:
    headers = {"Authorization": f"ApiKey {api_key}"} if api_key.strip() else {}
    response = client.get(
        f"{base_url.rstrip('/')}/_alias/{CURRENT_ALIAS}",
        headers=headers,
    )
    if response.status_code == 404:
        return set()
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or any(not isinstance(key, str) for key in payload):
        raise NotionIndexRebuildError("invalid_private_alias_response")
    return set(payload)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-id", type=int, default=int(os.getenv("OWNER_ID", "1")))
    parser.add_argument("--database-id", default=os.getenv("NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID"))
    parser.add_argument("--notion-token", default=os.getenv("NOTION_TOKEN"))
    parser.add_argument("--es-url", default=os.getenv("ELASTICSEARCH_URL"))
    parser.add_argument("--es-api-key", default=os.getenv("ELASTICSEARCH_API_KEY", ""))
    parser.add_argument("--embedding-provider", default=os.getenv("EMBEDDING_PROVIDER"))
    parser.add_argument("--reset-target", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    args = _parser().parse_args(argv)
    database_id = args.database_id or settings.notion_interview_knowledge_database_id
    notion_token = args.notion_token or settings.notion_token
    es_url = args.es_url or settings.elasticsearch_url
    es_api_key = args.es_api_key or settings.elasticsearch_api_key
    embedding_name = args.embedding_provider or settings.embedding_provider
    if args.owner_id <= 0 or not database_id or not notion_token or not es_url:
        print("rebuild failed: missing owner, Notion token, database ID, or Elasticsearch URL", flush=True)
        return 2

    try:
        with httpx.Client(timeout=60.0) as client:
            targets = _alias_targets(client, base_url=es_url, api_key=es_api_key)
            notion_source = NotionHttpProvider(
                token=notion_token,
                transport=HttpxNotionTransport(client=client),
            )
            es_transport = HttpxElasticsearchTransport(
                base_url=es_url,
                api_key=es_api_key,
                client=client,
            )
            result = rebuild_private_notion_index_v2(
                source=notion_source,
                transport=es_transport,
                owner_id=args.owner_id,
                notion_database_id=database_id,
                embedding_provider=build_embedding_provider(embedding_name),
                reset_target=args.reset_target,
                target_is_live="private_notion_chunks_v2" in targets,
            )
    except NotionIndexRebuildError as exc:
        print(f"rebuild failed: {exc.reason}", flush=True)
        return 1
    except (httpx.HTTPError, ValueError) as exc:
        print(f"rebuild failed: {type(exc).__name__}", flush=True)
        return 1

    print(json.dumps({
        "status": result.status,
        "fetchedPageCount": result.fetched_page_count,
        "indexedDocumentCount": result.indexed_document_count,
        "parentCount": result.parent_count,
        "childCount": result.child_count,
        "hydratedParentCount": result.hydrated_parent_count,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
