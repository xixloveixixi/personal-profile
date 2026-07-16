"""Learning Coach Tools - Read/write learning data via Go backend API."""

import json
from collections import Counter
from contextvars import ContextVar
from typing import Any

import httpx
from langchain_core.tools import tool

from app.config import get_settings

settings = get_settings()
BACKEND_URL = settings.backend_url

# Token to use for backend calls (set per request by the chat handler)
_request_token_var: ContextVar[str] = ContextVar("request_token", default="")


def set_request_token(token: str):
    """Set the token for the current request (pass-through from user)."""
    _request_token_var.set(token or "")


def clear_request_token():
    """Clear the request token for the current context."""
    _request_token_var.set("")


def _get_token() -> str:
    """Get auth token - prefer pass-through token, fallback to service login."""
    request_token = _request_token_var.get()
    if request_token:
        return request_token
    resp = httpx.post(
        f"{BACKEND_URL}/api/auth/login",
        json={"username": "owner", "password": "owner123"},
        timeout=10,
    )
    if resp.status_code != 200:
        return ""
    data = resp.json()
    return data.get("data", {}).get("accessToken", "")


# Cached fallback token
_cached_token: str = ""


def _ensure_token() -> str:
    global _cached_token
    request_token = _request_token_var.get()
    if request_token:
        return request_token
    if not _cached_token:
        _cached_token = _get_token()
    return _cached_token


def _headers() -> dict:
    token = _ensure_token()
    return {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}


def _backend_get(path: str) -> dict:
    """Sync GET request to Go backend with auth."""
    resp = httpx.get(f"{BACKEND_URL}{path}", headers=_headers(), timeout=10)
    if resp.status_code == 401:
        global _cached_token
        _cached_token = ""
        resp = httpx.get(f"{BACKEND_URL}{path}", headers=_headers(), timeout=10)
    if resp.status_code != 200:
        return {"error": f"Backend returned {resp.status_code}: {resp.text}"}
    data = resp.json()
    return data.get("data", data)


def _backend_post(path: str, body: dict) -> dict:
    """Sync POST request to Go backend with auth."""
    resp = httpx.post(f"{BACKEND_URL}{path}", headers=_headers(), json=body, timeout=10)
    if resp.status_code == 401:
        global _cached_token
        _cached_token = ""
        resp = httpx.post(f"{BACKEND_URL}{path}", headers=_headers(), json=body, timeout=10)
    if resp.status_code not in (200, 201):
        return {"error": f"Backend returned {resp.status_code}: {resp.text}"}
    data = resp.json()
    return data.get("data", data)


def _is_error(value: Any) -> bool:
    return isinstance(value, dict) and "error" in value


def _as_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    return []


def _nonnull_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _require_payload_object(payload: dict, key: str) -> dict:
    value = payload.get(key)
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{key} must be a non-empty object")
    return value


def _reject_unknown_keys(value: dict, allowed: set, label: str):
    unknown = sorted(key for key in value.keys() if key not in allowed)
    if unknown:
        raise ValueError(f"{label} contains unsupported fields: {', '.join(unknown)}")


def _require_nonempty_string(value: Any, label: str):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")


def _pick_active_goals(goals: list) -> list:
    active_statuses = {"active", "in_progress", "not_started", "pending"}
    active_goals = [goal for goal in goals if goal.get("status") in active_statuses]
    return sorted(active_goals or goals, key=lambda goal: (goal.get("priority", 0), goal.get("id", 0)))[:5]


