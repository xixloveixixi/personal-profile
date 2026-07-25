# 面试复盘检索评测与运行时指标设计

> 日期：2026-07-25
> 状态：已获用户确认，待实现
> 关联阶段：Stage 13 / FB-10 面试复盘与 Notion 证据库

## 1. 目标

为当前面试复盘检索链路建立自动化指标闭环，覆盖两类问题：

1. 离线评测：固定评测集能够计算候选召回和最终引用质量。
2. 运行时观测：自动采集 embedding、Notion、简历、Rerank 和整场分析的请求数、错误率和耗时分布。

本设计不要求用户手动操作浏览器。真实线上 Recall@K 不在没有标准答案时伪造；部署后的真实环境只负责自动采集性能和状态，检索质量由带标准证据标注的评测集或受控脱敏标注获得。

## 2. 范围

### 2.1 做什么

- 扩展现有 `agent-service/evals/run_interview_review_eval.py`，输出 Recall@K、MRR、Precision 和 unsupported citation rate。
- 为固定评测 case 增加离线标准证据标注，标注只存在于 fixture 和评测结果中。
- 增加 Agent 内部 metrics 模块，使用 Prometheus Counter 和 Histogram。
- 暴露 Agent 内部 `/metrics` 端点，供部署环境的 Prometheus 抓取。
- 为 query embedding、memory、Notion、简历、candidate/rerank、LLM 和整体分析增加计时与状态计数。
- 增加指标公式、隐私边界、异常和 fallback 的自动化测试。

### 2.2 不做什么

- 不修改 Notion、简历、RRF、候选池或 Rerank 算法。
- 不修改面试复盘业务 API、MySQL 表结构或现有 `interview_review_run.retrieval_summary` 字段。
- 不把高频 metrics 写入 MySQL trace。
- 不把问题正文、回答、简历正文、Notion 正文、URL、source key、embedding 或 owner 标识放入 metrics label。
- 不接 Grafana，不实现线上 A/B，不用自动化测试结果代替真实线上流量指标。

## 3. 方案选择

### 3.1 仅扩展 MySQL trace

实现最简单，但每次分析都会增加 JSON 写入，无法高效提供 Histogram 分位数，也会扩大既有脱敏契约，因此不采用。

### 3.2 仅输出结构化日志

不需要新增 Python 依赖，但当前仓库没有明确的日志聚合设施，无法保证线上能够查询和计算 p95，因此不作为第一版方案。

### 3.3 离线评测 runner + Prometheus metrics

离线 runner 负责准确率，Prometheus Counter/Histogram 负责线上请求、错误率和耗时；MySQL trace 继续保存运行摘要。两类数据职责清晰，且能够分别用 fixture 和 metrics endpoint 自动验证。本设计采用此方案。

## 4. 离线评测

### 4.1 标准证据标注

在现有 `interview_review_eval_cases.json` 的 case 中增加可选 `relevant` 字段：

```json
{
  "relevant": {
    "notion": ["notion:page-project:0"],
    "resume": ["resume:resume-v1:0"]
  }
}
```

标注使用服务端稳定 source key，仅用于合成 fixture 和受控离线评测，不写入线上 trace。

### 4.2 评测阶段

runner 记录三组结果：

1. 原始召回结果：用于计算候选 Recall@K 和 MRR。
2. 去重及来源限制后的候选池：验证同页去重、Notion Top 3、简历 Top 3 和最多 6 条候选的边界。
3. 最终 citation：用于计算个人证据 Precision 和 unsupported citation rate。

普通技术题即使命中个人材料，也必须验证 `evidenceUsage=discarded`，不能把它计为个人证据召回失败。

### 4.3 指标定义

```text
Recall@K = Top K 候选中相关证据数 / 相关证据总数
MRR      = 第一个相关候选排名的倒数
Precision = 最终被引用且相关的个人证据数 / 最终个人证据引用数
Unsupported Citation Rate = 最终个人证据引用中无法支持题目的数量 / 最终个人证据引用数
```

