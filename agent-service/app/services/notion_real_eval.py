"""Deterministic metrics and query planning for the real Notion shadow eval."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import time
from typing import Any, Mapping, Sequence

from app.services.notion_retrieval import (
    NotionKnowledgeChunk,
    NotionPageFetchResult,
    NotionPageRecord,
    NotionSearchHit,
    NotionRetrievalResult,
)


DATASET_VERSION = "notion-chunking-v1"
PARENT_CHILD_VERSION = "parent-child-v1"
DEFAULT_TOP_K = 5
DEFAULT_MIN_QUERY_COUNT = 10
_SOURCE_KEY_PATTERN = re.compile(r"^notion:[^:\s]+:\d+$")
_PROBE_KINDS = frozenset({"page_title", "heading_path", "section_title", "no_match"})


class NotionRealEvalError(ValueError):
    """Raised when the real evaluation inputs cannot be trusted."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class NotionEvalQuery:
    """A query and its private, in-memory relevance labels."""

    query_id: str
    text: str
    target_page_ids: frozenset[str] = frozenset()
    target_heading_paths: frozenset[tuple[str, ...]] = frozenset()
    target_source_keys: frozenset[str] = frozenset()
    no_match: bool = False


@dataclass(frozen=True)
class RetrievalRun:
    """One retriever result with only aggregate-safe runtime metadata."""

    status: str
    hits: tuple[NotionSearchHit, ...] = ()
    reason: str | None = None
    latency_ms: float = 0.0


@dataclass(frozen=True)
class CorpusCheck:
    """Paired-corpus validation without exposing page identifiers."""

    matches: bool
    fingerprint: str
    page_count: int
    v1_chunk_count: int
    reason: str | None = None
    v2_chunk_count: int = 0


