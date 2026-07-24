"""Conditional, redacted candidate reranking for private interview evidence.

The reranker never receives the interview question, answer, citation key, URL,
embedding, or the original retrieval object.  It only sees short evidence
snippets and opaque candidate IDs.  The original candidate remains in a
server-side mapping until the validated result is applied.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol, Sequence

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.config import get_settings


RERANK_STATUS = Literal["used", "not_needed", "fallback_deterministic"]
RERANK_THRESHOLD = 0.65
DETERMINISTIC_THRESHOLD = 0.25
MAX_RERANK_CANDIDATES = 6
MAX_SELECTED_CANDIDATES = 3
MAX_EVIDENCE_CHARS = 320
_URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s]+", re.IGNORECASE)
_SOURCE_KEY_PATTERN = re.compile(r"\b(?:answer|resume|notion):[^\s]+", re.IGNORECASE)


@dataclass(frozen=True)
class RerankCandidate:
    """A server-owned candidate plus its safe model-facing projection."""

    candidate_id: str
    source_type: Literal["notion", "resume"]
    evidence_text: str
    deterministic_score: float
    citation_key: str
    original: Any

    def to_model_payload(self) -> dict[str, str]:
        return {
            "candidateId": self.candidate_id,
            "source": self.source_type,
            "type": "evidence",
            "evidenceText": _redact_evidence(self.evidence_text),
        }


@dataclass(frozen=True)
class RerankScore:
    candidate_id: str
    relevance_score: float


@dataclass(frozen=True)
class RerankSelection:
    status: RERANK_STATUS
    selected: tuple[RerankCandidate, ...]


class InterviewReranker(Protocol):
    def rerank(self, candidates: Sequence[RerankCandidate]) -> tuple[RerankScore, ...]:
        """Return validated scores or raise for a provider/contract failure."""


def _redact_evidence(value: str) -> str:
    """Bound and redact evidence before it crosses the model boundary."""

    value = _URL_PATTERN.sub("[link]", value)
    value = _SOURCE_KEY_PATTERN.sub("[redacted]", value)
    value = re.sub(r"(?i)\b(?:source[_ ]?key|embedding|prompt)\b", "[redacted]", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:MAX_EVIDENCE_CHARS]


def _strict_json_loads(content: str) -> Any:
    def reject_constant(value: str) -> None:
        raise ValueError(f"invalid_json_constant:{value}")

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_json_field")
            result[key] = value
        return result

    return json.loads(
        content,
        parse_constant=reject_constant,
        object_pairs_hook=reject_duplicate_keys,
    )


def parse_rerank_response(
    content: str,
    candidate_ids: Sequence[str],
) -> tuple[RerankScore, ...]:
    """Strictly parse one response and bind every ID to this request."""

    payload = _strict_json_loads(content)
    if not isinstance(payload, list):
        raise ValueError("rerank_response_shape_invalid")
    rankings = payload
    if len(set(candidate_ids)) != len(candidate_ids):
        raise ValueError("rerank_candidate_id_duplicate")
    if len(rankings) > len(candidate_ids):
        raise ValueError("rerank_response_rankings_invalid")

    allowed = set(candidate_ids)
    seen: set[str] = set()
    parsed: list[RerankScore] = []
    for item in rankings:
        if not isinstance(item, dict) or set(item) != {"candidateId", "relevanceScore"}:
            raise ValueError("rerank_response_item_invalid")
        candidate_id = item["candidateId"]
        score = item["relevanceScore"]
        if not isinstance(candidate_id, str) or not candidate_id.strip():
            raise ValueError("rerank_candidate_id_invalid")
        if candidate_id not in allowed:
            raise ValueError("rerank_candidate_id_unknown")
        if candidate_id in seen:
            raise ValueError("rerank_candidate_id_duplicate")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise ValueError("rerank_score_invalid")
        score = float(score)
        if not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError("rerank_score_out_of_range")
        seen.add(candidate_id)
        parsed.append(RerankScore(candidate_id=candidate_id, relevance_score=score))
    return tuple(parsed)


_SYSTEM_PROMPT = (
    "你是私有面试证据候选排序器。只能对给出的候选证据进行相关性排序，"
    "只能返回 JSON 数组 [{candidateId:string,relevanceScore:number}]。"
    "不得生成新候选、改写证据或返回任何其他字段。分数必须是 0 到 1。"
)


class DeepSeekInterviewReranker:
    """OpenAI-compatible DeepSeek adapter with no repair/retry call."""

    def __init__(self, llm: Any | None = None) -> None:
        settings = get_settings()
        self.call_count = 0
        self.llm = llm or ChatOpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            model=settings.deepseek_model,
            temperature=0,
            timeout=getattr(settings, "interview_rerank_timeout_seconds", 5.0),
            max_retries=0,
        )

    def rerank(self, candidates: Sequence[RerankCandidate]) -> tuple[RerankScore, ...]:
        if not candidates or len(candidates) > MAX_RERANK_CANDIDATES:
            raise ValueError("rerank_candidate_count_invalid")
        candidate_ids = tuple(candidate.candidate_id for candidate in candidates)
        if len(set(candidate_ids)) != len(candidate_ids):
            raise ValueError("rerank_candidate_id_duplicate")
        payload = {"candidates": [candidate.to_model_payload() for candidate in candidates]}
        response = self.llm.invoke([
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False, separators=(",", ":"))),
        ])
        self.call_count += 1
        content = getattr(response, "content", response)
        if not isinstance(content, str):
            raise ValueError("rerank_response_content_invalid")
        return parse_rerank_response(content, candidate_ids)


def build_interview_reranker() -> InterviewReranker | None:
    """Avoid constructing an online client when local tests have no API key."""

    settings = get_settings()
    if not getattr(settings, "deepseek_api_key", "").strip():
        return None
    return DeepSeekInterviewReranker()


def rerank_needed(
    candidates: Sequence[RerankCandidate],
    *,
    deterministic_threshold: float = DETERMINISTIC_THRESHOLD,
) -> bool:
    """Trigger only for ambiguous, weak, conflicting, or duplicate evidence."""

    if len(candidates) < 2:
        return False
    ordered = sorted(candidates, key=lambda item: (-item.deterministic_score, item.candidate_id))
    top = ordered[0].deterministic_score
    second = ordered[1].deterministic_score
    if top < deterministic_threshold + 0.15:
        return True
    if any(candidate.deterministic_score < deterministic_threshold for candidate in candidates):
        return True
    if top < 0.8 and top - second <= 0.05:
        return True
    if ordered[0].source_type != ordered[1].source_type and abs(top - second) >= 0.35:
        return True
    normalized = [_redact_evidence(item.evidence_text).casefold() for item in candidates]
    return len(normalized) != len(set(normalized))


def _deterministic_selection(
    candidates: Sequence[RerankCandidate],
    *,
    threshold: float = DETERMINISTIC_THRESHOLD,
    max_selected: int = MAX_SELECTED_CANDIDATES,
) -> tuple[RerankCandidate, ...]:
    ordered = sorted(candidates, key=lambda item: (-item.deterministic_score, item.candidate_id))
    return tuple(
        candidate
        for candidate in ordered
        if candidate.deterministic_score >= threshold
    )[:max_selected]


def select_candidates(
    candidates: Sequence[RerankCandidate],
    *,
    reranker: InterviewReranker | None,
    rerank_threshold: float = RERANK_THRESHOLD,
    deterministic_threshold: float = DETERMINISTIC_THRESHOLD,
) -> RerankSelection:
    """Select candidates once, with a deterministic and citation-safe fallback."""

    if not candidates:
        return RerankSelection(status="not_needed", selected=())
    if not rerank_needed(candidates, deterministic_threshold=deterministic_threshold):
        return RerankSelection(
            status="not_needed",
            # The pre-rerank pool already enforces three items per source.
            selected=_deterministic_selection(
                candidates,
                threshold=deterministic_threshold,
                max_selected=len(candidates),
            ),
        )
    if reranker is None:
        return RerankSelection(
            status="fallback_deterministic",
            selected=_deterministic_selection(candidates, threshold=deterministic_threshold),
        )
    try:
        scores = reranker.rerank(candidates)
        by_id = {candidate.candidate_id: candidate for candidate in candidates}
        seen_ids: set[str] = set()
        for item in scores:
            if item.candidate_id not in by_id:
                raise ValueError("rerank_candidate_id_unknown")
            if item.candidate_id in seen_ids:
                raise ValueError("rerank_candidate_id_duplicate")
            if isinstance(item.relevance_score, bool) or not isinstance(item.relevance_score, (int, float)):
                raise ValueError("rerank_score_invalid")
            score = float(item.relevance_score)
            if not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError("rerank_score_out_of_range")
            seen_ids.add(item.candidate_id)
        selected = tuple(
            by_id[item.candidate_id]
            for item in sorted(scores, key=lambda item: (-item.relevance_score, item.candidate_id))
            if item.relevance_score >= rerank_threshold
        )[:MAX_SELECTED_CANDIDATES]
        return RerankSelection(status="used", selected=selected)
    except Exception:
        return RerankSelection(
            status="fallback_deterministic",
            selected=_deterministic_selection(candidates, threshold=deterministic_threshold),
        )
