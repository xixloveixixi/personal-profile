"""Run the offline Stage 13 interview-review regression fixture."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from unittest.mock import patch


SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.models.interview_analysis import (  # noqa: E402
    InterviewAnalyzeRequest,
    InterviewQuestionAnalysisPayload,
    InterviewReportPayload,
)
from app.services.embedding import EMBEDDING_DIMS  # noqa: E402
from app.services.interview_analyzer import analyze_interview_review  # noqa: E402
from app.services.interview_review_llm import (  # noqa: E402
    InterviewLLMQuestionResult,
    InterviewLLMReviewPayload,
)
from app.services.notion_retrieval import (  # noqa: E402
    NotionRetrievalResult,
    NotionSearchHit,
    dedupe_notion_hits,
)
from app.services.resume_retrieval import ResumeChunk, ResumeRetrievalResult  # noqa: E402


DEFAULT_FIXTURE_PATH = Path(__file__).with_name("interview_review_eval_cases.json")
_MISSING = object()
_PATH_TOKEN = re.compile(r"[^.\[\]]+|\[\d+\]")


class FakeEmbeddingProvider:
    """Return one fixed valid vector and record the analyzer call order."""

    def __init__(self, events: list[str]):
        self.events = events

    def embed(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        self.events.extend(["embedding"] * len(texts))
        vector = (1.0,) + (0.0,) * (EMBEDDING_DIMS - 1)
        return tuple(vector for _ in texts)


class FakeNotionRetriever:
    """Return fixture-owned Notion hits without making an HTTP or index call."""

    def __init__(self, spec: dict[str, Any], events: list[str]):
        self.status = spec["status"]
        self.reason = spec.get("reason")
        self.return_all_hits = bool(spec.get("returnAllHits", False))
        self.observed_hits: list[tuple[NotionSearchHit, ...]] = []
        self.hits = tuple(
            NotionSearchHit(
                page_id=item["pageId"],
                title=item["title"],
                url=item["url"],
                last_edited_time=item["lastEditedTime"],
                content_hash=item["contentHash"],
                chunk_index=item["chunkIndex"],
                content=item["content"],
                score=item["score"],
            )
            for item in spec.get("hits", [])
        )
        self.events = events

    def search(
        self,
        *,
        owner_id: int,
        notion_database_id: str,
        query: str,
        top_k: int = 5,
        query_embedding: Sequence[float] | None = None,
    ) -> NotionRetrievalResult:
        self.events.append("notion")
        if self.status == "hit":
            hits = self.hits if self.return_all_hits else self.hits[:top_k]
            self.observed_hits.append(tuple(hits))
            return NotionRetrievalResult.hit(hits)
        if self.status == "unavailable":
            return NotionRetrievalResult.unavailable(self.reason or "fixture_unavailable")
        return NotionRetrievalResult.no_match(self.reason or "fixture_no_match")


class FakeResumeRetriever:
    """Return fixture-owned resume chunks without touching the local resume store."""

    def __init__(self, spec: dict[str, Any], events: list[str]):
        self.status = spec["status"]
        self.reason = spec.get("reason")
        self.return_all_chunks = bool(spec.get("returnAllHits", False))
        self.observed_chunks: list[tuple[ResumeChunk, ...]] = []
        self.chunks = tuple(
            ResumeChunk(
                owner_id=1,
                source_id=item["sourceId"],
                chunk_index=item["chunkIndex"],
                content=item["content"],
                embedding=(1.0,) + (0.0,) * (EMBEDDING_DIMS - 1),
                metadata={"sourceKey": f"resume:{item['sourceId']}:{item['chunkIndex']}"},
                score=item["score"],
            )
            for item in spec.get("chunks", [])
        )
        self.events = events

    def search(
        self,
        *,
        owner_id: int,
        query: str,
        top_k: int = 3,
        query_embedding: Sequence[float] | None = None,
    ) -> ResumeRetrievalResult:
        self.events.append("resume")
        if self.status == "hit":
            chunks = self.chunks if self.return_all_chunks else self.chunks[:top_k]
            self.observed_chunks.append(tuple(chunks))
            return ResumeRetrievalResult.hit(chunks)
        if self.status == "unavailable":
            return ResumeRetrievalResult.unavailable(self.reason or "fixture_unavailable")
        return ResumeRetrievalResult.no_match(self.reason or "fixture_no_match")


class FakeReviewLLM:
    """Echo analyzer-owned context into a valid structured payload, offline."""

    def __init__(self, events: list[str]):
        self.events = events

    def analyze(self, context) -> InterviewLLMReviewPayload:
        self.events.append("llm")
        question_results: list[InterviewLLMQuestionResult] = []
        for item in context.questions:
            answer = item.answer.strip()
            analysis = InterviewQuestionAnalysisPayload.model_validate(
                {
                    "score": 7 if answer else 0,
                    "scoreRationale": "Deterministic fixture response.",
                    "answerEvidence": [answer] if answer else [],
                    "understanding": "The answer provides a deterministic evaluation input.",
                    "strengths": ["The response has a clear structure."],
                    "weaknesses": ["More concrete boundaries could be added."],
                    "improvementAdvice": ["Add tradeoffs, validation, and failure boundaries."],
                    "missingKeyPoints": ["Concrete result evidence."],
                    "summary": "Deterministic fixture analysis.",
                    "findings": [],
                    "improvementFramework": ["Context", "Tradeoffs", "Validation"],
                    "keyPoints": ["scope", "tradeoff"],
                    "evidenceCitationKeys": list(item.citation_keys),
                    "personalEvidenceStatus": item.personal_evidence_status,
                    "questionType": item.question_type,
                    "questionTypeSource": item.question_type_source,
                    "retrievalStatus": item.retrieval_status,
                    "evidenceUsage": item.evidence_usage,
                }
            )
            question_results.append(
                InterviewLLMQuestionResult(
                    questionId=item.question_id,
                    analysis=analysis,
                )
            )

        report = InterviewReportPayload.model_validate(
            {
                "averageScore": 0,
                "overallSummary": "Deterministic fixture report.",
                "reportMarkdown": "",
                "expressionHabits": ["The response is structured."],
                "thinkingStrengths": ["The response states a direction."],
                "thinkingWeaknesses": ["The response can add more boundaries."],
                "historicalProgress": ["No historical baseline is used in this fixture."],
                "persistentProblems": ["No persistent problem is inferred by the fake LLM."],
                "newFindings": ["No new finding is inferred by the fake LLM."],
                "findings": [],
                "strengths": [],
                "risks": [],
                "actionSuggestionIds": [],
            }
        )
        return InterviewLLMReviewPayload(
            report=report,
            questions=question_results,
            suggestions=[],
        )


def load_fixture(path: Path = DEFAULT_FIXTURE_PATH) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("fixture must contain a cases list")
    cases = payload["cases"]
    if not cases or any(not isinstance(case, dict) for case in cases):
        raise ValueError("fixture cases must be non-empty objects")
    for case in cases:
        _validate_relevance_annotation(case)
    return cases


def _validate_relevance_annotation(case: Mapping[str, Any]) -> None:
    """Validate offline-only gold source keys before running an eval case."""

    relevant = case.get("relevant")
    if relevant is None:
        return
    if not isinstance(relevant, Mapping):
        raise ValueError(f"case {case.get('id', '<unnamed>')} relevant must be an object")
    unknown_sources = set(relevant) - {"notion", "resume"}
    if unknown_sources:
        raise ValueError(
            f"case {case.get('id', '<unnamed>')} relevant has unknown sources: "
            f"{sorted(unknown_sources)}"
        )
    for source_type, prefix in (("notion", "notion:"), ("resume", "resume:")):
        values = relevant.get(source_type, [])
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise ValueError(
                f"case {case.get('id', '<unnamed>')} relevant.{source_type} must be a string list"
            )
        if len(values) != len(set(values)):
            raise ValueError(
                f"case {case.get('id', '<unnamed>')} relevant.{source_type} contains duplicates"
            )
        if any(not value.startswith(prefix) or not value[len(prefix):].strip() for value in values):
            raise ValueError(
                f"case {case.get('id', '<unnamed>')} relevant.{source_type} has an invalid source key"
            )


def _fixture_settings() -> Any:
    class SettingsSnapshot:
        notion_interview_knowledge_database_id = "fixture-private"

    return SettingsSnapshot()


def _build_request(case: dict[str, Any]) -> InterviewAnalyzeRequest:
    return InterviewAnalyzeRequest.model_validate(case["request"])


def _build_dependencies(case: dict[str, Any], events: list[str]) -> tuple[Any, Any, Any, Any]:
    retrieval = case["retrieval"]
    return (
        FakeNotionRetriever(retrieval["notion"], events),
        FakeEmbeddingProvider(events),
        FakeResumeRetriever(retrieval["resume"], events),
        FakeReviewLLM(events),
    )


def _observed(response: Any, events: list[str]) -> dict[str, Any]:
    response_payload = response.model_dump(by_alias=True)
    retrieval_indexes = [
        index
        for index, event in enumerate(events)
        if event in {"embedding", "notion", "resume"}
    ]
    llm_indexes = [index for index, event in enumerate(events) if event == "llm"]
    retrieval_before_llm = bool(retrieval_indexes and llm_indexes) and max(retrieval_indexes) < min(llm_indexes)
    return {
        "knowledgeStatus": response_payload["knowledgeStatus"],
        "questions": response_payload["questions"],
        "citationKeys": [item["sourceKey"] for item in response_payload["citations"]],
        "trace": response_payload["trace"],
        "meta": {
            "eventKinds": events,
            "retrievalBeforeLlm": retrieval_before_llm,
        },
    }


def _source_keys(items: Sequence[Any]) -> list[str]:
    return [item.source_key for item in items]


def _first_relevant_rank(ranked_keys: Sequence[str], relevant_keys: set[str]) -> float:
    for rank, key in enumerate(ranked_keys, start=1):
        if key in relevant_keys:
            return 1.0 / rank
    return 0.0


def _quality_case(
    case: Mapping[str, Any],
    notion_retriever: FakeNotionRetriever,
    resume_retriever: FakeResumeRetriever,
    response: Any,
) -> dict[str, Any] | None:
    """Score one labeled case without changing the production analyzer contract."""

    relevant = case.get("relevant")
    if not relevant:
        return None

    notion_hits = dedupe_notion_hits(
        notion_retriever.observed_hits[0] if notion_retriever.observed_hits else (),
        limit=3,
    )
    resume_chunks = (
        resume_retriever.observed_chunks[0][:3]
        if resume_retriever.observed_chunks
        else ()
    )
    candidate_by_source = {
        "notion": _source_keys(notion_hits),
        "resume": _source_keys(resume_chunks),
    }
    recall_values: list[float] = []
    mrr_values: list[float] = []
    all_relevant: set[str] = set()
    for source_type in ("notion", "resume"):
        relevant_keys = set(relevant.get(source_type, []))
        if not relevant_keys:
            continue
        all_relevant.update(relevant_keys)
        candidate_keys = candidate_by_source[source_type]
        recall_values.append(
            len(relevant_keys.intersection(candidate_keys)) / len(relevant_keys)
        )
        mrr_values.append(_first_relevant_rank(candidate_keys, relevant_keys))

    payload = response.model_dump(by_alias=True)
    personal_citations = [
        citation["sourceKey"]
        for citation in payload["citations"]
        if citation["sourceType"] in {"notion", "resume"}
    ]
    unsupported_count = sum(key not in all_relevant for key in personal_citations)
    citation_precision = (
        sum(key in all_relevant for key in personal_citations) / len(personal_citations)
        if personal_citations
        else 0.0
    )
    unsupported_rate = (
        unsupported_count / len(personal_citations)
        if personal_citations
        else 0.0
    )
    return {
        "caseId": case.get("id", "<unnamed>"),
        "candidateRecallAt3": sum(recall_values) / len(recall_values),
        "candidateMrr": sum(mrr_values) / len(mrr_values),
        "personalCitationPrecision": citation_precision,
        "unsupportedCitationRate": unsupported_rate,
    }


def _aggregate_quality_metrics(cases: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not cases:
        return {
            "labeledCaseCount": 0,
            "candidateRecallAt3": None,
            "candidateMrr": None,
            "personalCitationPrecision": None,
            "unsupportedCitationRate": None,
            "byCase": [],
        }

    metric_names = (
        "candidateRecallAt3",
        "candidateMrr",
        "personalCitationPrecision",
        "unsupportedCitationRate",
    )
    return {
        "labeledCaseCount": len(cases),
        **{
            metric_name: round(
                sum(float(case[metric_name]) for case in cases) / len(cases),
                4,
            )
            for metric_name in metric_names
        },
        "byCase": [dict(case) for case in cases],
    }


def _resolve_path(value: Any, path: str) -> Any:
    current = value
    for token in _PATH_TOKEN.findall(path):
        if token.startswith("["):
            current = current[int(token[1:-1])]
        else:
            current = current[token]
    return current


def _check_assertion(observed: dict[str, Any], assertion: dict[str, Any]) -> tuple[bool, Any, str]:
    path = assertion.get("path")
    operator = assertion.get("operator", "equals")
    if not isinstance(path, str) or not path:
        raise ValueError("assertion path must be a non-empty string")
    try:
        actual = _resolve_path(observed, path)
    except (KeyError, IndexError, TypeError, ValueError):
        actual = _MISSING

    expected = assertion.get("expected", assertion.get("equals"))
    if operator == "equals":
        passed = actual is not _MISSING and actual == expected
    elif operator == "contains":
        passed = actual is not _MISSING and expected in actual
    elif operator == "not_contains":
        passed = actual is not _MISSING and expected not in actual
    else:
        raise ValueError(f"unsupported assertion operator: {operator}")
    actual_value = "<missing>" if actual is _MISSING else actual
    message = f"{path} {operator} expected {expected!r}, got {actual_value!r}"
    return passed, actual_value, message


def _failure_assertion(path: str, expected: Any, actual: Any, message: str) -> dict[str, Any]:
    return {
        "path": path,
        "operator": "equals",
        "expected": expected,
        "actual": actual,
        "message": message,
    }


def run_cases(cases: Iterable[dict[str, Any]]) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    quality_cases: list[dict[str, Any]] = []
    case_list = list(cases)
    for case in case_list:
        case_id = case.get("id", "<unnamed>")
        scenario = case.get("scenario", "<unknown>")
        try:
            events: list[str] = []
            retriever, embedding_provider, resume_retriever, review_llm = _build_dependencies(case, events)
            with patch("app.services.interview_analyzer.get_settings", return_value=_fixture_settings()):
                response = analyze_interview_review(
                    _build_request(case),
                    retriever=retriever,
                    embedding_provider=embedding_provider,
                    resume_retriever=resume_retriever,
                    review_llm=review_llm,
                )
            observed = _observed(response, events)
            assertion_failures: list[dict[str, Any]] = []
            for assertion in case.get("assertions", []):
                passed, actual, message = _check_assertion(observed, assertion)
                if not passed:
                    expected = assertion.get("expected", assertion.get("equals"))
                    assertion_failures.append(
                        _failure_assertion(assertion.get("path", "<invalid>"), expected, actual, message)
                    )
            if assertion_failures:
                failures.append({"caseId": case_id, "scenario": scenario, "assertions": assertion_failures})
            else:
                quality = _quality_case(case, retriever, resume_retriever, response)
                if quality is not None:
                    quality_cases.append(quality)
        except Exception as exc:  # Keep the runner's failure output machine-readable.
            failures.append(
                {
                    "caseId": case_id,
                    "scenario": scenario,
                    "assertions": [
                        _failure_assertion(
                            "<case>",
                            "successful analysis",
                            f"{type(exc).__name__}: {exc}",
                            f"case execution failed: {type(exc).__name__}: {exc}",
                        )
                    ],
                }
            )

    passed = len(case_list) - len(failures)
    return {
        "caseCount": len(case_list),
        "passed": passed,
        "failed": len(failures),
        "passRate": round(passed / len(case_list), 4) if case_list else 0.0,
        "quality": _aggregate_quality_metrics(quality_cases),
        "failures": failures,
    }


def _load_failure_summary(exc: Exception) -> dict[str, Any]:
    return {
        "caseCount": 0,
        "passed": 0,
        "failed": 1,
        "passRate": 0.0,
        "quality": _aggregate_quality_metrics(()),
        "failures": [
            {
                "caseId": "<fixture>",
                "scenario": "fixture_load",
                "assertions": [
                    _failure_assertion(
                        "<fixture>",
                        "valid fixture",
                        f"{type(exc).__name__}: {exc}",
                        f"fixture load failed: {type(exc).__name__}: {exc}",
                    )
                ],
            }
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE_PATH)
    args = parser.parse_args(argv)
    try:
        summary = run_cases(load_fixture(args.fixture))
    except Exception as exc:
        summary = _load_failure_summary(exc)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
