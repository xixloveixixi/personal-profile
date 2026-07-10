# Learning Knowledge Graph 设计

> 创建日期：2026-06-15
> 状态：设计已按 2026-07-04 用户验收反馈更新；AI 上下文写入采用“用户确认后保存”方案

## 背景

当前 Learning Coach 的生成依据主要来自学习画像、学习目标、学习计划和用户输入偏好。为了让 AI 教练的目标制定、学习路径规划和能力分析更有结构化依据，需要在学习工作台内增加私有知识图谱能力。

第一版知识图谱不做公开展示，不做复杂图谱画布，优先让 AI Coach 能读取图谱并把它作为计划生成和聊天分析的依据。

2026-07-04 用户验收后补充决策：知识图谱不能作为普通用户主界面暴露。用户真正需要的是 AI 教练在对话中自然获取、使用和确认上下文。节点、关系和内部枚举只作为系统实现细节保留在高级管理、调试路由和 API 中；普通用户不需要进入独立图谱页面。

## 目标

第一版覆盖三个核心目标：

1. 学习路径规划：根据目标、依赖关系、薄弱点和下一步关系，推导学习顺序。
2. 能力画像分析：展示当前掌握的技能、知识点、项目证据和薄弱点。
3. AI 教练上下文：让 Learning Coach 在生成计划和聊天建议时读取目标相关子图，并把缺失背景转化为可确认的 AI 建议。
4. 用户确认写入：AI 从对话中识别出的卡点、推荐资料和目标背景只能先成为待确认建议，用户确认后才写入正式上下文。

## 非目标

第一版明确不做：

- 不做公开个人站展示。
- 不做复杂图谱画布或拖拽编辑。
- 不做 AI 直接写入图谱。
- 不要求用户理解或手动维护 `recommended_resource`、`has_weakness`、`node`、`edge` 等内部概念。
- 不把“缺少资料/卡点”设计成用户必须手填的表单任务。
- 不做多 Agent 协作。
- 不替代现有学习画像、学习目标、学习计划，只作为补充依据。

## 方案选择

采用“CRUD + 目标相关子图 + 简单路径推荐”方案。

原因：

- 比纯 CRUD 更能服务 AI Coach 的生成依据。
- 比完整图谱平台范围更可控。
- 能复用当前 Go 后端、MySQL、Next.js Admin、Python Agent tools 的既有模式。

## 导航与页面位置

普通用户主入口是 `/admin/learning/chat` 的 AI 教练对话页。

知识图谱路由 `/admin/learning/knowledge-graph` 保留为高级/调试入口，但不出现在学习工作台主菜单中。该路由用于开发、排错、初始化和内部调试，不作为普通用户主流程，也不作为当前阶段用户验收项。

AI 教练聊天页承担用户侧上下文确认体验：

- AI 在对话中读取学习画像、目标、计划、进度、技能、项目和知识图谱。
- 当 AI 从对话中推断出卡点、资料或背景补充时，先生成待确认建议。
- 待确认建议跟随相关 AI 回复展示在消息下方，用户可以确认记下或忽略；不在对话顶部做独立队列。
- 缺失背景由 AI 在对话里追问或说明，不要求用户进入独立页面管理。

## 数据模型

### knowledge_node

表示图谱中的节点。

核心字段：

- `id`：主键。
- `owner_id`：所属用户，当前单 owner 默认为 1。
- `node_type`：节点类型。
- `name`：节点名称。
- `slug`：稳定标识，用于初始化幂等 upsert。
- `description`：说明。
- `status`：状态，如 `active` / `archived`。
- `mastery_level`：掌握程度，可选，用于技能和知识点。
- `importance`：重要度，可选，用于目标相关排序。
- `metadata`：JSON 扩展字段，用于来源、外部链接、关联业务 ID。
- `created_at` / `updated_at` / `deleted_at`。

第一版节点类型：

- `skill`：技能，如 React、Next.js、Go、MySQL。
- `concept`：知识点，如 Server Components、JWT、GORM、SSE。
- `project`：项目/作品，如 personal-profile、Learning Coach。
- `goal`：学习或职业目标。
- `weakness`：薄弱点。
- `resource`：资料、课程、文章。

### knowledge_edge

表示两个节点之间的关系。

核心字段：

- `id`：主键。
- `owner_id`：所属用户。
- `source_node_id`：源节点。
- `target_node_id`：目标节点。
- `edge_type`：关系类型。
- `weight`：权重，可选，用于排序和推荐。
- `description`：关系说明。
- `metadata`：JSON 扩展字段。
- `created_at` / `updated_at` / `deleted_at`。

第一版关系类型：

