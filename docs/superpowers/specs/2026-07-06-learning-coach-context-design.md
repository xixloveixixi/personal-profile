# AI 教练上下文稳定化总设计

## 背景

当前 AI 教练已经具备画像、目标、计划、知识图谱和待确认建议等长期上下文能力，但聊天链路存在一个关键缺口：消息虽然写入了 `agent_message`，每轮调用模型时却主要依赖 Python 进程内的 LangGraph `MemorySaver`，没有稳定地从数据库恢复当前 `conversation_id` 的历史消息。

这会导致用户在同一会话中已经说明过的信息，下一轮仍被 AI 认为“当前会话没有聊过”。典型表现是：

- 用户已经提供薄弱点、学习偏好、简历背景。
- AI 创建了待确认建议或生成了草案。
- 用户追问“之前我们不是聊过的吗”时，AI 只看到当前消息和部分画像字段，无法引用前文。

本设计目标是补齐“当前会话短期上下文”这一层，让 AI 教练形成稳定的上下文闭环。

## 设计目标

- 每轮 AI 回复前，都根据 `conversation_id` 注入最近会话历史，不依赖用户是否提到“刚才/之前”。
- 刷新页面、切换历史会话、重启 `agent-service` 后，仍能基于数据库历史恢复上下文。
- 保持现有前端请求协议不变，继续使用 `message + conversation_id`。
- 保持长期上下文边界：画像、目标、计划、图谱和待确认建议仍通过工具读取。
- 不允许 AI 直接写正式画像或图谱；上下文写入仍走 pending suggestion + 用户确认。
- 第一版优先稳定 user/assistant 历史，工具消息上下文增强后续再做。

## 非目标

- 不新增数据库表。
- 不引入新的长期记忆系统。
- 不把 LangGraph `MemorySaver` 当生产级跨轮记忆。
- 不把全部历史无限塞入模型。
- 不在本轮实现自动摘要、向量记忆、工具结果手动隐藏等复杂能力。
- 不修改前端聊天页协议，除非后续阶段需要展示上下文预算。

## 上下文分层

AI 教练上下文分为四层：

| 层级 | 数据来源 | 作用 | 第一版策略 |
| --- | --- | --- | --- |
| 当前轮输入 | 当前请求 `message` | 用户本轮意图 | 必传 |
| 短期会话上下文 | `agent_message` 最近 N 条 | 指代消解、前文引用、多轮连续性 | 每轮固定注入 |
| 长期学习上下文 | `learning_profile`、`learning_goal`、`learning_plan`、`learning_progress`、`knowledge_*` | 画像、目标、计划、图谱依据 | 通过 `get_coach_context` 工具读取 |
| 待确认上下文 | `knowledge_suggestion` | AI 推断但未确认的信息 | 工具读取与前端卡片确认 |

关键原则：短期历史是模型输入的基础上下文，长期数据是按需工具上下文，两者不能互相替代。

## 待确认建议语义分流

`knowledge_suggestion` 不是单一“更新画像”通道。AI 教练从对话中提取可写入信息时，必须先判断写入目标，并允许一次对话拆出多张待确认卡片：

| 类别 | 识别标准 | 建议类型 | 确认后写入 |
| --- | --- | --- | --- |
| 学习计划 | 明确月份、周次、频率、每天/每周投入时间、任务列表 | `plan_update` | `learning_plan`，必要时创建 `learning_task` |
| 学习目标 | 结果导向、职业方向、阶段目标、截止时间、主攻技术栈 | `goal_update` | `learning_goal` |
| 学习画像 | 稳定背景、长期偏好、技能现状、长期弱点 | `context_update/profile_update` | `learning_profile` 白名单字段 |
| 图谱上下文 | AI 推断出的卡点、资料、技能关系、依赖关系 | `weakness` / `resource` / `edge` | `knowledge_node` / `knowledge_edge` |

分类优先级固定为：计划 > 目标 > 画像。只要用户表达中出现明确时间、频率、周次或任务列表，就优先生成 `plan_update`；只有“长期稳定特征”才允许写入学习画像。短期安排不能写入 `learningPreference`。

典型拆分：

- `goal_update`：标题“秋招后端岗冲刺”，描述“Go 主学，Java 辅学，结合实习代码阅读补齐工程能力”。
- `plan_update`：标题“2026 年 7 月秋招学习计划”，内容“周中每天 2h，W1 Go 并发，W2 MySQL，W3 Agent，W4 后端实战整合，实习间隙读 Java 代码”。
- 只有当用户表达“我长期更适合周中碎片化、周末整块学习”这类稳定偏好时，才生成 `context_update/profile_update` 修改 `learningPreference`。

## DataAgent 参考

本地 DataAgent 项目使用 `session_id -> MemoryBuffer -> history -> Agent` 的模式：

- 前端发送 `sessionId`。
- 后端 `GetOrCreateUserSession(sessionID, memLimit)` 获取会话态。
- `userSession.Memory.Messages()` 读取历史。
- `RunWithTraceAndHistory` / `RunWithTraceAndHistoryStream` 拼接 `system + history + current user input`。
- 本轮完成后 `AppendMessages(tr.Messages)` 写回 memory。
- 工具结果较大时，通过 `ContextCleanup` 替换为摘要，释放上下文。
- checkpoint 主要用于 HITL / 中断恢复，不是主要长期记忆。

AI 教练不应照搬纯内存 `MemoryBuffer`，因为本项目已经有 `agent_message` 表。更合适的结构是：

```text
DataAgent:
session_id -> MemoryBuffer -> history -> Agent

AI 教练:
conversation_id -> agent_message DB -> recent history -> Agent
```

