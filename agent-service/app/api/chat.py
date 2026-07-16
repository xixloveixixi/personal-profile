"""Chat API Router - Streaming chat endpoint with persistence."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Tuple, Union
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage

from app.models.schemas import ChatRequest, ChatHistoryResponse
from app.agents.learning_coach import get_agent, get_llm
from app.auth import verify_token, get_token_from_request
from app.config import get_settings
from app.db.session import SessionLocal
from app.db.models import AgentConversation, AgentMessage, AgentStreamEvent
from app.tools.learning import clear_request_token, set_request_token

router = APIRouter()
settings = get_settings()


CHAT_HISTORY_LIMIT = 20
SUMMARY_SOURCE_LIMIT = 80
VISIBLE_CHAT_ROLES = ("user", "assistant")
STREAM_TERMINAL_EVENTS = ("done", "error")
STREAM_KEEPALIVE_SECONDS = 15


@dataclass
class ActiveStreamRun:
    """In-process subscribers for a running chat stream."""

    run_id: str
    conversation_id: int
    owner_id: int
    next_seq: int = 1
    done: bool = False
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: Optional[asyncio.Task] = None


_active_stream_runs: dict[str, ActiveStreamRun] = {}
_active_stream_runs_lock = asyncio.Lock()
SUMMARY_SYSTEM_PROMPT = """你负责压缩 AI 学习教练的一段历史对话，输出中文短摘要。

