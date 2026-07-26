# Notion Real Shadow Parent-Child Evaluation

> 日期：2026-07-26
> 状态：设计已获用户确认，待实现
> 关联阶段：Stage 13 / Notion Parent-Child v2 rollout
> 关联设计：[Notion heading-aware chunking](./2026-07-23-notion-heading-aware-chunking-design.md)

## 1. 背景与目标

当前 Agent 的 `private_notion_chunks_current` 已指向 v2 parent-child 索引，真实 v2 重建和运行时 hydration 已通过结构验收。旧 v1 物理索引保留，但它对应的页面集合与当前 Notion 内容可能已经过期，因此不能直接把旧 v1 当作 A/B baseline。

本闭环以当前真实 Notion 页面为共同语料，使用不落盘的 metadata-driven query 和本地 qrels，单独生成 v1 eval baseline，再与当前 v2 生产物理索引进行 paired A/B。目标是证明：

- v1 和 v2 使用同一批真实页面、同一批 query、同一 embedding 和同一 top-k，可进行可解释比较；
- v2 的页面和章节检索质量不低于 v1，并至少在一项主要质量指标上改善；
- v2 的 child-only 检索、parent hydration、citation 回溯、scope 隔离和负例边界保持正确；
- 评测过程中不改变当前生产 alias，也不删除旧 v1；
- Git 和脱敏报告中不出现真实正文、完整 query、私有 URL、token 或候选正文。

本闭环只负责生成质量证据，不执行 alias 切换、回滚或索引清理。

## 2. 范围与非目标

### 2.1 本轮范围

- 显式 `--mode real` 读取当前真实 Notion 页面和当前 v2 物理索引。
- 新增固定的 `private_notion_chunks_v1_eval` 物理索引，使用现有 v1 `char-v1` mapping，不挂任何 alias。
- 使用同一批当前 Notion 页面，在 v1 eval 索引中重建 char-v1 baseline；不重建或 reset 当前 v2 物理索引。
- 先校验当前 v2 scope 覆盖相同的页面集合、编辑时间和内容 fingerprint；不一致时输出 `stale_corpus` 并停止。
- 对 v1 eval 和 v2 执行同一套脱敏/合成 query；qrels 只在进程内或工作区外临时目录保存真实 source key 映射。
- 计算页面级 Recall@1/3/5、章节级 Recall@1/3/5、MRR@5、nDCG@5、标题路径命中率、hydration/citation 完整性、no-match 误命中率和延迟。
- 输出只含聚合指标、delta、corpus fingerprint、样本量、索引版本和失败 case ID 的 JSON 报告。
- 增加 v1 eval 重建、当前 v2 corpus freshness、runner、指标、隔离、隐私和失败门禁测试。

### 2.2 非目标

- 不修改 Go API、MySQL schema、前端页面或 interview review 业务状态机。
- 不把真实 Notion 正文、真实面试问题、简历正文或 qrels 私密映射提交到 Git。
- 不把 metadata-driven synthetic query 的结果解释为完整线上用户效果；简历量化表述必须注明评测范围。
- 不在评测 runner 中调用 LLM、Rerank 或 DeepSeek；v1/v2 使用同一个 query embedding provider。
- 不修改 `private_notion_chunks_current`，不执行 alias 切换、删除 v1 或发布回滚。

## 3. 数据流与组件

### 3.1 预检

runner 先验证：

1. `private_notion_chunks_current` 只指向 `private_notion_chunks_v2`；
2. v2 mapping 与 parent-child 代码契约一致，且 v2 物理索引可读；
3. `private_notion_chunks_v1_eval` 不存在 alias，mapping 与旧 v1 契约一致；
4. owner/database、Notion token、ES URL 和 embedding 配置有效；
5. 真实查询使用同一个 embedding 配置和固定 top-k。

预检只返回状态和计数，不打印凭据或私有数据。生产 alias 预检失败时，runner fail-closed。

### 3.2 真实数据获取与语料配对

复用 `NotionHttpProvider.fetch_pages` 获取指定 scope 的页面、block、标题、编辑时间和结构 hash。provider 和 sync boundary 都必须再次校验 owner/database；遇到重复 page、分页错误、非法 block 或 scope mismatch 时 fail-closed。