这样既保留 DataAgent 的多轮注入模式，又能解决服务重启后上下文丢失的问题。

## 总体数据流

```text
Frontend /admin/learning/chat
  POST /api/chat { message, conversation_id }
        |
        v
agent-service /api/chat
  1. verify token
  2. find or create agent_conversation
  3. validate conversation.owner_id
  4. load recent user/assistant messages from agent_message
  5. save current user message
  6. build LangChain messages = recent_history + current_user
  7. invoke Learning Coach Agent
  8. tools read get_coach_context / suggestions / graph as needed
  9. stream assistant tokens and tool events
 10. save assistant/tool messages
```

## 组件设计

### 1. 历史加载器

新增内部函数，职责是从数据库加载可注入模型的短期历史：

- 输入：`db`、`conversation_id`、`limit`。
- 查询：`agent_message` 中 role 为 `user` / `assistant` 的最近 N 条。
- 排序：数据库倒序取最近 N 条，应用层反转为正序。
- 转换：
  - `user` -> `HumanMessage`
  - `assistant` -> `AIMessage`
- 跳过：
  - 空内容。
  - `tool` 消息。
  - 当前新消息，避免重复。

第一版建议 `limit = 20`，后续可配置化。

### 2. 会话归属校验

已有 `conversation_id` 时，必须校验：

- 对话存在。
- `conversation.owner_id == token.user.id`。

不匹配时返回 404，避免暴露其他用户是否存在某个 conversation。

### 3. Agent 输入构造

当前问题代码是每轮只传当前一句：

```python
messages = [HumanMessage(content=body.message)]
```

目标改为：

```python
history_messages = load_recent_history(...)
user_message = save current user message
messages = history_messages + [HumanMessage(content=body.message)]
```

注意：保存当前 user message 应在加载历史之后，避免当前消息重复注入。

### 4. LangGraph thread 策略

`MemorySaver` 只能作为单轮 tool loop 的内部状态，不再承担跨轮记忆。

建议每轮使用独立 `thread_id`：

```text
thread_id = "{conversation_id}:{user_message_id}"
```

这样可以避免 `MemorySaver` 把数据库历史和进程内历史重复叠加。跨轮记忆的唯一可信来源是 `agent_message`。

### 5. Prompt 约束

需要补充的不是“只有用户提到历史才读取历史”，而是：

```text
每轮对话都会收到当前会话的最近历史消息。回答任何问题时，都应结合这些历史消息理解用户意图、指代和上下文。
当用户询问“刚才、之前、当前会话、我们聊过”等内容时，必须优先依据传入的历史消息回答；如果传入历史中没有相关内容，明确说明“我没有看到更早记录”，不要声称当前会话没有聊过。
```

读取历史是后端固定行为，prompt 只约束模型如何使用历史。

## 工具消息策略

第一版不注入历史 tool 消息，原因：

- LangChain / OpenAI tool calling 对 assistant tool_calls 与 tool result 配对有严格要求。
- 现有数据库中 tool 消息可能不完整，直接注入会带来协议兼容风险。
- 当前最主要缺口是用户自然语言前文丢失，user/assistant 历史足以解决。

后续增强阶段再支持工具消息，要求：

- assistant tool_calls 必须与 tool result 成对注入。
- 缺失配对时跳过该工具步骤。
- 工具结果超长时只注入摘要。
- 支持用户追问“刚才工具查到了什么依据”。

## 上下文预算

第一版采用固定最近 20 条消息，属于简单可控方案。

后续增强可增加：

- `AGENT_HISTORY_LIMIT` 环境变量。
- 单条消息最大字符数。
- 总 token 预算。
- 超长 assistant/tool 消息摘要。
- 对话摘要字段或 `agent_conversation.metadata.summary`。

## 安全与一致性

- 会话读取必须绑定 owner。
- AI 工具调用继续使用用户 Bearer Token 透传。
- AI 只能创建 pending suggestion，不能直接写正式上下文。
- 前端历史展示与模型注入来源都来自同一张 `agent_message` 表，减少“页面能看到、模型看不到”的割裂。

## 验收标准

### 核心验收

1. 新建对话：
   - 用户：“我的薄弱点是后端没有系统学过，Agent 也是项目驱动学习。”
   - 用户：“我刚才说我的薄弱点是什么？”
   - 期望：AI 能回答后端系统性不足、Agent 理论体系主要来自项目实践。

2. 刷新页面后进入同一个会话：
   - 用户：“当前会话之前我们聊了什么？”
   - 期望：AI 能基于 `agent_message` 历史回答。

3. 重启 `agent-service` 后进入同一个会话：
   - 用户：“我之前说我的学习偏好是什么？”
   - 期望：AI 仍能基于 DB 历史回答，不依赖进程内存。

### 回归验收

- 新对话仍能正常创建 `agent_conversation`。
- `GET /api/private/agent/conversations/:id/history` 历史回放不受影响。
- `get_coach_context` 仍能读取画像、目标、计划、图谱和待确认建议。
- 创建待确认建议时，不会声称正式画像已经更新。

## 分阶段路线

| 阶段 | 目标 | 产出 |
| --- | --- | --- |
| Day 1 | DB 历史重建 | 最近 user/assistant 历史固定注入，修复当前会话丢上下文 |
| Day 2 | 工具上下文增强 | 成对注入工具步骤，支持依据追问 |
| Day 3 | 上下文预算优化 | 历史条数配置、消息截断、摘要方案 |

第一轮只推进 Day 1，形成小闭环。