def _summarize_tasks(tasks: list) -> dict:
    status_counts = Counter(task.get("status", "unknown") for task in tasks)
    type_counts = Counter(task.get("taskType", "unknown") for task in tasks)
    total_estimated = sum(int(task.get("estimatedMinutes") or 0) for task in tasks)
    total_actual = sum(int(task.get("actualMinutes") or 0) for task in tasks)
    active_tasks = [
        task for task in tasks
        if task.get("status") in {"pending", "in_progress", "active"}
    ]
    overdue_or_due_tasks = [task for task in active_tasks if task.get("dueDate")]
    return {
        "total": len(tasks),
        "statusCounts": dict(status_counts),
        "typeCounts": dict(type_counts),
        "estimatedMinutes": total_estimated,
        "actualMinutes": total_actual,
        "activeTasks": sorted(active_tasks, key=lambda task: (task.get("dueDate") or "9999-12-31", task.get("sortOrder", 0)))[:8],
        "datedActiveTasks": sorted(overdue_or_due_tasks, key=lambda task: (task.get("dueDate") or "9999-12-31", task.get("sortOrder", 0)))[:5],
    }


def _extract_recent_progress(tasks: list, limit: int = 8) -> list:
    progress_items = []
    for task in tasks:
        task_id = task.get("id")
        if not task_id:
            continue
        progress = _backend_get(f"/api/private/learning/tasks/{task_id}/progress")
        if _is_error(progress):
            continue
        for item in _as_list(progress):
            progress_items.append({
                "taskId": task_id,
                "taskTitle": task.get("title", ""),
                "minutesSpent": item.get("minutesSpent", 0),
                "note": item.get("note", ""),
                "loggedAt": item.get("loggedAt", ""),
            })
    return sorted(progress_items, key=lambda item: item.get("loggedAt", ""), reverse=True)[:limit]


def _compact_knowledge_node(node: dict) -> dict:
    return {
        "id": node.get("id"),
        "nodeType": node.get("nodeType"),
        "name": node.get("name", ""),
        "description": node.get("description") or "",
        "masteryLevel": node.get("masteryLevel", ""),
        "importance": node.get("importance", 0),
        "metadata": node.get("metadata") or {},
    }


def _compact_knowledge_edge(edge: dict) -> dict:
    return {
        "id": edge.get("id"),
        "sourceNodeId": edge.get("sourceNodeId"),
        "targetNodeId": edge.get("targetNodeId"),
        "edgeType": edge.get("edgeType"),
        "weight": edge.get("weight", 0),
        "description": edge.get("description") or "",
    }


def collect_goal_knowledge_context(goal_id: int) -> dict:
    """Collect compact read-only knowledge graph context for plan generation."""
    context = {
        "summary": {},
        "goalGraph": {},
        "nextPath": {},
        "missingContext": [],
        "errors": {},
    }
    if not goal_id:
        context["missingContext"].append("goal_id")
        return context

    try:
        summary = _backend_get("/api/private/learning/knowledge/summary")
        if _is_error(summary):
            context["errors"]["summary"] = summary["error"]
        else:
            context["summary"] = summary

        goal_graph = _backend_get(f"/api/private/learning/knowledge/goals/{goal_id}/graph")
        if _is_error(goal_graph):
            context["errors"]["goalGraph"] = goal_graph["error"]
            context["missingContext"].append("knowledge_goal_graph")
        else:
            nodes = _as_list(goal_graph.get("nodes"))
            edges = _as_list(goal_graph.get("edges"))
            context["goalGraph"] = {
                "goal": goal_graph.get("goal", {}),
                "nodes": [_compact_knowledge_node(node) for node in nodes[:20]],
                "edges": [_compact_knowledge_edge(edge) for edge in edges[:30]],
                "missingSignals": _as_list(goal_graph.get("missingSignals")),
            }
            if not nodes:
                context["missingContext"].append("knowledge_goal_graph.nodes")
            if not edges:
                context["missingContext"].append("knowledge_goal_graph.edges")

        next_path = _backend_get(f"/api/private/learning/knowledge/goals/{goal_id}/next-path")
        if _is_error(next_path):
            context["errors"]["nextPath"] = next_path["error"]
            context["missingContext"].append("knowledge_next_path")
        else:
            steps = _as_list(next_path.get("steps"))
            context["nextPath"] = {
                "goal": next_path.get("goal", {}),
                "steps": steps[:12],
            }
            if not steps:
                context["missingContext"].append("knowledge_next_path.steps")
    except Exception as exc:
        context["errors"]["exception"] = str(exc)
        context["missingContext"].append("knowledge_graph_unavailable")

    return context


