"""Low-cardinality Prometheus metrics for the private interview pipeline."""

from __future__ import annotations

from contextlib import contextmanager
from functools import wraps
from time import perf_counter
from typing import Any, Callable, Iterator, TypeVar

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, CollectorRegistry, generate_latest


_REGISTRY = CollectorRegistry(auto_describe=True)
_VALID_SOURCES = frozenset({"memory", "notion", "resume", "internal"})
_VALID_QUERY_VERSIONS = frozenset({"fixed-labeled-v1"})
_VALID_STATUSES = frozenset({"hit", "no_match", "unavailable"})
_VALID_RERANK_STATUSES = frozenset({"used", "not_needed", "fallback_deterministic"})
_VALID_STAGES = frozenset({
    "embedding",
    "memory",
    "notion",
    "resume",
    "candidate_selection",
    "rerank",
    "llm",
})
_VALID_PHASES = frozenset({"analysis", "reference_answer", "legacy"})
_VALID_ERROR_REASONS = frozenset({
    "exception",
    "embedding_unavailable",
    "invalid_response",
    "unknown",
})


RETRIEVAL_REQUESTS = Counter(
    "interview_retrieval_requests_total",
    "Interview retrieval requests by source and status.",
    ("source", "status", "query_version"),
    registry=_REGISTRY,
)
RETRIEVAL_ERRORS = Counter(
    "interview_retrieval_errors_total",
    "Interview retrieval errors by source and normalized reason.",
    ("source", "reason"),
    registry=_REGISTRY,
)
RETRIEVAL_STAGE_DURATION = Histogram(
    "interview_retrieval_stage_duration_seconds",
    "Interview retrieval pipeline stage duration in seconds.",
    ("stage", "source"),
    registry=_REGISTRY,
)
ANALYSIS_DURATION = Histogram(
    "interview_analysis_duration_seconds",
    "Interview analysis duration in seconds.",
    ("phase",),
    registry=_REGISTRY,
)
RERANK_REQUESTS = Counter(
    "interview_rerank_requests_total",
    "Interview candidate rerank decisions by result status.",
    ("status",),
    registry=_REGISTRY,
)
SELECTED_CANDIDATES = Counter(
    "interview_selected_candidates_total",
    "Interview candidates selected for model context by source.",
    ("source",),
    registry=_REGISTRY,
)


def _source(value: str) -> str:
    return value if value in _VALID_SOURCES else "internal"


def _status(value: str) -> str:
    return value if value in _VALID_STATUSES else "unavailable"


def _reason(value: str) -> str:
    return value if value in _VALID_ERROR_REASONS else "unknown"


def _query_version(value: str) -> str:
    return value if value in _VALID_QUERY_VERSIONS else "unknown"


def observe_retrieval(source: str, status: str, query_version: str) -> None:
    """Record one completed source retrieval without accepting unbounded labels."""

    try:
        RETRIEVAL_REQUESTS.labels(
            source=_source(source),
            status=_status(status),
            query_version=_query_version(query_version),
        ).inc()
    except Exception:
        pass


def observe_retrieval_error(source: str, reason: str) -> None:
    try:
        RETRIEVAL_ERRORS.labels(source=_source(source), reason=_reason(reason)).inc()
    except Exception:
        pass


def observe_rerank(status: str) -> None:
    try:
        RERANK_REQUESTS.labels(
            status=status if status in _VALID_RERANK_STATUSES else "fallback_deterministic"
        ).inc()
    except Exception:
        pass


def observe_selected_candidates(source: str, count: int) -> None:
    if count <= 0:
        return
    try:
        SELECTED_CANDIDATES.labels(source=_source(source)).inc(count)
    except Exception:
        pass


@contextmanager
def measure_stage(stage: str, source: str = "internal") -> Iterator[None]:
    """Measure one bounded pipeline stage; metric failures never escape the stage."""

    started_at = perf_counter()
    try:
        yield
    finally:
        normalized_stage = stage if stage in _VALID_STAGES else "candidate_selection"
        try:
            RETRIEVAL_STAGE_DURATION.labels(
                stage=normalized_stage,
                source=_source(source),
            ).observe(max(0.0, perf_counter() - started_at))
        except Exception:
            # Observability must not change the retrieval result.
            pass


_T = TypeVar("_T")


def measure_analysis(phase: str) -> Callable[[Callable[..., _T]], Callable[..., _T]]:
    """Decorate one analysis entry point with a low-cardinality phase timer."""

    normalized_phase = phase if phase in _VALID_PHASES else "analysis"

    def decorator(function: Callable[..., _T]) -> Callable[..., _T]:
        @wraps(function)
        def wrapped(*args: Any, **kwargs: Any) -> _T:
            started_at = perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                try:
                    ANALYSIS_DURATION.labels(phase=normalized_phase).observe(
                        max(0.0, perf_counter() - started_at)
                    )
                except Exception:
                    # Observability must not change the analysis result.
                    pass

        return wrapped

    return decorator


def render_metrics() -> tuple[bytes, str]:
    """Return Prometheus text output and its content type."""

    return generate_latest(_REGISTRY), CONTENT_TYPE_LATEST
