# 面试复盘检索准确度优化设计

> 日期：2026-07-23
> 状态：设计草案，待用户审阅
> 关联阶段：Stage 13 / FB-10 面试复盘与 Notion 证据库
> 关联设计：[面试复盘与 Notion 证据库设计](./2026-07-14-interview-review-notion-knowledge-design.md)
> 关联设计：[面试复盘多题分析编排优化设计](./2026-07-23-interview-review-batch-analysis-optimization-design.md)

## 1. 背景与问题

当前面试复盘已经具备按题检索个人证据的基础能力，但 Notion 和简历的检索链路不对称：

- Notion 生产检索已有 BM25、kNN 和 RRF 融合；
- 简历目前主要按当前 owner 的 `resume_chunk` 做 cosine 相似度排序，缺少词法召回；
- Agent 直接把问题、回答、岗位和 JD 摘要拼成 query，没有独立的 Query Rewrite/Query Expansion；
- 当前没有独立的候选 Rerank 阶段；
- 当前 Notion 检索存在词法 gate，可能让词面不一致但语义相关的候选无法进入后续混合检索。

本轮目标是提高“个人证据是否真正支持当前面试题”的准确度，同时控制 token、延迟和事实边界。

## 2. 核心决策

### 2.1 第一版不使用 Query Expansion

第一版不使用 DeepSeek 生成查询扩展，也不为每道题额外调用 LLM 生成多个 query。原因有三类：

1. **成本与延迟**：每道题额外调用 Query Expansion 会增加 token、调用次数和失败点，与多题分批分析的性能目标相冲突。
2. **事实边界**：查询扩展模型可能引入当前问题、回答和个人材料中没有出现的技术概念，造成错误召回。
3. **面试业务对齐**：项目经历题通常由简历中的项目锚点引出，Notion 是同一项目的详细经历证据。简历与 Notion 的项目名、技术栈和经历内容本来应当对齐，不需要先由 LLM 扩展成新的事实方向。

后续只有当固定查询、词法召回、向量召回和别名归一化经过评测仍存在稳定的漏召回问题时，才单独设计低频、批量式 Query Expansion。该能力不属于本轮实现范围。

### 2.2 固定检索输入

检索 query 由固定字段和固定模板确定性生成：

```text
question
answer
position
jdSummary
questionType
```

建议的结构化输入形态为：

```text
问题：{question}
回答：{answer}
岗位：{position}
JD 摘要：{jdSummary}
题型：{questionType}
```

这里的 `questionType` 是检索上下文和个人证据边界标记，不是自由生成的查询扩展。系统不修改用户原始问题和回答，不生成同义词 query，不把改写内容当成报告事实。

### 2.3 同时优化 Notion 和简历

Notion 与简历采用统一的题目级查询输入，但保持各自的数据源、过滤条件和检索实现独立：

```text
固定 query
  ├─ Notion：BM25 + kNN + RRF
  └─ 简历：BM25 + 向量召回 + rank fusion
```

- Notion 必须过滤当前 `owner_id` 和面试/项目经历专用 `notion_database_id`。
- 简历必须过滤当前 `owner_id` 和当前 `resume_document` 版本。
- 两个索引不互相回退，不把公开知识库作为个人证据来源。
- 简历全文和 Notion 全库都不能直接发送给面试分析模型。

## 3. 目标检索链路

```text
固定 query 构造
  → query embedding
  → Notion / 简历分别多路召回
  → 候选去重与基于排名的融合
  → 来源感知候选选择
  → 条件式 DeepSeek Rerank
  → 确定性证据筛选
  → citation allowlist
  → Prompt 拼接
  → 面试复盘 LLM 结构化生成
```

本轮不改变最终复盘 LLM 的职责：它仍然负责评分、逐题分析、整场报告、findings、训练行动和 memory candidates。检索层只负责返回真实、可追溯、与当前题目相关的候选证据。

## 4. Notion 检索设计

### 4.1 召回