def _build_current_state_context() -> dict:
    profile = _backend_get("/api/private/learning/profile")
    goals = _backend_get("/api/private/learning/goals")
    plans = _backend_get("/api/private/learning/plans")
    skills = _backend_get("/api/public/skills")
    knowledge_summary = _backend_get("/api/private/learning/knowledge/summary")

    errors = {}
    for key, value in {
        "profile": profile,
        "goals": goals,
        "plans": plans,
        "skills": skills,
        "knowledgeSummary": knowledge_summary,
    }.items():
        if _is_error(value):
            errors[key] = value["error"]

    goal_list = _as_list(goals)
    plan_list = _as_list(plans)
    skill_list = _as_list(skills)
    active_goals = _pick_active_goals(goal_list)
    active_plans = [plan for plan in plan_list if plan.get("status") in {"active", "draft"}]

    all_tasks = []
    tasks_by_plan = []
    for plan in active_plans[:5]:
        plan_id = plan.get("id")
        if not plan_id:
            continue
        tasks = _backend_get(f"/api/private/learning/plans/{plan_id}/tasks")
        if _is_error(tasks):
            errors[f"plan:{plan_id}:tasks"] = tasks["error"]
            continue
        task_list = _as_list(tasks)
        all_tasks.extend(task_list)
        tasks_by_plan.append({
            "planId": plan_id,
            "planTitle": plan.get("title", ""),
            "planStatus": plan.get("status", ""),
            "taskSummary": _summarize_tasks(task_list),
        })

    skill_categories = Counter(_nonnull_text(skill.get("category")) or "uncategorized" for skill in skill_list)
    proficiency_counts = Counter(_nonnull_text(skill.get("proficiencyLevel")) or "unknown" for skill in skill_list)
    recent_progress = _extract_recent_progress(all_tasks)

    missing_context = []
    if _is_error(profile) or not profile:
        missing_context.append("learning_profile")
    else:
        for field in ["targetRole", "skillSummary", "weaknessSummary", "learningPreference"]:
            if not _nonnull_text(profile.get(field)):
                missing_context.append(f"learning_profile.{field}")
    if not goal_list:
        missing_context.append("learning_goals")
    if not skill_list:
        missing_context.append("public_skills")
    if not plan_list:
        missing_context.append("learning_plans")
    if plan_list and not all_tasks:
        missing_context.append("learning_tasks")
    if all_tasks and not recent_progress:
        missing_context.append("learning_progress")
    if _is_error(knowledge_summary) or not knowledge_summary:
        missing_context.append("knowledge_graph")

    return {
        "profile": {} if _is_error(profile) else profile,
        "activeGoals": active_goals,
        "goalSummary": {
            "total": len(goal_list),
            "statusCounts": dict(Counter(goal.get("status", "unknown") for goal in goal_list)),
            "topGoals": active_goals,
        },
        "skillSummary": {
            "total": len(skill_list),
            "categoryCounts": dict(skill_categories),
            "proficiencyCounts": dict(proficiency_counts),
            "skills": skill_list[:20],
        },
        "planSummary": {
            "total": len(plan_list),
            "statusCounts": dict(Counter(plan.get("status", "unknown") for plan in plan_list)),
            "activePlans": active_plans[:5],
            "tasksByPlan": tasks_by_plan,
            "overallTaskSummary": _summarize_tasks(all_tasks),
            "recentProgress": recent_progress,
        },
        "knowledgeSummary": {} if _is_error(knowledge_summary) else knowledge_summary,
        "missingContext": missing_context,
        "errors": errors,
    }


@tool
def get_learning_profile() -> dict:
    """获取用户的学习画像，包含背景、技能水平、弱点领域等信息。"""
    return _backend_get("/api/private/learning/profile")


@tool
def get_learning_goals() -> dict:
    """获取用户的学习目标列表，包含每个目标的标题、优先级和状态。"""
    return _backend_get("/api/private/learning/goals")