要求：
- 保留用户目标、限制条件、学习偏好、已讨论计划、关键结论和明确承诺。
- 不新增用户没有说过的事实。
- 不声称任何目标、计划、画像或图谱已经正式保存。
- 如果已有摘要，请在其基础上合并新增对话，不要重复。
- 控制在 600 字以内。
"""
WRITE_INTENT_KEYWORDS = (
    "创建",
    "保存",
    "添加",
    "新增",
    "记录",
    "更新",
    "修改",
    "激活",
    "开始执行",
    "写入",
    "记下来",
    "记住",
    "确认",
    "可以记",
    "写入上下文",
    "保存到上下文",
    "补充背景",
    "待确认建议",
)
TRACKABLE_CONTEXT_KEYWORDS = (
    "跟踪",
    "追踪",
    "复盘",
    "进度",
    "版本",
    "这个计划",
    "学习计划",
    "计划",
    "规划",
    "安排",
    "冲刺",
)
GOAL_SIGNAL_KEYWORDS = (
    "目标",
    "秋招",
    "春招",
    "面试",
    "岗位",
    "后端岗",
    "前端岗",
    "主学",
    "辅学",
    "补齐",
    "工程能力",
    "截止",
    "deadline",
)
PLAN_SIGNAL_KEYWORDS = (
    "每天",
    "每周",
    "周中",
    "周末",
    "频率",
    "小时",
    "分钟",
    "2h",
    "W1",
    "W2",
    "W3",
    "W4",
    "任务",
    "清单",
    "7月",
    "2026 年 7 月",
    "2026年7月",
)
PLAN_REQUEST_KEYWORDS = (
    "制定计划",
    "生成计划",
    "写计划",
    "写个计划",
    "写一个计划",
    "总体计划",
    "本周计划",
    "周计划",
    "月计划",
    "学习计划",
    "规划一下",
    "安排一下",
)
ASSISTANT_PLAN_OUTPUT_KEYWORDS = (
    "总体计划",
    "本周计划",
    "阶段计划",
    "Phase",
    "周次",
    "任务",
    "产出",
    "每天投入",
)
STRUCTURED_PLAN_STAGE_PATTERN = re.compile(
    r"(W\d+|第[一二三四五六七八九十0-9]+周|阶段[一二三四五六七八九十0-9]+|Phase\s*\d+)",
    re.IGNORECASE,
)
DATE_RANGE_SEPARATOR = r"(?:到|至|~|→|->|—|–|-)"
DATE_RANGE_PATTERN = re.compile(
    r"(\d{4})\s*[-年/]\s*(\d{1,2})\s*[-月/]\s*(\d{1,2})\s*日?"
    rf"\s*{DATE_RANGE_SEPARATOR}\s*"
    r"(?:(\d{4})\s*[-年/]\s*)?(\d{1,2})\s*[-月/]\s*(\d{1,2})\s*日?"
)
SHORT_DATE_RANGE_PATTERN = re.compile(
    r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*[/-]\s*(\d{1,2})"
    rf"\s*{DATE_RANGE_SEPARATOR}\s*"
    r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*[/-]\s*(\d{1,2})"
)
CHINESE_DATE_RANGE_PATTERN = re.compile(
    r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日?"
    rf"\s*{DATE_RANGE_SEPARATOR}\s*"
    r"(?:(\d{4})\s*年\s*)?(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日?"
)
RELATIVE_PERIOD_PATTERN = re.compile(r"(?:接下来|未来|后续)\s*(\d+)\s*(天|周|个月|月)")
DAILY_HOURS_PATTERN = re.compile(r"每天\s*(\d+(?:\.\d+)?)\s*(?:小时|h|H)")
WEEKLY_HOURS_PATTERN = re.compile(r"每周\s*(\d+(?:\.\d+)?)\s*(?:小时|h|H)")
GOAL_TITLE_PATTERNS = (
    re.compile(r"(?:总目标|阶段目标)[:：]\s*([^，。,.；;!?？\n]{2,80})"),
    re.compile(r"把\s*([^，。,.；;!?？]{2,40}?)\s*(?:作为|设为|定为)"),
    re.compile(r"(?:目标是|目标[:：])\s*([^，。,.；;!?？]{2,40})"),
    re.compile(r"([^，。,.；;!?？]{2,40}(?:冲刺|备战|准备|面试|后端岗|前端岗))"),
)


def _allows_write_tools(message: str) -> bool:
    normalized = (message or "").strip()
    compact = normalized.replace(" ", "").replace("\u3000", "")
    if not normalized:
        return False

    if any(keyword in normalized or keyword in compact for keyword in WRITE_INTENT_KEYWORDS):
        return True
    if _looks_like_plan_request(normalized):
        return True

    has_trackable_context = any(keyword in normalized or keyword in compact for keyword in TRACKABLE_CONTEXT_KEYWORDS)
    has_goal_signal = any(keyword in normalized or keyword in compact for keyword in GOAL_SIGNAL_KEYWORDS)
    has_plan_signal = any(keyword in normalized or keyword in compact for keyword in PLAN_SIGNAL_KEYWORDS)
    has_week_task_shape = "W1" in normalized and any(marker in normalized for marker in ("W2", "W3", "W4"))

    return has_trackable_context and (has_plan_signal or has_goal_signal or has_week_task_shape)


def _looks_like_plan_request(message: str) -> bool:
    normalized = (message or "").strip()
    compact = normalized.replace(" ", "").replace("\u3000", "")
    if not normalized:
        return False
    if any(keyword in normalized or keyword in compact for keyword in PLAN_REQUEST_KEYWORDS):
        return True
    has_plan_word = "计划" in normalized or "规划" in normalized or "安排" in normalized
    has_create_word = any(word in normalized for word in ("写", "做", "列", "制定", "生成", "整理"))
    return has_plan_word and has_create_word


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    compact = text.replace(" ", "").replace("\u3000", "")
    return any(keyword in text or keyword in compact for keyword in keywords)


def _normalize_for_parse(message: str) -> str:
    return re.sub(r"\s+", " ", (message or "").strip())


def _infer_year_hint(message: str) -> int:
    match = re.search(r"(20\d{2})", message or "")
    if match:
        return int(match.group(1))
    return datetime.utcnow().year


def _format_iso_date(year: Union[str, int], month: Union[str, int], day: Union[str, int]) -> Optional[str]:
    try:
        parsed = datetime(int(year), int(month), int(day))
    except ValueError:
        return None
    return parsed.strftime("%Y-%m-%d")


def _extract_iso_date_range(message: str) -> Tuple[Optional[str], Optional[str]]:
    match = DATE_RANGE_PATTERN.search(message)
    if match:
        start_year, start_month, start_day, end_year, end_month, end_day = match.groups()
        end_year = end_year or start_year
        return _format_iso_date(start_year, start_month, start_day), _format_iso_date(end_year, end_month, end_day)

    year_hint = _infer_year_hint(message)
    for pattern in (CHINESE_DATE_RANGE_PATTERN, SHORT_DATE_RANGE_PATTERN):
        match = pattern.search(message)
        if not match:
            continue
        start_year, start_month, start_day, end_year, end_month, end_day = match.groups()
        start_year = start_year or year_hint
        end_year = end_year or start_year
        end_month = end_month or start_month
        return _format_iso_date(start_year, start_month, start_day), _format_iso_date(end_year, end_month, end_day)

    return None, None


def _extract_relative_period_label(message: str) -> str:
    match = RELATIVE_PERIOD_PATTERN.search(message)
    if not match:
        return ""
    return f"{match.group(1)}{match.group(2)}"


def _extract_goal_title(message: str) -> str:
    normalized = _normalize_for_parse(message)
    for pattern in GOAL_TITLE_PATTERNS:
        match = pattern.search(normalized)
        if not match:
            continue
        title = _clean_goal_title(match.group(1))
        if 2 <= len(title) <= 40:
            return title
    return ""


def _clean_goal_title(title: str) -> str:
    title = re.split(
        r"(?:每天投入|每日投入|每天|每周|Phase\s*\d+|阶段\s*\d+|本周计划|总体计划|产出|周次|时间)",
        title or "",
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    title = re.sub(r"^[#\-\*\s📋🗺️🎯]+", "", title)
    return title.strip(" ：:，,；;。.!?？")


def _clean_task_title(title: str) -> str:
    cleaned = re.sub(r"^[\-\*\d\.\)\s|]+", "", title or "")
    cleaned = re.sub(r"\s+", " ", cleaned.replace("\t", " ").replace("|", " "))
    cleaned = re.split(r"(?:后续跟踪|后续追踪|这个计划|这个版本|方便后续|是否|要不要|怎么样)", cleaned, maxsplit=1)[0]
    return cleaned.strip(" ：:，,；;。.-")


def _build_task(title: str, index: int) -> Optional[dict]:
    title = _clean_task_title(title)
    if len(title) < 2:
        return None
    return {
        "title": title[:255],
        "taskType": "practice" if any(word in title for word in ("项目", "实战", "整合", "实践", "demo", "代码")) else "learning",
        "status": "pending",
        "priority": index,
        "sortOrder": index,
    }


def _extract_stage_tasks_from_lines(message: str) -> list[dict]:
    tasks = []
    lines = [line.strip() for line in (message or "").splitlines()]
    for line in lines:
        if not line or set(line) <= {"-", "|", " "}:
            continue
        if any(header in line for header in ("周次", "日期", "任务", "产出")) and not STRUCTURED_PLAN_STAGE_PATTERN.search(line):
            continue
        matches = list(STRUCTURED_PLAN_STAGE_PATTERN.finditer(line))
        if not matches:
            continue
        if len(matches) == 1 and any(label in line for label in ("总体计划", "本周计划", "阶段计划")):
            continue
        for index, match in enumerate(matches):
            next_start = matches[index + 1].start() if index + 1 < len(matches) else len(line)
            marker = match.group(1)
            marker = marker.upper() if marker.lower().startswith("w") else re.sub(r"\s+", " ", marker)
            detail = line[match.end():next_start]
            detail = re.sub(r"^\s*[|:：\s-]*", "", detail)
            detail = re.sub(r"^\d{1,2}\s*[/-]\s*\d{1,2}\s*(?:[-~至到—–]\s*\d{1,2}\s*[/-]\s*\d{1,2})?\s*", "", detail)
            task = _build_task(f"{marker} {detail}", len(tasks) + 1)
            if task:
                tasks.append(task)
    return tasks[:12]


def _extract_daily_tasks_from_lines(message: str) -> list[dict]:
    tasks = []
    lines = [line.strip() for line in (message or "").splitlines()]
    for line in lines:
        match = re.match(r"^(周[一二三四五六日天]|星期[一二三四五六日天])\s*(?:\d{1,2}\s*[/-]\s*\d{1,2})?\s*(.+)$", line)
        if not match:
            continue
        task = _build_task(f"{match.group(1)} {match.group(2)}", len(tasks) + 1)
        if task:
            tasks.append(task)
    return tasks[:12]


def _extract_stage_tasks(message: str) -> list[dict]:
    line_tasks = _extract_stage_tasks_from_lines(message)
    if line_tasks:
        return line_tasks

    matches = list(STRUCTURED_PLAN_STAGE_PATTERN.finditer(message))
    tasks = []
    for index, match in enumerate(matches):
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(message)
        marker = match.group(1).upper() if match.group(1).lower().startswith("w") else match.group(1)
        raw_detail = message[match.end():next_start]
        detail = re.split(r"[。.!?？\n]|本周计划|总体计划|穿插|后端主攻|产出|月份|这个版本|方便|是否|要不要|怎么样", raw_detail, maxsplit=1)[0]
        detail = detail.strip(" ：:，,；;。.")
        if not detail:
            continue
        task = _build_task(f"{marker} {detail}", len(tasks) + 1)
        if task:
            tasks.append(task)
    return tasks[:12]


def _extract_inline_task_list(message: str) -> list[dict]:
    blocked_words = (
        "每天", "每周", "接下来", "未来", "后续", "方便", "跟踪", "追踪", "版本",
        "计划", "目标", "怎么样", "是否", "要不要", "确认",
    )
    clauses = re.split(r"[，,；;\n。.!?？]", message)
    tasks = []
    for clause in clauses:
        text = clause.strip(" ：:，,；;。.")
        if "、" not in text:
            continue
        if any(word in text for word in blocked_words):
            continue
        parts = [part.strip(" ：:，,；;。.") for part in text.split("、")]
        parts = [part for part in parts if 2 <= len(part) <= 60]
        if len(parts) < 2:
            continue
        for part in parts:
            tasks.append({
                "title": part[:255],
                "taskType": "practice" if any(word in part for word in ("项目", "实战", "整合", "实践")) else "learning",
                "status": "pending",
                "priority": len(tasks) + 1,
                "sortOrder": len(tasks) + 1,
            })
    return tasks[:12]


def _extract_plan_tasks(message: str) -> list[dict]:
    stage_tasks = _extract_stage_tasks(message)
    if stage_tasks:
        return stage_tasks
    daily_tasks = _extract_daily_tasks_from_lines(message)
    if daily_tasks:
        return daily_tasks
    return _extract_inline_task_list(message)


def _extract_weekly_minutes(message: str) -> int:
    weekly_match = WEEKLY_HOURS_PATTERN.search(message)
    if weekly_match:
        return int(float(weekly_match.group(1)) * 60)

    daily_match = DAILY_HOURS_PATTERN.search(message)
    if not daily_match:
        return 0
    days = 5 if "周中" in message or "工作日" in message else 7
    return int(float(daily_match.group(1)) * 60 * days)


def _fallback_has_structured_plan(
    message: str,
    tasks: list[dict],
    start_date: Optional[str],
    end_date: Optional[str],
) -> bool:
    has_time = bool(start_date and end_date) or bool(_extract_relative_period_label(message))
    has_frequency = DAILY_HOURS_PATTERN.search(message) is not None or WEEKLY_HOURS_PATTERN.search(message) is not None
    has_tasks = len(tasks) > 0
    has_plan_shape = _contains_any(message, TRACKABLE_CONTEXT_KEYWORDS) or _contains_any(message, ASSISTANT_PLAN_OUTPUT_KEYWORDS)
    return has_tasks and (has_time or has_frequency or has_plan_shape)


def _assistant_has_structured_plan(message: str) -> bool:
    normalized = _normalize_for_parse(message)
    start_date, end_date = _extract_iso_date_range(normalized)
    tasks = _extract_plan_tasks(message)
    return _fallback_has_structured_plan(normalized, tasks, start_date, end_date)


def _extract_goal_match_tokens(text: str) -> set[str]:
    tokens = set()
    for token in ("秋招", "春招", "后端", "前端", "面试", "Go", "Gin", "MySQL", "Agent", "LangGraph"):
        if token in text:
            tokens.add(token.lower())
    return tokens


def _backend_get_with_token(path: str, token: str) -> Union[dict, list]:
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    try:
        resp = httpx.get(f"{settings.backend_url}{path}", headers=headers, timeout=10)
    except httpx.HTTPError as exc:
        return {"error": str(exc)}
    if resp.status_code != 200:
        return {"error": f"Backend returned {resp.status_code}: {resp.text}"}
    data = resp.json()
    return data.get("data", data)


def _backend_post_with_token(path: str, body: dict, token: str) -> dict:
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    try:
        resp = httpx.post(f"{settings.backend_url}{path}", headers=headers, json=body, timeout=10)
    except httpx.HTTPError as exc:
        return {"error": str(exc)}
    if resp.status_code not in (200, 201):
        return {"error": f"Backend returned {resp.status_code}: {resp.text}"}
    data = resp.json()
    return data.get("data", data)


def _find_related_goal_id(message: str, goal_title: str, token: str) -> int:
    goals = _backend_get_with_token("/api/private/learning/goals", token)
    if not isinstance(goals, list):
        return 0

    signal_text = f"{message} {goal_title}"
    signal_tokens = _extract_goal_match_tokens(signal_text)
    active_goals = [
        goal for goal in goals
        if goal.get("status") in {"active", "in_progress", "not_started", "pending"}
    ] or goals

    best_goal_id = 0
    best_score = 0
    for goal in active_goals:
        title = str(goal.get("title") or "")
        description = str(goal.get("description") or "")
        goal_tokens = _extract_goal_match_tokens(f"{title} {description}")
        score = len(signal_tokens & goal_tokens)
        if goal_title and (goal_title in title or title in goal_title):
            score += 3
        if score > best_score:
            try:
                best_goal_id = int(goal.get("id") or 0)
            except (TypeError, ValueError):
                best_goal_id = 0
            best_score = score

    if best_score > 0:
        return best_goal_id
    if len(active_goals) == 1:
        try:
            return int(active_goals[0].get("id") or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def _should_attempt_fallback_suggestions(user_message: str, assistant_text: str, candidate_text: str) -> bool:
    if _allows_write_tools(user_message):
        return True
    if _looks_like_plan_request(user_message) and _assistant_has_structured_plan(assistant_text):
        return True
    if _contains_any(user_message, WRITE_INTENT_KEYWORDS) and _assistant_has_structured_plan(candidate_text):
        return True
    return False


def _references_prior_plan(message: str) -> bool:
    normalized = (message or "").strip()
    compact = normalized.replace(" ", "").replace("\u3000", "")
    reference_keywords = (
        "这个",
        "上面",
        "上面的",
        "刚才",
        "前面",
        "前面的",
        "上一版",
        "这个计划",
        "这份计划",
        "按这个",
        "保存这个",
        "确认这个",
        "记下这个",
    )
    return any(keyword in normalized or keyword in compact for keyword in reference_keywords)


def _fallback_candidate_text(message: str, assistant_text: str, history_text: str) -> str:
    parts = []
    if history_text and _references_prior_plan(message) and not _assistant_has_structured_plan(assistant_text):
        parts.append(history_text)
    parts.extend(part for part in (message, assistant_text) if part and part.strip())
    return "\n".join(parts)


def _build_fallback_suggestion_bodies(
    message: str,
    conversation_id: int,
    source_message_id: int,
    token: str,
    assistant_text: str = "",
    history_text: str = "",
) -> list[dict]:
    candidate_text = _fallback_candidate_text(message, assistant_text, history_text)
    normalized = _normalize_for_parse(candidate_text)
    if not _should_attempt_fallback_suggestions(message, assistant_text, normalized):
        return []

    start_date, end_date = _extract_iso_date_range(normalized)
    tasks = _extract_plan_tasks(candidate_text)
    if not _fallback_has_structured_plan(normalized, tasks, start_date, end_date):
        return []

    weekly_minutes = _extract_weekly_minutes(normalized)
    if weekly_minutes > 0:
        for task in tasks:
            task["estimatedMinutes"] = weekly_minutes

    goal_title = _extract_goal_title(normalized)
    related_goal_id = _find_related_goal_id(normalized, goal_title, token)
    suggestions = []
    reason = "本轮对话已形成可跟踪的目标/计划结构，但 Agent 未成功创建待确认卡片，系统按通用规则生成 pending 建议。"

    if goal_title and _contains_any(normalized, GOAL_SIGNAL_KEYWORDS):
        goal_payload = {
            "target": "learning_goal",
            "updateType": "goal_update",
            "goal": {
                "title": goal_title,
                "description": normalized[:500],
                "goalType": "interview" if any(word in normalized for word in ("秋招", "春招", "面试", "岗位")) else "skill",
                "priority": 1,
                "status": "active",
            },
        }
        if end_date:
            goal_payload["goal"]["deadline"] = end_date
        goal_body = {
            "suggestionType": "goal_update",
            "title": f"更新学习目标：{goal_title}",
            "description": "确认后会新增或更新学习目标，不会写入学习画像偏好字段。",
            "payload": goal_payload,
            "reason": reason,
            "sourceConversationId": conversation_id,
            "sourceMessageId": source_message_id,
        }
        if related_goal_id:
            goal_body["goalId"] = related_goal_id
        suggestions.append(goal_body)

    plan_label = _extract_relative_period_label(normalized)
    plan_title_base = goal_title or "阶段学习"
    plan_title = f"{plan_title_base} {plan_label}计划" if plan_label else f"{plan_title_base}计划"
    plan_payload = {
        "target": "learning_plan",
        "updateType": "plan_update",
        "plan": {
            "title": plan_title[:255],
            "description": normalized[:1000],
            "source": "ai_generated",
            "status": "draft",
        },
        "tasks": tasks,
    }
    if related_goal_id:
        plan_payload["plan"]["goalId"] = related_goal_id
    if start_date:
        plan_payload["plan"]["startDate"] = start_date
    if end_date:
        plan_payload["plan"]["endDate"] = end_date
    plan_body = {
        "suggestionType": "plan_update",
        "title": f"新增学习计划：{plan_title[:80]}",
        "description": "确认后会创建学习计划和关联任务，不会把短期安排写入学习画像。",
        "payload": plan_payload,
        "reason": reason,
        "sourceConversationId": conversation_id,
        "sourceMessageId": source_message_id,
    }
    if related_goal_id:
        plan_body["goalId"] = related_goal_id
    suggestions.append(plan_body)
    return suggestions


def _extract_created_suggestion_types(messages: list) -> set[str]:
    created_types = set()
    for msg in messages:
        if not isinstance(msg, ToolMessage) or msg.name != "propose_context_suggestion":
            continue
        try:
            result = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(result, dict) or "error" in result:
            continue
        suggestion_type = result.get("suggestionType")
        if isinstance(suggestion_type, str) and suggestion_type:
            created_types.add(suggestion_type)
    return created_types


def _create_fallback_suggestions(
    message: str,
    conversation_id: int,
    source_message_id: int,
    token: str,
    existing_types: set[str],
    assistant_text: str = "",
    history_text: str = "",
) -> list[dict]:
    bodies = _build_fallback_suggestion_bodies(
        message,
        conversation_id,
        source_message_id,
        token,
        assistant_text=assistant_text,
        history_text=history_text,
    )
    created = []
    for body in bodies:
        suggestion_type = body.get("suggestionType")
        if not isinstance(suggestion_type, str) or not suggestion_type:
            continue
        if suggestion_type in existing_types:
            continue
        result = _backend_post_with_token("/api/private/learning/knowledge/suggestions", body, token)
        if not (isinstance(result, dict) and "error" in result):
            existing_types.add(suggestion_type)
        elif "相同建议已存在" in str(result.get("error", "")):
            existing_types.add(suggestion_type)
        created.append({"suggestionType": suggestion_type, "result": result})
    return created


def _normalize_message_content(content) -> str:
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False)


def _message_text(message) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts).strip()
    return str(content).strip()


def _jsonable_tool_result(value):
    if isinstance(value, ToolMessage):
        try:
            return json.loads(value.content)
        except (json.JSONDecodeError, TypeError):
            return value.content
    if hasattr(value, "model_dump"):
        try:
            return _jsonable_tool_result(value.model_dump())
        except TypeError:
            pass
    if isinstance(value, dict):
        return {str(key): _jsonable_tool_result(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable_tool_result(item) for item in value]
    if isinstance(value, (dict, list, str, int, float, bool)) or value is None:
        return value
    content = getattr(value, "content", None)
    if content is not None:
        try:
            return json.loads(content) if isinstance(content, str) else content
        except (json.JSONDecodeError, TypeError):
            return content
    return str(value)


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _chunk_text(chunk) -> str:
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _extract_total_tokens(value) -> int:
    usage = getattr(value, "usage_metadata", None)
    if not isinstance(usage, dict):
        response_metadata = getattr(value, "response_metadata", None)
        if isinstance(response_metadata, dict):
            usage = response_metadata.get("token_usage") or response_metadata.get("usage")
    if not isinstance(usage, dict) and isinstance(value, dict):
        usage = value.get("usage_metadata") or value.get("token_usage") or value.get("usage")
    if not isinstance(usage, dict):
        return 0

    for key in ("total_tokens", "totalTokens", "total"):
        if usage.get(key) is None:
            continue
        try:
            return int(usage.get(key))
        except (TypeError, ValueError):
            return 0
    try:
        input_tokens = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
    except (TypeError, ValueError):
        return 0
    return input_tokens + output_tokens


def _conversation_metadata(conv: AgentConversation) -> dict:
    if isinstance(conv.metadata_, dict):
        return dict(conv.metadata_)
    return {}


def _load_visible_chat_records(db, conversation_id: int, limit: Optional[int] = None):
    query = (
        db.query(AgentMessage)
        .filter(
            AgentMessage.conversation_id == conversation_id,
            AgentMessage.role.in_(VISIBLE_CHAT_ROLES),
        )
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
    )
    if limit:
        query = query.limit(limit)
    records = query.all()
    return list(reversed(records))


def _records_to_langchain_messages(records) -> list:
    messages = []
    for record in records:
        content = (record.content or "").strip()
        if not content:
            continue
        if record.role == "user":
            messages.append(HumanMessage(content=content))
        elif record.role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


def _format_records_for_summary(records) -> str:
    lines = []
    for record in records:
        role = "用户" if record.role == "user" else "AI教练"
        content = (record.content or "").strip()
        if not content:
            continue
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


def _generate_conversation_summary(existing_summary: str, records) -> str:
    transcript = _format_records_for_summary(records)
    if not transcript:
        return existing_summary

    prompt = (
        f"已有摘要：\n{existing_summary or '无'}\n\n"
        f"新增历史对话：\n{transcript}\n\n"
        "请输出合并后的会话摘要。"
    )
    response = get_llm().invoke([
        SystemMessage(content=SUMMARY_SYSTEM_PROMPT),
        HumanMessage(content=prompt),
    ])
    return _message_text(response)[:2000]


def _update_conversation_summary_if_needed(db, conv: AgentConversation) -> str:
    metadata = _conversation_metadata(conv)
    existing_summary = str(metadata.get("summary") or "").strip()
    try:
        summarized_until = int(metadata.get("summarySourceMessageId") or 0)
    except (TypeError, ValueError):
        summarized_until = 0

    records = _load_visible_chat_records(db, conv.id, SUMMARY_SOURCE_LIMIT)
    if len(records) <= CHAT_HISTORY_LIMIT:
        return existing_summary

    older_records = records[:-CHAT_HISTORY_LIMIT]
    if not older_records:
        return existing_summary

    latest_older_id = int(older_records[-1].id)
    if summarized_until >= latest_older_id:
        return existing_summary

    records_to_summarize = [record for record in older_records if int(record.id) > summarized_until]
    if not records_to_summarize:
        return existing_summary

    try:
        summary = _generate_conversation_summary(existing_summary, records_to_summarize)
    except Exception:
        return existing_summary
    if not summary:
        return existing_summary

    next_metadata = {
        **metadata,
        "summary": summary,
        "summaryUpdatedAt": datetime.utcnow().isoformat(),
        "summarySourceMessageId": latest_older_id,
    }
    conv.metadata_ = next_metadata
    db.commit()
    return summary


def _build_agent_messages(summary: str, history_messages: list, current_message: str) -> list:
    messages = []
    if summary:
        messages.append(SystemMessage(content=f"当前会话更早内容摘要：\n{summary}"))
    messages.extend(history_messages)
    messages.append(HumanMessage(content=current_message))
    return messages


def _owner_id_from_user(user) -> int:
    try:
        return int(user.get("id") or 1)
    except (TypeError, ValueError):
        return 1


def _ensure_owned_conversation(db, conversation_id: int, owner_id: int) -> AgentConversation:
    conv = db.query(AgentConversation).filter(AgentConversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    try:
        conversation_owner_id = int(conv.owner_id)
    except (TypeError, ValueError):
        conversation_owner_id = 0

    if conversation_owner_id != owner_id:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return conv


def _load_recent_chat_history(db, conversation_id: int, limit: int = CHAT_HISTORY_LIMIT):
    return _records_to_langchain_messages(_load_visible_chat_records(db, conversation_id, limit))


def _save_message(db, conversation_id: int, role: str, content, tool_calls=None, tool_call_id=None, tokens_used=0):
    content_text = _normalize_message_content(content)
    tool_calls_data = None if tool_calls is None else tool_calls

    msg = AgentMessage(
        conversation_id=conversation_id,
        role=role,
        content=content_text,
        tool_calls=tool_calls_data,
        tool_call_id=tool_call_id,
        tokens_used=tokens_used,
        created_at=datetime.utcnow(),
    )
    db.add(msg)
    db.commit()
    return msg


def _load_recent_chat_history_before_message(
    db,
    conversation_id: int,
    before_message_id: int,
    limit: int = CHAT_HISTORY_LIMIT,
):
    records = (
        db.query(AgentMessage)
        .filter(
            AgentMessage.conversation_id == conversation_id,
            AgentMessage.id < before_message_id,
            AgentMessage.role.in_(VISIBLE_CHAT_ROLES),
        )
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(limit)
        .all()
    )
    return _records_to_langchain_messages(list(reversed(records)))


def _new_run_id() -> str:
    return f"run_{uuid4().hex}"


def _coerce_stream_payload(payload) -> dict:
    if isinstance(payload, dict):
        return dict(payload)
    if isinstance(payload, str):
        try:
            parsed = json.loads(payload)
        except (json.JSONDecodeError, TypeError):
            return {"content": payload}
        if isinstance(parsed, dict):
            return dict(parsed)
    return {"content": _jsonable_tool_result(payload)}


def _stream_payload_from_row(row: AgentStreamEvent) -> dict:
    payload = _coerce_stream_payload(row.payload)
    payload.setdefault("type", row.event_type)
    payload.setdefault("run_id", row.run_id)
    payload.setdefault("seq", int(row.seq))
    return payload


def _sse_stream_event(event_type: str, payload: dict) -> str:
    run_id = str(payload.get("run_id") or "")
    seq = str(payload.get("seq") or "")
    data = json.dumps(payload, ensure_ascii=False)
    return f"id: {run_id}:{seq}\nevent: {event_type}\ndata: {data}\n\n"


async def _register_active_stream_run(run: ActiveStreamRun):
    async with _active_stream_runs_lock:
        _active_stream_runs[run.run_id] = run


async def _get_active_stream_run(run_id: str) -> Optional[ActiveStreamRun]:
    async with _active_stream_runs_lock:
        return _active_stream_runs.get(run_id)


async def _remove_active_stream_run(run_id: str):
    async with _active_stream_runs_lock:
        _active_stream_runs.pop(run_id, None)


async def _add_stream_subscriber(run_id: str) -> tuple[Optional[ActiveStreamRun], Optional[asyncio.Queue]]:
    run = await _get_active_stream_run(run_id)
    if run is None:
        return None, None

    queue = asyncio.Queue()
    async with run.lock:
        run.subscribers.append(queue)
    return run, queue


async def _remove_stream_subscriber(run_id: str, queue: asyncio.Queue):
    run = await _get_active_stream_run(run_id)
    if run is None:
        return
    async with run.lock:
        with suppress(ValueError):
            run.subscribers.remove(queue)


def _load_stream_events(db, run_id: str, owner_id: int, after_seq: int = 0) -> list[AgentStreamEvent]:
    return (
        db.query(AgentStreamEvent)
        .filter(
            AgentStreamEvent.run_id == run_id,
            AgentStreamEvent.owner_id == owner_id,
            AgentStreamEvent.seq > after_seq,
        )
        .order_by(AgentStreamEvent.seq.asc())
        .all()
    )


def _ensure_stream_run_visible(db, run_id: str, owner_id: int):
    event = (
        db.query(AgentStreamEvent)
        .filter(
            AgentStreamEvent.run_id == run_id,
            AgentStreamEvent.owner_id == owner_id,
        )
        .order_by(AgentStreamEvent.seq.asc())
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Run not found")


async def _publish_stream_event(
    db,
    run: ActiveStreamRun,
    event_type: str,
    payload: dict,
) -> dict:
    async with run.lock:
        seq = run.next_seq
        run.next_seq += 1
        event_payload = {
            **payload,
            "type": event_type,
            "run_id": run.run_id,
            "seq": seq,
        }
        row = AgentStreamEvent(
            run_id=run.run_id,
            conversation_id=run.conversation_id,
            owner_id=run.owner_id,
            seq=seq,
            event_type=event_type,
            payload=event_payload,
            created_at=datetime.utcnow(),
        )
        db.add(row)
        db.commit()
        subscribers = list(run.subscribers)
        if event_type in STREAM_TERMINAL_EVENTS:
            run.done = True

    event = {"event_type": event_type, "payload": event_payload}
    for queue in subscribers:
        queue.put_nowait(event)

    if event_type in STREAM_TERMINAL_EVENTS:
        await _remove_active_stream_run(run.run_id)

    return event_payload


async def _emit_orphan_stream_error(run_id: str, next_seq: int) -> str:
    payload = {
        "type": "error",
        "run_id": run_id,
        "seq": next_seq,
        "content": "Agent run 已不在当前进程中，无法继续执行；已回放可用事件。",
        "retryable": False,
    }
    return _sse_stream_event("error", payload)


async def _stream_run_events(run_id: str, owner_id: int, after_seq: int = 0):
    db = SessionLocal()
    registered_queue = None
    last_seq = after_seq
    try:
        _, registered_queue = await _add_stream_subscriber(run_id)
        rows = _load_stream_events(db, run_id, owner_id, after_seq)
        terminal_seen = False

        for row in rows:
            payload = _stream_payload_from_row(row)
            last_seq = max(last_seq, int(payload.get("seq") or row.seq or 0))
            yield _sse_stream_event(row.event_type, payload)
            if row.event_type in STREAM_TERMINAL_EVENTS:
                terminal_seen = True

        if terminal_seen:
            return

        if not rows:
            last_event = (
                db.query(AgentStreamEvent)
                .filter(
                    AgentStreamEvent.run_id == run_id,
                    AgentStreamEvent.owner_id == owner_id,
                    AgentStreamEvent.seq <= after_seq,
                )
                .order_by(AgentStreamEvent.seq.desc())
                .first()
            )
            if last_event is not None and last_event.event_type in STREAM_TERMINAL_EVENTS:
                return

        active_run = await _get_active_stream_run(run_id)
        if active_run is None or registered_queue is None:
            yield await _emit_orphan_stream_error(run_id, last_seq + 1)
            return

        while True:
            try:
                event = await asyncio.wait_for(registered_queue.get(), timeout=STREAM_KEEPALIVE_SECONDS)
            except asyncio.TimeoutError:
                active_run = await _get_active_stream_run(run_id)
                if active_run is None:
                    db.rollback()
                    late_rows = _load_stream_events(db, run_id, owner_id, last_seq)
                    if late_rows:
                        for row in late_rows:
                            payload = _stream_payload_from_row(row)
                            last_seq = max(last_seq, int(payload.get("seq") or row.seq or 0))
                            yield _sse_stream_event(row.event_type, payload)
                            if row.event_type in STREAM_TERMINAL_EVENTS:
                                return
                    yield await _emit_orphan_stream_error(run_id, last_seq + 1)
                    return
                yield ": keepalive\n\n"
                continue

            payload = event.get("payload") or {}
            seq = int(payload.get("seq") or 0)
            if seq <= last_seq:
                continue

            event_type = str(event.get("event_type") or payload.get("type") or "")
            last_seq = seq
            yield _sse_stream_event(event_type, payload)
            if event_type in STREAM_TERMINAL_EVENTS:
                return
    finally:
        if registered_queue is not None:
            await _remove_stream_subscriber(run_id, registered_queue)
        db.close()


def _after_seq_from_last_event_id(last_event_id: str, run_id: str) -> int:
    value = (last_event_id or "").strip()
    if not value:
        return 0

    if ":" in value:
        event_run_id, _, seq_text = value.rpartition(":")
        if event_run_id and event_run_id != run_id:
            return 0
    else:
        seq_text = value

    try:
        return max(int(seq_text), 0)
    except (TypeError, ValueError):
        return 0


async def _prepare_chat_run(
    owner_id: int,
    token: str,
    requested_conversation_id: Optional[int],
    request_message: str,
) -> tuple[str, int, int]:
    db = SessionLocal()
    run = None
    try:
        if requested_conversation_id:
            conv = _ensure_owned_conversation(db, requested_conversation_id, owner_id)
        else:
            conv = AgentConversation(
                owner_id=owner_id,
                title=request_message[:50],
                status="active",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            db.add(conv)
            db.commit()
            db.refresh(conv)

        user_message = _save_message(db, int(conv.id), "user", request_message)
        run_id = _new_run_id()
        run = ActiveStreamRun(run_id=run_id, conversation_id=int(conv.id), owner_id=owner_id)
        await _register_active_stream_run(run)
        await _publish_stream_event(
            db,
            run,
            "run_started",
            {
                "conversation_id": int(conv.id),
                "user_message_id": int(user_message.id),
            },
        )
        run.task = asyncio.create_task(
            _execute_chat_run(
                run_id=run_id,
                owner_id=owner_id,
                token=token,
                conversation_id=int(conv.id),
                user_message_id=int(user_message.id),
                request_message=request_message,
            )
        )
        return run_id, int(conv.id), int(user_message.id)
    except Exception:
        db.rollback()
        if run is not None:
            await _remove_active_stream_run(run.run_id)
        raise
    finally:
        db.close()


async def _execute_chat_run(
    run_id: str,
    owner_id: int,
    token: str,
    conversation_id: int,
    user_message_id: int,
    request_message: str,
):
    db = SessionLocal()
    terminal_sent = False
    try:
        set_request_token(token)
        run = await _get_active_stream_run(run_id)
        if run is None:
            return

        conv = _ensure_owned_conversation(db, conversation_id, owner_id)
        summary = _update_conversation_summary_if_needed(db, conv)
        history_messages = _load_recent_chat_history_before_message(db, conversation_id, user_message_id)

        agent = get_agent()
        messages = _build_agent_messages(summary, history_messages, request_message)
        allow_write_tools = _allows_write_tools(request_message)
        initial_state = {"messages": messages, "owner_id": owner_id, "allow_write_tools": allow_write_tools}
        thread_id = f"{conversation_id}:{user_message_id}"
        config = {"configurable": {"thread_id": thread_id}}
        history_text_parts = []
        if summary:
            history_text_parts.append(summary)
        history_text_parts.extend(
            _normalize_message_content(getattr(msg, "content", ""))
            for msg in history_messages[-6:]
        )
        history_text = "\n".join(part for part in history_text_parts if part)
        streamed_text_parts = []
        total_tokens = 0

        async for event in agent.astream_events(initial_state, config=config, version="v2"):
            event_type = event.get("event")
            data = event.get("data") or {}

            if event_type == "on_chat_model_stream":
                text = _chunk_text(data.get("chunk"))
                if not text:
                    continue
                streamed_text_parts.append(text)
                await _publish_stream_event(db, run, "token", {"content": text})
            elif event_type == "on_tool_start":
                await _publish_stream_event(
                    db,
                    run,
                    "tool_call",
                    {
                        "name": event.get("name") or "",
                        "args": _jsonable_tool_result(data.get("input")),
                        "id": event.get("run_id") or "",
                    },
                )
            elif event_type == "on_tool_end":
                await _publish_stream_event(
                    db,
                    run,
                    "tool_result",
                    {
                        "name": event.get("name") or "",
                        "result": _jsonable_tool_result(data.get("output")),
                    },
                )
            elif event_type == "on_chat_model_end":
                total_tokens += _extract_total_tokens(data.get("output"))

        snapshot = await agent.aget_state(config)
        final_messages = (getattr(snapshot, "values", {}) or {}).get("messages", [])
        new_messages = list(final_messages[len(messages):])
        last_ai_msg = None

        for msg in new_messages:
            if isinstance(msg, ToolMessage):
                _save_message(db, conversation_id, "tool", msg.content, tool_call_id=msg.tool_call_id)
            elif isinstance(msg, AIMessage):
                last_ai_msg = msg

        if last_ai_msg is None:
            raise RuntimeError("Agent did not return an assistant message")

        assistant_content = _message_text(last_ai_msg) or "".join(streamed_text_parts)
        created_suggestion_types = _extract_created_suggestion_types(new_messages)
        fallback_results = _create_fallback_suggestions(
            request_message,
            conversation_id,
            user_message_id,
            token,
            created_suggestion_types,
            assistant_text=assistant_content,
            history_text=history_text,
        )
        if fallback_results:
            await _publish_stream_event(
                db,
                run,
                "tool_call",
                {
                    "name": "fallback_context_suggestions",
                    "args": {"sourceMessageId": user_message_id},
                    "id": f"fallback-{user_message_id}",
                },
            )
            await _publish_stream_event(
                db,
                run,
                "tool_result",
                {
                    "name": "fallback_context_suggestions",
                    "result": fallback_results,
                },
            )

        tool_calls = getattr(last_ai_msg, "tool_calls", None) or None
        tc_data = None
        if tool_calls:
            tc_data = [
                {"name": tc["name"], "args": tc.get("args", {}), "id": tc.get("id", "")}
                for tc in tool_calls
            ]
        _save_message(db, conversation_id, "assistant", assistant_content, tool_calls=tc_data, tokens_used=total_tokens)

        conv.updated_at = datetime.utcnow()
        db.commit()

        await _publish_stream_event(
            db,
            run,
            "done",
            {"conversation_id": conversation_id, "tokens_used": total_tokens},
        )
        terminal_sent = True
    except Exception as exc:
        db.rollback()
        run = await _get_active_stream_run(run_id)
        if run is not None:
            with suppress(Exception):
                await _publish_stream_event(
                    db,
                    run,
                    "error",
                    {"content": str(exc), "retryable": False},
                )
                terminal_sent = True
    finally:
        clear_request_token()
        db.close()
        if not terminal_sent:
            await _remove_active_stream_run(run_id)


@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    """Start a resumable Learning Coach Agent run and stream its events."""
    if not body.message:
        raise HTTPException(status_code=400, detail="message is required")

    user = await verify_token(request)
    owner_id = _owner_id_from_user(user)
    token = get_token_from_request(request)
    run_id, _, _ = await _prepare_chat_run(owner_id, token, body.conversation_id, body.message)

    return StreamingResponse(
        _stream_run_events(run_id, owner_id, after_seq=0),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/runs/{run_id}/events")
async def resume_chat_run_events(
    run_id: str,
    request: Request,
    after_seq: Optional[int] = Query(default=None, ge=0),
):
    """Replay and continue a resumable chat run event stream."""
    user = await verify_token(request)
    owner_id = _owner_id_from_user(user)
    resolved_after_seq = after_seq
    if resolved_after_seq is None:
        resolved_after_seq = _after_seq_from_last_event_id(request.headers.get("last-event-id", ""), run_id)

    db = SessionLocal()
    try:
        _ensure_stream_run_visible(db, run_id, owner_id)
    finally:
        db.close()

    return StreamingResponse(
        _stream_run_events(run_id, owner_id, after_seq=resolved_after_seq),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/chat/history/{conversation_id}", response_model=ChatHistoryResponse)
async def get_chat_history(
    conversation_id: int,
    request: Request,
    limit: int = Query(default=100, ge=1, le=100),
    before_id: Optional[int] = Query(default=None, ge=1),
):
    """Get paginated chat history for a conversation."""
    user = await verify_token(request)
    owner_id = _owner_id_from_user(user)

    db = SessionLocal()
    try:
        _ensure_owned_conversation(db, conversation_id, owner_id)
        query = db.query(AgentMessage).filter(
            AgentMessage.conversation_id == conversation_id,
            AgentMessage.role.in_(VISIBLE_CHAT_ROLES),
        )

        if before_id is not None:
            query = query.filter(AgentMessage.id < before_id)

        messages = (
            query.order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
            .limit(limit)
            .all()
        )

        messages = list(reversed(messages))
        next_before_id = messages[0].id if messages else None

        has_more = False
        if messages:
            oldest_message_id = messages[0].id
            has_more = (
                db.query(AgentMessage)
                .filter(
                    AgentMessage.conversation_id == conversation_id,
                    AgentMessage.role.in_(VISIBLE_CHAT_ROLES),
                    AgentMessage.id < oldest_message_id,
                )
                .first()
                is not None
            )

        return {
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "toolCalls": m.tool_calls,
                    "createdAt": m.created_at.isoformat() if m.created_at else "",
                }
                for m in messages
            ],
            "hasMore": has_more,
            "nextBeforeId": next_before_id,
        }
    finally:
        db.close()
