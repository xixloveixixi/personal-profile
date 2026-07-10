# Knowledge Graph Sync And Integrity 设计

> 创建日期：2026-07-10
> 状态：设计与契约冻结阶段，进入实现前需完成 `api-contract.md` / `schema.md` / `stage-plan.md` 同步更新

## 背景

Stage 12 已经落地 `knowledge_node`、`knowledge_edge`、`knowledge_suggestion`，AI Coach 也能通过 `get_coach_context` 读取目标相关图谱。但真实验收中出现了一个关键问题：用户已经补充了薄弱点和资料，当前目标的图谱仍然显示缺少 `has_weakness` 和 `recommended_resource`。

根因不是“没有数据”，而是数据生命周期没有闭合：

- `learning_goal`、`learning_plan`、`learning_task` 是业务真源。
- `knowledge_node`、`knowledge_edge` 是 AI Coach 的内部上下文层。
- `knowledge_suggestion.accept` 可以写入正式业务数据或图谱，但 `plan_update` 目前只写 `learning_plan` / `learning_task`，不会同步生成图谱资源节点和推荐资料关系。
- 旧目标、软删除目标、已确认建议和当前目标之间可能发生漂移。
- `next-path` 只按图谱边读取，未结合计划起止时间和任务排序，导致 8 月任务可能排在 7 月任务之前。

本设计目标是补齐“业务真源 -> 图谱上下文层”的同步和完整性检查，而不是引入新的图数据库或让用户手工维护内部关系。

## 目标

1. 提供只读完整性检查接口，明确告诉用户当前目标的图谱缺什么、为什么缺、可如何修复。
2. 提供幂等同步接口，把当前目标关联的计划、任务、薄弱点、资料补齐到 `knowledge_node` / `knowledge_edge`。
3. `plan_update.accept` 成功后自动触发当前目标图谱同步，避免下一次创建计划后再次出现“目标没有图谱”的问题。
4. 优化 `next-path` 排序，优先使用当前时间线下应该执行的计划任务，而不是单纯按边返回顺序。
5. 保持现有 MySQL 图谱结构，不引入 Graphiti、Mem0、Neo4j 或新的长期记忆服务。

## 非目标

- 不新增图数据库。
- 不做普通用户可见的图谱编辑入口。
- 不恢复“高级管理仍作为主流程维护节点和关系”的产品定位；高级页只保留调试和排错能力。
- 不让 AI 直接写正式图谱。AI 推断仍必须先进入 `knowledge_suggestion`，用户确认后才写入。
- 不把所有历史聊天自动抽取为图谱记忆。本轮只处理已确认建议、目标、计划、任务与资料文本。
- 不做复杂图算法。`next-path` 第一版仍是规则排序。

## 参考项目取舍

GitHub 上相近方向的项目主要给出三类启发：

- Graphiti / Zep 类项目强调事实来源、时间有效性和失效处理。
- Mem0 类项目强调记忆的 add/search/update/delete 生命周期和去重。
- 学习 Agent + KG 项目强调从目标、能力和资源生成学习路径。

本项目当前问题不在存储能力，而在生命周期和同步规则。因此第一版只借鉴“来源、幂等、失效、诊断”的设计，不替换现有 MySQL 表。

## 数据边界

### 业务真源

- `learning_goal`：目标是否存在、是否软删除、当前目标 ID。
- `learning_plan` / `learning_task`：计划任务、时间线、状态、任务描述中的资料文本。
- `knowledge_suggestion`：AI 推断经用户确认的事实来源。
- `learning_profile`：稳定画像文本，不能被图谱同步反向覆盖。

### 图谱上下文层

- `knowledge_node`：AI Coach 可检索的目标、任务概念、薄弱点、资料节点。
- `knowledge_edge`：目标支撑、薄弱点、推荐资料、下一步关系。

图谱同步只能从业务真源补齐上下文层，不允许用图谱反向覆盖目标、计划、任务或画像。

## 同步规则

新增同步服务，建议落点为后端 repository/service 层，供接口和 suggestion accept 复用。

### 1. 目标节点

对当前 `learning_goal.id = goalId`：

- 若目标不存在、跨 owner 或已软删除，返回 `40400`。
- 幂等 upsert `knowledge_node(node_type=goal, slug=goal-<goalId>)`。
- metadata 固定包含：
  - `source: "learning_goal"`
  - `sourceId: <goalId>`
  - `syncSource: "graph_sync"`

### 2. 计划任务节点与 `supports_goal`

读取当前目标下未软删除计划和任务：