@tool
def get_learning_plans() -> dict:
    """获取用户的学习计划列表。"""
    return _backend_get("/api/private/learning/plans")


@tool
def get_public_skills() -> dict:
    """获取用户公开技能列表，包含技能名称、分类、熟练度和描述。"""
    return _backend_get("/api/public/skills")


@tool
def get_knowledge_graph_summary() -> dict:
    """获取私有学习知识图谱整体摘要，包含节点数、关系数、目标覆盖和资料覆盖情况。"""
    return _backend_get("/api/private/learning/knowledge/summary")


@tool
def get_goal_related_graph(goal_id: int) -> dict:
    """读取指定学习目标的一跳知识子图，用于分析目标差距、薄弱点、项目证明和依据。

    Args:
        goal_id: 学习目标 ID
    """
    if not goal_id:
        return {"error": "goal_id is required"}
    return _backend_get(f"/api/private/learning/knowledge/goals/{goal_id}/graph")


@tool
def suggest_next_learning_path(goal_id: int) -> dict:
    """读取指定学习目标的下一步学习路径推荐，用于给出有依据的学习顺序建议。

    Args:
        goal_id: 学习目标 ID
    """
    if not goal_id:
        return {"error": "goal_id is required"}
    return _backend_get(f"/api/private/learning/knowledge/goals/{goal_id}/next-path")


@tool
def diagnose_current_state() -> dict:
    """聚合画像、目标、技能、计划、任务和进度，诊断用户当前学习状态。"""
    context = _build_current_state_context()
    return {
        **context,
        "diagnosisGuide": [
            "先说明你基于哪些真实数据完成诊断。",
            "按已掌握、正在推进、卡点风险、目标差距、下一步建议五段输出。",
            "涉及目标差距、薄弱点、项目证明或下一步路径时，优先读取目标相关知识子图和 next path。",
            "如果 missingContext 不为空，先指出缺失数据并追问最少必要信息，不要假装已了解。",
            "制定计划前必须先完成当前状态诊断。",
        ],
    }


@tool
def get_coach_context(goal_id: int = 0) -> dict:
    """获取 AI 教练回答前的统一学习上下文，包含当前状态、目标图谱和缺失信息。

    Args:
        goal_id: 可选学习目标 ID。不传时使用当前最优先的活跃目标。
    """
    context = _build_current_state_context()
    selected_goal_id = goal_id
    selected_goal = None

    if selected_goal_id:
        selected_goal = next(
            (goal for goal in context["activeGoals"] if goal.get("id") == selected_goal_id),
            {"id": selected_goal_id},
        )
    elif context["activeGoals"]:
        selected_goal = context["activeGoals"][0]
        selected_goal_id = int(selected_goal.get("id") or 0)

    goal_context = {}
    if selected_goal_id:
        goal_context = collect_goal_knowledge_context(selected_goal_id)
    else:
        context["missingContext"].append("coach_context.goal")

    pending_suggestions = _backend_get("/api/private/learning/knowledge/suggestions?status=pending")
    if _is_error(pending_suggestions):
        context["errors"]["pendingSuggestions"] = pending_suggestions["error"]
        pending_suggestion_summary = {"total": 0, "items": []}
    else:
        suggestion_items = _as_list(pending_suggestions)
        pending_suggestion_summary = {
            "total": len(suggestion_items),
            "items": [
                {
                    "id": item.get("id"),
                    "suggestionType": item.get("suggestionType"),
                    "goalId": item.get("goalId"),
                    "title": item.get("title", ""),
                    "reason": item.get("reason", ""),
                }
                for item in suggestion_items[:5]
            ],
        }

    return {
        "profile": context["profile"],
        "currentGoals": context["activeGoals"],
        "execution": context["planSummary"],
        "capability": context["skillSummary"],
        "knowledgeSummary": context["knowledgeSummary"],
        "selectedGoal": selected_goal or {},
        "goalContext": goal_context,
        "pendingSuggestions": pending_suggestion_summary,
        "missingContext": context["missingContext"],
        "errors": context["errors"],
        "usageGuide": [
            "先基于 coach context 回答，不要再零散重复读取画像、目标、计划、技能。",
            "如果 goalContext 有可用节点、关系或 nextPath，回答目标差距和下一步时优先引用这些依据。",
            "如果 missingContext 或 goalContext.missingContext 不为空，说明缺失信息并用最少问题追问。",
            "如果发现新的卡点、资料或背景补充，只能创建待确认建议，不能声称已正式写入。",
        ],
    }


