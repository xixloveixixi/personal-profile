# AI 教练上下文稳定化阶段文档

## 阶段定位

本阶段是 Stage 12 私有学习知识图谱之后的补丁小闭环，目标是修复 AI 教练当前会话上下文不稳定的问题。

总设计文档：

- `docs/superpowers/specs/2026-07-06-learning-coach-context-design.md`

## 当前问题

AI 教练页面能展示历史消息，但模型调用时没有稳定注入同一 `conversation_id` 下的历史消息。结果是：

- 用户在当前会话提供过背景、薄弱点、学习偏好。
- AI 后续仍可能说“当前会话没有聊过这些内容”。
- 服务重启或历史会话继续对话时，进程内 `MemorySaver` 无法恢复上下文。

## 本阶段做什么

- 在 `agent-service/app/api/chat.py` 中按 `conversation_id` 从 `agent_message` 加载最近 user/assistant 历史。
- 每轮 Agent 调用固定使用 `recent_history + current_user_message`。
- 校验 `conversation_id` 必须属于当前 owner。
- 调整 LangGraph `thread_id`，避免进程内 `MemorySaver` 与 DB 历史重复叠加。
- 在 `agent-service/app/agents/learning_coach.py` 中补充历史使用规则。
- 用最小验证证明刷新页面、重启 agent-service 后仍能引用前文。

## 本阶段不做什么

- 不新增表。
- 不修改前端请求协议。
- 不接入长期记忆摘要。
- 不注入历史 tool 消息。
- 不修改 `knowledge_suggestion` 的写入边界。
- 不让 AI 直接写正式画像或图谱。

## 影响范围

### 必改

- `agent-service/app/api/chat.py`
  - 加载最近历史。
  - 校验 conversation owner。
  - 调整 Agent 输入消息。
  - 调整 LangGraph thread_id。

- `agent-service/app/agents/learning_coach.py`
  - 补充历史使用 prompt 约束。

### 可能更新

- `docs/dev-harness/progress-log.md`
  - 记录本阶段完成事实。

- `docs/dev-harness/pitfalls.md`
  - 记录“保存聊天记录不等于注入模型上下文”的踩坑。

## 依赖关系

- 依赖已有 `agent_conversation` / `agent_message` 表。
- 依赖现有 `/api/chat` SSE 链路。
- 依赖现有前端继续传 `conversation_id`。
- 依赖现有 `get_coach_context` 工具读取长期学习上下文。

## 设计决策

- **上下文来源**：跨轮短期上下文以 `agent_message` 为准，不以 `MemorySaver` 为准。
- **历史范围**：第一版只取最近 20 条 `user` / `assistant` 消息。
- **工具历史**：第一版跳过 `tool` 消息，避免 tool call / tool result 配对风险。
- **thread_id**：使用 `conversation_id:user_message_id`，让 `MemorySaver` 只服务单轮 tool loop。
- **owner 校验**：对话归属不匹配返回 404，不暴露其他 owner 的 conversation 信息。

## Gate A：需求闸门

- [x] 是否确认本阶段只修 AI 教练当前会话上下文？
- [x] 是否确认不新增表、不改前端协议？
- [x] 是否确认 Day 1 只做 user/assistant 历史注入，不做 tool 历史增强？

## Gate B：设计闸门

- [x] 是否确认 `conversation_id -> agent_message -> recent history -> Agent` 为短期上下文主链路？
- [x] 是否确认长期画像/目标/计划/图谱继续通过 `get_coach_context` 工具读取？
- [x] 是否确认 `MemorySaver` 不作为跨轮记忆真源？
- [x] 是否确认历史注入是每轮固定行为，不依赖用户是否提到“刚才/之前”？

## Gate C：学习闸门

> Gate C 必须由用户确认，AI 不得代勾。

本阶段编码前，用户需要确认理解以下最小点：

- [x] `conversation_id` 是当前会话上下文锚点。
- [x] 最近 N 条历史消息需要在每轮模型调用前显式注入。
- [x] Python 进程内 `MemorySaver` 重启后会丢，不能作为生产级跨轮记忆。
- [x] LangChain `HumanMessage` / `AIMessage` 分别对应用户消息和助手消息。

## Gate D：编码闸门

- [x] 是否确认只改 `agent-service/app/api/chat.py` 和 `agent-service/app/agents/learning_coach.py`？
- [x] 是否确认保存当前用户消息前先读取历史，避免当前消息重复注入？
- [x] 是否确认已有 `conversation_id` 时必须校验 owner？
- [x] 是否确认本阶段验收方式为静态检查 + 最小对话回归？

## Gate E：验证闸门

- [x] 新建对话第二轮能回答“刚才说过的薄弱点”。
- [x] 刷新页面后继续同一会话，AI 能引用前文。
- [x] 重启 `agent-service` 后继续同一会话，AI 仍能引用前文。
- [x] 新对话创建、历史回放、待确认建议创建不回归。
- [x] agent-service 导入检查通过。

## Gate F：沉淀闸门

- [x] `progress-log.md` 已记录本阶段事实。
- [x] 如出现可复用踩坑，`pitfalls.md` 已记录。
- [x] 输出闭环产出物检查，等待用户确认后再进入下一闭环。

## Day 1 实施计划

### Step 1：读取历史

实现内部函数：

```text
load_recent_chat_history(db, conversation_id, limit=20)
```

规则：

- 查询 `agent_message`。
- role 只取 `user` / `assistant`。
- 最近 20 条，最终按时间正序返回。
- 空内容跳过。
- 转换为 `HumanMessage` / `AIMessage`。

### Step 2：调整 `/api/chat`

处理顺序：

```text
verify token
find or create conversation
validate owner
load recent history
save current user message
messages = history + current user
thread_id = "{conversation_id}:{user_message_id}"
agent.invoke(...)
save assistant/tool messages
```

### Step 3：补充 prompt

增加规则：

```text
每轮对话都会收到当前会话的最近历史消息。回答任何问题时，都应结合这些历史消息理解用户意图、指代和上下文。
当用户询问“刚才、之前、当前会话、我们聊过”等内容时，必须优先依据传入的历史消息回答；如果传入历史中没有相关内容，明确说明“我没有看到更早记录”，不要声称当前会话没有聊过。
```

### Step 4：验证

优先做：

- Python 导入检查。
- 最小手动对话回归。
- 如本地服务和密钥不可用，输出可执行 curl/浏览器验收步骤。

## Day 2 TODO / 暂缓项

Day 1 验收稳定后，暂不进入 Day 2。当前 Agent 工具主要是读取画像、目标、计划、技能、图谱摘要和待确认建议；这些数据每轮可重新调用工具获取，比回放旧 tool result 更稳。历史 tool 消息注入会引入 assistant tool_calls / tool result 成对、顺序和长度控制等复杂度，当前收益不足，先作为 TODO 保留。

- 支持历史 tool 消息成对注入。
- 缺失 tool result 时跳过该步骤。
- 超长 tool result 注入摘要。
- 支持用户追问工具依据。

## Day 3 候选计划

Day 2 稳定后再进入 Day 3。

- 历史条数环境变量配置。
- 单条消息长度限制。
- 总 token 预算。
- 对话摘要策略设计。

## 产出物检查模板

每个闭环完成后输出：

1. 文件变更清单。
2. 验收结果。
3. 当前 Gate 状态。
4. 下一步是否等待用户确认。
