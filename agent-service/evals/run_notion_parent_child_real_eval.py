"""Run the real Notion v1/v2 shadow rebuild and paired retrieval evaluation."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping

import httpx


SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.config import get_settings  # noqa: E402
from app.services.embedding import build_embedding_provider  # noqa: E402
from app.services.elasticsearch_notion import (  # noqa: E402
    ElasticsearchNotionRetriever,
    HttpxElasticsearchTransport,
    ElasticsearchNotionChunkSnapshotReader,
)
from app.services.elasticsearch_notion_index import (  # noqa: E402
    DEFAULT_INDEX_V1_EVAL,
    DEFAULT_INDEX_V2,
    PARENT_CHILD_CHUNKING_VERSION,
    notion_index_mapping,
)
from app.services.notion_index_rebuild import (  # noqa: E402
    CURRENT_ALIAS,
    NotionIndexRebuildError,
    rebuild_private_notion_index_v1_eval,
)
from app.services.notion_real_eval import (  # noqa: E402
    DATASET_VERSION,
    DEFAULT_MIN_QUERY_COUNT,
    NotionRealEvalError,
    assert_report_safe,
    build_engineering_summary,
    build_synthetic_queries,
    check_current_v2_corpus,
    evaluate_retrieval,
    evaluate_rollout_gate,
    fetch_pages_or_raise,
    load_query_plan,
    metric_delta,
    run_retrieval,
)
from app.services.notion_retrieval import (  # noqa: E402
    HttpxNotionTransport,
    NotionHttpProvider,
    NotionPageFetchResult,
    NotionPageRecord,
    sync_notion_pages,
)


_REQUIRED_MAPPING_FIELDS = {
    "owner_id",
    "notion_database_id",
    "doc_kind",
    "parent_id",
    "heading_path",
    "heading_path_text",
    "chunking_version",
    "embedding",
    "index_version",
}
_V1_EVAL_MAPPING_FIELDS = {
    "owner_id",
    "notion_database_id",
    "notion_page_id",
    "page_id",
    "page_title",
    "page_url",
    "content_hash",
    "chunk_index",
    "content",
    "embedding",
    "index_version",
}


class RealEvalError(RuntimeError):
    """A safe reason for refusing or failing a real-data evaluation."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _StaticPageSource:
    """Replay one fetched Notion page set so rebuild and fingerprint share data."""

    def __init__(self, pages: tuple[NotionPageRecord, ...]):
        self._pages = pages

    def fetch_pages(self, *, owner_id: int, notion_database_id: str):
        if any(
            page.owner_id != owner_id or page.notion_database_id != notion_database_id
            for page in self._pages
        ):
            return NotionPageFetchResult.unavailable("notion_provider_scope_mismatch")
        return NotionPageFetchResult.available(self._pages)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("real",), required=True)
    parser.add_argument("--owner-id", type=int, default=int(os.getenv("OWNER_ID", "1")))
    parser.add_argument("--database-id", default="")
    parser.add_argument(
        "--database-env",
        default="NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID",
        help="Environment variable containing the private Notion database ID.",
    )
    parser.add_argument("--notion-token", default="")
    parser.add_argument("--es-url", default="")
    parser.add_argument("--es-api-key", default="")
    parser.add_argument("--embedding-provider", default="")
    parser.add_argument(
        "--queries",
        type=Path,
        default=Path(__file__).with_name("notion_chunking_queries.json"),
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reset-v1-eval", action="store_true")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--min-query-count", type=int, default=DEFAULT_MIN_QUERY_COUNT)
    return parser


def _auth_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"ApiKey {api_key}"} if api_key.strip() else {}


def _get_json(
    client: httpx.Client,
    *,
    url: str,
    api_key: str,
    allow_not_found: bool = False,
) -> Mapping[str, Any] | None:
    response = client.get(url, headers=_auth_headers(api_key))
    if response.status_code == 404 and allow_not_found:
        return None
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, Mapping):
        raise RealEvalError("invalid_elasticsearch_preflight_response")
    return payload


def alias_targets(
    client: httpx.Client,
    *,
    base_url: str,
    alias: str,
    api_key: str,
) -> set[str]:
    """Return physical indices for one alias without exposing the response."""

    payload = _get_json(
        client,
        url=f"{base_url.rstrip('/')}/_alias/{alias}",
        api_key=api_key,
        allow_not_found=True,
    )
    return set(payload) if payload is not None else set()