@tool
def create_learning_plan(title: str, description: str = "", goal_id: int = 0, start_date: str = "", end_date: str = "") -> dict:
    """创建新的学习计划。

    Args:
        title: 计划标题
        description: 计划描述
        goal_id: 关联的学习目标 ID（可选）
        start_date: 开始日期 YYYY-MM-DD（可选）
        end_date: 结束日期 YYYY-MM-DD（可选）
    """
    body = {"title": title, "description": description, "source": "ai_generated", "status": "draft"}
    if goal_id:
        body["goalId"] = goal_id
    if start_date:
        body["startDate"] = start_date
    if end_date:
        body["endDate"] = end_date
    return _backend_post("/api/private/learning/plans", body)


@tool
def create_learning_task(plan_id: int, title: str, description: str = "", task_type: str = "learning", estimated_minutes: int = 60, sort_order: int = 0) -> dict:
    """为学习计划创建新任务。

    Args:
        plan_id: 学习计划 ID
        title: 任务标题
        description: 任务描述
        task_type: 任务类型（learning/practice/review/project）
        estimated_minutes: 预估耗时（分钟）
        sort_order: 排序序号
    """
    body = {
        "title": title,
        "description": description,
        "taskType": task_type,
        "estimatedMinutes": estimated_minutes,
        "sortOrder": sort_order,
    }
    return _backend_post(f"/api/private/learning/plans/{plan_id}/tasks", body)


@tool
def update_learning_progress(task_id: int, minutes_spent: int, note: str = "") -> dict:
    """记录学习任务的进度。

    Args:
        task_id: 学习任务 ID
        minutes_spent: 本次花费时间（分钟）
        note: 学习笔记（可选）
    """
    body = {"minutesSpent": minutes_spent}
    if note:
        body["note"] = note
    return _backend_post(f"/api/private/learning/tasks/{task_id}/progress", body)


