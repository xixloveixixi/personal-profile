# 面试复盘多题分析编排优化设计

> 日期：2026-07-23
> 状态：设计草案，待用户审阅
> 关联阶段：Stage 13 / FB-10 面试复盘与 Notion 证据库
> 关联设计：[面试复盘完整报告闭环设计](./2026-07-21-interview-review-report-delivery-design.md)

## 1. 背景与问题

一份面试复盘文档可能包含多道问题。当前 Agent 的分析流程已经不是“每道题单独调用一次 LLM”：它会先对每道题分别检索简历和 Notion 证据，然后把所有题目的上下文放入一次 LLM 分析请求中。

当前主要问题在于逐题检索是串行的：

```text
问题 1 检索
  → 问题 2 检索
    → 问题 3 检索
      → 所有题目一次 LLM 分析
```

当题目较多或回答、检索证据较长时，还会出现单次 LLM 输入过大、失败重试成本高和整场总结上下文过重的风险。

本设计将分析编排优化为：

```text
受控并行逐题检索
  → 动态 token 预算分批
  → 每批逐题分析
  → 精简逐题投影
  → 整场汇总
  → 现有 Go 校验与事务持久化
```

## 2. 目标与非目标

### 2.1 目标

- 将逐题 Notion、简历和 embedding 检索改为受控并行，默认最多同时处理 4 道题。
- 短文档保持一次 LLM 分析，避免优化后增加不必要的汇总调用。
- 长文档按估算输入 token 和题目数量动态分批，降低单次 LLM 上下文超限风险。
- 长文档批次只生成逐题分析；`findings`、训练行动和 `memoryCandidates` 由最终汇总阶段统一生成。
- 最终汇总只接收后端生成的、已校验的精简逐题投影，不重新接收完整回答、简历正文或 Notion 正文。
- 保持现有 API、MySQL schema、报告 DTO、citation allowlist、owner 隔离、异步状态机和原子持久化语义不变。
- 任一检索、批次分析或最终汇总失败时，整次运行进入 `failed/analysis`，retry 从头执行。

### 2.2 非目标

- 不新增 HTTP API、MySQL 表、批次检查点或前端局部完成状态。
- 不改变复盘状态机、报告字段、评分规则、训练行动确认语义或长期记忆写入边界。
- 不把每道题拆成一次独立的 LLM 请求。
- 不引入 LangGraph、异步检索接口改造或新的队列系统。
- 不把完整回答、简历全文、Notion 正文或 embedding 发送给最终整场汇总器。
- 不保存未完成批次的中间结果；部分完成的批次不能被前端读取或持久化。

## 3. 已确认的核心决策

### 3.1 两条分析路径

系统根据所有题目的估算输入规模和题目数量选择路径：

#### 短文档路径

当所有题目合计未超过单批 token 预算，且题目数量未超过单批上限时：

```text
最多 4 道题并行检索
  → 一次 LLM 调用
  → 逐题分析 + 整场报告 + findings + suggestions + memoryCandidates
```

这条路径尽量复用现有批量分析语义，保持短文档的调用次数、报告结构和成功路径兼容。

#### 长文档路径

当总估算 token 超过预算或题目数量超过上限时：

```text
最多 4 道题并行检索
  → 动态分批
  → 每批一次 LLM 调用，只生成该批逐题分析
  → 校验全部逐题结果
  → 后端生成精简逐题投影
  → 一次 LLM 汇总
  → 生成 report + findings + suggestions + memoryCandidates
```

最终汇总阶段只使用已经通过结构校验的逐题结果，避免跨批次重复生成 finding 或训练行动。

### 3.2 规模阈值

默认配置如下，全部属于 Agent 内部配置：

```text
INTERVIEW_REVIEW_MAX_RETRIEVAL_CONCURRENCY=4
INTERVIEW_REVIEW_MAX_BATCH_INPUT_TOKENS=8000
INTERVIEW_REVIEW_MAX_QUESTIONS_PER_BATCH=8
INTERVIEW_REVIEW_MAX_ANSWER_EVIDENCE_ITEMS=2
INTERVIEW_REVIEW_MAX_ANSWER_EVIDENCE_CHARS=500
```

短文档必须同时满足以下条件：

- 所有题目的估算输入 token 不超过 `MAX_BATCH_INPUT_TOKENS`；
- 题目数量不超过 `MAX_QUESTIONS_PER_BATCH`。

任意条件不满足即进入长文档路径。配置项可以在不改变业务逻辑的情况下根据真实模型表现调整。

## 4. 总体数据流

