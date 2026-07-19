"""Deterministic interview analysis orchestration for the first async loop.

The service deliberately keeps generation local and structured in this loop. A
future LLM adapter can replace the wording step, but it must consume the same
retrieval result and citation allowlist.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Optional
from uuid import uuid4

from app.config import get_settings
from app.models.interview_analysis import (
    InterviewAnalysisCitation,
    InterviewAnalyzeRequest,
    InterviewAnalyzeResponse,
    InterviewAnalyzeQuestionResult,
    InterviewReferenceAnswerRequest,
    InterviewReferenceAnswerResponse,
    InterviewQuestionAnalysisPayload,
    InterviewReportBullet,
    InterviewReportPayload,
)
from app.services.citation_allowlist import CitationAllowlist
from app.services.notion_retriever_factory import build_notion_retriever
from app.services.notion_retrieval import (
    FixtureNotionRetriever,
    NotionKnowledgeChunk,
    NotionRetriever,
    NotionRetrievalResult,
)


ANALYSIS_VERSION = "interview-review-v1"
REFERENCE_ANSWER_VERSION = "interview-reference-answer-v1"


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
    citation_keys: list[str],
) -> InterviewQuestionAnalysisPayload:
    if notion_result.status == "hit":
        status = "supported"
        summary = "回答包含个人经历依据，可以进一步补充技术取舍和验证结果。"
        findings = ["已找到与问题相关的私有经历依据", "还可以把个人贡献、边界和验证方式说得更具体"]
    elif answer.strip():
        status = "missing"
        summary = "回答已形成初步思路，但当前没有匹配到可引用的个人经历依据。"
        findings = ["缺少可核验的个人项目或实习证据", "需要补充结果、边界和验证方式"]
    else:
        status = "missing"
        summary = "当前回答缺少可分析内容和个人证据。"
        findings = ["回答为空或信息不足", "需要先补充实际处理过程"]

    return InterviewQuestionAnalysisPayload(
        summary=summary,
        findings=findings,
        improvementFramework=["先说明问题背景和约束", "再说明方案取舍与个人贡献", "最后补充验证结果和失败边界"],
        keyPoints=_key_points(question, answer),
        evidenceCitationKeys=citation_keys,
        personalEvidenceStatus=status,
    )


def analyze_interview_review(
    request: InterviewAnalyzeRequest,
    *,
    retriever: Optional[NotionRetriever] = None,
) -> InterviewAnalyzeResponse:
    settings = get_settings()
    retriever = retriever or _default_retriever()
    now = datetime.now(timezone.utc).isoformat()
    all_citations: dict[str, InterviewAnalysisCitation] = {}
    question_results: list[InterviewAnalyzeQuestionResult] = []
    notion_unavailable = False
    strengths: list[InterviewReportBullet] = []
    risks: list[InterviewReportBullet] = []

    for item in request.questions:
        result = retriever.search(
            owner_id=request.owner_id,
            notion_database_id=settings.notion_interview_knowledge_database_id,
            query=f"{item.question} {item.answer} {request.position} {request.jd_summary or ''}",
            top_k=3,
        )
        notion_unavailable = notion_unavailable or result.status == "unavailable"
        answer_key = f"answer:question:{item.question_id}"
        resume_keys = ("resume:summary",) if request.resume_summary is not None else ()
        allowlist = CitationAllowlist.from_context(
            answer_source_keys=(answer_key,),
            resume_source_keys=resume_keys,
            notion_hits=result.hits,
        )
        citation_keys = [answer_key]
        if request.resume_summary is not None:
            citation_keys.append("resume:summary")
        citation_keys.extend(hit.source_key for hit in result.hits)
        if result.status != "hit":
            citation_keys.append("ai_general")
        validated = allowlist.validate(citation_keys)
        accepted_keys = [source.source_key for source in validated.accepted]
        for source in validated.accepted:
            all_citations[source.source_key] = InterviewAnalysisCitation.model_validate(source.to_dict())

        analysis = _analyze_question(item.question, item.answer, result, accepted_keys)
        question_results.append(InterviewAnalyzeQuestionResult(questionId=item.question_id, analysis=analysis))

        if result.status == "hit":
            strengths.append(
                InterviewReportBullet(
                    title="有个人经历依据",
                    description="回答可以连接到已有项目或实习材料。",
                    citationKeys=[hit.source_key for hit in result.hits],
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

    knowledge_status = "unavailable" if notion_unavailable else "fresh"
    return InterviewAnalyzeResponse(
        runId=f"interview-review-{request.review_id}-{uuid4().hex}",
        knowledgeStatus=knowledge_status,
        knowledgeSnapshotAt=now,
        analysisVersion=ANALYSIS_VERSION,
        report=InterviewReportPayload(
            overallSummary="本次复盘已完成逐题结构化分析；建议继续补充个人贡献、技术取舍和验证结果。",
            strengths=strengths,
            risks=risks,
            actionSuggestionIds=[],
        ),
        questions=question_results,
        citations=list(all_citations.values()),
        suggestions=[],
    )


def _reference_answer_text(request: InterviewReferenceAnswerRequest, *, has_notion_evidence: bool) -> str:
    evidence_note = (
        "如需补充个人项目或实习细节，只能引用已确认的本次材料或私有经历依据。"
        if has_notion_evidence or request.resume_summary is not None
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


def generate_reference_answer(
    request: InterviewReferenceAnswerRequest,
    *,
    retriever: Optional[NotionRetriever] = None,
) -> InterviewReferenceAnswerResponse:
    settings = get_settings()
    retriever = retriever or _default_retriever()
    retrieval = retriever.search(
        owner_id=request.owner_id,
        notion_database_id=settings.notion_interview_knowledge_database_id,
        query=f"{request.question} {request.answer} {request.position} {request.jd_summary or ''}",
        top_k=3,
    )
    answer_key = f"answer:question:{request.question_id}"
    resume_keys = ("resume:summary",) if request.resume_summary is not None else ()
    allowlist = CitationAllowlist.from_context(
        answer_source_keys=(answer_key,),
        resume_source_keys=resume_keys,
        notion_hits=retrieval.hits,
        include_ai_general=retrieval.status != "hit",
    )
    source_keys = [answer_key]
    if request.resume_summary is not None:
        source_keys.append("resume:summary")
    source_keys.extend(hit.source_key for hit in retrieval.hits)
    if retrieval.status != "hit":
        source_keys.append("ai_general")
    validated = allowlist.validate(source_keys)
    if validated.rejected:
        raise ValueError("reference answer contains an invalid citation key")

    return InterviewReferenceAnswerResponse(
        runId=f"{REFERENCE_ANSWER_VERSION}-{request.review_id}-{request.question_id}-{uuid4().hex}",
        questionId=request.question_id,
        referenceAnswer=_reference_answer_text(request, has_notion_evidence=bool(retrieval.hits)),
        generatedAt=datetime.now(timezone.utc).isoformat(),
        citations=[InterviewAnalysisCitation.model_validate(source.to_dict()) for source in validated.accepted],
    )
