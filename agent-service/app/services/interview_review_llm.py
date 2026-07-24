"""DeepSeek adapter for structured interview-review analysis."""

from __future__ import annotations

import json
import hashlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import Field, ValidationError

from app.config import get_settings
from app.models.interview_analysis import (
    InterviewAnalysisModel,
    InterviewAnalysisSuggestion,
    InterviewMemoryCandidate,
    InterviewQuestionAnalysisPayload,
    InterviewReportPayload,
)

logger = logging.getLogger(__name__)
INTERVIEW_REVIEW_LLM_VERSION = "interview-review-llm-v1"

_SYSTEM_PROMPT = (
    "你是严谨的技术面试复盘分析器。只能依据输入的当前问答和检索证据判断，不能编造个人经历、"
    "职责、项目结果、量化数据、历史比较或引用。"
    "评分标准：0=完全跑偏；3=有印象但理解有误；5=大方向对但浅；7=理解正确且有自己思考；10=深入透彻。"
    "只返回一个 JSON 对象，不要 Markdown 或解释。questions 必须覆盖输入的全部 questionId，不能新增、删除或重复。"
    "每题必须包含完整 analysis 字段。evidenceCitationKeys 只能使用对应题目的 allowedCitationKeys，至少一个。"
    "每题的 answerEvidence、strengths、weaknesses、improvementAdvice、missingKeyPoints 必须都是非空数组，且每项都要有具体文字；"
    "即使没有明显优点，也要明确写出‘本次回答暂未呈现可确认的优势’，不能省略 strengths。"
    "strengths、weaknesses、improvementAdvice 和 missingKeyPoints 必须针对当前题目和回答，不能跨题复制同一套内容；"
    "improvementAdvice 必须对应本题的具体缺口，至少包含题目或回答中出现的一个具体概念、方案或边界。"
    "personalEvidenceStatus 必须与上下文一致；没有简历或 Notion 命中时只能为 missing。"
    "每题必须原样返回上下文中的 questionType、questionTypeSource、retrievalStatus 和 evidenceUsage。"
    "general_technical 必须使用 evidenceUsage=discarded，且不得引用 resume: 或 notion:；即使检索命中，也只能基于本次回答和 AI 通用建议。"
    "report 的总结数组必须非空；没有历史上下文时明确说明没有足够历史基线。findings 必须是 candidate。"
    "每个 finding 的 fingerprint 必须是稳定、可复用的语义标识，不能使用 f1、f2、finding-1、weakness-1 这类序号占位符；"
    "title、observation 和 newFindings 必须写可读的问题描述，newFindings 不能只重复 fingerprint。"
    "suggestions 只能为 goal_update 或 plan_update，并且必须引用已有 finding；没有完整 payload 时不要输出 suggestion。"
    "memoryCandidates 必须是最多 32 项的顶层数组；每项只能使用 candidateId、operation、subjectType、topicKey、topicLabel、canonicalFingerprint、title、observation、aliases、masteryDelta、confidence、severity、evidence、sourceReviewId，"
    "候选只能引用当前题目及当前题目的 allowedCitationKeys；evidence 的 questionId、citationKey、evidenceType、quote 必须来自当前上下文，不能跨题拼接。"
    "memoryCandidates 只能描述本次当前问答可解释的候选变化，不能输出完整个人画像、历史画像、未提供的跨复盘事实或最终掌握度；证据不足时输出空数组或合法 NOOP。"
    "goal_update payload 必须是 {target:\"learning_goal\",updateType:\"goal_update\",goal:{title,description,goalType,priority,deadline,status}}；"
    "plan_update payload 必须是 {target:\"learning_plan\",updateType:\"plan_update\",plan:{goalId,title,description,source,status,startDate,endDate},tasks:[{title,description,taskType,status,priority,estimatedMinutes,dueDate,sortOrder}]}，"
    "字段不得扩展，缺少必要结构时不要猜测。平均分、Markdown、行动 ID 由服务端生成。"
    "输出结构固定：report 使用 overallSummary/expressionHabits/thinkingStrengths/thinkingWeaknesses/"
    "historicalProgress/persistentProblems/newFindings/findings；questions[].analysis 必须是对象，"
    "不能把 analysis 写成字符串，也不能把题目评分字段放在 analysis 外层。"
)