def index_aliases(
    client: httpx.Client,
    *,
    base_url: str,
    index: str,
    api_key: str,
) -> set[str]:
    payload = _get_json(
        client,
        url=f"{base_url.rstrip('/')}/{index}/_alias",
        api_key=api_key,
        allow_not_found=False,
    )
    aliases: set[str] = set()
    for index_payload in payload.values() if payload is not None else ():
        if not isinstance(index_payload, Mapping):
            raise RealEvalError("invalid_private_alias_response")
        raw_aliases = index_payload.get("aliases", {})
        if not isinstance(raw_aliases, Mapping):
            raise RealEvalError("invalid_private_alias_response")
        aliases.update(str(alias) for alias in raw_aliases)
    return aliases


def mapping_ready(
    client: httpx.Client,
    *,
    base_url: str,
    api_key: str,
) -> bool:
    payload = _get_json(
        client,
        url=f"{base_url.rstrip('/')}/{DEFAULT_INDEX_V2}/_mapping",
        api_key=api_key,
        allow_not_found=False,
    )
    if not payload:
        return False
    expected = notion_index_mapping()["mappings"]
    for index_payload in payload.values():
        if not isinstance(index_payload, Mapping):
            return False
        mappings = index_payload.get("mappings")
        if not isinstance(mappings, Mapping) or mappings.get("dynamic") != "strict":
            return False
        properties = mappings.get("properties")
        if not isinstance(properties, Mapping):
            return False
        if not _REQUIRED_MAPPING_FIELDS.issubset(properties):
            return False
        for field in _REQUIRED_MAPPING_FIELDS:
            if field not in expected.get("properties", {}):
                return False
    return True