- 每个任务 upsert 为 `concept` 或 `resource` 节点，slug 为 `plan-task-<taskId>`。
- `taskType=resource` 时节点类型为 `resource`，其他任务默认 `concept`。
- 任务节点 metadata 包含 `source=learning_task`、`sourceId=taskId`、`goalId`、`planId`、`planStartDate`、`planEndDate`、`taskSortOrder`、`taskStatus`。
- 创建或更新 `taskNode -> goalNode` 的 `supports_goal` 边。

### 3. 资料文本解析与 `recommended_resource`

对任务描述中明确出现的资料行做保守解析：

- 支持 `资料：xxx`、`参考资料：xxx`、`资源：xxx`、`recommendedResources: xxx`。
- 多个资料用中文顿号、逗号、分号、换行或 Markdown 列表分隔。
- 每条资料 upsert 为 `resource` 节点，slug 为 `resource-task-<taskId>-<hash>`。
- resource node metadata 包含：
  - `source: "learning_task_resource"`
  - `sourceId: <taskId>`
  - `goalId`
  - `planId`
  - `taskId`
  - `text`
  - `extractedFrom: "learning_task.description"`
- 创建两类边：
  - `taskNode -> resourceNode` 的 `recommended_resource`。
  - `resourceNode -> goalNode` 的 `recommended_resource`，用于满足当前 goal graph 的 `missingSignals` 检查。

解析策略必须保守：没有明确资料前缀时不从普通描述中猜测资源，避免把任务说明误当资料。

### 4. 薄弱点关联

同步只处理已确认事实，不从画像文本直接生成薄弱点：

- 已存在 `knowledge_node(node_type=weakness)` 且 metadata 中能识别 `goalId`、`source=knowledge_suggestion` 或旧目标映射时，可补齐到当前目标。
- 已 accepted 的 `knowledge_suggestion(suggestion_type=weakness, goal_id=goalId)` 如果缺少正式图谱边，则补齐 weakness 节点和 `weaknessNode -> goalNode` 的 `has_weakness` 边。
- 不把 `learning_profile.weaknessSummary` 直接拆成节点。需要 AI 生成 pending weakness 建议并由用户确认后再写入。

### 5. 幂等与软删除

- 同步可重复运行，多次运行不得产生重复节点或重复边。
- 系统生成节点以 `owner_id + slug` 幂等。
- 系统生成边以 `owner_id + source_node_id + target_node_id + edge_type` 幂等。
- 同步不物理删除用户手工节点/边。
- 对软删除目标或计划，不新增新图谱关系；历史系统边是否软删第一版只做 integrity warning，不自动删除。

## 完整性检查

新增只读接口：

```text
GET /api/private/learning/knowledge/integrity?goalId=13
```

返回当前目标图谱是否可被 AI Coach 使用，以及可修复的问题列表。

第一版检查项：

- `goal_node_missing`：当前目标没有 `goal` 图谱节点。
- `goal_deleted_but_plan_active`：存在未软删除计划仍指向软删除目标。
- `plan_task_missing_supports_goal`：当前目标有计划任务，但缺少任务节点或 `supports_goal` 边。
- `accepted_weakness_missing_edge`：已确认 weakness 建议，但当前目标缺少 `has_weakness` 边。
- `accepted_resource_missing_edge`：已确认 resource 建议，但当前目标缺少 `recommended_resource` 边。
- `task_resource_text_not_synced`：任务描述存在明确资料文本，但没有 resource 节点或推荐资料边。
- `next_path_order_mismatch`：next path 顺序与计划时间线或任务 `sortOrder` 不一致。
- `orphan_goal_edges`：图谱边仍指向软删除或不存在目标节点。

每个 issue 至少包含：

- `type`
- `severity`: `error/warning/info`
- `message`
- `repairable`: 是否可由 sync 自动修复
- `evidence`: 相关 `goalId`、`planId`、`taskId`、`suggestionId`、`nodeId`、`edgeId`

## 同步接口

新增写接口：

```text
POST /api/private/learning/knowledge/sync
```

请求：

```json
{
  "goalId": 13,
  "scope": ["plans", "weaknesses", "resources"],
  "dryRun": false
}
```

规则：

- `goalId` 必填。
- `scope` 可选，默认 `["plans", "weaknesses", "resources"]`。
- `dryRun=true` 只返回将创建/更新/跳过的统计和预览，不写库。
- `dryRun=false` 执行幂等 upsert。

响应包含：