@dataclass(frozen=True)
class InterviewReviewQuestionContext:
    question_id: int
    question: str
    answer: str
    citation_keys: tuple[str, ...]
    evidence: tuple[dict[str, Any], ...]
    personal_evidence_status: str
    question_type: str = "general_technical"
    question_type_source: str = "model"
    retrieval_status: str = "no_match"
    evidence_usage: str = "not_applicable"


@dataclass(frozen=True)
class InterviewReviewMemoryFactContext:
    subject_type: str
    topic_key: str
    title: str
    observation: str
    status: str
    created_at: str
    score: float


@dataclass(frozen=True)
class InterviewReviewMemoryContext:
    status: str = "unavailable"
    source: str = "none"
    facts: tuple[InterviewReviewMemoryFactContext, ...] = ()


@dataclass(frozen=True)
class InterviewReviewLLMContext:
    title: str
    company: str
    position: str
    interview_round: str
    interview_date: str | None
    jd_summary: str | None
    resume_summary: dict[str, Any] | None
    questions: tuple[InterviewReviewQuestionContext, ...]
    memory_context: InterviewReviewMemoryContext = field(default_factory=InterviewReviewMemoryContext)


class InterviewReviewLLM(Protocol):
    def analyze(self, context: InterviewReviewLLMContext) -> "InterviewLLMReviewPayload":
        ...


class InterviewLLMQuestionResult(InterviewAnalysisModel):
    question_id: int = Field(alias="questionId")
    analysis: InterviewQuestionAnalysisPayload


class InterviewLLMReviewPayload(InterviewAnalysisModel):
    report: InterviewReportPayload
    questions: list[InterviewLLMQuestionResult]
    suggestions: list[InterviewAnalysisSuggestion] = Field(default_factory=list)
    memory_candidates: list[InterviewMemoryCandidate] = Field(
        default_factory=list,
        alias="memoryCandidates",
        max_length=32,
    )