Notion 使用固定 query 同时执行词法和向量召回：

- BM25/`multi_match`：检索 `page_title` 和 `content`，标题提高权重；
- Elasticsearch kNN：检索 `dense_vector`；
- 两路结果使用 RRF 或等价的 rank fusion 合并；
- 所有召回请求都强制带 `owner_id + notion_database_id` 过滤。

当前词法 gate 不应成为语义召回的硬阻断。实现时应将词法命中作为一路候选，而不是在没有词法命中时直接结束整个检索；如果 Elasticsearch 运行环境或兼容性仍需要 gate，必须通过离线评测证明它不会显著损失向量召回 Recall@K，并把 gate 结果记录到 trace。

### 4.2 候选约束

- Notion 初始候选最多保留 Top 3；
- 同一 Notion 页面最多保留 1 个 chunk；
- 同一页面多个 chunk 按融合排名只保留最高者；
- 页面标题、URL、page ID 和 chunk source key 由服务端维护；
- 模型只能选择服务端提供的 source key，不能生成或修改 Notion 元数据。

## 5. 简历检索设计

### 5.1 召回

简历从当前单路 cosine 相似度检索升级为两路召回：

- 词法召回：基于当前简历 chunk 的文本和固定 query，匹配项目名、技术名、组织名和经历关键词；
- 向量召回：使用固定 query embedding 检索当前 owner、当前简历版本的 `resume_chunk`。

两路结果不直接比较原始分数，而是先按排名做融合，避免 BM25、cosine 和其他向量分数处于不同量纲。

### 5.2 版本和隐私边界

- 查询必须同时过滤 `owner_id` 和当前简历版本；
- 旧简历 chunk 不得参与召回；
- 简历候选返回 source key、受限文本和必要元数据；
- 不向浏览器返回 embedding、真实存储路径或整份简历；
- 简历是个人经历证据，不能被模型改写成新的个人事实。

## 6. 候选融合与选择

### 6.1 统一使用 rank fusion

BM25、kNN 和简历 cosine 的原始分数不可直接相加。每一路先转换为排名贡献，再使用 RRF 或等价的 rank fusion：

```text
Notion BM25 rank
Notion kNN rank
简历 BM25 rank
简历向量 rank
  → rank fusion
  → 合并候选池
```

同一候选被多路召回时合并为一个候选，并累加其排名贡献；候选保留真实 source key、来源类型、正文和服务端元数据。

### 6.2 来源感知候选池

每道题在 Rerank 前最多保留 6 条候选：Notion 最多 3 条、简历最多 3 条。选择规则为：

1. 先按 source key 去重。
2. 如果 Notion 有有效候选，至少保留 1 条。
3. 如果当前简历有有效候选，至少保留 1 条。
4. 剩余名额按融合排名补足，最多 6 条。
5. 同一 Notion 页面最多保留 1 个 chunk。
6. 某一来源没有命中时不强行放入空结果。

这一步只保证候选池有机会比较两个来源，不代表两个来源都一定会进入最终 Prompt。

## 7. 条件式 DeepSeek Rerank

### 7.1 触发条件

Rerank 不是每道题无条件调用。满足以下任一条件时，才对当前题目的候选池执行 Rerank：

- Top 候选融合分接近，确定性排序无法明确区分；
- BM25 与向量召回结果冲突；
- Notion 与简历的 Top 候选相互冲突；
- 最高确定性相关性不足；
- 候选内容重复或缺少证据多样性；
- 固定评测标记该类题目需要语义重排。

没有触发条件时，直接使用确定性排序和独立的确定性置信度阈值。

### 7.2 请求边界

每道题最多发起一次 Rerank 请求，把 Notion 和简历候选合并交给 DeepSeek：

```text
当前问题与固定检索上下文
  + 最多 6 条真实候选
  → 一次 DeepSeek Rerank
```

Rerank 模型只负责判断候选是否能够支持当前问题，不负责：