def load_query_plan(path: Path) -> tuple[str, tuple[tuple[str, int], ...]]:
    """Load a safe probe plan; the plan contains no private source data."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise NotionRealEvalError("query_plan_unavailable") from exc
    if not isinstance(payload, Mapping) or payload.get("version") != 1:
        raise NotionRealEvalError("query_plan_version_invalid")
    dataset_version = payload.get("datasetVersion")
    if dataset_version != DATASET_VERSION:
        raise NotionRealEvalError("query_plan_dataset_invalid")
    raw_probes = payload.get("probes")
    if not isinstance(raw_probes, list) or not raw_probes:
        raise NotionRealEvalError("query_plan_probes_missing")

    probes: list[tuple[str, int]] = []
    seen: set[str] = set()
    for raw_probe in raw_probes:
        if not isinstance(raw_probe, Mapping):
            raise NotionRealEvalError("query_plan_probe_invalid")
        kind = raw_probe.get("kind")
        max_queries = raw_probe.get("maxQueries")
        if (
            not isinstance(kind, str)
            or kind not in _PROBE_KINDS
            or kind in seen
            or isinstance(max_queries, bool)
            or not isinstance(max_queries, int)
            or max_queries <= 0
        ):
            raise NotionRealEvalError("query_plan_probe_invalid")
        probes.append((kind, max_queries))
        seen.add(kind)
    return dataset_version, tuple(probes)


def build_synthetic_queries(
    chunks: Sequence[NotionKnowledgeChunk],
    probes: Sequence[tuple[str, int]],
) -> tuple[NotionEvalQuery, ...]:
    """Create safe synthetic probes from real metadata, never from body text.

    Page titles and heading paths are materialized only in memory. They are
    useful for comparing the old page/chunk index with the title-aware v2
    index, while the query plan itself remains private-data free.
    """

    scoped_chunks = tuple(
        chunk for chunk in chunks if chunk.chunking_version == PARENT_CHILD_VERSION
    )
    if not scoped_chunks:
        raise NotionRealEvalError("v2_chunks_missing_for_query_plan")

    by_page: dict[str, list[NotionKnowledgeChunk]] = {}
    by_path: dict[tuple[str, tuple[str, ...]], list[NotionKnowledgeChunk]] = {}
    for chunk in scoped_chunks:
        by_page.setdefault(chunk.page_id, []).append(chunk)
        if chunk.heading_path:
            by_path.setdefault((chunk.page_id, chunk.heading_path), []).append(chunk)

    queries: list[NotionEvalQuery] = []
    ordinal = 0
    for kind, max_queries in probes:
        if kind == "no_match":
            for index in range(max_queries):
                ordinal += 1
                queries.append(
                    NotionEvalQuery(
                        query_id=f"no_match_{ordinal:03d}",
                        text=f"notion-eval-no-match-{index:03d}-unseen",
                        no_match=True,
                    )
                )
            continue

        if kind == "page_title":
            candidates = sorted(
                by_page.values(),
                key=lambda items: (items[0].title, items[0].page_id),
            )
            for items in candidates[:max_queries]:
                ordered = sorted(items, key=lambda item: item.chunk_index)
                ordinal += 1
                queries.append(
                    NotionEvalQuery(
                        query_id=f"page_title_{ordinal:03d}",
                        text=ordered[0].title,
                        target_page_ids=frozenset({ordered[0].page_id}),
                        target_source_keys=frozenset(
                            f"notion:{item.page_id}:{item.chunk_index}" for item in ordered
                        ),
                    )
                )
            continue

        candidates = sorted(
            by_path.items(),
            key=lambda item: (item[0][1], item[0][0]),
        )
        for (page_id, heading_path), items in candidates[:max_queries]:
            ordered = sorted(items, key=lambda item: item.chunk_index)
            ordinal += 1
            text = (
                " > ".join(heading_path)
                if kind == "heading_path"
                else ordered[0].section_title
            )
            queries.append(
                NotionEvalQuery(
                    query_id=f"{kind}_{ordinal:03d}",
                    text=text,
                    target_page_ids=frozenset({page_id}),
                    target_heading_paths=frozenset({heading_path}),
                    target_source_keys=frozenset(
                        f"notion:{item.page_id}:{item.chunk_index}" for item in ordered
                    ),
                )
            )
    if not queries:
        raise NotionRealEvalError("query_plan_produced_no_queries")
    return tuple(queries)


def _canonical_hash(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _page_metadata(pages: Sequence[NotionPageRecord]) -> list[dict[str, str]]:
    return [
        {
            "pageId": page.page_id,
            "lastEditedTime": page.last_edited_time,
            "contentHash": page.content_hash,
        }
        for page in sorted(pages, key=lambda item: item.page_id)
    ]


def _chunk_metadata(chunks: Sequence[NotionKnowledgeChunk]) -> list[dict[str, Any]]:
    return [
        {
            "pageId": chunk.page_id,
            "chunkIndex": chunk.chunk_index,
            "lastEditedTime": chunk.last_edited_time,
            "contentHash": chunk.content_hash,
        }
        for chunk in sorted(chunks, key=lambda item: (item.page_id, item.chunk_index))
    ]


def corpus_fingerprint(
    pages: Sequence[NotionPageRecord],
    v1_chunks: Sequence[NotionKnowledgeChunk],
) -> str:
    """Fingerprint paired metadata, excluding body text and URLs."""

    return _canonical_hash(
        {
            "pages": _page_metadata(pages),
            "v1Chunks": _chunk_metadata(v1_chunks),
        }
    )


def check_paired_corpus(
    pages: Sequence[NotionPageRecord],
    v1_chunks: Sequence[NotionKnowledgeChunk],
) -> CorpusCheck:
    """Require the current v1 scope to describe the fetched Notion pages."""

    fingerprint = corpus_fingerprint(pages, v1_chunks)
    page_by_id = {page.page_id: page for page in pages}
    chunks_by_page: dict[str, list[NotionKnowledgeChunk]] = {}
    for chunk in v1_chunks:
        chunks_by_page.setdefault(chunk.page_id, []).append(chunk)

    if set(page_by_id) != set(chunks_by_page):
        return CorpusCheck(
            matches=False,
            fingerprint=fingerprint,
            page_count=len(page_by_id),
            v1_chunk_count=len(v1_chunks),
            reason="stale_corpus_page_set",
        )
    for page_id, page in page_by_id.items():
        chunks = chunks_by_page[page_id]
        if any(chunk.last_edited_time != page.last_edited_time for chunk in chunks):
            return CorpusCheck(
                matches=False,
                fingerprint=fingerprint,
                page_count=len(page_by_id),
                v1_chunk_count=len(v1_chunks),
                reason="stale_corpus_last_edited_time",
            )
        if any(chunk.content_hash != page.content_hash for chunk in chunks):
            return CorpusCheck(
                matches=False,
                fingerprint=fingerprint,
                page_count=len(page_by_id),
                v1_chunk_count=len(v1_chunks),
                reason="stale_corpus_content_hash",
            )
    return CorpusCheck(
        matches=True,
        fingerprint=fingerprint,
        page_count=len(page_by_id),
        v1_chunk_count=len(v1_chunks),
    )


def check_current_v2_corpus(
    pages: Sequence[NotionPageRecord],
    v2_chunks: Sequence[NotionKnowledgeChunk],
    expected_v2_chunks: Sequence[NotionKnowledgeChunk],
) -> CorpusCheck:
    """Require the live v2 scope to match the freshly fetched Notion corpus."""

    fingerprint = _canonical_hash(
        {
            "pages": _page_metadata(pages),
            "v2Chunks": _chunk_metadata(expected_v2_chunks),
        }
    )
    page_by_id = {page.page_id: page for page in pages}
    actual_by_key = {
        (chunk.page_id, chunk.chunk_index): chunk
        for chunk in v2_chunks
    }
    expected_by_key = {
        (chunk.page_id, chunk.chunk_index): chunk
        for chunk in expected_v2_chunks
    }
    if set(page_by_id) != {chunk.page_id for chunk in v2_chunks}:
        return CorpusCheck(
            matches=False,
            fingerprint=fingerprint,
            page_count=len(page_by_id),
            v1_chunk_count=0,
            reason="stale_corpus_v2_page_set",
            v2_chunk_count=len(v2_chunks),
        )
    if set(actual_by_key) != set(expected_by_key):
        return CorpusCheck(
            matches=False,
            fingerprint=fingerprint,
            page_count=len(page_by_id),
            v1_chunk_count=0,
            reason="stale_corpus_v2_chunk_set",
            v2_chunk_count=len(v2_chunks),
        )
    for key, expected in expected_by_key.items():
        actual = actual_by_key[key]
        page = page_by_id[key[0]]
        if (
            actual.last_edited_time != page.last_edited_time
            or actual.last_edited_time != expected.last_edited_time
            or actual.content_hash != expected.content_hash
            or actual.chunking_version != PARENT_CHILD_VERSION
            or actual.parent_id is None
        ):
            return CorpusCheck(
                matches=False,
                fingerprint=fingerprint,
                page_count=len(page_by_id),
                v1_chunk_count=0,
                reason="stale_corpus_v2_metadata",
                v2_chunk_count=len(v2_chunks),
            )
    return CorpusCheck(
        matches=True,
        fingerprint=fingerprint,
        page_count=len(page_by_id),
        v1_chunk_count=0,
        v2_chunk_count=len(v2_chunks),
    )


def _page_relevant(query: NotionEvalQuery, hit: NotionSearchHit) -> bool:
    return hit.page_id in query.target_page_ids


def _section_relevant(query: NotionEvalQuery, hit: NotionSearchHit) -> bool:
    return (
        hit.page_id in query.target_page_ids
        and bool(query.target_heading_paths)
        and hit.heading_path in query.target_heading_paths
    )


def _source_relevant(query: NotionEvalQuery, hit: NotionSearchHit) -> bool:
    return hit.source_key in query.target_source_keys


def _macro_recall(
    queries: Sequence[NotionEvalQuery],
    runs: Mapping[str, RetrievalRun],
    k: int,
    matcher,
) -> float:
    eligible = [query for query in queries if not query.no_match]
    if not eligible:
        return 0.0
    hits = sum(
        any(matcher(query, hit) for hit in runs.get(query.query_id, RetrievalRun("unavailable")).hits[:k])
        for query in eligible
    )
    return hits / len(eligible)


def _reciprocal_rank(query: NotionEvalQuery, hits: Sequence[NotionSearchHit]) -> float:
    for index, hit in enumerate(hits[:DEFAULT_TOP_K], start=1):
        if _source_relevant(query, hit):
            return 1.0 / index
    return 0.0


def _relevance(query: NotionEvalQuery, hit: NotionSearchHit) -> int:
    if _source_relevant(query, hit):
        return 3
    if _section_relevant(query, hit):
        return 2
    if _page_relevant(query, hit):
        return 1
    return 0


def _ndcg(query: NotionEvalQuery, hits: Sequence[NotionSearchHit]) -> float:
    if not query.target_source_keys:
        return 0.0
    actual = [_relevance(query, hit) for hit in hits[:DEFAULT_TOP_K]]
    ideal = sorted(
        [3] * len(query.target_source_keys),
        reverse=True,
    )[:DEFAULT_TOP_K]

    def dcg(values: Sequence[int]) -> float:
        return sum(
            (2**value - 1) / math.log2(index + 2)
            for index, value in enumerate(values)
            if value > 0
        )

    ideal_score = dcg(ideal)
    return dcg(actual) / ideal_score if ideal_score else 0.0


def evaluate_retrieval(
    queries: Sequence[NotionEvalQuery],
    runs: Mapping[str, RetrievalRun],
) -> dict[str, Any]:
    """Compute paired-safe quality metrics from ranked hits."""

    section_queries = [query for query in queries if query.target_heading_paths]
    no_match_queries = [query for query in queries if query.no_match]
    mrr_values = [
        _reciprocal_rank(query, runs.get(query.query_id, RetrievalRun("unavailable")).hits)
        for query in queries
        if not query.no_match and query.target_source_keys
    ]
    ndcg_values = [
        _ndcg(query, runs.get(query.query_id, RetrievalRun("unavailable")).hits)
        for query in queries
        if not query.no_match and query.target_source_keys
    ]
    path_hits = sum(
        any(_section_relevant(query, hit) for hit in runs.get(query.query_id, RetrievalRun("unavailable")).hits[:DEFAULT_TOP_K])
        for query in section_queries
    )
    no_match_false_positives = sum(
        bool(runs.get(query.query_id, RetrievalRun("unavailable")).hits[:3])
        for query in no_match_queries
    )
    metrics = {
        "pageRecallAt1": _macro_recall(queries, runs, 1, _page_relevant),
        "pageRecallAt3": _macro_recall(queries, runs, 3, _page_relevant),
        "pageRecallAt5": _macro_recall(queries, runs, 5, _page_relevant),
        "sectionRecallAt1": _macro_recall(queries, runs, 1, _section_relevant),
        "sectionRecallAt3": _macro_recall(queries, runs, 3, _section_relevant),
        "sectionRecallAt5": _macro_recall(queries, runs, 5, _section_relevant),
        "mrrAt5": sum(mrr_values) / len(mrr_values) if mrr_values else 0.0,
        "ndcgAt5": sum(ndcg_values) / len(ndcg_values) if ndcg_values else 0.0,
        "headingPathAccuracy": path_hits / len(section_queries) if section_queries else 0.0,
        "noMatchFalsePositiveRateAt3": (
            no_match_false_positives / len(no_match_queries)
            if no_match_queries
            else 0.0
        ),
        "queryCount": len(queries),
        "sectionQueryCount": len(section_queries),
        "noMatchQueryCount": len(no_match_queries),
    }
    return metrics


def metric_delta(
    baseline: Mapping[str, Any],
    optimized: Mapping[str, Any],
) -> dict[str, float]:
    """Return optimized minus baseline for numeric quality metrics."""

    ignored = {"queryCount", "sectionQueryCount", "noMatchQueryCount"}
    return {
        key: round(float(optimized.get(key, 0.0)) - float(baseline.get(key, 0.0)), 6)
        for key in baseline
        if key not in ignored
        and isinstance(baseline.get(key), (int, float))
        and isinstance(optimized.get(key), (int, float))
    }


def percentile(values: Sequence[float], percentile_value: float) -> float:
    """Use nearest-rank percentile with deterministic finite output."""

    if not values:
        return 0.0
    if not 0 <= percentile_value <= 100:
        raise ValueError("percentile must be between 0 and 100")
    ordered = sorted(float(value) for value in values)
    rank = max(1, math.ceil((percentile_value / 100) * len(ordered)))
    return round(ordered[rank - 1], 3)


def build_engineering_summary(
    runs: Mapping[str, RetrievalRun],
    *,
    query_count: int,
) -> dict[str, Any]:
    """Summarize v2 hydration, citation and latency without private data."""

    hit_runs = [run for run in runs.values() if run.status == "hit"]
    hydration_checks = sum(1 for run in hit_runs)
    hydration_successes = sum(
        1
        for run in hit_runs
        if all(
            hit.parent_content is not None
            and hit.parent_id is not None
            and hit.chunking_version == PARENT_CHILD_VERSION
            for hit in run.hits
        )
    )
    candidate_count = sum(len(run.hits) for run in hit_runs)
    citation_successes = sum(
        1
        for run in hit_runs
        for hit in run.hits
        if _SOURCE_KEY_PATTERN.fullmatch(hit.source_key)
        and hit.source_key == f"notion:{hit.page_id}:{hit.chunk_index}"
    )
    failures = sum(1 for run in runs.values() if run.status == "unavailable")
    latencies = [run.latency_ms for run in runs.values()]
    return {
        "queryCount": query_count,
        "retrievalFailureCount": failures,
        "candidateCount": candidate_count,
        "hydrationChecks": hydration_checks,
        "hydrationSuccessRate": (
            hydration_successes / hydration_checks if hydration_checks else 1.0
        ),
        "citationCount": candidate_count,
        "citationTraceabilityRate": (
            citation_successes / candidate_count if candidate_count else 1.0
        ),
        "p50LatencyMs": percentile(latencies, 50),
        "p95LatencyMs": percentile(latencies, 95),
    }


def evaluate_rollout_gate(
    baseline: Mapping[str, Any],
    optimized: Mapping[str, Any],
    delta: Mapping[str, float],
    engineering: Mapping[str, Any],
    *,
    query_count: int,
    min_query_count: int = DEFAULT_MIN_QUERY_COUNT,
    corpus_matches: bool = True,
    scope_negative_passed: bool = True,
) -> tuple[str, bool, list[str]]:
    """Return status, rollout eligibility and safe failure reasons."""

    failures: list[str] = []
    if not corpus_matches:
        failures.append("stale_corpus")
    if query_count < min_query_count:
        failures.append("insufficient_sample")
    if engineering.get("hydrationSuccessRate") != 1.0:
        failures.append("parent_hydration_incomplete")
    if engineering.get("citationTraceabilityRate") != 1.0:
        failures.append("citation_traceability_incomplete")
    if engineering.get("childVectorCoverageRate") != 1.0:
        failures.append("child_vector_coverage_incomplete")
    if engineering.get("retrievalFailureCount", 0) != 0:
        failures.append("retrieval_failed")
    if optimized.get("headingPathAccuracy", 0.0) != 1.0:
        failures.append("heading_path_accuracy_failed")
    if optimized.get("noMatchFalsePositiveRateAt3", 0.0) != 0.0:
        failures.append("no_match_false_positive")
    if optimized.get("pageRecallAt5", 0.0) < baseline.get("pageRecallAt5", 0.0):
        failures.append("page_recall_regressed")
    improvements = [
        delta.get("sectionRecallAt5", 0.0),
        delta.get("mrrAt5", 0.0),
        delta.get("ndcgAt5", 0.0),
    ]
    if not any(value > 0 for value in improvements):
        failures.append("no_quality_improvement")
    primary_metrics = (
        "pageRecallAt5",
        "sectionRecallAt5",
        "mrrAt5",
        "ndcgAt5",
    )
    if any(delta.get(key, 0.0) < -0.05 for key in primary_metrics):
        failures.append("major_quality_regression")
    if not scope_negative_passed:
        failures.append("scope_negative_failed")

    if "stale_corpus" in failures:
        return "stale_corpus", False, failures
    if "insufficient_sample" in failures:
        return "insufficient_sample", False, failures
    if failures:
        return "failed", False, failures
    return "passed", True, []


def assert_report_safe(report: Mapping[str, Any]) -> None:
    """Reject accidental private payloads before a report is written."""

    encoded = json.dumps(report, ensure_ascii=False, sort_keys=True)
    forbidden = (
        "http://",
        "https://",
        "Bearer ",
        "ApiKey ",
        "embedding",
        "content",
        "queryText",
        "responseBody",
    )
    if any(value in encoded for value in forbidden):
        raise NotionRealEvalError("report_privacy_scan_failed")


def fetch_pages_or_raise(
    source,
    *,
    owner_id: int,
    notion_database_id: str,
) -> tuple[NotionPageRecord, ...]:
    """Normalize the provider boundary for the real runner."""

    result = source.fetch_pages(
        owner_id=owner_id,
        notion_database_id=notion_database_id,
    )
    if not isinstance(result, NotionPageFetchResult) or result.status != "available":
        raise NotionRealEvalError(
            result.reason if isinstance(result, NotionPageFetchResult) and result.reason else "notion_provider_unavailable"
        )
    pages = tuple(result.pages)
    if any(
        page.owner_id != owner_id or page.notion_database_id != notion_database_id
        for page in pages
    ):
        raise NotionRealEvalError("notion_provider_scope_mismatch")
    if len({page.page_id for page in pages}) != len(pages):
        raise NotionRealEvalError("duplicate_page_id")
    return pages


def run_retrieval(
    retriever,
    queries: Sequence[NotionEvalQuery],
    *,
    owner_id: int,
    notion_database_id: str,
    embedding_provider,
    top_k: int = DEFAULT_TOP_K,
) -> dict[str, RetrievalRun]:
    """Run a deterministic query batch while keeping query text in memory."""

    output: dict[str, RetrievalRun] = {}
    for query in queries:
        started = time.monotonic()
        try:
            vector = None if query.no_match else embedding_provider.embed((query.text,))[0]
            result = retriever.search(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                query=query.text,
                top_k=top_k,
                query_embedding=vector,
            )
            if not isinstance(result, NotionRetrievalResult):
                raise NotionRealEvalError("invalid_retrieval_result")
            output[query.query_id] = RetrievalRun(
                status=result.status,
                hits=tuple(result.hits),
                reason=result.reason,
                latency_ms=(time.monotonic() - started) * 1000,
            )
        except Exception:
            output[query.query_id] = RetrievalRun(
                status="unavailable",
                reason="retrieval_unavailable",
                latency_ms=(time.monotonic() - started) * 1000,
            )
    return output
