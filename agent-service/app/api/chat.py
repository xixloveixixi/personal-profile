"""Chat API Router - Streaming chat endpoint with persistence."""

import json
import asyncio
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage

from app.models.schemas import ChatRequest, ChatHistoryResponse
from app.agents.learning_coach import get_agent
from app.auth import verify_token, get_token_from_request
from app.db.session import SessionLocal
from app.db.models import AgentConversation, AgentMessage
from app.tools.learning import set_request_token

router = APIRouter()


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
