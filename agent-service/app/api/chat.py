"""Chat API Router - Streaming chat endpoint with persistence."""

from __future__ import annotations

import json
import asyncio
import re
from datetime import datetime
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage

from app.models.schemas import ChatRequest, ChatHistoryResponse
from app.agents.learning_coach import get_agent
from app.auth import verify_token, get_token_from_request
from app.config import get_settings
from app.db.session import SessionLocal
from app.db.models import AgentConversation, AgentMessage
from app.tools.learning import set_request_token

router = APIRouter()
settings = get_settings()


CHAT_HISTORY_LIMIT = 20
VISIBLE_CHAT_ROLES = ("user", "assistant")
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
STRUCTURED_PLAN_STAGE_PATTERN = re.compile(
    r"(W\d+|第[一二三四五六七八九十0-9]+周|阶段[一二三四五六七八九十0-9]+)",
    re.IGNORECASE,
)
DATE_RANGE_PATTERN = re.compile(
    r"(\d{4})\s*[-年/]\s*(\d{1,2})\s*[-月/]\s*(\d{1,2})\s*日?"
    r"\s*(?:到|至|~|—|–)\s*"
    r"(?:(\d{4})\s*[-年/]\s*)?(\d{1,2})\s*[-月/]\s*(\d{1,2})\s*日?"
)
RELATIVE_PERIOD_PATTERN = re.compile(r"(?:接下来|未来|后续)\s*(\d+)\s*(天|周|个月|月)")
DAILY_HOURS_PATTERN = re.compile(r"每天\s*(\d+(?:\.\d+)?)\s*(?:小时|h|H)")
WEEKLY_HOURS_PATTERN = re.compile(r"每周\s*(\d+(?:\.\d+)?)\s*(?:小时|h|H)")
GOAL_TITLE_PATTERNS = (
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

    has_trackable_context = any(keyword in normalized or keyword in compact for keyword in TRACKABLE_CONTEXT_KEYWORDS)
    has_goal_signal = any(keyword in normalized or keyword in compact for keyword in GOAL_SIGNAL_KEYWORDS)
    has_plan_signal = any(keyword in normalized or keyword in compact for keyword in PLAN_SIGNAL_KEYWORDS)
    has_week_task_shape = "W1" in normalized and any(marker in normalized for marker in ("W2", "W3", "W4"))

    return has_trackable_context and (has_plan_signal or has_goal_signal or has_week_task_shape)


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    compact = text.replace(" ", "").replace("\u3000", "")
    return any(keyword in text or keyword in compact for keyword in keywords)


def _normalize_for_parse(message: str) -> str:
    return re.sub(r"\s+", " ", (message or "").strip())


def _extract_iso_date_range(message: str) -> tuple[str | None, str | None]:
    match = DATE_RANGE_PATTERN.search(message)
    if not match:
        return None, None

    start_year, start_month, start_day, end_year, end_month, end_day = match.groups()
    end_year = end_year or start_year
    try:
        start = f"{int(start_year):04d}-{int(start_month):02d}-{int(start_day):02d}"
        end = f"{int(end_year):04d}-{int(end_month):02d}-{int(end_day):02d}"
    except ValueError:
        return None, None
    return start, end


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
        title = match.group(1).strip(" ，。,.；;!?？")
        if 2 <= len(title) <= 40:
            return title
    return ""


def _extract_stage_tasks(message: str) -> list[dict]:
    matches = list(STRUCTURED_PLAN_STAGE_PATTERN.finditer(message))
    tasks = []
    for index, match in enumerate(matches):
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(message)
        marker = match.group(1).upper() if match.group(1).lower().startswith("w") else match.group(1)
        raw_detail = message[match.end():next_start]
        detail = re.split(r"[。.!?？\n]|这个版本|方便|是否|要不要|怎么样", raw_detail, maxsplit=1)[0]
        detail = detail.strip(" ：:，,；;。.")
        if not detail:
            continue
        title = f"{marker} {detail}"
        tasks.append({
            "title": title[:255],
            "taskType": "practice" if any(word in detail for word in ("项目", "实战", "整合", "实践")) else "learning",
            "status": "pending",
            "priority": index + 1,
            "sortOrder": index + 1,
        })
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


def _fallback_has_structured_plan(message: str, tasks: list[dict], start_date: str | None, end_date: str | None) -> bool:
    has_time = bool(start_date and end_date) or bool(_extract_relative_period_label(message))
    has_frequency = DAILY_HOURS_PATTERN.search(message) is not None or WEEKLY_HOURS_PATTERN.search(message) is not None
    has_tasks = len(tasks) > 0
    return has_tasks and (has_time or has_frequency or _contains_any(message, TRACKABLE_CONTEXT_KEYWORDS))


def _extract_goal_match_tokens(text: str) -> set[str]:
    tokens = set()
    for token in ("秋招", "春招", "后端", "前端", "面试", "Go", "Gin", "MySQL", "Agent", "LangGraph"):
        if token in text:
            tokens.add(token.lower())
    return tokens


def _backend_get_with_token(path: str, token: str) -> dict | list:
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


def _build_fallback_suggestion_bodies(message: str, conversation_id: int, source_message_id: int, token: str) -> list[dict]:
    normalized = _normalize_for_parse(message)
    if not _allows_write_tools(normalized):
        return []

    start_date, end_date = _extract_iso_date_range(normalized)
    tasks = _extract_plan_tasks(normalized)
    if not _fallback_has_structured_plan(normalized, tasks, start_date, end_date):
        return []

    weekly_minutes = _extract_weekly_minutes(normalized)
    if weekly_minutes > 0:
        for task in tasks:
            task["estimatedMinutes"] = weekly_minutes

    goal_title = _extract_goal_title(normalized)
    related_goal_id = _find_related_goal_id(normalized, goal_title, token)
    suggestions = []
    reason = "用户提供了可跟踪的目标/计划结构，但本轮 Agent 未创建待确认卡片，系统按高置信规则生成 pending 建议。"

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


def _create_fallback_suggestions(message: str, conversation_id: int, source_message_id: int, token: str, existing_types: set[str]) -> list[dict]:
    bodies = _build_fallback_suggestion_bodies(message, conversation_id, source_message_id, token)
    created = []
    for body in bodies:
        suggestion_type = body.get("suggestionType")
        if suggestion_type in existing_types:
            continue
        result = _backend_post_with_token("/api/private/learning/knowledge/suggestions", body, token)
        created.append({"suggestionType": suggestion_type, "result": result})
    return created


def _normalize_message_content(content) -> str:
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False)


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
    records = (
        db.query(AgentMessage)
        .filter(
            AgentMessage.conversation_id == conversation_id,
            AgentMessage.role.in_(VISIBLE_CHAT_ROLES),
        )
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(limit)
        .all()
    )

    messages = []
    for record in reversed(records):
        content = (record.content or "").strip()
        if not content:
            continue
        if record.role == "user":
            messages.append(HumanMessage(content=content))
        elif record.role == "assistant":
            messages.append(AIMessage(content=content))
    return messages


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