- 生成查询扩展；
- 生成个人经历；
- 修改候选正文、标题、URL、owner 或 source key；
- 生成报告、评分或训练行动。

模型输出严格限制为候选 ID 和相关性分数：

```json
{
  "candidateId": "notion:page-id:0",
  "relevanceScore": 0.92
}
```

候选元数据由服务端保留，模型返回的 ID 必须属于本次请求候选集合，分数必须为 0-1。

### 7.3 结果筛选

Rerank 成功后：

- 按 `relevanceScore` 降序；
- 只保留 `relevanceScore >= 0.65` 的候选；
- 最多保留 Top 3；
- 没有候选达到阈值时，该资料源标记为 `no_match`；
- 不因为候选池存在弱相关内容而强行提供个人证据。

`0.65` 是 Reranker 专用阈值，配置化并通过固定评测集校准。它不适用于确定性回退排序。

## 8. Rerank 降级和确定性置信度

DeepSeek Rerank 超时、返回非法 JSON、返回未知候选 ID 或服务不可用时：

```text
DeepSeek Rerank 失败
  → 回退 rank fusion 的确定性排序
  → 使用独立 deterministic confidence threshold
  → 最多保留 Top 3
```

确定性阈值与 DeepSeek 的 `0.65` 完全独立，不能直接复用。该阈值必须通过固定评测集校准，并在实现进入 Gate E 前记录到配置和评测报告。确定性置信度不足时，资料源为 `no_match`，继续使用另一来源、回答证据或 `ai_general`。

降级信息写入现有脱敏 trace，例如：

```json
{
  "rerankAttempted": true,
  "rerankStatus": "fallback_deterministic",
  "rerankFailureReason": "timeout",
  "selectedCandidateCount": 2
}
```

Rerank 失败不阻断整次复盘，但低置信度候选不能因为降级而绕过过滤。

## 9. Citation 与 Prompt 边界

检索层完成最终证据选择后，才建立或更新本题的个人来源 allowlist：

- `answer:question:<id>` 始终由服务端提供；
- 只有通过最终候选筛选的 Notion/简历 source key 才能进入个人证据 allowlist；
- Notion 的标题、URL、page ID 和更新时间由服务端候选元数据补齐；
- 模型只能返回 source key，不能返回新的 URL、页面 ID 或简历路径；
- 没有达到相关性阈值时，不将弱相关候选送入 Prompt；
- 没有个人证据时使用 `ai_general`，但不能声称新的个人经历事实。

最终复盘 LLM 的 Prompt 只接收：

- 当前题目和用户原回答；
- 通过最终筛选的最多 3 条个人证据；
- 对应的 allowed citation keys；
- 检索状态、证据使用状态和题型边界。

它不接收完整简历、Notion 全库、embedding、未筛选候选或 Reranker 的内部 prompt。

## 10. 观测与评测

### 10.1 Trace

继续复用 `interview_review_run` 的脱敏 JSON 摘要，不新增数据库表或对外 API。每道题至少记录：

- query construction version；
- Notion lexical/vector hit count；
- resume lexical/vector hit count；
- fusion candidate count；
- Rerank 是否触发；
- Rerank 状态：`used` / `not_needed` / `fallback_deterministic`；
- Rerank 触发原因和失败原因；
- 最终选中候选数量；
- `no_match` 的资料源类型。

trace 不记录完整回答、简历正文、Notion 正文、embedding、prompt、密钥或完整模型响应。

### 10.2 固定评测集

在真实模型接入前，先建立或扩展固定检索评测集，至少覆盖：

- 简历项目名与 Notion 页面名称一致；
- 项目名略有差异但技术栈一致；
- 项目经历题与普通技术题的个人证据边界；
- BM25 命中但向量不命中；
- 向量命中但词面不一致；
- 简历与 Notion 同时命中；
- 候选内容重复；
- 两个来源互相冲突；
- 无个人证据；
- Rerank 超时或返回非法候选。

至少记录：