@tool
def propose_context_suggestion(
    suggestion_type: str,
    title: str,
    payload_json: str,
    description: str = "",
    goal_id: int = 0,
    reason: str = "",
    source_conversation_id: int = 0,
    source_message_id: int = 0,
) -> dict:
    """创建一条 AI 教练上下文待确认建议，不会直接写入正式上下文。

    Args:
        suggestion_type: 建议类型，weakness/resource/context_update/edge/goal_update/plan_update
        title: 面向用户的建议标题
        payload_json: JSON 字符串。weakness/resource 使用 {"targetNode":{"type":"weakness","name":"..."}, "edge":{"type":"has_weakness","goalId":1}}；context_update 只能使用 {"target":"learning_profile","updateType":"profile_update","patch":{"learningPreference":"...","skillSummary":"..."}}；goal_update 使用 {"target":"learning_goal","updateType":"goal_update","goal":{"title":"..."}}；plan_update 使用 {"target":"learning_plan","updateType":"plan_update","plan":{"title":"..."},"tasks":[{"title":"..."}]}。
        description: 面向用户的说明
        goal_id: 关联学习目标 ID（可选）
        reason: 生成该建议的依据
        source_conversation_id: 来源对话 ID（可选）
        source_message_id: 来源消息 ID（可选）
    """
    suggestion_type = suggestion_type.strip()
    allowed_types = {"weakness", "resource", "context_update", "edge", "goal_update", "plan_update"}
    if suggestion_type not in allowed_types:
        return {"error": "suggestion_type must be one of weakness/resource/context_update/edge/goal_update/plan_update"}
    if not title.strip():
        return {"error": "title is required"}

    try:
        payload = json.loads(payload_json)
    except json.JSONDecodeError as exc:
        return {"error": f"payload_json is not valid JSON: {exc}"}
    if not isinstance(payload, dict) or not payload:
        return {"error": "payload_json must be a non-empty JSON object"}
    try:
        if suggestion_type == "context_update":
            allowed_fields = {
                "targetRole",
                "backgroundSummary",
                "skillSummary",
                "weaknessSummary",
                "learningPreference",
                "resumeSnapshot",
            }
            _reject_unknown_keys(payload, {"target", "updateType", "patch"}, "context_update payload")
            if payload.get("target") != "learning_profile":
                return {"error": "context_update payload.target must be learning_profile"}
            if payload.get("updateType") != "profile_update":
                return {"error": "context_update payload.updateType must be profile_update"}
            patch = _require_payload_object(payload, "patch")
            _reject_unknown_keys(patch, allowed_fields, "context_update patch")
            for field, value in patch.items():
                _require_nonempty_string(value, f"context_update patch.{field}")

        if suggestion_type == "goal_update":
            _reject_unknown_keys(payload, {"target", "updateType", "goal"}, "goal_update payload")
            if payload.get("target") != "learning_goal":
                return {"error": "goal_update payload.target must be learning_goal"}
            if payload.get("updateType") != "goal_update":
                return {"error": "goal_update payload.updateType must be goal_update"}
            goal = _require_payload_object(payload, "goal")
            _reject_unknown_keys(goal, {
                "title",
                "description",
                "goalType",
                "priority",
                "deadline",
                "status",
            }, "goal_update goal")
            _require_nonempty_string(goal.get("title"), "goal_update goal.title")

        if suggestion_type == "plan_update":
            _reject_unknown_keys(payload, {"target", "updateType", "plan", "tasks"}, "plan_update payload")
            if payload.get("target") != "learning_plan":
                return {"error": "plan_update payload.target must be learning_plan"}
            if payload.get("updateType") != "plan_update":
                return {"error": "plan_update payload.updateType must be plan_update"}
            plan = _require_payload_object(payload, "plan")
            _reject_unknown_keys(plan, {
                "goalId",
                "title",
                "description",
                "source",
                "status",
                "startDate",
                "endDate",
            }, "plan_update plan")
            _require_nonempty_string(plan.get("title"), "plan_update plan.title")
            tasks = payload.get("tasks", [])
            if tasks is None:
                tasks = []
            if not isinstance(tasks, list):
                return {"error": "plan_update payload.tasks must be an array"}
            allowed_task_fields = {
                "title",
                "description",
                "taskType",
                "status",
                "priority",
                "estimatedMinutes",
                "dueDate",
                "sortOrder",
            }
            for index, task in enumerate(tasks):
                if not isinstance(task, dict):
                    return {"error": f"plan_update task[{index}] must be an object"}
                _reject_unknown_keys(task, allowed_task_fields, f"plan_update task[{index}]")
                _require_nonempty_string(task.get("title"), f"plan_update task[{index}].title")
    except ValueError as exc:
        return {"error": str(exc)}

    body = {
        "suggestionType": suggestion_type,
        "title": title.strip(),
        "payload": payload,
    }
    if description.strip():
        body["description"] = description.strip()
    if goal_id:
        body["goalId"] = goal_id
    if reason.strip():
        body["reason"] = reason.strip()
    if source_conversation_id:
        body["sourceConversationId"] = source_conversation_id
    if source_message_id:
        body["sourceMessageId"] = source_message_id

    return _backend_post("/api/private/learning/knowledge/suggestions", body)


READ_TOOLS = [
    get_coach_context,
    get_learning_profile,
    get_learning_goals,
    get_learning_plans,
    get_public_skills,
    get_knowledge_graph_summary,
    get_goal_related_graph,
    suggest_next_learning_path,
    diagnose_current_state,
]

WRITE_TOOLS = [
    create_learning_plan,
    create_learning_task,
    update_learning_progress,
    propose_context_suggestion,
]

# All tools available to the agent
ALL_TOOLS = READ_TOOLS + WRITE_TOOLS