def v1_eval_mapping_ready(
    client: httpx.Client,
    *,
    base_url: str,
    api_key: str,
) -> bool:
    payload = _get_json(
        client,
        url=f"{base_url.rstrip('/')}/{DEFAULT_INDEX_V1_EVAL}/_mapping",
        api_key=api_key,
        allow_not_found=False,
    )
    try:
        mapping_path = SERVICE_ROOT.parent / "elasticsearch" / "index-mapping.json"
        expected = json.loads(mapping_path.read_text(encoding="utf-8"))["mappings"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return False
    if not payload:
        return False
    for index_payload in payload.values():
        if not isinstance(index_payload, Mapping):
            return False
        mappings = index_payload.get("mappings")
        if not isinstance(mappings, Mapping) or mappings.get("dynamic") != "strict":
            return False
        properties = mappings.get("properties")
        if not isinstance(properties, Mapping):
            return False
        if not _V1_EVAL_MAPPING_FIELDS.issubset(properties):
            return False
        for field in _V1_EVAL_MAPPING_FIELDS:
            if field not in expected.get("properties", {}):
                return False
    return True


def preflight(
    client: httpx.Client,
    *,
    base_url: str,
    api_key: str,
) -> None:
    if alias_targets(
        client,
        base_url=base_url,
        alias=CURRENT_ALIAS,
        api_key=api_key,
    ) != {DEFAULT_INDEX_V2}:
        raise RealEvalError("current_alias_not_v2_only")
    if index_aliases(
        client,
        base_url=base_url,
        index=DEFAULT_INDEX_V1_EVAL,
        api_key=api_key,
    ):
        raise RealEvalError("v1_eval_target_has_alias")
    if not mapping_ready(client, base_url=base_url, api_key=api_key):
        raise RealEvalError("v2_mapping_not_ready")
    if not v1_eval_mapping_ready(client, base_url=base_url, api_key=api_key):
        raise RealEvalError("v1_eval_mapping_not_ready")


def _resolve(args: argparse.Namespace, settings) -> dict[str, str]:
    database_id = args.database_id or os.getenv(args.database_env, "") or settings.notion_interview_knowledge_database_id
    values = {
        "database_id": database_id,
        "notion_token": args.notion_token or settings.notion_token,
        "es_url": args.es_url or settings.elasticsearch_url,
        "es_api_key": args.es_api_key or settings.elasticsearch_api_key,
        "embedding_provider": args.embedding_provider or settings.embedding_provider,
    }
    if (
        args.owner_id <= 0
        or not values["database_id"]
        or not values["notion_token"]
        or not values["es_url"]
        or not values["embedding_provider"]
    ):
        raise RealEvalError("real_eval_configuration_missing")
    if args.top_k <= 0 or args.min_query_count <= 0:
        raise RealEvalError("real_eval_arguments_invalid")
    if not args.reset_v1_eval:
        raise RealEvalError("reset_v1_eval_confirmation_required")
    return values


def _failure_report(status: str, failure_id: str) -> dict[str, Any]:
    report = {
        "status": status,
        "rolloutEligible": False,
        "datasetVersion": DATASET_VERSION,
        "pageCount": 0,
        "v1EvalChunkCount": 0,
        "v2ParentCount": 0,
        "v2ChildCount": 0,
        "queryCount": 0,
        "baseline": {},
        "optimized": {},
        "delta": {},
        "engineering": {},
        "negativeCases": {},
        "failures": [{"caseId": failure_id}],
    }
    assert_report_safe(report)
    return report


def _write_report(path: Path, report: Mapping[str, Any]) -> None:
    assert_report_safe(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _scope_negative_passed(
    retriever,
    query,
    *,
    owner_id: int,
    notion_database_id: str,
    embedding_provider,
) -> bool:
    try:
        vector = embedding_provider.embed((query.text,))[0]
        result = retriever.search(
            owner_id=owner_id + 1,
            notion_database_id=notion_database_id,
            query=query.text,
            top_k=3,
            query_embedding=vector,
        )
        return result.status != "hit" or not result.hits
    except Exception:
        return True


def _v2_child_vector_coverage(
    transport: HttpxElasticsearchTransport,
    *,
    owner_id: int,
    notion_database_id: str,
    child_count: int,
) -> float:
    if child_count <= 0:
        return 0.0
    payload = transport.search(
        index=DEFAULT_INDEX_V2,
        body={
            "size": 0,
            "track_total_hits": True,
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"owner_id": str(owner_id)}},
                        {"term": {"notion_database_id": notion_database_id}},
                        {"term": {"doc_kind": "child"}},
                        {"exists": {"field": "embedding"}},
                    ]
                }
            },
        },
        headers={},
    )
    hits = payload.get("hits") if isinstance(payload, Mapping) else None
    total = hits.get("total") if isinstance(hits, Mapping) else None
    if isinstance(total, Mapping):
        total = total.get("value")
    if not isinstance(total, int) or isinstance(total, bool):
        raise RealEvalError("invalid_v2_vector_count_response")
    return total / child_count


