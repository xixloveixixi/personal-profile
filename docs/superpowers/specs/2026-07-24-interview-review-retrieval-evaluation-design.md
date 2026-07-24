# 面试复盘检索效果评测设计

> 日期：2026-07-24
> 状态：设计已获用户确认，待实现
> 关联阶段：Stage 13 / FB-10 面试复盘与 Notion 证据库
> 关联设计：[面试复盘检索准确度优化](./2026-07-23-interview-review-retrieval-quality-optimization-design.md)

## 1. 背景与目标

Stage 13 已完成固定 query、Notion BM25 + kNN、简历词法 + 向量 RRF、候选去重、来源上限和条件式 Rerank 的实现与契约测试，但现有 7 个固定 eval case 主要验证证据边界、citation allowlist 和 fail-closed 行为，不能证明检索准确率相对旧方案提升。

本闭环建立一个可复跑、脱敏的检索质量 benchmark，用用户提供的真实简历作为 resume 语料，用真实 Notion 私有索引的本地 shadow snapshot 作为 Notion 语料，用合成面试问题构造 query，并在相同语料、问题和相关性标注上对比优化前后的检索结果。指标 runner 本身离线运行；Notion API/Elasticsearch 只在生成本地临时 snapshot 时以只读方式访问。

本闭环的结果可以支持带限定语的简历表述，例如“在自建合成面试问题 benchmark 上，Recall@5 从 X 提升至 Y”。不能把合成问题 benchmark 的结果表述为真实面试线上效果。

## 2. 范围与非目标

### 2.1 本轮范围

- 本地读取用户提供的 PDF 简历，沿用生产的 pypdf 提取、1000 字符 chunk、150 字符 overlap 规则。
- 从真实 Notion 私有索引导出本地 shadow snapshot，默认使用当前 `char-v1` 语料，并为来源保留稳定文档 ID。
- 当本机没有真实 Notion/Elasticsearch 配置时，允许使用仓库项目文档 proxy fixture 验证 runner 逻辑，但该结果不能作为真实 Notion 效果或简历收益数字。
- 创建约 30 道合成面试问题，覆盖项目经历、实习经历、混合问题、普通技术问题和无个人证据问题。
- 为每道问题建立人工可审查的 qrels，标记相关 resume/Notion chunk 及相关性等级。
- 以同一套 query、语料和 qrels 对比 baseline 与 optimized 两条检索策略。
- 输出 `Recall@1/3/5`、`MRR`、`nDCG@5`，分别报告 resume、Notion 和总体结果。
- 输出不包含简历正文、项目正文、电话号码、邮箱、URL 或模型请求的 JSON 与 Markdown 报告。

### 2.2 非目标

- 不把合成问题当作真实面试数据。
- 不把用户简历原文、chunk 正文或 qrels 中的私密文本提交到 Git。
- 不在指标 runner 中调用 Notion、Elasticsearch、embedding provider、DeepSeek 或其他外部服务；snapshot 准备阶段允许使用已配置的 Notion/ES 只读连接。
- 不修改 HTTP API、MySQL schema、前端页面或生产分析状态机。
- 不把已有 Rerank 合成在线验收结果与检索 Recall/MRR/nDCG 混成一个准确率数字。
- 不在本轮实现 Query Expansion 或多题批处理编排。

## 3. 数据边界

### 3.1 Resume 语料

评测命令通过显式 `--resume` 参数接收本地 PDF 路径。runner 只在进程内读取文件并提取文本，不复制原文件到仓库、不写入 SQLite、不打印正文，也不把正文写入结果报告。

resume chunk 使用生产处理器的固定配置：

```text
chunk_size = 1000
overlap = 150
```

每次运行根据 PDF 内容生成 `resumeCorpusFingerprint`，报告只保留哈希、chunk 数量和字符统计。resume source key 使用本次运行的稳定形态 `resume:eval-resume:<chunkIndex>`，不包含真实文件路径。

### 3.2 Notion 真实 shadow 语料