```text
用户已校正的 questions
  → Batch Retrieval Orchestrator
      ├─ question 1: embedding + Notion + resume + allowlist
      ├─ question 2: embedding + Notion + resume + allowlist
      └─ ...（最多 4 个并发 worker）
  → 按原始 sortOrder 恢复 QuestionContext 顺序
  → 估算每题输入规模并规划 batches
  ├─ 短文档：一次完整分析
  └─ 长文档：
       ├─ batch 1：逐题分析
       ├─ batch 2：逐题分析
       └─ ...
       → 校验所有逐题分析
       → CompactQuestionProjection
       → FinalReviewSummary
  → 合并 report/questions/citations/suggestions/memoryCandidates
  → 现有 Agent 响应校验
  → Go owner/question/citation/action 校验
  → MySQL 单事务保存
  → status=completed
```

所有题目的检索结果先作为独立返回值汇总，不允许 worker 直接写共享的 citation map 或结果数组。主线程按输入顺序合并，保证报告顺序和 citation 处理稳定。

## 5. 模块设计

### 5.1 Batch Retrieval Orchestrator

在 `agent-service/app/services/interview_analyzer.py` 中增加题目级检索和批量编排的清晰边界：

```text
retrieve_question_context(question)
  → QuestionContextResult

retrieve_all_question_contexts(questions)
  → 按上限 4 并行执行
  → 按原始输入顺序返回
```

单题函数负责：

- 生成当前题目的 query 和 query embedding；
- 查询 owner 隔离的 Notion 私有索引；
- 查询当前 owner 的简历 chunk；
- 按题目类型决定个人证据是否可以使用；
- 建立该题 citation allowlist；
- 返回该题的 `QuestionContext`、来源集合和检索状态。

批量编排使用受控线程池，因为当前 Notion、简历检索和 embedding provider 接口是同步函数。第一版不改造外部接口为 async，也不让 worker 修改共享状态。

并行边界：

- 默认最多 4 个题目同时执行；
- 并发上限由配置读取，并限制为正整数；
- 任一题检索异常即终止本次分析；
- 所有 worker 完成后，主线程统一合并 citation；
- 输出顺序始终与用户校正后的 `sortOrder` 一致。

### 5.2 Batch Planner

检索完成后，规划器为每道题生成待发送上下文并估算输入规模。估算至少包含：

- 问题文本；
- 回答文本；
- 题目类型和证据使用状态；
- 当前题目检索到的简历和 Notion 证据文本；
- 当前题目允许的 citation key 和必要来源元数据；
- 固定 system prompt 和结构化输出约束的保守开销。

规划使用保持原始顺序的 first-fit 策略：

1. 读取下一道题的估算 token。
2. 如果加入当前批次后未超过 token 预算且题数未达到上限，则加入当前批次。
3. 否则结束当前批次并创建新批次。
4. 如果单题自身超过预算，则该题单独成批，不与其他题合并。

规划器不截断用户回答或检索证据；单题超预算时保持内容完整，并通过独立批次控制上下文规模。估算值只用于路由和分批，不写入数据库，也不替代 LLM adapter 返回的真实 token 用量。

为防止配置错误导致无法收敛，运行时需要保证：

- token 预算和题目上限均为正整数；
- 并发上限至少为 1；
- 题目列表为空时沿用现有空输入错误边界，不创建成功报告；
- 单题超预算不会触发无限拆分。

### 5.3 Question Batch Analyzer

长文档路径为批次分析定义独立的内部响应契约：

```text
QuestionBatchAnalysis
  batchIndex
  questionResults[]
  traceSummary
```

批次 LLM 只能返回当前批次的逐题结果。每个结果必须包含现有逐题分析字段：

- score；
- scoreRationale；
- answerEvidence；
- understanding；
- strengths；
- weaknesses；
- improvementAdvice；
- missingKeyPoints；
- summary；
- evidenceCitationKeys；
- personalEvidenceStatus；
- questionType；
- questionTypeSource；
- retrievalStatus；
- evidenceUsage。

批次响应不得生成或接受：

- 整场 `report`；
- `findings`；
- `suggestions`；
- `memoryCandidates`。

批次结果立即做确定性校验：

- 返回的问题 ID 集合必须与本批次完全一致；
- 不允许漏题、重复题或引用其他批次的问题；
- 逐题评分字段必须完整，分数在 0-10 范围内；
- citation key 必须属于对应题目的 allowlist；
- `general_technical` 不得使用 `resume:` 或 `notion:` citation；
- 题目类型、检索状态和证据使用方式必须与后端上下文一致；
- `answerEvidence` 必须是当前题目回答的证据摘录，不能跨题拼接。

### 5.4 Compact Projection Builder

所有批次逐题结果校验通过后，后端生成最终汇总专用的精简投影：