没有相关个人证据标注的普通技术题不参与个人证据 Precision 分母，只单独断言个人证据被丢弃。

评测报告至少包含 case 数量、candidate Recall@3、candidate MRR、personal citation precision、unsupported citation rate 和 pass rate。所有标注只存在于离线 fixture，不进入线上 trace。

## 5. 运行时指标

### 5.1 指标名称

使用 `prometheus-client`，增加以下指标：

```text
interview_retrieval_requests_total{source,status,query_version}
interview_retrieval_errors_total{source,reason}
interview_retrieval_stage_duration_seconds{stage,source}
interview_analysis_duration_seconds{phase}
interview_rerank_requests_total{status}
interview_selected_candidates_total{source}
```

Counter 用于请求、错误、Rerank 状态和最终候选数；Histogram 用于阶段耗时和整场分析耗时，以便计算 p50、p95 和 p99。

### 5.2 计时范围

- `embedding`：query embedding 生成。
- `memory`：长期记忆查询。
- `notion`：私有 Elasticsearch Notion 查询。
- `resume`：当前简历向量和词法查询。
- `candidate_selection`：去重、来源限制和确定性选择。
- `rerank`：条件式 DeepSeek Rerank。
- `llm`：面试复盘模型分析。
- `analysis`：整场 Agent 分析。

### 5.3 标签和隐私

允许的标签只使用低基数值：

- `source`：`memory` / `notion` / `resume`。
- `status`：`hit` / `no_match` / `unavailable`。
- `stage`：固定阶段名称。
- `phase`：`analysis` / `reference_answer` / `legacy`。
- `query_version`：固定版本字符串。
- `reason`：服务端维护的有限错误类别，不使用原始异常文本。

禁止使用以下内容作为指标标签或指标值：

- owner_id、question_id、review_id、run_id。
- 问题、回答、简历或 Notion 正文。
- source key、URL、页面 ID、embedding、prompt 和模型完整响应。

`interview_review_run.retrieval_summary` 继续只保存现有脱敏来源摘要，不新增逐题候选和阶段原始数据。

## 6. 端点与运行方式

Agent 内部增加 `/metrics` 端点，仅用于内部网络抓取，不加入公开前端 API。端点返回 Prometheus text exposition format；生产环境由 Prometheus 定期抓取，开发环境可用 curl 验证。

没有 Prometheus 服务时，评测 runner 和 Agent 测试仍然可以运行；缺少抓取端不应影响面试复盘业务请求。

## 7. 测试策略

### 7.1 评测测试

- 评测标注格式非法时明确失败。
- Recall、MRR、Precision 和 unsupported citation rate 的公式测试。
- 原始候选、候选池、最终 citation 三个阶段的边界测试。
- 普通技术题个人证据命中后仍被丢弃。
- 现有固定评测集全部通过并输出指标报告。

### 7.2 运行时指标测试

- Counter 在 hit、no_match、unavailable 和 fallback 路径正确增加。
- Histogram 在成功和异常路径都记录耗时。
- `/metrics` 能返回预期指标名称和标签。
- 输出不包含正文、URL、source key、embedding、prompt 或 owner 标识。
- metrics 采集异常不会改变检索返回结果。

### 7.3 仓库验收

```text
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -p 'test_*.py'
go test ./...
npm run harness:check
git diff --check
```

## 8. 实施顺序

### Day 1：离线质量评测

- 增加标准证据标注和评测计算模块。
- 保持现有断言兼容，新增 JSON/终端指标报告。
- 补评测单测和固定 case 验收。

### Day 2：运行时 metrics

- 增加 metrics 依赖和模块。
- 接入 Agent 各检索阶段和分析阶段。
- 增加 `/metrics` 端点、隐私测试和异常路径测试。

每个 Day 结束输出文件变更、自动化验收结果和 Gate E 状态，等待用户确认后再推进下一个 Day。
