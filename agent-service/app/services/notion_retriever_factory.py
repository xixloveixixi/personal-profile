"""Runtime selection for the private Notion retriever."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.services.elasticsearch_notion import (
    ElasticsearchNotionRetriever,
    HttpxElasticsearchTransport,
)
from app.services.notion_retrieval import NotionRetriever


def build_notion_retriever(
    fallback: NotionRetriever,
    *,
    settings: Settings | None = None,
) -> NotionRetriever:
    """Use ES only when explicitly enabled and fully configured.

    The fallback remains the deterministic fixture so imports and offline tests
    never make an external request by accident.
    """

    resolved = settings or get_settings()
    if not resolved.elasticsearch_enabled or not resolved.elasticsearch_url.strip():
        return fallback
    try:
        transport = HttpxElasticsearchTransport(
            base_url=resolved.elasticsearch_url,
            api_key=resolved.elasticsearch_api_key,
        )
        return ElasticsearchNotionRetriever(
            index_alias=resolved.elasticsearch_index_alias,
            transport=transport,
        )
    except ValueError:
        return fallback
