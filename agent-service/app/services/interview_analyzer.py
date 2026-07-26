"""Deterministic interview analysis orchestration for the first async loop.

The service deliberately keeps generation local and structured in this loop. A
future LLM adapter can replace the wording step, but it must consume the same
retrieval result and citation allowlist.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from time import perf_counter
from typing import Optional, Sequence
from uuid import uuid4

from app.config import get_settings
from app.models.interview_analysis import (
    InterviewAnalysisCitation,
    InterviewAnalyzeRequest,
    InterviewAnalyzeResponse,
    InterviewAnalyzeQuestionResult,
    InterviewAnalysisSuggestion,
    InterviewFinding,
    InterviewReferenceAnswerRequest,
    InterviewReferenceAnswerResponse,
    InterviewQuestionAnalysisPayload,
    InterviewReportBullet,
    InterviewReportPayload,
    InterviewRetrievalTraceSource,
    InterviewRunTraceSummary,
)
from app.services.citation_allowlist import CitationAllowlist
from app.services.embedding import TextEmbeddingProvider, build_embedding_provider
from app.services.elasticsearch_notion import HttpxElasticsearchTransport
from app.services.notion_retriever_factory import build_notion_retriever
from app.services.notion_retrieval import (
    FixtureNotionRetriever,
    NotionKnowledgeChunk,
    NotionRetriever,
    NotionRetrievalResult,
    NotionSearchHit,
    dedupe_notion_hits,
)
from app.services.resume_retrieval import ResumeChunk, ResumeRetriever, ResumeRetrievalResult
from app.services.interview_memory_index import (
    InterviewMemoryRetriever,
    MemoryRetrieveResult,
    MySQLMemoryFallbackClient,
)
from app.services.interview_rerank import (
    InterviewReranker,
    RerankCandidate,
    build_interview_reranker,
    select_candidates,
)
from app.services.metrics import (
    measure_analysis,
    measure_stage,
    observe_retrieval,
    observe_retrieval_error,
    observe_rerank,
    observe_selected_candidates,
)
from app.services.interview_review_llm import (
    INTERVIEW_REVIEW_LLM_VERSION,
    InterviewReviewLLM,
    InterviewReviewLLMContext,
    InterviewReviewMemoryContext,
    InterviewReviewMemoryFactContext,
    InterviewReviewQuestionContext,
    build_interview_review_llm,
)


ANALYSIS_VERSION = INTERVIEW_REVIEW_LLM_VERSION
REFERENCE_ANSWER_VERSION = "interview-reference-answer-v1"
RETRIEVAL_QUERY_VERSION = "fixed-labeled-v1"
_VALIDATION_SIGNALS = (
    "验证", "指标", "监控", "测试", "失败", "补偿", "边界", "重试", "回滚",
    "validate", "metric", "monitor", "test", "failure", "retry", "rollback", "boundary",
)


def _unique_ints(values: list[int]) -> list[int]:
    """Keep evidence identifiers deterministic while removing duplicates."""

    return list(dict.fromkeys(values))


def _unique_strings(values: list[str]) -> list[str]:
    """Keep citation keys deterministic while removing duplicates."""

    return list(dict.fromkeys(values))


def _default_retriever() -> NotionRetriever:
    """Use configured private ES, retaining the deterministic local fixture."""

    database_id = get_settings().notion_interview_knowledge_database_id
    fixture = FixtureNotionRetriever(
        [
            NotionKnowledgeChunk(
                owner_id=1,
                notion_database_id=database_id,
                page_id="fixture-message-platform",
                title="消息平台重构",
                url="https://www.notion.so/fixture-message-platform",
                last_edited_time="2026-07-18T10:00:00Z",
                content_hash="fixture-message-platform-v1",
                chunk_index=0,
                content="负责消息平台重构，处理 Go 幂等、失败补偿和 MySQL 事务边界。",
            ),
            NotionKnowledgeChunk(
                owner_id=1,
                notion_database_id=database_id,
                page_id="fixture-api-internship",
                title="后端实习经历",
                url="https://www.notion.so/fixture-api-internship",
                last_edited_time="2026-07-17T10:00:00Z",
                content_hash="fixture-api-internship-v1",
                chunk_index=0,
                content="参与后端接口开发、日志排查和接口稳定性改进。",
            ),
        ]
    )
    return build_notion_retriever(fixture)


def _default_embedding_provider() -> TextEmbeddingProvider:
    return build_embedding_provider(get_settings().embedding_provider)


def _default_resume_retriever() -> ResumeRetriever:
    return ResumeRetriever.from_settings()


def _default_memory_retriever(settings: object) -> InterviewMemoryRetriever | None:
    """Build the private memory reader only when the private ES runtime is enabled."""

    if not getattr(settings, "elasticsearch_enabled", False):
        return None
    elasticsearch_url = str(getattr(settings, "elasticsearch_url", ""))
    if not elasticsearch_url.strip():
        return None
    try:
        transport = HttpxElasticsearchTransport(
            base_url=elasticsearch_url,
            api_key=str(getattr(settings, "elasticsearch_api_key", "")),
        )
        fallback = None
        backend_url = str(getattr(settings, "backend_url", ""))
        service_token = str(getattr(settings, "internal_service_token", ""))
        if backend_url.strip() and service_token.strip():
            fallback = MySQLMemoryFallbackClient(
                backend_url=backend_url,
                service_token=service_token,
            )
        return InterviewMemoryRetriever(transport=transport, fallback=fallback)
    except ValueError:
        return None


def _bounded_memory_text(value: object, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _memory_context_from_result(result: MemoryRetrieveResult | None) -> InterviewReviewMemoryContext:
    if result is None:
        return InterviewReviewMemoryContext()
    status = result.status if result.status in {"hit", "no_match", "unavailable"} else "unavailable"
    source = result.source if result.source in {"elasticsearch", "mysql_fallback"} else "none"
    if status != "hit":
        return InterviewReviewMemoryContext(status=status, source=source)
    facts = tuple(
        InterviewReviewMemoryFactContext(
            subject_type=_bounded_memory_text(hit.subject_type, 64),
            topic_key=_bounded_memory_text(hit.topic_key, 128),
            title=_bounded_memory_text(hit.title, 160),
            observation=_bounded_memory_text(hit.observation, 500),
            status=_bounded_memory_text(hit.status, 32),
            created_at=_bounded_memory_text(hit.created_at, 64),
            score=round(float(hit.score), 6),
        )
        for hit in result.hits[:5]
    )
    return InterviewReviewMemoryContext(
        status="hit" if facts else "no_match",
        source=source if facts else "none",
        facts=facts,
    )


def _merge_memory_contexts(contexts: Sequence[InterviewReviewMemoryContext]) -> InterviewReviewMemoryContext:
    facts: list[InterviewReviewMemoryFactContext] = []
    seen: set[tuple[str, str, str, str]] = set()
    sources: set[str] = set()
    has_unavailable = False
    for context in contexts:
        if context.status == "unavailable":
            has_unavailable = True
        if context.facts:
            sources.add(context.source)
        for fact in context.facts:
            key = (fact.subject_type, fact.topic_key, fact.title, fact.observation)
            if key in seen:
                continue
            seen.add(key)
            facts.append(fact)
            if len(facts) == 16:
                break
        if len(facts) == 16:
            break
    if facts:
        source = next(iter(sources)) if len(sources) == 1 else "mixed"
        return InterviewReviewMemoryContext(status="hit", source=source, facts=tuple(facts))
    if has_unavailable:
        return InterviewReviewMemoryContext(status="unavailable")
    return InterviewReviewMemoryContext(status="no_match")


def _query_embedding(provider: TextEmbeddingProvider, query: str) -> Sequence[float] | None:
    try:
        with measure_stage("embedding", "internal"):
            embeddings = provider.embed((query,))
            if len(embeddings) != 1:
                return None
            return embeddings[0]
    except Exception:
        observe_retrieval_error("internal", "embedding_unavailable")
        return None


def _record_retrieval_result(source: str, result: object) -> None:
    status = str(getattr(result, "status", "unavailable"))
    observe_retrieval(source, status, RETRIEVAL_QUERY_VERSION)
    if status == "unavailable":
        reason = str(getattr(result, "reason", ""))
        normalized_reason = "invalid_response" if reason.startswith(("invalid_", "missing_")) else "unknown"
        observe_retrieval_error(source, normalized_reason)


def _retrieve_notion(
    retriever: NotionRetriever,
    *,
    owner_id: int,
    notion_database_id: str,
    query: str,
    query_embedding: Sequence[float] | None,
    top_k: int,
) -> NotionRetrievalResult:
    try:
        with measure_stage("notion", "notion"):
            result = retriever.search(
                owner_id=owner_id,
                notion_database_id=notion_database_id,
                query=query,
                top_k=top_k,
                query_embedding=query_embedding,
            )
    except Exception:
        observe_retrieval("notion", "unavailable", RETRIEVAL_QUERY_VERSION)
        observe_retrieval_error("notion", "exception")
        raise
    _record_retrieval_result("notion", result)
    return result


def _retrieve_resume(
    retriever: ResumeRetriever,
    *,
    owner_id: int,
    query: str,
    query_embedding: Sequence[float] | None,
    top_k: int,
) -> ResumeRetrievalResult:
    try:
        with measure_stage("resume", "resume"):
            result = retriever.search(
                owner_id=owner_id,
                query=query,
                top_k=top_k,
                query_embedding=query_embedding,
            )
    except Exception:
        observe_retrieval("resume", "unavailable", RETRIEVAL_QUERY_VERSION)
        observe_retrieval_error("resume", "exception")
        raise
    _record_retrieval_result("resume", result)
    return result


def _retrieve_memory(
    retriever: InterviewMemoryRetriever,
    *,
    owner_id: int,
    query: str,
    query_embedding: Sequence[float] | None,
) -> MemoryRetrieveResult:
    try:
        with measure_stage("memory", "memory"):
            result = retriever.retrieve(
                owner_id=owner_id,
                query=query,
                top_k=5,
                query_embedding=query_embedding,
            )
    except Exception:
        observe_retrieval("memory", "unavailable", RETRIEVAL_QUERY_VERSION)
        observe_retrieval_error("memory", "exception")
        raise
    _record_retrieval_result("memory", result)
    return result


def _build_retrieval_query(
    *,
    question: str,
    answer: str,
    position: str,
    jd_summary: str | None,
    question_type: str,
) -> str:
    """Build the stable, field-labeled query shared by all retrieval paths."""

    return "\n".join(
        (
            f"question: {question}",
            f"answer: {answer}",
            f"position: {position}",
            f"jdSummary: {jd_summary or ''}",
            f"questionType: {question_type}",
        )
    )


def _personal_evidence_allowed(question_type: str) -> bool:
    return question_type in {"project_experience", "internship_experience", "mixed"}


def _retrieval_status(notion_result: NotionRetrievalResult, resume_result: ResumeRetrievalResult) -> str:
    if notion_result.status == "unavailable" or resume_result.status == "unavailable":
        return "unavailable"
    if notion_result.status == "hit" or resume_result.status == "hit":
        return "hit"
    return "no_match"


def _select_retrieval_candidates(
    notion_hits: Sequence[NotionSearchHit],
    resume_chunks: Sequence[ResumeChunk],
) -> tuple[tuple[NotionSearchHit, ...], tuple[ResumeChunk, ...]]:
    """Apply source-aware limits before citations or model context are built."""

    return dedupe_notion_hits(notion_hits, limit=3), tuple(resume_chunks[:3])


def _safe_candidate_score(value: object) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    return score if score == score and score not in (float("inf"), float("-inf")) else 0.0


def _build_rerank_candidates(
    notion_hits: Sequence[NotionSearchHit],
    resume_chunks: Sequence[ResumeChunk],
) -> tuple[RerankCandidate, ...]:
    candidates: list[RerankCandidate] = []
    for hit in notion_hits:
        candidates.append(
            RerankCandidate(
                candidate_id=f"c{len(candidates) + 1:02d}",
                source_type="notion",
                evidence_text=hit.content,
                deterministic_score=_safe_candidate_score(hit.score),
                citation_key=hit.source_key,
                original=hit,
            )
        )
    for chunk in resume_chunks:
        candidates.append(
            RerankCandidate(
                candidate_id=f"c{len(candidates) + 1:02d}",
                source_type="resume",
                evidence_text=chunk.content,
                deterministic_score=_safe_candidate_score(chunk.score),
                citation_key=chunk.source_key,
                original=chunk,
            )
        )
    return tuple(candidates)


def _select_retrieval_candidates_with_metrics(
    notion_hits: Sequence[NotionSearchHit],
    resume_chunks: Sequence[ResumeChunk],
) -> tuple[tuple[NotionSearchHit, ...], tuple[ResumeChunk, ...]]:
    with measure_stage("candidate_selection", "internal"):
        return _select_retrieval_candidates(notion_hits, resume_chunks)


def _select_candidates_with_metrics(
    candidates: Sequence[RerankCandidate],
    *,
    reranker: InterviewReranker | None,
    rerank_threshold: float,
    deterministic_threshold: float,
):
    with measure_stage("rerank", "internal"):
        selection = select_candidates(
            candidates,
            reranker=reranker,
            rerank_threshold=rerank_threshold,
            deterministic_threshold=deterministic_threshold,
        )
    observe_rerank(selection.status)
    return selection


def _record_selected_candidates(
    notion_hits: Sequence[NotionSearchHit],
    resume_chunks: Sequence[ResumeChunk],
) -> None:
    observe_selected_candidates("notion", len(notion_hits))
    observe_selected_candidates("resume", len(resume_chunks))


def _aggregate_rerank_status(statuses: Sequence[str]) -> str:
    if "fallback_deterministic" in statuses:
        return "fallback_deterministic"
    if "used" in statuses:
        return "used"
    return "not_needed"


def _retrieval_trace_source(
    statuses: Sequence[str],
    selected_count: int,
) -> InterviewRetrievalTraceSource:
    return InterviewRetrievalTraceSource(
        hitCount=sum(status == "hit" for status in statuses),
        noMatchCount=sum(status == "no_match" for status in statuses),
        unavailableCount=sum(status == "unavailable" for status in statuses),
        selectedCount=selected_count,
    )


def _key_points(question: str, answer: str) -> list[str]:
    terms = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{1,}|[\u4e00-\u9fff]{2,6}", f"{question} {answer}")
    unique: list[str] = []
    for term in terms:
        if term not in unique:
            unique.append(term)
        if len(unique) == 4:
            break
    return unique or ["问题边界", "回答依据"]


def _analyze_question(
    question: str,
    answer: str,
    notion_result: NotionRetrievalResult,
    resume_result: ResumeRetrievalResult,
    citation_keys: list[str],
) -> InterviewQuestionAnalysisPayload:
    has_personal_evidence = notion_result.status == "hit" or resume_result.status == "hit"
    if has_personal_evidence:
        status = "supported"
        summary = "回答可以和已有的个人材料建立联系，可以进一步补充技术取舍和验证结果。"
        findings = ["已找到与问题相关的私有个人依据", "还可以把个人贡献、边界和验证方式说得更具体"]
    elif answer.strip():
        status = "missing"
        summary = "回答已形成初步思路，但当前没有匹配到可引用的个人经历依据。"
        findings = ["缺少可核验的个人项目或实习证据", "需要补充结果、边界和验证方式"]
    else:
        status = "missing"
        summary = "当前回答缺少可分析内容和个人证据。"
        findings = ["回答为空或信息不足", "需要先补充实际处理过程"]

    normalized = answer.casefold()
    validation_present = any(signal.casefold() in normalized for signal in _VALIDATION_SIGNALS)
    if not answer.strip():
        score = 0.0
        score_rationale = "没有可评估的回答内容，按 0 分处理。"
        understanding = "无法判断理解是否正确。"
        strengths: list[str] = []
        weaknesses = ["没有提供回答内容"]
        advice = ["先补充问题理解、方案、边界和验证方式"]
        missing = ["问题核心方向", "方案细节", "验证方式和失败边界"]
    elif validation_present and len(answer.strip()) >= 80:
        score = 7.0
        score_rationale = "回答覆盖了方案方向，并提到验证或失败边界；距离深入透彻还需要更多取舍和结果证据。"
        understanding = "从回答看，已正确理解问题的主要方向。"
        strengths = ["能够说明方案方向", "提到了验证或失败边界"]
        weaknesses = ["个人贡献和量化结果仍不够具体"]
        advice = ["补充关键取舍、个人负责范围和可验证结果"]
        missing = ["量化结果或验证数据"]
    elif len(answer.strip()) >= 30:
        score = 5.0
        score_rationale = "回答覆盖了大方向，但展开较浅，缺少足够的边界、取舍或结果证据。"
        understanding = "基本理解问题方向，但理解深度仍需补充。"
        strengths = ["抓住了问题的基本方向"]
        weaknesses = ["技术细节和边界展开不足"]
        advice = ["按背景、方案、取舍、验证和结果补充完整回答"]
        missing = ["验证方式和失败边界", "个人贡献与结果"]
    else:
        score = 3.0
        score_rationale = "回答只有零散印象或结论，尚不足以证明对问题的完整理解。"
        understanding = "理解信息不足，暂不能确认关键概念是否掌握。"
        strengths = ["提到了一部分相关方向"]
        weaknesses = ["回答过短，缺少推理和证据"]
        advice = ["先解释核心概念，再补充方案、边界和验证"]
        missing = ["问题核心原理", "方案推理", "验证方式"]

    return InterviewQuestionAnalysisPayload(
        score=score,
        scoreRationale=score_rationale,
        answerEvidence=[answer.strip()] if answer.strip() else [],
        understanding=understanding,
        strengths=strengths,
        weaknesses=weaknesses,
        improvementAdvice=advice,
        missingKeyPoints=missing,
        summary=summary,
        findings=findings,
        improvementFramework=["先说明问题背景和约束", "再说明方案取舍与个人贡献", "最后补充验证结果和失败边界"],
        keyPoints=_key_points(question, answer),
        evidenceCitationKeys=citation_keys,
        personalEvidenceStatus=status,
    )


def _lacks_validation_signal(answer: str) -> bool:
    normalized = answer.casefold()
    return bool(answer.strip()) and not any(signal.casefold() in normalized for signal in _VALIDATION_SIGNALS)


def _build_finding(
    question_ids: list[int],
    citation_keys: list[str],
) -> InterviewFinding:
    return InterviewFinding(
        fingerprint="validation-and-failure-boundary",
        title="工程方案验证与失败边界仍不完整",
        observation=(
            "本次回答能描述方案，但没有充分说明如何验证稳定性、处理失败场景或确认结果。"
            "这只是基于本次回答的候选待加强项，不能等同于能力缺失。"
        ),
        evidenceQuestionIds=_unique_ints(question_ids),
        evidenceCitationKeys=_unique_strings(citation_keys),
    )


def _build_training_suggestion(finding: InterviewFinding) -> InterviewAnalysisSuggestion:
    return InterviewAnalysisSuggestion(
        suggestionType="plan_update",
        findingFingerprint=finding.fingerprint,
        title="补充工程方案验证与失败边界训练",
        description="通过一次口述复盘和一次小型演练，补充验证指标、失败场景和补偿边界。",
        reason="本次复盘中的回答缺少可核验的验证和失败处理说明。",
        evidenceQuestionIds=_unique_ints(finding.evidence_question_ids),
        evidenceCitationKeys=_unique_strings(finding.evidence_citation_keys),
        payload={
            "target": "learning_plan",
            "updateType": "plan_update",
            "plan": {
                "title": "工程方案验证与失败边界训练",
                "description": "针对本次复盘发现，练习说明验证指标、失败场景和补偿边界。",
                "source": "ai_generated",
                "status": "draft",
            },
            "tasks": [
                {
                    "title": "重新口述一次方案的验证指标和失败处理",
                    "description": "围绕本次复盘题目写下验证方式、失败场景和补偿边界。",
                    "taskType": "practice",
                    "status": "pending",
                    "priority": 1,
                    "estimatedMinutes": 60,
                    "sortOrder": 1,
                }
            ],
        },
    )


def _format_report_markdown(
    report: InterviewReportPayload,
    questions: list[InterviewAnalyzeQuestionResult],
    question_texts: dict[int, str],
) -> str:
    """Render the structured report into a stable, user-readable Markdown snapshot."""

    lines = [
        "# 面试复盘报告", "",
        f"## 总体评分：{report.average_score:g}/10", "",
        "> 评分锚点：0=完全跑偏；3=有印象但理解有误；5=大方向对但浅；7=理解正确且有自己思考；10=深入透彻。", "",
        "## 整体评价", report.overall_summary, "",
        "## 表达与思维", "",
        "### 表达习惯", *[f"- {item}" for item in report.expression_habits], "",
        "### 思维优势", *[f"- {item}" for item in report.thinking_strengths], "",
        "### 思维短板", *[f"- {item}" for item in report.thinking_weaknesses], "",
        "### 历史进步", *[f"- {item}" for item in report.historical_progress], "",
        "### 持续存在的问题", *[f"- {item}" for item in report.persistent_problems], "",
        "### 新发现的问题", *[f"- {item}" for item in report.new_findings], "",
        "## 逐题复盘", "",
    ]
    for index, item in enumerate(questions, start=1):
        analysis = item.analysis
        answer_evidence = [f"- {value}" for value in analysis.answer_evidence] or ["- 未提供回答证据"]
        strengths = [f"- {value}" for value in analysis.strengths] or ["- 暂无"]
        weaknesses = [f"- {value}" for value in analysis.weaknesses] or ["- 暂无"]
        improvement_advice = [f"- {value}" for value in analysis.improvement_advice] or ["- 暂无"]
        missing_key_points = [f"- {value}" for value in analysis.missing_key_points] or ["- 暂无"]
        lines.extend([
            f"### {index}. {question_texts.get(item.question_id, f'问题 {item.question_id}')}", "",
            f"**题目 ID：** {item.question_id}", "",
            f"**评分：{analysis.score:g}/10**", "",
            f"**评分理由：** {analysis.score_rationale}", "",
            f"**理解判断：** {analysis.understanding}", "",
            "**回答证据：**", *answer_evidence, "",
            "**优点：**", *strengths, "",
            "**缺点：**", *weaknesses, "",
            "**具体改进建议：**", *improvement_advice, "",
            "**遗漏关键点：**", *missing_key_points, "",
        ])
    return "\n".join(lines).strip() + "\n"


@measure_analysis("analysis")
def analyze_interview_review(
    request: InterviewAnalyzeRequest,
    *,
    retriever: Optional[NotionRetriever] = None,
    embedding_provider: Optional[TextEmbeddingProvider] = None,
    resume_retriever: Optional[ResumeRetriever] = None,
    memory_retriever: Optional[InterviewMemoryRetriever] = None,
    review_llm: Optional[InterviewReviewLLM] = None,
    reranker: Optional[InterviewReranker] = None,
) -> InterviewAnalyzeResponse:
    """Retrieve server-owned evidence, then delegate scoring and wording to DeepSeek."""

    started_at = perf_counter()
    settings = get_settings()
    retriever = retriever or _default_retriever()
    embedding_provider = embedding_provider or _default_embedding_provider()
    resume_retriever = resume_retriever or _default_resume_retriever()
    memory_retriever = memory_retriever if memory_retriever is not None else _default_memory_retriever(settings)
    review_llm = review_llm or build_interview_review_llm()
    reranker = reranker if reranker is not None else build_interview_reranker()
    now = datetime.now(timezone.utc).isoformat()
    all_citations: dict[str, InterviewAnalysisCitation] = {}
    contexts: list[InterviewReviewQuestionContext] = []
    notion_statuses: list[str] = []
    resume_statuses: list[str] = []
    notion_selected_count = 0
    resume_selected_count = 0
    notion_unavailable = False
    private_knowledge_available = True
    rerank_statuses: list[str] = []
    memory_contexts: list[InterviewReviewMemoryContext] = []

    for item in request.questions:
        query = _build_retrieval_query(
            question=item.question,
            answer=item.answer,
            position=request.position,
            jd_summary=request.jd_summary,
            question_type=item.question_type,
        )
        query_embedding = _query_embedding(embedding_provider, query)
        memory_result: MemoryRetrieveResult | None = None
        if memory_retriever is not None:
            try:
                memory_result = _retrieve_memory(
                    memory_retriever,
                    owner_id=request.owner_id,
                    query=query,
                    query_embedding=query_embedding,
                )
            except Exception:
                memory_result = MemoryRetrieveResult(
                    status="unavailable",
                    reason="retrieve_failed",
                    source="none",
                )
        memory_contexts.append(_memory_context_from_result(memory_result))
        notion_result = _retrieve_notion(
            retriever,
            owner_id=request.owner_id,
            notion_database_id=settings.notion_interview_knowledge_database_id,
            query=query,
            top_k=3,
            query_embedding=query_embedding,
        )
        resume_result = _retrieve_resume(
            resume_retriever,
            owner_id=request.owner_id,
            query=query,
            top_k=3,
            query_embedding=query_embedding,
        )
        notion_unavailable = notion_unavailable or notion_result.status == "unavailable"
        private_knowledge_available = (
            private_knowledge_available
            and notion_result.status != "unavailable"
            and resume_result.status != "unavailable"
        )

        retrieval_status = _retrieval_status(notion_result, resume_result)
        use_personal_evidence = _personal_evidence_allowed(item.question_type)
        notion_hits, resume_chunks = _select_retrieval_candidates_with_metrics(
            notion_result.hits,
            resume_result.chunks,
        )
        if use_personal_evidence:
            rerank_selection = _select_candidates_with_metrics(
                _build_rerank_candidates(notion_hits, resume_chunks),
                reranker=reranker,
                rerank_threshold=getattr(settings, "interview_rerank_threshold", 0.65),
                deterministic_threshold=getattr(settings, "interview_deterministic_threshold", 0.25),
            )
            rerank_statuses.append(rerank_selection.status)
            notion_hits = tuple(
                candidate.original
                for candidate in rerank_selection.selected
                if candidate.source_type == "notion"
            )
            resume_chunks = tuple(
                candidate.original
                for candidate in rerank_selection.selected
                if candidate.source_type == "resume"
            )
            if notion_result.status != "unavailable" and resume_result.status != "unavailable":
                retrieval_status = "hit" if notion_hits or resume_chunks else "no_match"
        else:
            rerank_statuses.append("not_needed")
            observe_rerank("not_needed")
        notion_statuses.append(notion_result.status)
        resume_statuses.append(resume_result.status)
        if use_personal_evidence:
            notion_selected_count += len(notion_hits)
            resume_selected_count += len(resume_chunks)
        _record_selected_candidates(
            notion_hits if use_personal_evidence else (),
            resume_chunks if use_personal_evidence else (),
        )

        answer_key = f"answer:question:{item.question_id}"
        resume_keys = tuple(chunk.source_key for chunk in resume_chunks) if use_personal_evidence else ()
        resume_titles = {
            chunk.source_key: f"简历片段 {chunk.chunk_index + 1}"
            for chunk in resume_chunks
        }
        allowlist = CitationAllowlist.from_context(
            answer_source_keys=(answer_key,),
            resume_source_keys=resume_keys,
            resume_source_titles=resume_titles,
            notion_hits=notion_hits if use_personal_evidence else (),
        )
        source_keys = [answer_key, *resume_keys]
        source_keys.extend(hit.source_key for hit in (notion_hits if use_personal_evidence else ()))
        if not use_personal_evidence or retrieval_status != "hit":
            source_keys.append("ai_general")
        validated = allowlist.validate(_unique_strings(source_keys))
        if validated.rejected:
            raise ValueError("analysis contains a citation outside the allowlist")
        accepted_keys = _unique_strings([source.source_key for source in validated.accepted])
        for source in validated.accepted:
            all_citations[source.source_key] = InterviewAnalysisCitation.model_validate(source.to_dict())

        evidence: list[dict[str, object]] = []
        for chunk in (resume_chunks if use_personal_evidence else ()):
            evidence.append({
                "sourceKey": chunk.source_key,
                "sourceType": "resume",
                "sourceTitle": f"简历片段 {chunk.chunk_index + 1}",
                "content": chunk.content,
            })
        for hit in (notion_hits if use_personal_evidence else ()):
            evidence.append({
                "sourceKey": hit.source_key,
                "sourceType": "notion",
                "sourceTitle": hit.title,
                "content": hit.context_content,
            })
        personal_status = "supported" if use_personal_evidence and retrieval_status == "hit" else "missing"
        evidence_usage = "used" if use_personal_evidence and retrieval_status == "hit" else ("discarded" if not use_personal_evidence else "not_applicable")
        contexts.append(
            InterviewReviewQuestionContext(
                question_id=item.question_id,
                question=item.question,
                answer=item.answer,
                citation_keys=tuple(accepted_keys),
                evidence=tuple(evidence),
                personal_evidence_status=personal_status,
                question_type=item.question_type,
                question_type_source=item.question_type_source,
                retrieval_status=retrieval_status,
                evidence_usage=evidence_usage,
            )
        )

    llm_context = InterviewReviewLLMContext(
        title=request.title,
        company=request.company,
        position=request.position,
        interview_round=request.interview_round,
        interview_date=request.interview_date,
        jd_summary=request.jd_summary,
        resume_summary=(request.resume_summary.model_dump(by_alias=True) if request.resume_summary else None),
        questions=tuple(contexts),
        memory_context=_merge_memory_contexts(memory_contexts),
    )
    try:
        with measure_stage("llm", "internal"):
            generated = review_llm.analyze(llm_context)
    except ValueError:
        # The API layer converts this into a failed/analysis session. Do not
        # silently replace a real model failure with deterministic scores.
        raise
    question_results = [
        InterviewAnalyzeQuestionResult(
            questionId=result.question_id,
            analysis=result.analysis,
        )
        for result in generated.questions
    ]
    average_score = round(
        sum(result.analysis.score for result in question_results) / len(question_results),
        1,
    ) if question_results else 0.0
    report = generated.report.model_copy(
        update={
            "average_score": average_score,
            "report_markdown": "",
            "action_suggestion_ids": [],
        }
    )
    report.report_markdown = _format_report_markdown(
        report,
        question_results,
        {item.question_id: item.question for item in request.questions},
    )
    knowledge_status = "unavailable" if not private_knowledge_available else "fresh"
    status_counts = {"hit": 0, "no_match": 0, "unavailable": 0}
    for context in contexts:
        status_counts[context.retrieval_status] = status_counts.get(context.retrieval_status, 0) + 1
    llm_calls = getattr(review_llm, "call_count", 1)
    tokens_used = getattr(review_llm, "tokens_used", None)
    trace = InterviewRunTraceSummary(
        questionCount=len(contexts),
        hitCount=status_counts["hit"],
        noMatchCount=status_counts["no_match"],
        unavailableCount=status_counts["unavailable"],
        citationCount=len(all_citations),
        phase="analysis",
        llmCalls=llm_calls if isinstance(llm_calls, int) else 1,
        tokensUsed=tokens_used if isinstance(tokens_used, int) else None,
        durationMs=int((perf_counter() - started_at) * 1000),
        promptVersion=INTERVIEW_REVIEW_LLM_VERSION,
        queryVersion=RETRIEVAL_QUERY_VERSION,
        rerankStatus=_aggregate_rerank_status(rerank_statuses),
        notion=_retrieval_trace_source(notion_statuses, notion_selected_count),
        resume=_retrieval_trace_source(resume_statuses, resume_selected_count),
    )
    # Pydantic's alias-aware model_copy uses field names for updates.
    report = InterviewReportPayload.model_validate(report.model_dump(by_alias=True))
    return InterviewAnalyzeResponse(
        runId=request.run_id or f"interview-review-{request.review_id}-{uuid4().hex}",
        knowledgeStatus=knowledge_status,
        knowledgeSnapshotAt=now,
        analysisVersion=INTERVIEW_REVIEW_LLM_VERSION,
        report=report,
        questions=question_results,
        citations=list(all_citations.values()),
        suggestions=generated.suggestions,
        memoryCandidates=generated.memory_candidates,
        trace=trace,
    )


@measure_analysis("legacy")
def _analyze_interview_review_deterministic_legacy(
    request: InterviewAnalyzeRequest,
    *,
    retriever: Optional[NotionRetriever] = None,
    embedding_provider: Optional[TextEmbeddingProvider] = None,
    resume_retriever: Optional[ResumeRetriever] = None,
) -> InterviewAnalyzeResponse:
    started_at = perf_counter()
    settings = get_settings()
    retriever = retriever or _default_retriever()
    embedding_provider = embedding_provider or _default_embedding_provider()
    resume_retriever = resume_retriever or _default_resume_retriever()
    now = datetime.now(timezone.utc).isoformat()
    all_citations: dict[str, InterviewAnalysisCitation] = {}
    question_results: list[InterviewAnalyzeQuestionResult] = []
    notion_unavailable = False
    strengths: list[InterviewReportBullet] = []
    risks: list[InterviewReportBullet] = []
    finding_question_ids: list[int] = []
    finding_citation_keys: list[str] = []
    scores: list[float] = []
    notion_statuses: list[str] = []
    resume_statuses: list[str] = []
    notion_selected_count = 0
    resume_selected_count = 0
    status_counts = {"hit": 0, "no_match": 0, "unavailable": 0}

    for item in request.questions:
        query = _build_retrieval_query(
            question=item.question,
            answer=item.answer,
            position=request.position,
            jd_summary=request.jd_summary,
            question_type=item.question_type,
        )
        query_embedding = _query_embedding(embedding_provider, query)
        result = _retrieve_notion(
            retriever,
            owner_id=request.owner_id,
            notion_database_id=settings.notion_interview_knowledge_database_id,
            query=query,
            top_k=3,
            query_embedding=query_embedding,
        )
        resume_result = _retrieve_resume(
            resume_retriever,
            owner_id=request.owner_id,
            query=query,
            top_k=3,
            query_embedding=query_embedding,
        )
        notion_unavailable = notion_unavailable or result.status == "unavailable"
        notion_hits, resume_chunks = _select_retrieval_candidates_with_metrics(result.hits, resume_result.chunks)
        retrieval_status = _retrieval_status(result, resume_result)
        status_counts[retrieval_status] += 1
        notion_statuses.append(result.status)
        resume_statuses.append(resume_result.status)
        notion_selected_count += len(notion_hits)
        resume_selected_count += len(resume_chunks)
        _record_selected_candidates(notion_hits, resume_chunks)
        answer_key = f"answer:question:{item.question_id}"
        resume_keys = tuple(chunk.source_key for chunk in resume_chunks)
        resume_titles = {
            chunk.source_key: f"简历片段 {chunk.chunk_index + 1}"
            for chunk in resume_chunks
        }
        allowlist = CitationAllowlist.from_context(
            answer_source_keys=(answer_key,),
            resume_source_keys=resume_keys,
            resume_source_titles=resume_titles,
            notion_hits=notion_hits,
        )
        citation_keys = [answer_key]
        citation_keys.extend(resume_keys)
        citation_keys.extend(hit.source_key for hit in notion_hits)
        if result.status != "hit" and resume_result.status != "hit":
            citation_keys.append("ai_general")
        validated = allowlist.validate(_unique_strings(citation_keys))
        if validated.rejected:
            raise ValueError("analysis contains a citation outside the allowlist")
        accepted_keys = _unique_strings([source.source_key for source in validated.accepted])
        for source in validated.accepted:
            all_citations[source.source_key] = InterviewAnalysisCitation.model_validate(source.to_dict())

        analysis = _analyze_question(item.question, item.answer, result, resume_result, accepted_keys)
        question_results.append(InterviewAnalyzeQuestionResult(questionId=item.question_id, analysis=analysis))
        scores.append(analysis.score)

        if _lacks_validation_signal(item.answer):
            if item.question_id not in finding_question_ids:
                finding_question_ids.append(item.question_id)
            for key in accepted_keys:
                if key not in finding_citation_keys:
                    finding_citation_keys.append(key)

        personal_keys = [
            key for key in accepted_keys
            if key.startswith("resume:") or key.startswith("notion:")
        ]
        if personal_keys:
            strengths.append(
                InterviewReportBullet(
                    title="有个人经历依据",
                    description="回答可以连接到已有项目或实习材料。",
                    citationKeys=personal_keys,
                )
            )
        else:
            risks.append(
                InterviewReportBullet(
                    title="个人证据不足",
                    description="本题没有匹配到私有经历页面，建议补充可核验的项目、职责或结果。",
                    citationKeys=[key for key in accepted_keys if key == "ai_general" or key.startswith("answer:")],
                )
            )

    findings = []
    suggestions = []
    if finding_question_ids:
        finding = _build_finding(finding_question_ids, finding_citation_keys)
        findings.append(finding)
        suggestions.append(_build_training_suggestion(finding))

    knowledge_status = "unavailable" if notion_unavailable else "fresh"
    average_score = round(sum(scores) / len(scores), 1) if scores else 0.0
    report = InterviewReportPayload(
        averageScore=average_score,
        overallSummary="本次复盘已完成逐题结构化分析；建议继续补充个人贡献、技术取舍和验证结果。",
        expressionHabits=["回答倾向先给出方案方向，部分题目缺少验证结果展开。"],
        thinkingStrengths=["能够围绕问题给出初步解决方向。"] if scores else ["当前没有足够题目形成思维优势判断。"],
        thinkingWeaknesses=["需要更稳定地说明边界、取舍和验证方式。"] if finding_question_ids else ["本次题目较少，暂未形成稳定的思维短板判断。"],
        historicalProgress=["当前版本已建立本次复盘基线，后续可与历史复盘比较。"],
        persistentProblems=["验证与失败边界说明不足。"] if finding_question_ids else ["暂无可确认的持续问题。"],
        newFindings=["本次回答中出现验证与失败边界展开不足。"] if finding_question_ids else ["暂无新的待确认问题。"],
        findings=findings,
        strengths=strengths,
        risks=risks,
        actionSuggestionIds=[],
    )
    report.report_markdown = _format_report_markdown(
        report,
        question_results,
        {item.question_id: item.question for item in request.questions},
    )
    return InterviewAnalyzeResponse(
        runId=f"interview-review-{request.review_id}-{uuid4().hex}",
        knowledgeStatus=knowledge_status,
        knowledgeSnapshotAt=now,
        analysisVersion=ANALYSIS_VERSION,
        report=report,
        questions=question_results,
        citations=list(all_citations.values()),
        suggestions=suggestions,
        trace=InterviewRunTraceSummary(
            questionCount=len(question_results),
            hitCount=status_counts["hit"],
            noMatchCount=status_counts["no_match"],
            unavailableCount=status_counts["unavailable"],
            citationCount=len(all_citations),
            phase="analysis",
            llmCalls=0,
            durationMs=int((perf_counter() - started_at) * 1000),
            promptVersion=ANALYSIS_VERSION,
            queryVersion=RETRIEVAL_QUERY_VERSION,
            notion=_retrieval_trace_source(notion_statuses, notion_selected_count),
            resume=_retrieval_trace_source(resume_statuses, resume_selected_count),
        ),
    )


def _reference_answer_text(request: InterviewReferenceAnswerRequest, *, has_notion_evidence: bool) -> str:
    evidence_note = (
        "如需补充个人项目或实习细节，只能引用已确认的本次材料或私有经历依据。"
        if has_notion_evidence
        else "当前没有足够的个人经历依据，个人项目、职责和结果应明确标记为待补充。"
    )
    return (
        f"针对“{request.question}”，可以按以下顺序组织回答：\n"
        "1. 先说明问题背景、约束和需要解决的核心矛盾。\n"
        f"2. 保留本次回答中已经确认的内容：{request.answer.strip()}\n"
        "3. 说明方案选择、关键技术细节、边界条件，以及为什么这样取舍。\n"
        "4. 补充验证方式、失败场景和后续改进，避免只描述结论。\n"
        f"{evidence_note}"
    )


@measure_analysis("reference_answer")
def generate_reference_answer(
    request: InterviewReferenceAnswerRequest,
    *,
    retriever: Optional[NotionRetriever] = None,
    embedding_provider: Optional[TextEmbeddingProvider] = None,
    resume_retriever: Optional[ResumeRetriever] = None,
    reranker: Optional[InterviewReranker] = None,
) -> InterviewReferenceAnswerResponse:
    started_at = perf_counter()
    settings = get_settings()
    retriever = retriever or _default_retriever()
    embedding_provider = embedding_provider or _default_embedding_provider()
    resume_retriever = resume_retriever or _default_resume_retriever()
    reranker = reranker if reranker is not None else build_interview_reranker()
    query = _build_retrieval_query(
        question=request.question,
        answer=request.answer,
        position=request.position,
        jd_summary=request.jd_summary,
        question_type="",
    )
    query_embedding = _query_embedding(embedding_provider, query)
    retrieval = _retrieve_notion(
        retriever,
        owner_id=request.owner_id,
        notion_database_id=settings.notion_interview_knowledge_database_id,
        query=query,
        top_k=3,
        query_embedding=query_embedding,
    )
    resume_retrieval = _retrieve_resume(
        resume_retriever,
        owner_id=request.owner_id,
        query=query,
        top_k=3,
        query_embedding=query_embedding,
    )
    notion_hits, resume_chunks = _select_retrieval_candidates_with_metrics(
        retrieval.hits,
        resume_retrieval.chunks,
    )
    rerank_selection = _select_candidates_with_metrics(
        _build_rerank_candidates(notion_hits, resume_chunks),
        reranker=reranker,
        rerank_threshold=getattr(settings, "interview_rerank_threshold", 0.65),
        deterministic_threshold=getattr(settings, "interview_deterministic_threshold", 0.25),
    )
    notion_hits = tuple(
        candidate.original
        for candidate in rerank_selection.selected
        if candidate.source_type == "notion"
    )
    resume_chunks = tuple(
        candidate.original
        for candidate in rerank_selection.selected
        if candidate.source_type == "resume"
    )
    _record_selected_candidates(notion_hits, resume_chunks)
    retrieval_status = (
        "unavailable"
        if retrieval.status == "unavailable" or resume_retrieval.status == "unavailable"
        else ("hit" if notion_hits or resume_chunks else "no_match")
    )
    answer_key = f"answer:question:{request.question_id}"
    resume_keys = tuple(chunk.source_key for chunk in resume_chunks)
    resume_titles = {
        chunk.source_key: f"简历片段 {chunk.chunk_index + 1}"
        for chunk in resume_chunks
    }
    allowlist = CitationAllowlist.from_context(
        answer_source_keys=(answer_key,),
        resume_source_keys=resume_keys,
        resume_source_titles=resume_titles,
        notion_hits=notion_hits,
        include_ai_general=retrieval_status != "hit",
    )
    source_keys = [answer_key]
    source_keys.extend(resume_keys)
    source_keys.extend(hit.source_key for hit in notion_hits)
    if retrieval_status != "hit":
        source_keys.append("ai_general")
    validated = allowlist.validate(source_keys)
    if validated.rejected:
        raise ValueError("reference answer contains an invalid citation key")

    trace = InterviewRunTraceSummary(
        questionCount=1,
        hitCount=1 if retrieval_status == "hit" else 0,
        noMatchCount=1 if retrieval_status == "no_match" else 0,
        unavailableCount=1 if retrieval_status == "unavailable" else 0,
        citationCount=len(validated.accepted),
        phase="reference_answer",
        llmCalls=0,
        durationMs=int((perf_counter() - started_at) * 1000),
        promptVersion=REFERENCE_ANSWER_VERSION,
        queryVersion=RETRIEVAL_QUERY_VERSION,
        rerankStatus=rerank_selection.status,
        notion=_retrieval_trace_source((retrieval.status,), len(notion_hits)),
        resume=_retrieval_trace_source((resume_retrieval.status,), len(resume_chunks)),
    )
    return InterviewReferenceAnswerResponse(
        runId=request.run_id or f"{REFERENCE_ANSWER_VERSION}-{request.review_id}-{request.question_id}-{uuid4().hex}",
        questionId=request.question_id,
        referenceAnswer=_reference_answer_text(
            request,
            has_notion_evidence=bool(notion_hits) or bool(resume_chunks),
        ),
        generatedAt=datetime.now(timezone.utc).isoformat(),
        citations=[InterviewAnalysisCitation.model_validate(source.to_dict()) for source in validated.accepted],
        trace=trace,
    )