真实 Notion 数据已经接入过私有 Elasticsearch。本轮优先从当前真实索引生成本地 shadow snapshot，保留 `owner_id`、`notion_database_id`、页面 ID、chunk ID、当前 chunking version 和必要的检索字段。snapshot 生成后，指标 runner 不再访问 Notion 或 Elasticsearch。

snapshot 只保存在工作区外的临时目录或用户指定的本地数据目录。报告只记录页面数、chunk 数、chunking version、corpus fingerprint 和聚合指标，不输出页面正文、私有 URL、token 或完整 query。当前主评测使用已接入的 `char-v1` 语料；`heading-v2` 属于另一个标题感知切分设计，等实现后再做独立 A/B 评测，不在本闭环中假设它已经存在。

如果本机真实 Notion/Elasticsearch 配置暂时不可用，runner 可以切换到仓库项目文档 proxy fixture 进行逻辑回归。proxy 结果必须标记 `corpusType=notion_proxy`，不能与真实 Notion 结果合并，也不能用于简历收益数字。

### 3.3 合成问题与 qrels

问题文件和 qrels 是可审查的 benchmark 定义，不包含简历正文。问题覆盖以下类别：

- `project_experience`：询问项目设计、技术决策、故障处理和结果。
- `internship_experience`：询问实习经历、交付和协作。
- `mixed`：同时需要简历锚点和项目细节。
- `general_technical`：只评估通用技术回答，不应依赖个人证据。
- `no_match`：语料中不存在可靠个人依据的主题。

每道问题至少标记一个相关候选或明确标记 no-match。相关性等级使用：

```text
0 = 不相关
1 = 弱相关，可作为背景但不能直接支撑答案
2 = 相关，可支撑部分答案
3 = 高度相关，可直接支撑答案
```

qrels 只保存 `queryId`、`sourceType`、`sourceKey` 和等级，不保存候选正文。qrels 生成后必须先通过 fixture 校验和人工审阅，再用于正式指标计算。

## 4. 对比策略

### 4.1 Baseline

baseline 以 2026-07-23 检索优化前的生产行为为准，不通过切换当前工作区源码实现：

- resume：只按 query embedding 与 chunk embedding 的 cosine 分数排序。
- Notion：保留旧 lexical gate 行为，不把词法和向量召回作为独立候选路合并。
- 使用与 optimized 完全相同的 query、owner/source scope、候选数量和 qrels。

baseline adapter 是评测专用代码，必须在测试中用已知排序 fixture 校验其行为与 Git 历史版本一致，避免把当前实现误当作 baseline。

### 4.2 Optimized

optimized 调用当前检索优化定义的离线等价实现：

- 固定 query 字段：`question`、`answer`、`position`、`jdSummary`、`questionType`。
- Notion：BM25/词法候选与向量候选分别召回，再按排名贡献做 RRF。
- resume：词法候选与向量候选分别召回，再按排名贡献做 RRF。
- Notion 同页只保留最高排名 chunk；resume/Notion 的来源上限和候选池边界与生产一致。
- Rerank 不进入第一版主指标，避免外部模型随机性和私有文本出境影响结果可复现性。Rerank 继续使用已有定向测试和合成在线验收单独报告。

两条策略必须使用同一批 query、同一 corpus、同一 embedding fixture、同一排序 tie-break 规则，并保存数据集版本和配置版本。

## 5. 指标定义

### 5.1 Recall@K

对每个 query，若 top K 结果中至少出现一个 qrels 相关文档，则该 query 命中。分别计算 K=1、3、5，并按 query macro average 汇总：

```text
Recall@K = 命中的 query 数 / 有效 query 总数
```

### 5.2 MRR

对每个 query，取第一个相关结果的倒数排名；没有命中时为 0：

```text
RR = 1 / firstRelevantRank
MRR = 所有 query 的 RR 平均值
```

### 5.3 nDCG@5

使用 qrels 的 0-3 相关性等级计算 DCG@5，并除以该 query 理想排序的 IDCG@5。没有有效正例的 no-match query 不参与 nDCG 分母，但单独统计 false positive rate。