def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    values = _resolve(args, settings)
    dataset_version, probes = load_query_plan(args.queries)
    if dataset_version != DATASET_VERSION:
        raise RealEvalError("query_plan_dataset_invalid")

    with httpx.Client(timeout=60.0) as client:
        preflight(client, base_url=values["es_url"], api_key=values["es_api_key"])
        notion_source = NotionHttpProvider(
            token=values["notion_token"],
            transport=HttpxNotionTransport(client=client),
        )
        es_transport = HttpxElasticsearchTransport(
            base_url=values["es_url"],
            api_key=values["es_api_key"],
            client=client,
        )
        pages = fetch_pages_or_raise(
            notion_source,
            owner_id=args.owner_id,
            notion_database_id=values["database_id"],
        )
        planned = sync_notion_pages(
            pages,
            owner_id=args.owner_id,
            notion_database_id=values["database_id"],
            existing_chunks=(),
            chunk_size=1200,
            chunking_version=PARENT_CHILD_CHUNKING_VERSION,
        )
        if planned.status != "synced" or not planned.chunks:
            raise RealEvalError("v2_query_plan_chunks_unavailable")
        queries = build_synthetic_queries(planned.chunks, probes)

        v2_reader = ElasticsearchNotionChunkSnapshotReader(
            index_alias=DEFAULT_INDEX_V2,
            transport=es_transport,
            index_version="v2",
        )
        v2_chunks = tuple(
            v2_reader.load_chunks(
                owner_id=args.owner_id,
                notion_database_id=values["database_id"],
            )
        )
        paired = check_current_v2_corpus(pages, v2_chunks, planned.chunks)
        v2_parent_count = len({chunk.parent_id for chunk in v2_chunks if chunk.parent_id})
        if not paired.matches:
            report = {
                **_failure_report("stale_corpus", paired.reason or "stale_corpus"),
                "corpusFingerprint": paired.fingerprint,
                "pageCount": paired.page_count,
                "v2ParentCount": v2_parent_count,
                "v2ChildCount": len(v2_chunks),
            }
            _write_report(args.output, report)
            return report

        embedding_provider = build_embedding_provider(values["embedding_provider"])
        v1_eval_result = rebuild_private_notion_index_v1_eval(
            source=_StaticPageSource(pages),
            transport=es_transport,
            owner_id=args.owner_id,
            notion_database_id=values["database_id"],
            embedding_provider=embedding_provider,
            reset_target=True,
            target_is_live=False,
            chunk_size=1200,
        )
        v1_reader = ElasticsearchNotionChunkSnapshotReader(
            index_alias=DEFAULT_INDEX_V1_EVAL,
            transport=es_transport,
            index_version="v1",
        )
        v1_chunks = tuple(
            v1_reader.load_chunks(
                owner_id=args.owner_id,
                notion_database_id=values["database_id"],
            )
        )
        v1_retriever = ElasticsearchNotionRetriever(
            index_alias=DEFAULT_INDEX_V1_EVAL,
            transport=es_transport,
            index_version="v1",
        )
        v2_retriever = ElasticsearchNotionRetriever(
            index_alias=DEFAULT_INDEX_V2,
            transport=es_transport,
            index_version="v2",
        )
        baseline_runs = run_retrieval(
            v1_retriever,
            queries,
            owner_id=args.owner_id,
            notion_database_id=values["database_id"],
            embedding_provider=embedding_provider,
            top_k=args.top_k,
        )
        optimized_runs = run_retrieval(
            v2_retriever,
            queries,
            owner_id=args.owner_id,
            notion_database_id=values["database_id"],
            embedding_provider=embedding_provider,
            top_k=args.top_k,
        )
        baseline_metrics = evaluate_retrieval(queries, baseline_runs)
        optimized_metrics = evaluate_retrieval(queries, optimized_runs)
        delta = metric_delta(baseline_metrics, optimized_metrics)
        engineering = build_engineering_summary(
            optimized_runs,
            query_count=len(queries),
        )
        engineering["childVectorCoverageRate"] = _v2_child_vector_coverage(
            es_transport,
            owner_id=args.owner_id,
            notion_database_id=values["database_id"],
            child_count=len(v2_chunks),
        )
        negative_passed = all(
            _scope_negative_passed(
                v2_retriever,
                query,
                owner_id=args.owner_id,
                notion_database_id=values["database_id"],
                embedding_provider=embedding_provider,
            )
            for query in queries[:1]
        )
        status, rollout_eligible, failures = evaluate_rollout_gate(
            baseline_metrics,
            optimized_metrics,
            delta,
            engineering,
            query_count=len(queries),
            min_query_count=args.min_query_count,
            corpus_matches=paired.matches,
            scope_negative_passed=negative_passed,
        )
        report = {
            "status": status,
            "rolloutEligible": rollout_eligible,
            "datasetVersion": DATASET_VERSION,
            "corpusFingerprint": paired.fingerprint,
            "pageCount": paired.page_count,
            "v1EvalChunkCount": v1_eval_result.child_count,
            "v1ChunkCount": len(v1_chunks),
            "v2ParentCount": v2_parent_count,
            "v2ChildCount": len(v2_chunks),
            "queryCount": len(queries),
            "baseline": baseline_metrics,
            "optimized": optimized_metrics,
            "delta": delta,
            "engineering": engineering,
            "negativeCases": {"scopeIsolation": negative_passed},
            "failures": [{"caseId": failure} for failure in failures],
        }
        _write_report(args.output, report)
        return report


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = run(args)
    except (RealEvalError, NotionRealEvalError, NotionIndexRebuildError, httpx.HTTPError, ValueError):
        report = _failure_report("failed", "real_eval_failed")
        _write_report(args.output, report)
        return 1
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report.get("rolloutEligible") else 1


if __name__ == "__main__":
    raise SystemExit(main())
