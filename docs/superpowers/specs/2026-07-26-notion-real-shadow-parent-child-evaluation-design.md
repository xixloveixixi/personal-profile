# Notion Real Shadow Parent-Child Evaluation

> 日期：2026-07-26
> 状态：设计已获用户确认，待实现
> 关联阶段：Stage 13 / Notion Parent-Child v2 rollout
> 关联设计：[Notion heading-aware chunking](./2026-07-23-notion-heading-aware-chunking-design.md)
> 关联评测设计：[Interview retrieval evaluation](./2026-07-24-interview-review-retrieval-evaluation-design.md)

## 1. 背景与目标

当前 Agent 已有 v1 生产索引、v2 parent-child mapping/writer/retriever、真实 Notion provider、ES snapshot reader 和安全的 v2 rebuild boundary，但这些能力还没有组成一个可自动执行的真实数据验收闭环。

本闭环以真实 Notion/Elasticsearch 私有语料为主，使用脱敏/合成问题和本地 qrels 做配对 A/B。目标是证明：

- v2 物理索引完整重建，parent/child、embedding、owner/database scope 和 hydration 均正确；
- v1 与 v2 在同一批真实页面语料、同一批 query、同一 embedding 和同一 top-k 下可比较；
- v2 的页面和章节检索质量不低于 v1，并能在至少一项主要质量指标上改善；
- 失败时保留 v1 alias 可用，不把半成品 v2 当作生产索引；
- 报告和 Git 中不出现真实正文、完整 query、私有 URL、token 或候选正文。

本闭环不切换 `private_notion_chunks_current`。alias 原子切换与回滚 smoke 属于下一闭环。

## 2. 范围与非目标

### 2.1 本轮范围

- 显式 `--mode real` 运行真实 Notion/ES 读取和 v2 shadow rebuild。
- 读取指定 owner/database 的真实 Notion 页面和 block，以及当前 v1 alias 的同 scope snapshot。
- 使用 `parent-child-v1` 构建真实 `private_notion_chunks_v2` 物理索引。
- 对 v1 和 v2 执行同一套脱敏/合成 query；qrels 只在临时目录保存真实 source key 映射。
- 计算页面级 Recall@1/3/5、章节级 Recall@1/3/5、MRR@5、nDCG@5、标题路径命中率、hydration/citation 完整性和负例指标。
- 输出只含聚合指标、delta、corpus fingerprint、样本量、配置版本和失败 case ID 的 JSON/Markdown 报告。
- 增加 runner、指标、隔离、重建保护、隐私和失败门禁测试。

### 2.2 非目标

- 不修改 Go API、MySQL schema、前端页面或 interview review 业务状态机。
- 不把真实 Notion 正文、真实面试问题、简历正文或 qrels 私密映射提交到 Git。
- 不把合成 query benchmark 解释为真实线上用户效果。
- 不在评测 runner 中调用 LLM、Rerank 或 DeepSeek；query embedding 使用同一可配置 provider。
- 不接受 alias 作为 v2 rebuild 目标，不在本轮执行 alias 切换、删除 v1 或回滚发布。

## 3. 数据流与组件

### 3.1 预检

runner 先验证：

1. 当前 `private_notion_chunks_current` alias 只指向 `private_notion_chunks_v1`；
2. `private_notion_chunks_v2` 存在且 mapping 与代码契约一致；
3. v2 不是任何生产 alias 的目标；
4. owner/database 参数有效，Notion token、ES URL 和 embedding 配置存在；
5. 真实查询使用同一个 embedding 配置和固定 top-k。

预检只返回状态和计数，不打印凭据或私有数据。

### 3.2 真实数据获取

复用 `NotionHttpProvider.fetch_pages` 获取指定 scope 的页面、block、标题、编辑时间和结构 hash。provider 和 sync boundary 都必须再次校验 owner/database，遇到重复 page、分页错误、非法 block 或 scope mismatch 时 fail-closed。

复用 `ElasticsearchNotionChunkSnapshotReader(index_version="v1")` 读取当前 alias 的同 scope snapshot。snapshot 只保存到工作区外的临时目录或用户指定目录；报告只保留页面数、chunk 数和 fingerprint。

runner 在重建前比较 Notion 页面集合与 v1 snapshot 的页面 ID、编辑时间和内容 fingerprint。集合不一致或 v1 stale 时，停止 paired A/B，并输出 `stale_corpus`，不生成通过报告。

### 3.3 v2 shadow rebuild

复用 `rebuild_private_notion_index_v2` 和 `ElasticsearchNotionIndexWriter(index_version="v2")`：

- 只写 `private_notion_chunks_v2`；
- v2 非空时必须显式传入 `--reset-v2`，reset 条件只带 owner/database scope；
- parent 写完整章节上下文但不写 embedding；
- child 写 `heading_path_text + 正文` 的 `search_text` 和 embedding；
- bulk、版本、scope、parent-child 数量或 embedding 校验失败时整次运行失败。

