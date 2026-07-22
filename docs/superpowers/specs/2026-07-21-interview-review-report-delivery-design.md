# 面试复盘完整报告闭环设计

> 状态：已获用户确认，待实现
> 日期：2026-07-21
> 目标阶段：Stage 13 / FB-10
> 关联设计：[面试复盘与 Notion 证据库设计](./2026-07-14-interview-review-notion-knowledge-design.md)

## 1. 目标与范围

本轮完成一个可验证的“真实分析 → 结构化报告持久化 → 当前报告页展示 → 定向验收”闭环。输入继续使用已有的问答校正结果和当前用户简历资源，不恢复每次复盘临时上传简历，也不加入录音、双人对答、模拟面试或自动追问。

本轮包含：

- 复用现有异步 analyzing → completed/failed 状态机和轮询机制。
- Agent 按题检索当前用户的 resume_chunk 和私有 Notion 证据，不发送整份简历。
- 生成并校验逐题 0-10 分析：分数、理由、回答证据、理解判断、优点、缺点、改进建议、遗漏关键点。
- 生成并校验整场报告：平均分、整体评价、表达习惯、思维优势、思维短板、历史进步、持续问题、新发现问题、待加强项和训练行动。
- Go 校验问题 ID、评分范围、citation allowlist、Notion 页面元数据和行动证据，然后事务性保存 JSON、逐题分析、引用和 pending 行动。
- 报告页继续使用当前桌面端左报告/右行动、移动端上报告/下行动布局；补充评分和整场总结字段，不进行页面结构重构。
- 保留现有按需生成参考答案入口，不把参考答案混入首次分析请求。

本轮不包含：

- 不新增 MySQL 表、API 路径或新的上传入口。
- 不实现 trace/eval 固定回归集 UI；只保留已有 analyze/retry 链路，trace/eval 另做独立闭环。
- 不将分析结果自动写入长期画像、知识图谱、目标、计划或任务；训练行动仍必须由用户确认。

## 2. 现状约束

- API 和 schema 已冻结，业务代码只能遵循 docs/dev-harness/api-contract.md 与 docs/dev-harness/schema.md。
- 当前 Agent 已有确定性分析、简历向量检索、Notion 私有检索和 citation allowlist；本轮优先补齐契约字段的展示与服务端边界验证，不引入交互式 LangGraph。
- 当前详情页已经是 Row + Col 双栏结构：报告区域 lg={16}，训练行动区域 lg={8}，移动端通过 xs={24} 自动上下排列。
- 修改时只做报告字段和展示逻辑的聚焦修正，不覆盖其他用户改动。

## 3. 数据流与职责

详情页点击开始分析 → Go BeginAnalysis（owner + review lock）→ 后台调用 Agent analyze → Agent 按题检索 resume_chunk + 私有 Notion → 返回结构化 JSON → Go 校验 question/citation/score/action 约束 → MySQL 事务保存 → status=completed → 前端轮询读取 DTO 并在现有双栏布局中渲染。

- Agent 负责检索编排和候选分析，不拥有数据库写入权限，不直接写正式学习数据。
- Go 负责 owner 隔离、状态机、响应校验、幂等、事务和 pending 行动。
- Next.js 负责状态轮询、报告可读呈现、来源链接和行动确认交互。

## 4. 结构化输出校验

Go 在保存前必须确认：

- 每个当前问题恰好有一份分析，不能缺题、重复题或引用其他复盘的问题 ID。
- score 为 0-10；scoreRationale、answerEvidence、understanding、strengths、weaknesses、improvementAdvice、missingKeyPoints 均存在于结构化 payload 中。
- averageScore 为 0-10，并与逐题分数保持可解释的一致性。
- 每个 citation key 都来自 Agent 本轮返回的 citation 集合；Notion citation 必须有页面 ID和 URL。
- findings 和 actions 的证据题目、引用均属于当前复盘；action 类型仅允许 goal_update / plan_update。
- 任意校验失败都进入 failed/analysis，保留可 retry 的结构化草稿，不写入半成品报告。

## 5. 报告页展示

报告区按以下顺序展示，沿用现有卡片和栅格：

1. 复盘元信息和岗位摘要。
2. 整场概览：平均分、整体评价、表达习惯、思维优势、思维短板、历史进步、持续问题、新发现问题。
3. 亮点、风险与缺口、候选待加强项及其题目/引用证据。
4. 逐题复盘：问题、原回答、分数、评分理由、理解判断、优缺点、改进建议、遗漏关键点、现有分析摘要、来源标签、按需参考答案。
5. 右栏训练行动：pending/accepted/rejected/expired 状态和确认/拒绝按钮。

评分展示使用 0-10 分标签，并显示固定锚点说明：0 完全跑偏；3 有印象但理解有误；5 大方向对但浅；7 理解正确且有自己思考；10 深入透彻。

Notion 来源继续以标题链接展示；本次回答、简历片段和 AI 通用建议继续使用非外链标签。报告页不得展示真实简历路径、完整简历全文、embedding 或私有索引内部字段。

## 6. 错误与降级

- Agent 不可用、响应格式错误、无效引用或持久化失败：状态为 failed，页面展示脱敏后的 failureMessage，保留草稿并允许重新分析。
- Notion 无命中：使用 AI 通用建议标记，不伪造个人经历；若简历命中，则仍可使用简历片段作为个人依据。
- 当前简历未上传或向量不可用：分析仍可运行，但只能使用问答、Notion 或 AI 通用建议，并标记个人证据缺失。
- 页面轮询仅在 parsing/analyzing 时运行，页面失焦时停止；不新增 SSE。

## 7. 验收

- Agent 测试覆盖评分字段、平均分、简历检索、citation allowlist、缺少个人依据和空回答 0 分。
- Go 测试覆盖 Agent 响应校验、owner/question/citation 边界和保存状态转换。
- 前端类型检查和构建通过。
- 浏览器验证从已有 completed 或 ready session 进入详情页，确认整场概览、逐题评分字段、来源和右侧行动仍按当前双栏布局显示。
- npm run harness:check 与 git diff --check 通过。

## 8. 实施顺序

1. 先补 Agent/Go 输出契约中仍缺失的报告字段和校验测试。
2. 再补前端类型和详情页展示，保持双栏布局不变。
3. 运行定向测试、构建和静态检查。
4. 启动本机服务，进行真实分析轮询和报告页浏览器验收。
5. 更新 progress-log.md；如发现可复用问题，再更新 pitfalls.md。