- `goalId`
- `dryRun`
- `nodeSummary`
- `edgeSummary`
- `issuesBefore`
- `issuesAfter`
- `actions`

`actions` 用于调试，不面向普通用户主流程展示。

## `plan_update.accept` 自动同步

`plan_update` 被用户确认后，后端已经创建或更新 `learning_plan` / `learning_task`。本次补充要求：

1. accept 前校验 `goalId` 存在、属于当前 owner、未软删除。
2. accept 成功后，在同一事务或事务提交后触发当前 `goalId` 的图谱同步。
3. 自动同步 scope 至少包含 `plans` 和 `resources`。
4. 如果同步失败，不应让 plan accept 静默成功但图谱缺失。第一版建议：accept 返回 `40001/50000` 并保持事务回滚；如果实现上选择事务后同步，则必须在 accept 响应中返回 `syncWarning`，并让 integrity 能检测出来。

推荐实现是把 plan accept 与图谱同步放到同一事务可复用逻辑中，避免“计划创建成功、图谱没同步”的中间状态。

## `next-path` 排序规则

目标相关 next path 第一版按以下优先级排序：

1. 未完成任务优先于已完成任务。
2. 当前日期所在计划或更早未完成计划优先于未来计划。
3. `learning_plan.start_date ASC`。
4. `learning_task.sort_order ASC`。
5. `learning_task.due_date ASC`。
6. 图谱边 `weight DESC`。
7. 节点 `importance DESC`。
8. `node.id ASC` 稳定兜底。

如果节点不是由 `learning_task` 同步而来，则回退到原有图谱规则：`next_step`、`has_weakness`、`recommended_resource`、`weight`、`importance`。

返回的每个 step 需要尽量带上可解释依据：

- `source`: `learning_task/knowledge_edge`
- `planId`
- `taskId`
- `planStartDate`
- `taskSortOrder`
- `status`
- `reason`

这样 AI Coach 在回答“下一步是什么”时能说明是基于 7 月计划 W1，而不是泛泛推荐。

## 前端定位

普通用户仍从 `/admin/learning/chat` 使用 AI Coach。图谱同步和完整性检查不新增普通用户主导航。

高级/调试页面 `/admin/learning/knowledge-graph` 可以增加两个 owner 调试能力：

- 按目标查看 integrity issues。
- 手动执行 sync / dryRun。

这些能力用于排错，不作为普通学习流程。AI Coach 聊天页只需要在读取到 `missingContext` 或 integrity warning 时，用自然语言说明“我需要先同步当前目标上下文”，并引导用户确认同步或重新生成建议。

## 验收标准

### 后端 curl 验收

1. 对目标 13 调 `GET /knowledge/integrity?goalId=13`，能明确列出缺少 weakness/resource 边或任务资料未同步的问题。
2. 对目标 13 调 `POST /knowledge/sync`，返回创建/更新/跳过统计。
3. 再次调用 sync，created 为 0 或不增加重复节点/边。
4. 再次调用 goal graph，`missingSignals` 中不再出现已修复的 `recommended_resource` / `has_weakness`。
5. 再次调用 next path，7 月计划任务排在 8 月计划任务之前。
6. 对不存在、跨 owner 或软删除目标调用 sync，返回 `40400`。

### Agent 验收

1. AI Coach 对“基于当前目标的图谱说明差距和下一步路径”必须先读取 `get_coach_context` 或 goal graph / next path。
2. 当 integrity 已修复后，回答中能明确引用图谱节点、关系、薄弱点和推荐资料。
3. 新确认一个 `plan_update` 后，不需要手动 initialize，下一轮 AI Coach 能读到该目标任务和资料。

### 文档与构建

- `api-contract.md` 已冻结 integrity / sync / next-path 排序 / plan accept 自动同步契约。
- `schema.md` 已冻结 metadata 约定，无需新增表。
- `stage-plan.md` 已新增 Stage 12 Day 10 小闭环。
- `npm run harness:check` 通过。

## 实施顺序

1. 文档闭环：写本设计，冻结 API/schema/stage-plan，更新 progress/pitfalls。
2. 后端闭环：实现 integrity + sync repository/service + handler/router，并补单元测试。
3. accept 闭环：`plan_update.accept` 调用同步逻辑并扩展返回结果。
4. next path 闭环：按计划时间线和任务排序调整推荐路径。
5. 前端调试闭环：高级页加入 integrity / sync 调试入口。

第一轮实现建议只做后端闭环和 curl 验收；前端调试入口可以作为下一小闭环，避免一次性扩大范围。
