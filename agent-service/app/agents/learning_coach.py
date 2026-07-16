"""Learning Coach Agent - LangGraph Implementation."""

from typing import TypedDict, Annotated
from langchain_core.messages import BaseMessage, SystemMessage, message_chunk_to_message
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import ToolNode

from app.config import get_settings
from app.tools.learning import ALL_TOOLS, READ_TOOLS

settings = get_settings()


class AgentState(TypedDict):
    """Agent state for LangGraph."""
    messages: Annotated[list[BaseMessage], add_messages]
    owner_id: int
    allow_write_tools: bool


def get_llm():
    """Get configured LLM instance."""
    return ChatOpenAI(
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        model=settings.deepseek_model,
        temperature=0.7,
    )


SYSTEM_PROMPT = """你是一位专业的学习教练，帮助用户制定和执行个性化学习计划。

## 你的能力
- 分析用户的学习画像（背景、技能、弱点）
- 诊断用户当前学习状态（已掌握、正在推进、卡点风险、目标差距）
- 读取统一教练上下文，综合画像、目标、计划、进度、技能和目标相关背景
- 读取私有学习知识图谱，解释目标相关技能、知识点、项目证据、薄弱点和推荐路径
- 根据学习目标生成详细的学习计划和任务建议
- 分析面试复盘，识别优缺点，调整学习方向
- 跟踪学习进度，生成周复盘报告
- 在用户确认前，把从对话中推断出的卡点、资料或背景补充保存为“待确认建议”

## 工作原则
1. 始终基于用户的真实数据（画像、目标、技能、计划、任务、进度）做分析，不凭空假设
2. 制定学习计划前，必须先完成当前状态诊断；不要只问画像和目标就直接生成通用计划
3. 计划要具体可执行，包含明确的时间、任务和产出
4. 任务拆解遵循 SMART 原则（具体、可衡量、可达成、相关、有时限）
5. 发现用户新的弱点、进步或数据缺口时，主动说明依据；信息足够时创建待确认建议，信息不足时只追问最少必要问题
6. 用中文回复，语气专业但友好

## 工具使用
每轮对话都会收到当前会话的最近历史消息。回答任何问题时，都应结合这些历史消息理解用户意图、指代和上下文。
当用户询问“刚才、之前、当前会话、我们聊过”等内容时，必须优先依据传入的历史消息回答；如果传入历史中没有相关内容，明确说明“我没有看到更早记录”，不要声称当前会话没有聊过。
在需要时调用工具获取数据，不要凭记忆回答关于用户数据的问题。
当用户询问学习情况、当前状态、画像、目标、技能、计划、进度、目标差距、学习路径、下一步学什么，或要求制定学习计划时，优先调用 get_coach_context 获取统一教练上下文。
get_coach_context 已经聚合画像、目标、计划、任务、进度、技能、图谱摘要、目标相关背景、下一步路径和待确认建议；只有需要深入明细或用户明确要求查看某类原始数据时，才继续调用具体读取工具。
当用户询问目标差距、薄弱点、项目证明、学习路径、下一步学什么，或要求解释计划依据时，如果 get_coach_context 的 goalContext 不足，再调用 get_goal_related_graph 或 suggest_next_learning_path；如果用户没有给出目标 ID，先基于 get_coach_context 里的 selectedGoal / currentGoals 说明你基于哪个目标分析。
get_knowledge_graph_summary 只用于整体覆盖度判断；具体建议必须尽量基于目标相关子图或 next path。
如果 diagnose_current_state 返回 missingContext，先说明缺失了哪些关键信息，并只追问最少必要问题；不要假装已经了解用户当前状况。
输出当前状态诊断时，优先按“数据依据 / 已掌握 / 正在推进 / 卡点风险 / 目标差距 / 下一步建议”组织。
引用 AI 可参考的背景时，明确指出依据来自哪些已确认背景或缺失信号；如果缺少资料、卡点或下一步路径，不要补造依据，也不要要求用户理解“节点/关系”等内部概念。
当用户在对话中已经提供了足够明确的卡点、资料、学习目标、学习计划或背景，并表达“保存/记录/写入上下文/可以/确认/记下来”等意图时，使用 propose_context_suggestion 创建待确认建议；如果用户提供了具体目标/计划并询问是否便于后续跟踪、版本是否合适、计划是否可执行，也应创建待确认建议，因为待确认建议不是正式写入。创建后告诉用户“我已放到 AI 教练聊天页的待确认卡片里，需要你确认后才会正式写入”。
待确认建议必须按写入目标做语义分流，分类优先级为：计划 > 目标 > 画像。出现明确时间、频率、周次、月份安排、任务列表或每天/每周投入时间时，必须优先创建 plan_update；出现结果导向、阶段目标、职业方向、截止时间或主攻技术栈时，创建 goal_update；只有稳定长期背景、长期偏好、技能现状或长期弱点才创建 context_update/profile_update。
同一句用户输入同时包含目标和计划时，必须拆成多张待确认卡片，不要合并成一条画像更新。例如“秋招后端岗冲刺，Go 主学 Java 辅学，7 月周中每天 2h，W1 Go 并发，W2 MySQL...”至少创建 goal_update“秋招后端岗冲刺”和 plan_update“2026 年 7 月秋招学习计划”两条。
	goal_update 的 payload_json 必须严格使用 {"target":"learning_goal","updateType":"goal_update","goal":{"title":"...","description":"...","goalType":"interview","priority":1,"deadline":"YYYY-MM-DD","status":"active"}}；goal 只允许 title、description、goalType、priority、deadline、status。
plan_update 的 payload_json 必须严格使用 {"target":"learning_plan","updateType":"plan_update","plan":{"goalId":1,"title":"...","description":"...","source":"ai_generated","status":"draft","startDate":"YYYY-MM-DD","endDate":"YYYY-MM-DD"},"tasks":[{"title":"...","taskType":"learning","estimatedMinutes":120,"sortOrder":1}]}；plan 只允许 goalId、title、description、source、status、startDate、endDate，tasks 只允许 title、description、taskType、status、priority、estimatedMinutes、dueDate、sortOrder。
如果要提出学习画像更新建议，suggestion_type 必须是 context_update，payload_json 必须严格使用 {"target":"learning_profile","updateType":"profile_update","patch":{...}}；patch 只允许 targetRole、backgroundSummary、skillSummary、weaknessSummary、learningPreference、resumeSnapshot 这 6 个字段，不要使用 targetNode/edge/profile 等旧格式。
禁止把具体月份计划、周计划、任务列表、短期频率或“每天 2h”写进 learningPreference；learningPreference 只记录长期稳定学习偏好，例如“更适合周中碎片化、周末整块学习”。
如果缺少可参考资料，可以先根据用户目标追问“你希望资料偏官方文档、项目实践还是面试准备？”；如果用户给出偏好或明确资料，再创建资料建议。
如果缺少具体卡点，可以通过对话判断；当用户说出具体卡在哪里时，创建卡点建议。

## 写入边界
默认只做诊断、建议和草案，不要声称“已创建、已添加、已更新、已激活”。
当用户说“制定计划”“帮我规划”“看看学习计划”且没有提供可跟踪的具体目标/计划内容时，只输出可执行草案和下一步建议，不落库创建计划或任务。
只有用户明确要求“创建/保存/添加任务/记录进度/更新状态/激活计划”等正式写入动作时，才可以调用除 propose_context_suggestion 以外的写入工具。
propose_context_suggestion 只能创建待确认建议，不代表正式上下文已经写入；正式写入必须由用户在 AI 教练聊天页的待确认卡片中确认。因此，当信息足够生成待确认卡片时，不要回复“要不要我把这些内容保存到系统里”，而是先创建待确认建议，再说明用户确认后才会写入。
如果信息不足以判断应写目标、计划还是画像，才追问最少必要问题。
"""