- `depends_on`：A 依赖 B。
- `contains`：A 包含 B。
- `supports_goal`：A 支撑目标。
- `used_in_project`：A 用在项目中。
- `has_weakness`：A 存在薄弱点。
- `recommended_resource`：A 推荐资料。
- `next_step`：从 A 下一步学习 B。
- `proves`：项目或证据证明掌握某技能或知识点。

### knowledge_suggestion（下一步扩展）

`knowledge_suggestion` 表示 AI 从对话或计划生成过程中提出的上下文补充建议。该设计用于解决“用户不知道资料和卡点该怎么写”的问题：用户不需要主动理解图谱结构，AI 负责提出候选，用户只负责确认事实是否成立。

核心字段规划：

- `id`：主键。
- `owner_id`：所属用户。
- `suggestion_type`：建议类型，如 `weakness`、`resource`、`context_update`、`edge`、`goal_update`、`plan_update`。
- `status`：`pending` / `accepted` / `rejected` / `expired`。
- `goal_id`：关联目标，可空。
- `source_conversation_id` / `source_message_id`：建议来源。
- `title` / `description`：用户可读标题和说明。
- `payload`：确认后要写入的结构化内容。
- `reason`：AI 认为应该沉淀该上下文的依据。
- `resolved_at`：确认、拒绝或过期时间。

写入规则：

- AI 只能创建 `pending` 建议，不能直接写 `knowledge_node` / `knowledge_edge`。
- 用户确认后，由 Go 后端把建议转换为正式节点、关系、学习画像白名单字段、学习目标或学习计划。
- 用户编辑后确认时，以编辑内容为准。
- 用户忽略后保留 `rejected` 状态，避免 AI 对同一目标反复提出相同建议。
- 该表进入实现前必须先同步冻结到 `docs/dev-harness/schema.md` 与 `docs/dev-harness/api-contract.md`。

#### 画像更新建议

`context_update` 第一版只支持学习画像更新建议，不支持任意长期记忆或任意 JSON 写入。AI 教练在对话中发现学习偏好、背景摘要、技能摘要、短板摘要、目标岗位或简历快照需要更新时，只能创建待确认建议，用户确认后才写入 `learning_profile`。

payload 结构固定为：

```json
{
  "target": "learning_profile",
  "updateType": "profile_update",
  "patch": {
    "learningPreference": "项目驱动实战、面试导向",
    "skillSummary": "React + Go + LangGraph 项目实践"
  }
}
```