def _strip_json_fence(content: str) -> str:
    value = content.strip()
    if value.startswith("\x60\x60\x60"):
        lines = value.splitlines()
        if lines and lines[0].strip().startswith("\x60\x60\x60"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "\x60\x60\x60":
            lines = lines[:-1]
        value = "\n".join(lines).strip()
    return value


def _response_text(response: Any) -> str:
    content = getattr(response, "content", response)
    if not isinstance(content, str):
        raise ValueError("interview_review_llm_invalid_content")
    return content


def _context_payload(context: InterviewReviewLLMContext) -> dict[str, Any]:
    return {
        "interview": {
            "title": context.title,
            "company": context.company,
            "position": context.position,
            "interviewRound": context.interview_round,
            "interviewDate": context.interview_date,
            "jdSummary": context.jd_summary,
            "resumeSummary": context.resume_summary,
        },
        "questions": [
            {
                "questionId": item.question_id,
                "question": item.question,
                "answer": item.answer,
                "questionType": item.question_type,
                "questionTypeSource": item.question_type_source,
                "retrievalStatus": item.retrieval_status,
                "evidenceUsage": item.evidence_usage,
                "personalEvidenceStatus": item.personal_evidence_status,
                "allowedCitationKeys": list(item.citation_keys),
                "evidence": list(item.evidence),
            }
            for item in context.questions
        ],
        "history": {
            "status": context.memory_context.status,
            "source": context.memory_context.source,
            "facts": [
                {
                    "subjectType": fact.subject_type,
                    "topicKey": fact.topic_key,
                    "title": fact.title,
                    "observation": fact.observation,
                    "status": fact.status,
                    "createdAt": fact.created_at,
                    "score": fact.score,
                }
                for fact in context.memory_context.facts
            ],
        },
        "memoryCandidateRules": {
            "maxItems": 32,
            "scope": "只描述当前题目/当前回答/当前 evidence，不能输出完整画像",
            "evidence": "每条 evidence 的 citationKey 必须来自对应题目的 allowedCitationKeys",
        },
    }


def _text_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _first_value(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _citation_list(value: Any) -> list[str]:
    return _text_list(value)


def _finding_text_list(value: Any) -> list[str]:
    """Extract readable descriptions when a model returns finding objects."""
    if not isinstance(value, list):
        return _text_list(value)

    result: list[str] = []
    for item in value:
        if isinstance(item, dict):
            nested = _first_value(item, "newFindings", "observation", "description", "title")
            if isinstance(nested, list):
                result.extend(_finding_text_list(nested))
            elif nested is not None and str(nested).strip():
                result.append(str(nested).strip())
        elif str(item).strip():
            result.append(str(item).strip())
    return result


def _question_ids_for_citations(keys: list[str], context: InterviewReviewLLMContext) -> list[int]:
    result: list[int] = []
    for item in context.questions:
        if any(key in item.citation_keys for key in keys):
            result.append(item.question_id)
    return result


def _infer_question_ids(text: str, index: int, context: InterviewReviewLLMContext) -> list[int]:
    terms = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}|[\u4e00-\u9fff]{2,8}", text.casefold())
    ranked: list[tuple[int, int]] = []
    for item in context.questions:
        haystack = f"{item.question} {item.answer}".casefold()
        score = sum(1 for term in terms if term in haystack)
        if score > 0:
            ranked.append((score, item.question_id))
    if ranked:
        best = max(score for score, _ in ranked)
        return [question_id for score, question_id in ranked if score == best]
    if context.questions:
        return [context.questions[min(index, len(context.questions) - 1)].question_id]
    return []


def _citation_keys_for_questions(question_ids: list[int], context: InterviewReviewLLMContext) -> list[str]:
    keys: list[str] = []
    for item in context.questions:
        if item.question_id not in question_ids:
            continue
        answer_key = f"answer:question:{item.question_id}"
        if answer_key in item.citation_keys:
            keys.append(answer_key)
        elif item.citation_keys:
            keys.append(item.citation_keys[0])
    return list(dict.fromkeys(keys))


def _normalize_goal_priority(value: Any) -> Any:
    if isinstance(value, str):
        return {"high": 1, "medium": 2, "low": 3}.get(value.casefold(), value)
    return value


def _normalize_action_payload(action_type: str, payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    normalized = dict(payload)
    if action_type == "goal_update" and "goal" not in normalized and isinstance(payload.get("goal_update"), dict):
        normalized = {"target": "learning_goal", "updateType": "goal_update", "goal": payload["goal_update"]}
    if action_type == "plan_update" and "plan" not in normalized and isinstance(payload.get("plan_update"), dict):
        normalized = {"target": "learning_plan", "updateType": "plan_update", **payload["plan_update"]}
    if action_type == "goal_update" and isinstance(normalized.get("goal"), dict):
        goal = dict(normalized["goal"])
        goal["priority"] = _normalize_goal_priority(goal.get("priority"))
        normalized["goal"] = goal
    return normalized


_PLACEHOLDER_FINGERPRINT = re.compile(
    r"^(?:f|finding|weakness|risk|issue|item)[-_]?\d+$",
    re.IGNORECASE,
)


def _is_placeholder_fingerprint(value: str) -> bool:
    return bool(_PLACEHOLDER_FINGERPRINT.fullmatch(value.strip()))


def _semantic_fingerprint(title: str, observation: str, index: int) -> str:
    source = " ".join((title or observation or f"模型观察 {index + 1}").split()).casefold()
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:12]
    return f"finding-{digest}"


def _ensure_mapping_fields(value: Any, allowed: set[str]) -> bool:
    return isinstance(value, dict) and set(value).issubset(allowed)


def _validate_action_payload(suggestion: InterviewAnalysisSuggestion) -> None:
    payload = suggestion.payload
    if suggestion.suggestion_type == "goal_update":
        if not _ensure_mapping_fields(payload, {"target", "updateType", "goal"}):
            raise ValueError("interview_review_llm_goal_payload_invalid")
        goal = payload.get("goal")
        if payload.get("target") != "learning_goal" or payload.get("updateType") != "goal_update":
            raise ValueError("interview_review_llm_goal_payload_invalid")
        if (
            not _ensure_mapping_fields(goal, {"title", "description", "goalType", "priority", "deadline", "status"})
            or not str(goal.get("title") or "").strip()
            or not str(goal.get("description") or "").strip()
            or not str(goal.get("goalType") or "").strip()
            or not str(goal.get("status") or "").strip()
        ):
            raise ValueError("interview_review_llm_goal_payload_invalid")
        return

    if not _ensure_mapping_fields(payload, {"target", "updateType", "plan", "tasks"}):
        raise ValueError("interview_review_llm_plan_payload_invalid")
    plan = payload.get("plan")
    tasks = payload.get("tasks")
    if payload.get("target") != "learning_plan" or payload.get("updateType") != "plan_update":
        raise ValueError("interview_review_llm_plan_payload_invalid")
    if (
        not _ensure_mapping_fields(plan, {"goalId", "title", "description", "source", "status", "startDate", "endDate"})
        or not str(plan.get("title") or "").strip()
        or not str(plan.get("description") or "").strip()
        or not str(plan.get("source") or "").strip()
        or not str(plan.get("status") or "").strip()
        or not isinstance(tasks, list)
    ):
        raise ValueError("interview_review_llm_plan_payload_invalid")
    task_fields = {"title", "description", "taskType", "status", "priority", "estimatedMinutes", "dueDate", "sortOrder"}
    for task in tasks:
        if not _ensure_mapping_fields(task, task_fields) or not str(task.get("title") or "").strip():
            raise ValueError("interview_review_llm_plan_payload_invalid")


def _normalize_legacy_payload(raw: Any, context: InterviewReviewLLMContext) -> Any:
    """Normalize one known DeepSeek shape drift into the frozen response contract."""
    if not isinstance(raw, dict):
        return raw

    raw_report = raw.get("report")
    raw_questions = raw.get("questions")
    if not isinstance(raw_report, dict) or not isinstance(raw_questions, list):
        return raw

    raw_report = dict(raw_report)
    if "newFindings" in raw_report:
        raw_report["newFindings"] = _finding_text_list(raw_report.get("newFindings"))

    legacy_shape = (
        isinstance(raw_report.get("summary"), list)
        or isinstance(raw_report.get("expressionHabits"), str)
        or isinstance(raw_report.get("thinkingStrengths"), str)
        or isinstance(raw_report.get("thinkingWeaknesses"), str)
        or isinstance(raw_report.get("historicalProgress"), str)
        or isinstance(raw_report.get("persistentProblems"), str)
        or any(isinstance(item, dict) and isinstance(item.get("analysis"), str) for item in raw_questions)
        or any(
            isinstance(item, dict) and ("id" in item or "type" in item)
            for item in (raw_report.get("findings") or [])
            if isinstance(raw_report.get("findings"), list)
        )
    )
    # DeepSeek sometimes returns object-valued newFindings while otherwise
    # following the current envelope. Keep the repaired string list in place.
    normalized_raw = dict(raw)
    normalized_raw["report"] = raw_report
    if not legacy_shape:
        return normalized_raw

    legacy_questions: list[dict[str, Any]] = []
    for index, item in enumerate(raw_questions):
        if not isinstance(item, dict):
            legacy_questions.append(item)
            continue
        analysis = item.get("analysis")
        if isinstance(analysis, dict) and not any(
            key in item for key in ("score", "evidenceCitationKeys", "personalEvidenceStatus")
        ):
            legacy_questions.append(item)
            continue
        question_id = item.get("questionId")
        context_item = next((q for q in context.questions if q.question_id == question_id), None)
        analysis_mapping = analysis if isinstance(analysis, dict) else {}
        correctness = str(_first_value(item, "understanding", "correctness") or _first_value(analysis_mapping, "understanding", "correctness") or "").strip()
        depth = str(_first_value(item, "depth") or _first_value(analysis_mapping, "depth") or "").strip()
        completeness = str(_first_value(item, "completeness") or _first_value(analysis_mapping, "completeness") or "").strip()
        summary = analysis.strip() if isinstance(analysis, str) else str(_first_value(item, "summary") or _first_value(analysis_mapping, "summary", "analysis") or correctness or "").strip()
        answer = context_item.answer.strip() if context_item else ""
        evidence_keys = _citation_list(_first_value(item, "evidenceCitationKeys") or _first_value(analysis_mapping, "evidenceCitationKeys") or [])
        score_value = _first_value(item, "score") if _first_value(item, "score") is not None else (_first_value(analysis_mapping, "score") or 0)
        reasoning = _first_value(item, "scoreRationale", "reason") or _first_value(analysis_mapping, "scoreRationale", "reasoning", "reason") or "；".join(value for value in (correctness, depth, completeness) if value) or summary or "模型未提供独立评分理由。"
        legacy_questions.append({
            "questionId": question_id,
            "analysis": {
                "score": score_value,
                "scoreRationale": reasoning,
                "answerEvidence": _text_list(_first_value(item, "answerEvidence") or _first_value(analysis_mapping, "answerEvidence")) or ([answer] if answer else []),
                "understanding": correctness or summary or "模型未提供独立理解判断。",
                "strengths": _text_list(_first_value(item, "strengths") or _first_value(analysis_mapping, "strengths")) or ([correctness] if correctness else ["本次回答暂未呈现可确认的优势。"]),
                "weaknesses": _text_list(_first_value(item, "weaknesses") or _first_value(analysis_mapping, "weaknesses")) or ([depth] if depth else ["回答展开深度不足，缺少具体推理和边界。"]),
                "improvementAdvice": _text_list(_first_value(item, "improvementAdvice") or _first_value(analysis_mapping, "improvementAdvice")) or ([completeness] if completeness else ["补充方案取舍、边界和验证结果。"]),
                "missingKeyPoints": _text_list(_first_value(item, "missingKeyPoints") or _first_value(analysis_mapping, "missingKeyPoints")) or ([completeness] if completeness else ["方案细节、验证方式和失败边界。"]),
                "summary": summary or reasoning,
                "findings": _text_list(_first_value(item, "findings") or _first_value(analysis_mapping, "findings")),
                "improvementFramework": _text_list(_first_value(item, "improvementFramework") or _first_value(analysis_mapping, "improvementFramework")),
                "keyPoints": _text_list(_first_value(item, "keyPoints") or _first_value(analysis_mapping, "keyPoints")),
                "evidenceCitationKeys": evidence_keys,
                "personalEvidenceStatus": _first_value(item, "personalEvidenceStatus") or _first_value(analysis_mapping, "personalEvidenceStatus") or (context_item.personal_evidence_status if context_item else "missing"),
                "questionType": _first_value(item, "questionType") or _first_value(analysis_mapping, "questionType") or (context_item.question_type if context_item else "general_technical"),
                "questionTypeSource": _first_value(item, "questionTypeSource") or _first_value(analysis_mapping, "questionTypeSource") or (context_item.question_type_source if context_item else "model"),
                "retrievalStatus": _first_value(item, "retrievalStatus") or _first_value(analysis_mapping, "retrievalStatus") or (context_item.retrieval_status if context_item else "no_match"),
                "evidenceUsage": _first_value(item, "evidenceUsage") or _first_value(analysis_mapping, "evidenceUsage") or (context_item.evidence_usage if context_item else "not_applicable"),
            },
        })

    raw_findings = raw_report.get("findings")
    normalized_findings: list[dict[str, Any]] = []
    strengths: list[dict[str, Any]] = []
    risks: list[dict[str, Any]] = []
    finding_aliases: dict[str, str] = {}
    if isinstance(raw_findings, list):
        for index, item in enumerate(raw_findings):
            if not isinstance(item, dict):
                continue
            title = str(_first_value(item, "title", "name", "description") or "模型观察").strip()
            observation = str(_first_value(item, "observation", "description", "newFindings") or title).strip()
            keys = _citation_list(_first_value(item, "evidenceCitationKeys", "citationKeys") or [])
            question_ids = _first_value(item, "evidenceQuestionIds", "questionIds") or _question_ids_for_citations(keys, context)
            if not question_ids:
                question_ids = _infer_question_ids(f"{title} {observation}", index, context)
            if not keys:
                keys = _citation_keys_for_questions(question_ids, context)
            raw_fingerprint = str(_first_value(item, "fingerprint", "id") or "").strip()
            fingerprint = raw_fingerprint or _semantic_fingerprint(title, observation, index)
            if _is_placeholder_fingerprint(fingerprint):
                fingerprint = _semantic_fingerprint(title, observation, index)
            if raw_fingerprint:
                finding_aliases[raw_fingerprint] = fingerprint
            bullet = {"title": title, "description": observation, "citationKeys": keys}
            finding = {
                "fingerprint": fingerprint,
                "title": title,
                "observation": observation,
                "evidenceQuestionIds": question_ids,
                "evidenceCitationKeys": keys,
                "status": "candidate",
            }
            kind = str(_first_value(item, "type", "category") or "").lower()
            if kind == "strength":
                strengths.append(bullet)
            else:
                normalized_findings.append(finding)
                if kind in {"weakness", "risk"}:
                    risks.append(bullet)

    summary = _text_list(raw_report.get("summary"))
    weakness_text = [finding["observation"] for finding in normalized_findings]
    raw_new_findings = _finding_text_list(raw_report.get("newFindings"))
    new_findings = [finding_aliases.get(value, value) for value in raw_new_findings]
    if any(_is_placeholder_fingerprint(value) for value in new_findings) and normalized_findings:
        new_findings = [
            finding["observation"] if _is_placeholder_fingerprint(value) else value
            for value, finding in zip(new_findings, normalized_findings)
        ] + new_findings[len(normalized_findings):]
    new_findings = [
        next((finding["observation"] for finding in normalized_findings if finding["fingerprint"] == value), value)
        for value in new_findings
    ]
    report = {
        "averageScore": raw_report.get("averageScore", 0),
        "overallSummary": raw_report.get("overallSummary") or "；".join(summary) or "本次复盘已完成结构化分析。",
        "reportMarkdown": raw_report.get("reportMarkdown", ""),
        "expressionHabits": _text_list(raw_report.get("expressionHabits")) or ["当前模型输出未提供独立的表达习惯结论。"],
        "thinkingStrengths": _text_list(raw_report.get("thinkingStrengths")) or [item["description"] for item in strengths] or ["当前模型输出未提供足够的思维优势证据。"],
        "thinkingWeaknesses": _text_list(raw_report.get("thinkingWeaknesses")) or weakness_text or ["当前模型输出未提供足够的思维短板证据。"],
        "historicalProgress": _text_list(raw_report.get("historicalProgress")) or ["当前 analyze 契约未提供历史基线，无法可靠比较进步。"],
        "persistentProblems": _text_list(raw_report.get("persistentProblems")) or weakness_text or ["当前没有足够历史样本判断持续问题。"],
        "newFindings": new_findings or weakness_text or ["当前模型输出未提供独立的新发现。"],
        "findings": normalized_findings,
        "strengths": strengths,
        "risks": risks,
        "actionSuggestionIds": [],
    }

    raw_suggestions = raw.get("suggestions")
    if not isinstance(raw_suggestions, list):
        raw_suggestions = raw_report.get("suggestions") if isinstance(raw_report.get("suggestions"), list) else []
    suggestions: list[dict[str, Any]] = []
    for item in raw_suggestions:
        if not isinstance(item, dict):
            continue
        action_type = _first_value(item, "suggestionType", "type", "updateType")
        if not action_type:
            for candidate in ("goal_update", "plan_update"):
                if isinstance(item.get(candidate), dict):
                    action_type = candidate
                    break
        action_type = action_type or "plan_update"
        raw_finding_fingerprint = str(_first_value(item, "findingFingerprint", "findingId", "fingerprint") or "")
        finding_fingerprint = finding_aliases.get(raw_finding_fingerprint, raw_finding_fingerprint)
        keys = _citation_list(item.get("evidenceCitationKeys"))
        raw_payload = _first_value(item, "payload", "action")
        if raw_payload is None:
            raw_payload = item.get(action_type)
        if raw_payload is None and action_type == "goal_update" and isinstance(item.get("goal"), dict):
            raw_payload = {"target": item.get("target"), "updateType": item.get("updateType"), "goal": item.get("goal")}
        if raw_payload is None and action_type == "plan_update" and isinstance(item.get("plan"), dict):
            raw_payload = {"target": item.get("target"), "updateType": item.get("updateType"), "plan": item.get("plan"), "tasks": item.get("tasks", [])}
        payload = _normalize_action_payload(action_type, raw_payload)
        finding = next((value for value in normalized_findings if value["fingerprint"] == finding_fingerprint), None)
        evidence_question_ids = _first_value(item, "evidenceQuestionIds", "questionIds") or (finding["evidenceQuestionIds"] if finding else [])
        if not keys and finding:
            keys = finding["evidenceCitationKeys"]
        nested = payload.get("goal") or payload.get("plan") or {}
        suggestions.append({
            "suggestionType": action_type,
            "findingFingerprint": finding_fingerprint,
            "title": _first_value(item, "title", "name", "description") or nested.get("title") or "复盘后续训练",
            "description": _first_value(item, "description", "title", "name") or nested.get("description") or "根据本次复盘补充训练。",
            "reason": _first_value(item, "reason", "rationale") or "来源于本次面试复盘观察。",
            "evidenceQuestionIds": evidence_question_ids or _question_ids_for_citations(keys, context),
            "evidenceCitationKeys": keys,
            "payload": payload,
        })
    return {"report": report, "questions": legacy_questions, "suggestions": suggestions}


def _validate_citation_keys(keys: Iterable[str], allowed: set[str], label: str) -> None:
    seen: set[str] = set()
    for key in keys:
        if key in seen:
            raise ValueError(f"{label}_duplicate_citation")
        seen.add(key)
        if key not in allowed:
            raise ValueError(f"{label}_citation_outside_allowlist")


def _validate_payload(payload: InterviewLLMReviewPayload, context: InterviewReviewLLMContext) -> InterviewLLMReviewPayload:
    expected_ids = [item.question_id for item in context.questions]
    if [item.question_id for item in payload.questions] != expected_ids:
        raise ValueError("interview_review_llm_question_ids_mismatch")
    allowed_by_id = {item.question_id: set(item.citation_keys) for item in context.questions}
    expected_status = {item.question_id: item.personal_evidence_status for item in context.questions}
    expected_types = {item.question_id: item.question_type for item in context.questions}
    expected_type_sources = {item.question_id: item.question_type_source for item in context.questions}
    expected_retrieval = {item.question_id: item.retrieval_status for item in context.questions}
    expected_usage = {item.question_id: item.evidence_usage for item in context.questions}
    all_allowed = set().union(*allowed_by_id.values()) if allowed_by_id else set()
    for result in payload.questions:
        analysis = result.analysis
        semantic_fields = (
            analysis.answer_evidence,
            analysis.strengths,
            analysis.weaknesses,
            analysis.improvement_advice,
            analysis.missing_key_points,
        )
        if any(
            not values or any(not value.strip() for value in values)
            for values in semantic_fields
        ):
            raise ValueError("interview_review_llm_question_semantic_fields_incomplete")
        _validate_citation_keys(analysis.evidence_citation_keys, allowed_by_id[result.question_id], "question")
        if not analysis.evidence_citation_keys:
            raise ValueError("question_citation_required")
        if analysis.personal_evidence_status != expected_status[result.question_id]:
            raise ValueError("question_personal_evidence_status_mismatch")
        if analysis.question_type != expected_types[result.question_id]:
            raise ValueError("question_type_mismatch")
        if analysis.question_type_source != expected_type_sources[result.question_id]:
            raise ValueError("question_type_source_mismatch")
        if analysis.retrieval_status != expected_retrieval[result.question_id]:
            raise ValueError("retrieval_status_mismatch")
        if analysis.evidence_usage != expected_usage[result.question_id]:
            raise ValueError("evidence_usage_mismatch")
        if analysis.question_type == "general_technical":
            if analysis.evidence_usage != "discarded":
                raise ValueError("general_technical_personal_evidence_must_be_discarded")
            if any(key.startswith(("resume:", "notion:")) for key in analysis.evidence_citation_keys):
                raise ValueError("general_technical_personal_citation_forbidden")
    advice_signatures = [
        tuple(re.sub(r"\s+", "", value.casefold()) for value in result.analysis.improvement_advice)
        for result in payload.questions
    ]
    if len(advice_signatures) > 1 and len(advice_signatures) != len(set(advice_signatures)):
        raise ValueError("interview_review_llm_question_advice_not_specific")
    report = payload.report
    required = (report.expression_habits, report.thinking_strengths, report.thinking_weaknesses, report.historical_progress, report.persistent_problems, report.new_findings)
    if not report.overall_summary.strip() or any(not values or any(not value.strip() for value in values) for values in required):
        raise ValueError("interview_review_llm_report_summary_incomplete")
    if any(_is_placeholder_fingerprint(value) for value in report.new_findings):
        raise ValueError("interview_review_llm_new_finding_placeholder")
    for bullet in [*report.strengths, *report.risks]:
        _validate_citation_keys(bullet.citation_keys, all_allowed, "report")
    for finding in report.findings:
        if _is_placeholder_fingerprint(finding.fingerprint):
            raise ValueError("interview_review_llm_finding_fingerprint_placeholder")
        if finding.status != "candidate":
            raise ValueError("interview_review_llm_finding_status_invalid")
        if any(question_id not in expected_ids for question_id in finding.evidence_question_ids):
            raise ValueError("interview_review_llm_finding_question_invalid")
        _validate_citation_keys(finding.evidence_citation_keys, all_allowed, "finding")
    fingerprints = {finding.fingerprint for finding in report.findings}
    for suggestion in payload.suggestions:
        if suggestion.finding_fingerprint not in fingerprints:
            raise ValueError("interview_review_llm_suggestion_finding_missing")
        if not suggestion.title.strip() or not suggestion.description.strip():
            raise ValueError("interview_review_llm_suggestion_incomplete")
        _validate_action_payload(suggestion)
        if any(question_id not in expected_ids for question_id in suggestion.evidence_question_ids):
            raise ValueError("interview_review_llm_suggestion_question_invalid")
        _validate_citation_keys(suggestion.evidence_citation_keys, all_allowed, "suggestion")
    seen_candidates: set[tuple[str, str, str]] = set()
    question_by_id = {item.question_id: item for item in context.questions}
    for candidate in payload.memory_candidates:
        identity = (candidate.topic_key, candidate.canonical_fingerprint, candidate.subject_type)
        if identity in seen_candidates:
            raise ValueError("interview_review_llm_memory_candidate_duplicate")
        seen_candidates.add(identity)
        for evidence in candidate.evidence:
            question = question_by_id.get(evidence.question_id)
            if question is None:
                raise ValueError("interview_review_llm_memory_candidate_question_invalid")
            if evidence.citation_key not in question.citation_keys:
                raise ValueError("interview_review_llm_memory_candidate_citation_invalid")
            _validate_citation_keys([evidence.citation_key], set(question.citation_keys), "memory_candidate")
            if evidence.evidence_type == "answer" and not evidence.citation_key.startswith("answer:"):
                raise ValueError("interview_review_llm_memory_candidate_evidence_type_mismatch")
            if evidence.evidence_type == "resume" and not evidence.citation_key.startswith("resume:"):
                raise ValueError("interview_review_llm_memory_candidate_evidence_type_mismatch")
            if evidence.evidence_type == "notion" and not evidence.citation_key.startswith("notion:"):
                raise ValueError("interview_review_llm_memory_candidate_evidence_type_mismatch")
            if evidence.evidence_type == "ai_general" and evidence.citation_key != "ai_general":
                raise ValueError("interview_review_llm_memory_candidate_evidence_type_mismatch")
    return payload


class DeepSeekInterviewReviewLLM:
    def __init__(self, llm: Any | None = None) -> None:
        settings = get_settings()
        self.call_count = 0
        self.tokens_used: int | None = None
        self.llm = llm or ChatOpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            model=settings.deepseek_model,
            temperature=0,
            timeout=60,
            max_retries=0,
        )

    def _invoke(self, prompt: str) -> str:
        response = self.llm.invoke([
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        self.call_count += 1
        usage = getattr(response, "usage_metadata", None)
        if not isinstance(usage, dict):
            metadata = getattr(response, "response_metadata", None)
            usage = metadata.get("token_usage") if isinstance(metadata, dict) else None
        if isinstance(usage, dict):
            total = usage.get("total_tokens")
            if not isinstance(total, int):
                total = sum(
                    value for key, value in usage.items()
                    if key in {"prompt_tokens", "completion_tokens", "input_tokens", "output_tokens"}
                    and isinstance(value, int)
                )
            if total:
                self.tokens_used = (self.tokens_used or 0) + total
        return _response_text(response)

    def _parse(self, content: str, context: InterviewReviewLLMContext) -> InterviewLLMReviewPayload:
        raw = json.loads(_strip_json_fence(content))
        payload = InterviewLLMReviewPayload.model_validate(_normalize_legacy_payload(raw, context))
        return _validate_payload(payload, context)

    def analyze(self, context: InterviewReviewLLMContext) -> InterviewLLMReviewPayload:
        prompt = (
            "请分析以下当前面试复盘上下文并严格返回 JSON。"
            "所有引用必须使用对应题目的 allowedCitationKeys；memoryCandidates 只能引用当前题目/当前 allowlist，不能输出完整画像。\n\n"
            + json.dumps(_context_payload(context), ensure_ascii=False, indent=2)
        )
        first_response = ""
        try:
            first_response = self._invoke(prompt)
            return self._parse(first_response, context)
        except (json.JSONDecodeError, ValidationError, ValueError) as first_error:
            logger.warning(
                "interview_review_llm_repair_requested stage=%s error=%s details=%s",
                INTERVIEW_REVIEW_LLM_VERSION,
                type(first_error).__name__,
                str(first_error),
            )
            repair_prompt = (
                "上一次输出没有通过 JSON 或复盘契约校验。修复后只返回合法 JSON，不要解释；"
                "保留 questionId 和合法 citation key，不新增个人事实。\n\n上下文：\n"
                + json.dumps(_context_payload(context), ensure_ascii=False, indent=2)
                + "\n\n待修复输出：\n"
                + first_response[-20000:]
            )
            try:
                return self._parse(self._invoke(repair_prompt), context)
            except (json.JSONDecodeError, ValidationError, ValueError) as second_error:
                logger.warning(
                    "interview_review_llm_repair_failed stage=%s error=%s details=%s",
                    INTERVIEW_REVIEW_LLM_VERSION,
                    type(second_error).__name__,
                    str(second_error),
                )
                raise ValueError("interview_review_llm_invalid_response") from second_error


def build_interview_review_llm() -> DeepSeekInterviewReviewLLM:
    return DeepSeekInterviewReviewLLM()