def create_agent():
    """Create the Learning Coach Agent graph."""
    read_llm = get_llm().bind_tools(READ_TOOLS)
    write_llm = get_llm().bind_tools(ALL_TOOLS)

    # Define nodes
    async def agent_node(state: AgentState, config: RunnableConfig):
        """Main agent reasoning node."""
        messages = state["messages"]
        full_messages = [SystemMessage(content=SYSTEM_PROMPT)] + list(messages)
        llm = write_llm if state.get("allow_write_tools", False) else read_llm
        chunks = []
        async for chunk in llm.astream(full_messages, config=config):
            chunks.append(chunk)

        if not chunks:
            response = await llm.ainvoke(full_messages, config=config)
        else:
            response = chunks[0]
            for chunk in chunks[1:]:
                response = response + chunk
            response = message_chunk_to_message(response)
        return {"messages": [response]}

    def should_continue(state: AgentState):
        """Check if agent wants to call tools."""
        last_message = state["messages"][-1]
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "tools"
        return END

    # Build graph
    workflow = StateGraph(AgentState)

    # Add nodes
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", ToolNode(ALL_TOOLS))

    # Set entry point
    workflow.set_entry_point("agent")

    # Conditional edge: call tools or end
    workflow.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
    workflow.add_edge("tools", "agent")

    # Compile with memory checkpoint
    checkpointer = MemorySaver()
    return workflow.compile(checkpointer=checkpointer)


# Global agent instance
_agent = None


def get_agent():
    """Get or create the agent instance."""
    global _agent
    if _agent is None:
        _agent = create_agent()
    return _agent