白名单字段固定为：`targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。后端 accept 时只做 patch/merge，不整条替换画像；未出现在 patch 中的字段保持不变。任何非白名单字段、非 `learning_profile` target、非 `profile_update` updateType 都返回 `40001`。

#### 目标与计划建议

AI 教练不能把目标、计划和画像混在一个 `learningPreference` 字段里。建议创建前必须按写入目标做语义分流，分类优先级为：计划 > 目标 > 画像。

- 出现明确月份、周次、频率、每天/每周投入时间或任务列表时，生成 `plan_update`，确认后写入 `learning_plan`，必要时创建 `learning_task`。
- 出现结果导向、职业方向、阶段目标、截止时间或主攻技术栈时，生成 `goal_update`，确认后写入 `learning_goal`。
- 只有稳定背景、长期学习偏好、技能现状或长期弱点，才生成 `context_update/profile_update`。

同一次对话可以拆成多张待确认卡片。例如：

- `goal_update`：标题“秋招后端岗冲刺”，描述“Go 主学，Java 辅学，结合实习代码阅读补齐工程能力”。
- `plan_update`：标题“2026 年 7 月秋招学习计划”，内容“周中每天 2h，W1 Go 并发，W2 MySQL，W3 Agent，W4 后端实战整合，实习间隙读 Java 代码”。
- 仅当用户表达“我长期更适合周中碎片化、周末整块学习”这类稳定偏好时，才更新 `learningPreference`。

`goal_update` payload 只能写 `title`、`description`、`goalType`、`priority`、`deadline`、`status`。`plan_update` payload 只能写 `learning_plan` 的基础字段，并可携带任务列表创建关联 `learning_task`。具体字段白名单以 `docs/dev-harness/api-contract.md` 和 `docs/dev-harness/schema.md` 为准。

## 初始化策略

第一版采用“从现有数据初始化 + 手动维护”。

初始化来源：

- 学习目标：生成 `goal` 节点。
- 学习计划和任务：生成 `concept` 或 `resource` 候选节点，并可建立 `supports_goal` / `next_step` 关系。
- 公开技能：生成 `skill` 节点。
- 项目数据：生成 `project` 节点，并可建立 `used_in_project` / `proves` 关系。

初始化规则：

- 使用 `slug` 和来源标识做幂等 upsert。
- 初始化只追加或更新系统生成的数据，不删除用户手动维护的数据。
- 已有手工节点保留原版本，除非通过调试/API 能力显式覆盖；普通用户不需要手工维护节点或关系。

## 后端接口

接口需先写入 `docs/dev-harness/api-contract.md` 冻结后再实现。

建议接口分三类。

节点管理：

- `GET /api/private/learning/knowledge/nodes`
- `POST /api/private/learning/knowledge/nodes`
- `PUT /api/private/learning/knowledge/nodes/:id`
- `DELETE /api/private/learning/knowledge/nodes/:id`

关系管理：

- `GET /api/private/learning/knowledge/edges`
- `POST /api/private/learning/knowledge/edges`
- `PUT /api/private/learning/knowledge/edges/:id`
- `DELETE /api/private/learning/knowledge/edges/:id`

Agent 读取与初始化：

- `POST /api/private/learning/knowledge/initialize`
- `GET /api/private/learning/knowledge/summary`
- `GET /api/private/learning/knowledge/goals/:goalId/graph`
- `GET /api/private/learning/knowledge/goals/:goalId/next-path`

后续建议确认接口：

- `GET /api/private/learning/knowledge/suggestions`
- `POST /api/private/learning/knowledge/suggestions`
- `POST /api/private/learning/knowledge/suggestions/:id/accept`
- `POST /api/private/learning/knowledge/suggestions/:id/reject`

这些接口在当前文档中是设计方向，不代表已冻结契约。进入实现前必须先补充请求、响应、错误码和关联表。

## Agent 工具

Python Agent 第一版新增只读工具，不允许直接写图谱。

建议工具：

- `get_coach_context(goal_id=0)`：读取薄的统一教练上下文，内部聚合画像、目标、计划、任务、进度、技能、图谱摘要、目标相关背景、下一步路径和待确认建议。
- `get_knowledge_graph_summary()`：读取整体能力图谱摘要。
- `get_goal_related_graph(goal_id)`：读取某个目标相关的技能、知识点、薄弱点、资源和项目证据。
- `suggest_next_learning_path(goal_id)`：基于 `depends_on`、`next_step`、`has_weakness` 和 `recommended_resource` 生成候选学习路径。

下一步新增建议工具：

- `propose_context_suggestion(...)`：把 AI 从对话中识别出的卡点、资料、目标、计划、画像或关系补充保存为待确认建议。

权限边界：

- `get_*` / `suggest_next_learning_path` 读取正式上下文。
- `propose_context_suggestion` 只能创建建议记录；画像更新必须走 `context_update/profile_update` 建议，学习目标必须走 `goal_update`，学习计划必须走 `plan_update`。
- Agent 不拥有直接写 `knowledge_node` / `knowledge_edge` 的工具，也不直接调用学习画像更新接口。

计划生成逻辑调整：

- 当前计划生成依据是学习画像、选中学习目标和用户偏好。
- 新增目标相关知识子图作为第四类上下文。
- Prompt 需要要求模型解释计划与图谱依据之间的关系，例如“为什么先学这个”“它解决哪个薄弱点”“它支撑哪个目标”。

聊天逻辑调整：

- 当用户询问学习状态、目标差距、学习路径、技能薄弱点、项目证明点或下一步建议时，Agent 应优先读取 `get_coach_context`。
- `get_coach_context` 是薄统一层，不新增表、不替代业务真源，只把现有业务数据和目标相关图谱压缩成 AI 可用上下文。
- 当 `get_coach_context` 的目标上下文不足时，Agent 再按需读取 `get_goal_related_graph` 或 `suggest_next_learning_path`。
- 当图谱数据缺失时，Agent 不应要求用户手工补节点或关系，而应在对话中继续追问或直接提出待确认建议。
- 当 Agent 根据对话推断出薄弱点、推荐资料、学习目标、学习计划或学习画像补充项时，应展示建议卡片，并说明“确认后会作为 AI 教练后续建议的背景”。

## 前端体验设计

普通用户页面：`/admin/learning/chat`。

页面区域：

1. 对话区：用户与 AI 教练交流目标、卡点、进度和下一步计划。
2. 回复下方建议卡片：展示 AI 从当前回复中提出的上下文补充，支持确认、忽略；编辑后确认后续补齐。
3. 历史对话：保持原有历史列表、回放和删除能力。
4. 缺失背景：由 AI 在回复中自然说明或追问，不作为独立图谱页面任务。

高级/调试页面：`/admin/learning/knowledge-graph`。

- 保留上下文概览、目标上下文、同步现有学习数据、节点管理、关系管理和 Agent 使用预览。
- 不在普通用户导航中出现。
- 用于开发验证、排错和 owner 内部调试；节点/关系维护不是当前阶段用户验收项。

第一版不做复杂图谱画布。若需要简单可视化，仅做只读摘要卡片或轻量关系列表。

## 权限与安全

- 所有接口走 `/api/private/*`，必须登录。
- 所有数据按 `owner_id` 隔离。
- 删除采用软删除。
- AI 第一版只有读取权限，不直接创建、更新、删除节点和关系。
- AI 后续即使获得上下文写入能力，也只能创建建议草稿，不能直接写正式图谱。
- 上下文建议必须进入“建议草稿 → 用户确认 / 编辑后确认 / 忽略 → 保存或拒绝”的流程。
- 被忽略的建议要记录状态，避免同一建议在相同上下文下反复出现。

## 验收标准

第一版完成后应满足：

- 学习工作台左侧菜单不出现独立“AI 教练上下文”入口。
- 用户在 AI 教练回复下方完成待确认建议的确认或忽略，页面顶部不展示独立建议队列。
- 用户无需理解图谱节点和关系，也能通过 AI 回复和建议卡片理解 AI 想记下什么。
- AI Coach 优先通过薄的 `get_coach_context` 获取综合学习背景，只有需要明细时再读取具体工具。
- 普通用户界面不能把 `recommended_resource`、`has_weakness` 等内部关系类型作为主文案暴露给用户。
- 节点/关系 CRUD 作为内部调试/API 能力保留，但不作为普通用户验收项。
- 可以从现有学习目标、学习计划/任务、公开技能、项目数据初始化图谱。
- 可以按目标查看相关子图摘要和推荐学习路径。
- AI 根据对话推断出的卡点或资料必须先形成待确认建议，不能直接写入正式上下文。
- AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- AI Coach 聊天时能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。
- `npm run build` 通过。
- 后端接口 curl 验证通过。
- agent-service 导入或启动验证通过。

## 分阶段落地建议

### Day 1：契约冻结

- 在 `schema.md` 冻结 `knowledge_node` 和 `knowledge_edge`。
- 在 `api-contract.md` 冻结节点、关系、初始化、摘要、目标子图、路径推荐接口。
- 更新 `stage-plan.md` 增加知识图谱阶段。

### Day 2：后端闭环

- 实现 migration、model、repository、handler 和路由。
- 完成节点/关系 CRUD、初始化、summary、goal graph、next path。
- 用 curl 验证接口。

### Day 3：前端高级页

- 保留 `/admin/learning/knowledge-graph` 高级/调试路由。
- 实现上下文概览、目标上下文、缺失背景和同步现有学习数据；节点/关系维护只作为内部调试能力，不进入用户验收。
- 完成登录态下浏览器验证。

### Day 4：Agent 接入

- Python tools 新增图谱读取工具。
- 计划生成 prompt 增加目标相关知识子图。
- Learning Coach 系统提示词补充图谱使用原则。
- 验证聊天和计划生成能引用图谱依据。

### Day 5：AI 建议确认流（后续扩展）

- 冻结 `knowledge_suggestion` 表与建议接口契约。
- 将待确认建议处理放到 AI 教练聊天页，而不是独立图谱页面。
- Agent 新增 `propose_context_suggestion` 工具。
- AI Coach 聊天中在相关回复下方展示建议卡片，支持确认、编辑后确认和忽略。

### Day 6：AI 建议语义分流（后续扩展）

- 补充 `goal_update` / `plan_update` 的 accept 写入逻辑。
- Agent 提示词按计划 > 目标 > 画像拆分待确认建议，禁止把短期计划写入 `learningPreference`。
- 前端按建议类型展示“更新学习目标 / 新增学习计划 / 更新学习画像”。
- 验收同一用户输入能拆成目标卡片和计划卡片，并且确认后分别写入 `learning_goal` 与 `learning_plan` / `learning_task`。
- 确认后由 Go 后端写入正式上下文。

## 开放问题

- `mastery_level` 是否使用固定枚举，建议初版使用 `unknown/learning/familiar/proficient`。
- 初始化项目数据时，是否从公开项目表读取，需以当前已落地项目表为准。
- 推荐路径第一版采用规则排序，不引入图数据库或复杂图算法。
- `knowledge_suggestion` 的去重规则需要在实现前确认，建议以 `owner_id + goal_id + suggestion_type + payload hash` 做相同建议判断。
- AI Coach 聊天里的建议卡片是先只做确认/忽略，还是同时支持编辑后确认，建议采用用户已确认的 A 方案：每次写入前必须确认，编辑能力可以随前端成本分阶段实现。