```text
CompactQuestionProjection
  questionId
  question
  score
  scoreRationale
  summary
  strengths[]
  weaknesses[]
  improvementAdvice[]
  missingKeyPoints[]
  answerEvidence[]
  evidenceCitationKeys[]
```

其中 `answerEvidence` 每题最多保留 `MAX_ANSWER_EVIDENCE_ITEMS` 条，每条最多 `MAX_ANSWER_EVIDENCE_CHARS` 字符。它来自已校验的逐题分析，不重新读取原始回答。

精简投影明确不包含：

- 完整回答原文；
- 简历 chunk 正文；
- Notion 页面正文；
- embedding；
- Elasticsearch 内部字段；
- 未经过 allowlist 校验的 URL、页面 ID 或来源 key。

### 5.5 Final Review Summarizer

长文档最终汇总器接收：

- 复盘标题、公司、岗位、轮次、日期和 JD 摘要；
- 所有已校验的 `CompactQuestionProjection`；
- 当前题目 citation key 的服务端允许集合及问题归属关系；
- 生成 findings、训练行动和 memory candidate 所需的证据约束。

最终汇总器返回：

```text
FinalReviewSummary
  report summary fields
  findings[]
  suggestions[]
  memoryCandidates[]
```

最终阶段统一生成：

- `report.findings`；
- `suggestions`，后续由 Go 创建 pending `interview_review_action`；
- `memoryCandidates`，后续由现有复盘持久化事务处理。

最终阶段不能新增 citation key、URL、Notion page ID 或简历路径。`memoryCandidates.evidence.quote` 只能来自精简投影中的 `answerEvidence`。

短文档路径不单独调用该汇总器，而是继续使用一次完整分析调用，保持现有一次调用返回逐题结果和整场结果的行为。

## 6. 内部契约与校验边界

### 6.1 内部类型

实现层增加或等价拆分以下内部类型，具体命名可在实施阶段按现有 Python 模型风格确定：

- `QuestionBatchAnalysis`：当前批次逐题结果和脱敏 trace 统计。
- `CompactQuestionProjection`：最终汇总输入。
- `FinalReviewSummary`：整场 report、findings、suggestions 和 memory candidates。
- `BatchPlan`：批次索引、题目 ID、估算 token 和题目上下文。

这些类型仅服务 Agent 内部，不进入 API contract、MySQL schema 或前端类型。

### 6.2 Citation 规则

- 每道题的逐题分析只能引用该题 allowlist。
- `general_technical` 的个人检索结果即使存在，也必须按现有规则标记为 discarded，不能使用简历或 Notion 引用。
- findings 和 actions 的证据题目必须属于当前复盘。
- `memoryCandidates.evidence.questionId` 必须属于当前问题集合。
- `memoryCandidates.evidence.citationKey` 必须属于该题 allowlist，并与 `evidenceType` 前缀一致。
- `memoryCandidates.evidence.quote` 必须能在该题已校验的 `answerEvidence` 投影中找到来源；无法对应时整次分析失败。
- Agent 不得自行生成未由服务端提供的 citation key、URL、Notion page ID 或简历路径。

### 6.3 持久化边界

Agent 只有在全部批次和最终汇总成功后，才返回完整 `InterviewAnalyzeResponse`。现有 Go 流程继续负责：

- owner 隔离；
- 当前问题覆盖和重复校验；
- citation allowlist 和 Notion 元数据校验；
- 分数、平均分和 action payload 校验；
- MySQL 事务保存 report、逐题分析、citations、pending actions 和 memory event。

任一内部阶段失败都不返回可持久化的部分结果。Go 继续将失败标记为 `failed/analysis`，保留用户已确认的问答草稿并允许 retry。

## 7. Trace 与可观测性

继续复用 `interview_review_run`，不新增表字段。将以下脱敏统计放入现有 retrieval/tool summary：

```json
{
  "questionCount": 18,
  "batchCount": 3,
  "retrievalConcurrency": 4,
  "questionAnalysisCalls": 3,
  "summaryCalls": 1,
  "llmCalls": 4
}
```

短文档路径的统计为 `batchCount=1`、`questionAnalysisCalls=1`、`summaryCalls=0`。长文档路径的 `llmCalls` 为逐题批次数加最终汇总次数。

trace 不记录：

- 原始回答全文；
- 简历正文；
- Notion 正文；
- prompt 全文；
- API key、服务密钥或 embedding；
- 完整模型响应。

## 8. 错误、取消与重试