重建成功后，runner 用 v2 snapshot/count 和查询 smoke 验证物理索引，不改变 alias。

### 3.4 配对 A/B

v1 使用当前 alias + `index_version="v1"`，v2 使用物理索引 + `index_version="v2"`。每道 query 对两条路径使用完全相同的：

- query 文本和结构字段；
- owner/database scope；
- query embedding；
- top-k、tie-break 和统计规则。

v2 查询必须只命中 child，并在返回前完成 parent hydration。候选保存稳定 source key、page ID、chunk index、heading path、排名和分数；正文只在进程内或临时 shadow 中使用。

## 4. Query、qrels 与隐私

评测问题使用仓库中的脱敏/合成定义，覆盖项目经历、实习经历、混合问题、通用技术问题和 no-match。真实语料只影响候选结果，不把真实页面正文写入 query 文件。

真实 source key 与 qrels 映射在运行时临时生成或读取，仅保存在 `/private/tmp` 或用户指定的临时目录。qrels 必须校验 query ID、source type、source key、相关性等级、重复值和 scope；缺正例的 no-match 需要显式标注，不能静默当作普通 query。

报告隐私扫描拒绝以下内容：Notion 正文、简历正文、完整 query、URL、token、embedding、原始 ES/Notion response、候选正文和本地敏感路径。报告可保留 corpus fingerprint、页面/chunk 数、配置版本、样本量、聚合指标和失败 case ID。

## 5. 指标与通过条件

### 5.1 检索质量

- 页面级 Recall@1/3/5：命中正确 page 即算命中；
- 章节级 Recall@1/3/5：必须同时命中 page 和正确 `heading_path`；
- MRR@5：第一个相关候选的倒数排名；
- nDCG@5：使用 qrels 相关性等级；
- 标题路径准确率：v2 命中 child 的路径与 qrels 一致；
- citation 回溯率：citation source key 能回到真实 child。

### 5.2 工程与负例

- v2 parent hydration 成功率；
- child embedding 覆盖率；
- 查询 P50/P95；
- 错误 owner/database 返回 0；
- no-match 个人证据误命中率；
- parent 不可被当作检索候选返回。

### 5.3 发布前门禁

本闭环仅输出是否具备发布资格，不执行发布。`rolloutEligible=true` 必须同时满足：

- v1/v2 corpus fingerprint 一致；
- v2 hydration、citation 回溯和 child embedding 覆盖率均为 100%；
- 标题路径准确率为 100%；
- v2 页面 Recall@5 不低于 v1；
- 章节 Recall@5、MRR 或 nDCG 至少一项高于 v1；
- 其他主要质量指标相对 v1 下降不超过 5 个百分点；
- scope 负例和 no-match 边界通过；
- query 数量达到配置的最小样本量，否则为 `insufficient_sample`。

任何一项失败都不得标记 rollout eligible。真实运行只能产生 `passed`、`insufficient_sample`、`stale_corpus` 或 `failed` 状态，不能伪造质量收益。

## 6. CLI 与报告

评测入口位于 `agent-service/evals/`，命令需要显式真实模式和 v2 reset：

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python \
  evals/run_notion_parent_child_real_eval.py \
  --mode real \
  --owner-id 1 \
  --database-env NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID \
  --reset-v2 \
  --queries evals/notion_chunking_queries.json \
  --output /private/tmp/notion-parent-child-eval.json
```

报告至少包含：

```json
{
  "status": "passed|insufficient_sample|stale_corpus|failed",
  "rolloutEligible": false,
  "datasetVersion": "notion-chunking-v1",
  "corpusFingerprint": "sha256:...",
  "pageCount": 0,
  "v1ChunkCount": 0,
  "v2ParentCount": 0,
  "v2ChildCount": 0,
  "queryCount": 0,
  "baseline": {},
  "optimized": {},
  "delta": {},
  "engineering": {},
  "negativeCases": {},
  "failures": []
}
```

示例中的零值只表示字段结构，不得作为真实运行默认结果。输入、scope、snapshot、mapping 或 query 不完整时，runner 必须退出非零且不生成通过报告。

## 7. 自动化验收

实现后按以下顺序验收：

1. runner 单元测试：CLI 校验、scope 隔离、v2 reset 目标、alias 未修改、stale corpus、mapping 和 hydration 失败。
2. 指标测试：Recall/MRR/nDCG、paired delta、标题路径和 no-match 公式；注入已知排序回归以验证门禁会失败。
3. 隐私测试：报告和 Git diff 不包含正文、URL、query、token、embedding 或原始 response。
4. Agent 定向测试和全量测试。
5. 使用真实配置运行 `--mode real` runner，记录聚合结果和失败 case ID。
6. `npm run harness:check` 与 `git diff --check`。

真实 runner 失败时保留 v1 alias 可用；v2 物理索引可保留用于诊断，但不执行 alias 写操作、不删除 v1。通过后暂停，输出文件清单、验收结果和 Gate E 状态，等待用户确认后再进入 alias 切换闭环。
