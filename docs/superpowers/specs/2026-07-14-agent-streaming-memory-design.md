# Agent Streaming And Memory Design

## 背景

当前 AI Coach 已经具备多轮对话、历史回放、工具调用、知识图谱读取和待确认建议流。但对话链路仍有两个工程缺口：

- 流式响应仍是 `agent.invoke()` 完整生成后再切片输出，用户看到的是伪流式。
- 对话上下文只注入最近 N 条消息，长对话会在“上下文完整性”和“token 成本”之间摇摆。

本设计目标是把 AI Coach 对话从“能聊天”优化为“事件级流式、可恢复、可压缩上下文”的对话系统，同时保持现有写入边界不变。

## 目标

- 将 Python Agent 服务的 `/api/chat` 改为事件级流式输出。
- 保持现有前端 SSE 协议兼容：`token` / `tool_call` / `tool_result` / `error` / `done`。
- 引入三层对话记忆：会话摘要、最近消息、业务上下文。
- 复用 `agent_conversation.metadata` 存储会话摘要，不新增数据库表。
- 保持 AI 写入边界：Agent 只能创建 pending 建议，用户确认后才写正式数据。

## 不做

- 不新增 `agent_memory` 表。
- 不做多 Agent 协作。
- 不重写前端聊天 UI。
- 不改变 suggestions 的创建、确认、拒绝契约。
- 不引入外部向量库或长期记忆服务。
- 不在本闭环做完整 Agent 评测集。

## 方案

### 1. 事件级流式

后端将 `/api/chat` 的执行方式从：

```text
agent.invoke -> 收集全部 new_messages -> 循环切片 yield
```

调整为：

```text
agent.astream_events 或等价流式接口 -> 边执行边转换 SSE 事件
```

输出事件保持现有协议：

- `tool_call`：工具调用开始时输出，包含工具名、参数和调用 ID。
- `tool_result`：工具调用完成后输出，包含工具名和结果。
- `token`：模型增量文本。
- `error`：执行失败时输出可读错误。
- `done`：一轮对话完成，返回 `conversation_id` 和 `tokens_used`。

如果 LangGraph 当前版本对 `astream_events` 的事件字段与预期不一致，降级为 `agent.astream` 并尽量保留工具事件；若仍不稳定，保留现有 `invoke` 作为兼容 fallback，但代码路径需要明确标注为降级。

### 2. 三层对话记忆

每轮 Agent 输入由三部分组成：

1. **Conversation summary**
   - 存在于 `agent_conversation.metadata.summary`。
   - 用 `SystemMessage` 注入，说明这是当前会话更早内容摘要。
   - 摘要只用于帮助理解历史，不代表正式业务事实。

2. **Recent messages**
   - 继续读取最近 N 条 `user` / `assistant` 消息。
   - 不注入历史 tool 消息，避免 tool call 和 tool result 配对问题。
   - 保存当前用户消息前先读取历史，避免当前消息重复注入。

3. **Business context**
   - 继续由 `get_coach_context` 工具读取画像、目标、计划、进度、知识图谱和 pending suggestions。
   - 不把业务上下文复制进会话摘要，避免摘要和业务真源漂移。

### 3. 摘要更新策略

第一版不做每轮强制摘要，采用阈值触发：

- 当可见历史消息数超过 `CHAT_HISTORY_LIMIT` 时，选取更早的 `user` / `assistant` 消息进行摘要。
- 摘要更新后，后续 Agent 输入只注入摘要和最近消息。
- 摘要文本覆盖写回 `agent_conversation.metadata.summary`。
- `metadata.summaryUpdatedAt` 记录更新时间。

摘要模型调用使用现有 `get_llm()`，输入必须明确要求：

- 保留用户目标、约束、重要偏好、已讨论计划、待办结论。
- 不新增用户没有说过的事实。
- 不写“已保存”“已创建”等正式写入表述。
- 输出中文短摘要。

如果摘要生成失败，不阻断本轮聊天；降级为只注入最近消息，并通过服务端日志或 SSE `tool_result`/`error` 路径暴露可诊断信息。

### 4. 数据结构

不新增表。复用 `agent_conversation.metadata`：

```json
{
  "summary": "本会话更早内容摘要...",
  "summaryUpdatedAt": "2026-07-14T12:00:00Z",
  "summarySourceMessageId": 123
}
```

Python SQLAlchemy 模型已有 `metadata_ = Column("metadata", JSON, nullable=True)`，实现时应通过 `conv.metadata_` 读写。

### 5. 前端兼容

前端聊天页已经消费：

- `token`
- `tool_call`
- `tool_result`
- `done`
- `error`

本闭环尽量不改 UI。若后端 token 粒度更细，前端已有 `requestAnimationFrame` 合并 token 的逻辑，应继续复用，避免频繁渲染。

### 6. 验收标准

必须通过：

- Python 语法检查：`python -m py_compile app/api/chat.py app/agents/learning_coach.py`。
- Agent service 导入验证。
- 函数级验证：
  - 有摘要时，Agent 输入包含摘要和最近消息。
  - 超过阈值时会更新 `agent_conversation.metadata.summary`。
  - 摘要失败不影响本轮聊天。
- SSE 验证：
  - 工具调用事件能在最终 assistant 回复完成前输出。
  - `token` 事件来自模型增量输出或 LangGraph 流事件，而不是最终文本切片。
  - `done` 事件仍返回 `conversation_id`。
- 回归验证：
  - pending 建议 fallback 仍能运行。
  - 普通问答负例仍不创建建议。
  - 历史回放接口不受影响。

可选通过：

- 在浏览器聊天页发送长回答请求，确认文本逐步出现且工具事件不打断回复。

## 风险与降级

- **LangGraph 事件字段不稳定**：先封装事件转换函数，避免事件解析散落在 `/api/chat`。
- **摘要模型额外耗时**：摘要只在阈值触发，失败不阻断主流程。
- **摘要污染事实**：摘要只作为会话上下文，不写业务表；正式长期上下文仍走 pending 建议和用户确认。
- **前端高频 token 渲染压力**：继续使用现有 token buffer 和 `requestAnimationFrame` 批量刷新。

## 简历表达

完成后可以写：

- 将 AI Coach 对话链路从同步调用改造为事件级 SSE 流式输出，支持 token、工具调用、工具结果和错误事件推送。
- 设计三层对话上下文机制，将会话摘要、最近消息和业务长期上下文组合注入 Agent，降低长对话上下文膨胀并支持刷新后续聊。