- 并行检索任一题异常：停止当前分析，进入 `failed/analysis`。
- 任一逐题批次返回非法 JSON、题目覆盖不完整、字段缺失或引用越界：整次分析失败。
- 最终汇总返回非法 JSON、缺少 findings/action/memory 约束或证据无法映射：整次分析失败。
- 不向用户展示已完成批次，也不写入部分 report。
- retry 重新执行检索、分批、批次分析、精简投影和最终汇总。
- 同一复盘的重复 analyze 仍遵守现有状态锁和幂等语义，不创建并行的第二个运行。
- 如果运行被取消或超时，按现有失败语义处理，不保留批次检查点。

## 9. 实施顺序

1. 提取当前逐题检索逻辑为可独立测试的题目级函数，保持单题 allowlist 语义不变。
2. 增加受控并行检索编排，并验证顺序、并发上限、异常传播和共享状态安全。
3. 增加 token 估算、短文档路由和 first-fit 动态分批规划器。
4. 增加批次逐题分析内部契约和批次级确定性校验。
5. 增加精简逐题投影和最终汇总器，统一生成 findings、suggestions 和 memory candidates。
6. 合并短文档/长文档结果，复用现有平均分计算、Markdown 格式化、Agent 响应校验和 Go 持久化。
7. 补齐 Agent 单元测试、Go 回归测试和 trace 统计测试。
8. 运行 type-check、build、Harness 检查，并进行多题长文档真实分析和失败 retry 验收。

每一步只推进一个可验证小闭环；不在本设计范围内修改 API/schema 或前端。

## 10. 验收标准

### Agent 离线测试

- 并行检索最终按原始问题顺序返回。
- 实际并发数不超过配置上限 4。
- worker 不直接修改共享 citation map 或结果数组。
- 检索异常能够终止当前运行并向上层传播。
- 预算未超限且题目不超过 8 道时只调用一次完整 LLM 分析。
- 超过预算或题目数量上限时进入动态分批。
- first-fit 分批保持题目顺序。
- 超长单题独立成批，不被截断或与其他题合并。
- 批次结果不能包含 report、findings、suggestions 或 memory candidates。
- 批次问题 ID、逐题字段、题型和 citation allowlist 校验有效。
- 精简投影不含完整回答、简历正文、Notion 正文和 embedding。
- 每题 answer evidence 的数量和长度受配置限制。
- 最终汇总只能使用精简投影。
- findings、suggestions 和 memory candidates 只由最终汇总阶段生成。
- memory candidate evidence 能映射到题目、citation key 和 answer evidence。
- 任一批次或汇总失败都不返回部分成功报告。
- retry 从头重跑。

### 现有回归与在线验收

- 现有 citation allowlist、owner 隔离、空回答、`general_technical` 证据边界和平均分计算测试继续通过。
- Go 端 Agent 响应校验、状态转换和事务持久化测试继续通过。
- TypeScript 类型检查和 Next.js 构建通过。
- `npm run harness:check` 通过。
- `git diff --check` 通过。
- 使用一份多题长文档完成真实分析，确认批次数、LLM 调用数、最终报告、findings、pending action 和 trace 统计正确。
- 模拟一次检索、批次分析或汇总失败，确认状态为 `failed/analysis`，没有半成品报告，retry 可以从头恢复。

## 11. 兼容性与风险

### 兼容性

- 对外 API 和前端 DTO 不变。
- MySQL 表结构和 migration 不变。
- 短文档仍保持一次完整分析调用。
- Go 仍是 owner 隔离、确定性校验、平均分计算和事务持久化的最终边界。
- Agent 仍不拥有正式学习数据的直接写权限。

### 风险与缓解

- **线程池放大外部压力**：使用配置化并发上限，默认 4，并测试实际并发不越界。
- **token 估算不准确**：采用保守估算，单题超预算独立成批，并保留可调配置；不把估算值当作真实用量。
- **长文档汇总丢失细节**：精简投影保留评分理由、summary、优缺点、改进建议、遗漏点、回答证据和 citation key；整场汇总不再需要个人资料正文。
- **批次间 finding 重复**：批次禁止生成 findings/actions/memory candidates，由最终汇总统一生成。
- **失败后部分结果泄露**：批次结果只在内存中存在，全部成功后才交给现有 Go 事务保存。
- **真实模型输出字段不完整**：批次和汇总分别执行严格结构化校验；失败进入 `failed/analysis`，不使用静默确定性评分替代。

## 12. 本设计不改变的边界

- 复盘问答仍由用户在分析前校正确认。
- 简历仍是独立维护的当前用户资源，按题检索 chunk，不发送整份简历。
- Notion 仍是私有个人证据库，不是本次复盘上传材料。
- citation 仍必须来自服务端 allowlist。
- AI 仍只能提出候选 findings 和 pending actions，用户确认后才进入正式学习数据。
- 复盘链路仍不调用知识图谱或直接写入知识图谱表。
- MySQL 仍是复盘和长期记忆的业务真源，检索索引仍是可重建派生层。
