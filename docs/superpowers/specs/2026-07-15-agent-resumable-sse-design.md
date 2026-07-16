# AI Coach 可恢复 SSE 事件流设计

## 背景

AI Coach 已经基于 LangGraph `astream_events` 输出真实事件级 SSE，前端可以实时接收 `token`、`tool_call`、`tool_result`、`done` 和 `error`。但当前生成过程仍绑定在一次 HTTP 长连接里：页面刷新、网络断开或浏览器中止请求时，服务端 generator 可能被取消，前端只能依赖历史消息回放，无法恢复正在执行的同一轮 Agent run。

本闭环只解决一个技术点：把单次聊天响应提升为可记录、可补发、可续接的 Agent 运行事件流。

## 目标

- 每轮用户消息生成一个稳定 `run_id`。
- 每个 SSE 事件拥有单调递增的 `seq` 和可标准化复用的 SSE `id`。
- 服务端先将事件写入 `agent_stream_event`，再推送给在线连接。
- 客户端断线或刷新后，可以基于 `run_id + last_seq` 补发缺失事件。
- 生成任务与客户端连接解耦；客户端断开后，单进程内 Agent run 继续执行并持续落事件日志。

## 不做

- 不引入 Redis、消息队列或多实例广播。
- 不做服务重启后的 Agent run 继续执行；重启后只回放已落库事件，并返回不可继续的错误事件。
- 不改学习目标、计划、画像、知识图谱的业务写入逻辑。
- 不把工具事件展示成新的 UI 卡片；前端仍保持现有隐藏消费方式。

## 数据模型

新增 `agent_stream_event` 表：

- `run_id`：一次用户消息对应的一次 Agent run。
- `conversation_id`：所属会话。
- `owner_id`：所属用户，用于鉴权。
- `seq`：run 内递增序号，从 1 开始。
- `event_type`：`run_started` / `token` / `tool_call` / `tool_result` / `done` / `error`。
- `payload`：实际 SSE data JSON。
- `created_at`：事件产生时间。

唯一约束 `uk_run_seq(run_id, seq)` 保证补发顺序和幂等读取。

## API 设计

### `POST /api/chat`

保持原入口和请求体不变。响应仍为 SSE，但新增标准 SSE 字段：

```text
id: <run_id>:<seq>
event: token
data: {"type":"token","run_id":"...","seq":2,"content":"好"}
```

第一条事件固定为：

```json
{
  "type": "run_started",
  "run_id": "...",
  "conversation_id": 123,
  "user_message_id": 456,
  "seq": 1
}
```

现有前端只读 `data:` 的解析方式仍可兼容。

### `GET /api/chat/runs/{run_id}/events`

用于断线或刷新后的补流。支持：

- Query：`after_seq=12`
- Header：`Last-Event-ID: <run_id>:12`

服务端先从 `agent_stream_event` 补发 `seq > after_seq` 的已落库事件。如果 run 仍在当前进程执行，继续订阅实时事件直到 `done` / `error`。如果没有终止事件且当前进程也没有 active run，则返回 `error` 事件说明该 run 已不可继续。

## 服务端执行模型

1. `POST /api/chat` 完成鉴权、创建/校验会话、保存用户消息。
2. 创建 `run_id`，写入 `run_started` 事件。
3. 用 `asyncio.create_task` 启动后台 Agent run。
4. 当前 HTTP 连接只负责订阅事件日志和实时队列；连接断开只移除订阅者，不取消后台 run。
5. 后台 run 执行 LangGraph `astream_events`，每个模型 token 或工具事件先落库再广播。
6. 后台 run 结束后保存 tool / assistant 消息，更新会话时间，再写入 `done`。

## 前端续接策略

- 收到 `run_started` 后，把 `{ runId, conversationId, lastSeq }` 写入 `localStorage`。
- 每处理一个带 `seq` 的事件，更新 `lastSeq`。
- 收到 `done` 后清除 pending run，并重新加载会话列表和待确认建议。
- 页面初始化时，如果存在 pending run，先加载该会话历史，再调用补流接口；刷新场景从 `after_seq=0` 回放，以重建未落库的 assistant 临时内容。
- 普通网络中断时优先用当前 `lastSeq` 续接，避免重复 token。

## 验收

- 正常发送消息时，仍能实时看到 token 流，最终 `done` 后历史会话可回放。
- 人工中断前端连接后，后台 Agent run 不被取消，并可通过补流接口继续收到后续事件。
- 刷新页面后，前端能从 pending run 续接并最终进入 `done`。
- `token`、`tool_call`、`tool_result`、`done` 不丢、不重复。
- `npm run harness:check` 无 error。