### 5.4 负例指标

`no_match` query 单独记录 top K 是否返回任何个人候选。报告至少包含：

- `noMatchFalsePositiveRate@3`
- `generalTechnicalPersonalEvidenceRate@3`
- baseline 与 optimized 的候选数量和来源分布

负例指标不能替代 Recall/MRR/nDCG，只用于验证优化没有扩大个人事实误用边界。

## 6. Runner 与报告

评测入口放在 `agent-service/evals/`，支持：

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python \
  evals/run_interview_retrieval_quality_eval.py \
  --resume /absolute/path/to/resume.pdf \
  --questions evals/interview_retrieval_quality_questions.json \
  --qrels evals/interview_retrieval_quality_qrels.json \
  --output /tmp/interview-retrieval-quality.json
```

runner 输出结构至少包含：

```json
{
  "datasetVersion": "interview-retrieval-v1",
  "resumeCorpusFingerprint": "sha256:...",
  "queryCount": 30,
  "sourceCounts": {"resume": 0, "notion": 0},
  "corpusType": {"resume": "local_pdf", "notion": "real_shadow"},
  "baseline": {
    "resume": {"recallAt1": 0, "recallAt3": 0, "recallAt5": 0, "mrr": 0, "ndcgAt5": 0},
    "notion": {"recallAt1": 0, "recallAt3": 0, "recallAt5": 0, "mrr": 0, "ndcgAt5": 0},
    "overall": {}
  },
  "optimized": {
    "resume": {},
    "notion": {},
    "overall": {}
  },
  "delta": {
    "recallAt5": 0,
    "mrr": 0,
    "ndcgAt5": 0
  },
  "negativeCases": {},
  "failures": []
}
```

实际报告不得保留上述示例的零值作为默认结果；当输入、qrels 或评测策略不完整时 runner 必须失败。Markdown 报告展示 absolute score、百分点变化和数据集限制，便于复核后写入简历。

## 7. 验收标准

- 使用提供的简历 PDF 能在本地完成文本提取和固定 chunk，失败时不产生半成品报告。
- 能从真实 Notion 私有索引生成当前 `char-v1` 本地 shadow snapshot；snapshot 失败时明确标记 unavailable，不伪造真实 Notion 指标。
- questions、qrels、corpus fingerprint 和配置版本可验证，缺 query、未知 source key、重复 qrels 或无正例 query 按规则失败。
- baseline 与 optimized 使用相同输入，且测试能检测到故意注入的排序回归。
- runner 能输出 resume、Notion real shadow（或明确标记的 proxy fixture）、overall 三组 Recall@1/3/5、MRR、nDCG@5 和 delta。
- `no_match` 与 `general_technical` 负例单独统计，不允许因为优化召回更多候选而掩盖个人证据误用。
- 报告和 Git diff 中不出现简历正文、联系方式、原始文件路径、私有 URL 或候选正文。
- 指标 runner 不访问网络、不调用 DeepSeek、不依赖 MySQL/Elasticsearch，并能从本地 snapshot 在当前 Agent 测试环境复跑；snapshot 准备命令另行记录其只读依赖。
- 增加 runner 单元测试、指标公式测试、baseline/optimized 差异测试和隐私输出测试。
- 结果只能以“自建合成面试问题 benchmark”限定语写入简历；在真实面试数据出现前，不宣称线上 Recall 或真实用户提升。

## 8. 交付顺序

1. 从本地简历生成临时 corpus 摘要，确认 chunk 数量和字段边界。
2. 从真实 Notion `char-v1` 私有索引生成本地 shadow snapshot，确认页面、chunk 和 owner/database scope。
3. 编写并审阅合成问题与 qrels，不把简历或 Notion 正文写入仓库。
4. 实现 baseline/optimized 离线 adapter 和指标计算器。
5. 实现 runner、报告和测试。
6. 使用简历和真实 Notion snapshot 运行一次完整 benchmark，复核指标、delta 和隐私输出。
7. 更新 `progress-log.md`，记录数据集性质、运行命令、指标和剩余限制。