@router.post("/chat")
async def chat(request: Request, body: ChatRequest):
    """Streaming chat with Learning Coach Agent. Returns SSE stream."""
    if not body.message:
        raise HTTPException(status_code=400, detail="message is required")

    user = await verify_token(request)
    owner_id = _owner_id_from_user(user)
    token = get_token_from_request(request)
    set_request_token(token)

    db = SessionLocal()
    try:
        conversation_id = body.conversation_id
        if conversation_id:
            conv = _ensure_owned_conversation(db, conversation_id, owner_id)
        else:
            conv = AgentConversation(
                owner_id=owner_id,
                title=body.message[:50],
                status="active",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            db.add(conv)
            db.commit()
            db.refresh(conv)
            conversation_id = conv.id

        history_messages = _load_recent_chat_history(db, conversation_id)
        user_message = _save_message(db, conversation_id, "user", body.message)

        agent = get_agent()
        messages = history_messages + [HumanMessage(content=body.message)]
        allow_write_tools = _allows_write_tools(body.message)
        initial_state = {"messages": messages, "owner_id": owner_id, "allow_write_tools": allow_write_tools}
        thread_id = f"{conversation_id}:{user_message.id}"
        config = {"configurable": {"thread_id": thread_id}}

        async def event_stream():
            total_tokens = 0
            try:
                result = agent.invoke(initial_state, config=config)
                new_messages = result["messages"][len(messages):]
                last_ai_msg = None

                for msg in new_messages:
                    if isinstance(msg, AIMessage):
                        last_ai_msg = msg

                    if isinstance(msg, AIMessage) and hasattr(msg, "tool_calls") and msg.tool_calls:
                        for tc in msg.tool_calls:
                            yield f"data: {json.dumps({'type': 'tool_call', 'name': tc['name'], 'args': tc.get('args', {}), 'id': tc.get('id', '')}, ensure_ascii=False)}\n\n"
                    elif isinstance(msg, ToolMessage):
                        try:
                            result_data = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                        except (json.JSONDecodeError, TypeError):
                            result_data = msg.content
                        yield f"data: {json.dumps({'type': 'tool_result', 'name': msg.name or '', 'result': result_data}, ensure_ascii=False)}\n\n"
                        _save_message(db, conversation_id, "tool", msg.content, tool_call_id=msg.tool_call_id)
                    elif isinstance(msg, AIMessage) and msg.content:
                        content = msg.content
                        chunk_size = 12
                        for index in range(0, len(content), chunk_size):
                            chunk = content[index:index + chunk_size]
                            yield f"data: {json.dumps({'type': 'token', 'content': chunk}, ensure_ascii=False)}\n\n"
                            await asyncio.sleep(0.03)

                if last_ai_msg is None:
                    raise RuntimeError("Agent did not return an assistant message")

                created_suggestion_types = _extract_created_suggestion_types(new_messages)
                fallback_results = []
                if allow_write_tools:
                    fallback_results = _create_fallback_suggestions(
                        body.message,
                        conversation_id,
                        user_message.id,
                        token,
                        created_suggestion_types,
                    )
                    if fallback_results:
                        yield f"data: {json.dumps({'type': 'tool_call', 'name': 'fallback_context_suggestions', 'args': {'sourceMessageId': user_message.id}, 'id': f'fallback-{user_message.id}'}, ensure_ascii=False)}\n\n"
                        yield f"data: {json.dumps({'type': 'tool_result', 'name': 'fallback_context_suggestions', 'result': fallback_results}, ensure_ascii=False)}\n\n"

                assistant_content = last_ai_msg.content if hasattr(last_ai_msg, "content") else str(last_ai_msg)
                tc_data = None
                if hasattr(last_ai_msg, "tool_calls") and last_ai_msg.tool_calls:
                    tc_data = [{"name": tc["name"], "args": tc.get("args", {}), "id": tc.get("id", "")} for tc in last_ai_msg.tool_calls]
                _save_message(db, conversation_id, "assistant", assistant_content, tool_calls=tc_data, tokens_used=total_tokens)

                conv.updated_at = datetime.utcnow()
                db.commit()

                yield f"data: {json.dumps({'type': 'done', 'conversation_id': conversation_id, 'tokens_used': total_tokens})}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'content': str(e)})}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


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