使用 v2 snapshot reader 读取当前 v2 物理索引的同 scope metadata。runner 比较 Notion 页面集合与 v2 child snapshot 的页面 ID、编辑时间和内容 fingerprint。集合不一致、页面编辑时间不一致或内容 hash 不一致时，输出 `stale_corpus`，不生成 A/B 质量指标。

query plan 不保存私有正文。runner 基于内存中的 parent-child 计划生成 page title、heading path、section title 和 no-match probes；同一批 query 只传递给 v1/v2 两个 retriever，query 文本不写入报告。

### 3.3 v1 eval baseline rebuild

新增 v1 eval rebuild boundary，目标固定为 `private_notion_chunks_v1_eval`：

- 只有显式 `--reset-v1-eval` 才允许清理指定 owner/database scope；
- reset 使用 owner/database filter，并校验目标没有 alias；
- 使用 `char-v1` 生成旧版固定字符 chunk；
- v1 child 文档写入原有 `content` 和 embedding 契约；
- bulk、scope、数量或 mapping 校验失败时整次运行失败；
- rebuild 完成后只返回页面数、chunk 数和状态，不返回正文。

v1 eval 索引不会被 Agent 默认 factory 使用，也不会成为生产 alias 的候选目标。

### 3.4 配对 A/B

v1 使用 `private_notion_chunks_v1_eval` + `index_version="v1"`，v2 使用 `private_notion_chunks_v2` + `index_version="v2"`。每道 query 对两条路径使用完全相同的：

- query 文本和目标 qrels；
- owner/database scope；
- query embedding；
- top-k、tie-break 和统计规则。

v2 查询必须只命中 child，并在返回前完成 parent hydration。候选的 source key、page ID、chunk index、heading path、排名和分数只在进程内参与计算；正文不写入报告。

## 4. Query、qrels 与隐私

评测 query 使用仓库中的脱敏/合成定义，覆盖页面标题、标题路径、章节标题和 no-match。真实语料只影响候选结果，不把真实页面正文写入 query 文件。

真实 source key 与 qrels 映射在运行时临时生成，仅保存在 `/private/tmp` 或用户指定的工作区外临时目录。qrels 必须校验 query ID、source key、相关性等级、重复值和 scope；no-match 必须显式标注，不能静默当作普通 query。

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
- v2 child embedding 覆盖率；
- 查询 P50/P95；
- 错误 owner/database 返回 0；
- no-match 误命中率；
- parent 不得作为检索候选直接返回。

### 5.3 评测门禁

`rolloutEligible=true` 只表示本次 A/B 具备发布证据，不执行发布。必须同时满足：

- Notion 与 v2 corpus fingerprint 一致；
- v1/v2 query 数量达到配置的最小样本量；
- v2 hydration、citation 回溯和 child embedding 覆盖率均为 100%；
- 标题路径准确率为 100%；
- v2 页面 Recall@5 不低于 v1；
- 章节 Recall@5、MRR 或 nDCG 至少一项高于 v1；
- 其他主要质量指标相对 v1 下降不超过 5 个百分点；
- scope 负例和 no-match 边界通过。

任何一项失败都不得标记 `rolloutEligible=true`。真实运行只能产生 `passed`、`insufficient_sample`、`stale_corpus` 或 `failed` 状态，不能伪造质量收益。

## 6. CLI 与报告

评测入口位于 `agent-service/evals/`，命令需要显式真实模式和 v1 eval reset：

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python \
  evals/run_notion_parent_child_real_eval.py \
  --mode real \
  --owner-id 1 \
  --database-env NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID \
  --reset-v1-eval \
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
  "v1EvalChunkCount": 0,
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

1. runner 单元测试：CLI 校验、v1 eval target 白名单、scope reset、生产 alias 未修改、v2 corpus stale、mapping 和 hydration 失败。
2. 指标测试：Recall/MRR/nDCG、paired delta、标题路径和 no-match 公式；注入已知排序回归以验证门禁会失败。
3. 隐私测试：报告和 Git diff 不包含正文、URL、query、token、embedding 或原始 response。
4. Agent 定向测试和全量测试。
5. 使用真实配置运行 `--mode real` runner，记录脱敏聚合结果和失败 case ID。
6. `npm run harness:check` 与 `git diff --check`。

真实 runner 失败时保持当前 v2 alias 不变；v1 eval 物理索引可保留用于复现，但不执行 alias 写操作、不删除生产 v1。通过后暂停，输出文件清单、验收结果和 Gate E 状态，等待用户确认后再进入后续发布闭环。