- Recall@K；
- Precision@K；
- MRR 或 nDCG；
- 个人证据引用准确率；
- `no_match` 误判率；
- Rerank 触发率、fallback 率和平均延迟；
- 每道题平均 token 和整场额外 token。

Query Expansion 暂不纳入第一版对比组；只有固定 query 方案的漏召回问题被评测确认后，才单独增加 Query Expansion 对照实验。

## 11. 实施顺序

1. 冻结固定 query 输入、候选 source key 和 trace 摘要规则。
2. 为 Notion 补齐 BM25/vector 两路召回结果的统一候选表示，并评估现有 lexical gate。
3. 为简历增加词法召回，与现有向量召回通过 rank fusion 合并。
4. 增加候选去重、同页单 chunk 限制和来源感知 Top 6 选择。
5. 增加确定性排序、触发条件和独立 deterministic confidence threshold。
6. 增加 DeepSeek Top-N 跨来源 Rerank、严格 JSON 校验和失败回退。
7. 将最终 Top 3 候选接入 citation allowlist 和现有 Prompt 编排。
8. 运行固定评测集，校准 `0.65` 和 deterministic threshold，并补充真实多题复盘验收。
9. 与已确认的多题并行/分批分析设计联调，确认每题 Rerank 调用不会破坏整体 token 和延迟预算。

每一步只推进一个可验证小闭环；本设计不要求修改复盘对外 API、MySQL 表结构或前端页面。

## 12. 验收标准

### Agent 离线验收

- 固定 query 只使用 `question`、`answer`、`position`、`jdSummary`、`questionType`，不触发 Query Expansion。
- Notion 召回同时覆盖 BM25 和 kNN，并正确执行 owner/database 过滤。
- 简历召回同时覆盖词法和向量，并正确执行 owner/current resume version 过滤。
- 不直接比较不同召回器的原始分数；rank fusion 顺序稳定。
- 同一 source key 去重；同一 Notion 页面最多一个 chunk。
- Rerank 前候选最多 6 条，并满足来源感知选择规则。
- Rerank 每题最多一次，只能返回候选 ID 和 0-1 分数。
- Rerank 成功时使用 `0.65` 专用阈值，最多保留 Top 3。
- Rerank 失败时使用独立 deterministic threshold，不能绕过最低置信度过滤。
- 未通过最终筛选的候选不进入 Prompt 或个人 citation allowlist。
- Rerank 不能新增或修改 source key、URL、page ID、owner 或正文。
- 没有有效个人候选时正确返回 `no_match`/`ai_general`，不生成虚假个人经历。
- trace 能区分 Rerank 使用、未触发和确定性降级。

### 集成验收

- 现有 Agent citation、owner 隔离、题型边界、空回答和结构化输出测试继续通过。
- Go 端 owner/question/citation 校验和复盘事务测试继续通过。
- 多题并行/分批分析仍能在每题检索完成后使用稳定的最终证据集合。
- `npm run type-check`、`npm run build`、`npm run harness:check` 和 `git diff --check` 通过。
- 固定评测集输出 Recall@K、Precision@K、MRR/nDCG、引用准确率、Rerank fallback 率和 token/延迟数据。
- 真实在线验收至少覆盖：项目题同时命中简历和 Notion、普通技术题丢弃个人证据、Rerank 故障回退、无个人证据和跨 owner 隔离。

## 13. 不改变的边界

- 复盘仍使用用户校正后的问题和回答作为正式分析输入。
- 简历仍独立维护，按当前 owner 和版本检索，不作为每次复盘临时上传材料。
- Notion 仍是长期个人证据库，不是本次复盘上传材料。
- MySQL 仍是复盘业务真源，检索索引是可重建派生层。
- Agent 只能提出候选 findings、训练行动和 memory candidates，不能绕过用户确认写正式学习数据。
- 复盘链路不调用公开知识库，也不因检索失败生成个人经历。
- 本轮不实现 Query Expansion；它是后续由评测结果决定的独立议题。
