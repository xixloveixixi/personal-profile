# Notion Parent-Child Chunking 与真实 A/B 评测复盘

> 日期：2026-07-26
> 主题：Notion 私有知识库的数据接入、Chunk 切分、检索链路和质量评测
> 当前状态：Parent-Child v2 已接入当前生产检索路径，v1/v2 同条件 A/B 已完成

## 1. 为什么要优化

原来的 Notion 索引使用固定字符切分。它能快速把页面拆成可检索的 chunk，但有三个问题：

1. chunk 和标题层级之间的关系不明确，检索结果不容易表达“这段内容属于哪个章节”；
2. chunk 太细时，召回结果可能只包含局部句子，交给 LLM 的上下文不完整；
3. chunk 太大时，向量语义变得分散，细节问题的检索精度会下降。

因此，优化目标不是简单地把 chunk 变大或变小，而是把“检索粒度”和“阅读上下文”拆开：

- 检索时使用细粒度 child，减少无关内容，提高定位精度；
- 生成时根据 `parent_id` 回填完整 parent，让 LLM 看到完整章节；
- 通过标题路径保留文档结构，让检索结果不仅有正文，还有明确的语义位置。

这个方案对应 Parent-Child Chunking：检索用 child，阅读用 parent。

## 2. 数据从哪里来

数据源仍然是 Notion 私有知识库，没有把博客迁移到其他系统，也没有把 Notion 正文写入 MySQL。

数据链路大致是：

```text
Notion Database
      |
      v
Notion API 分页读取页面
      |
      v
Block 树递归解析与富文本标准化
      |
      v
页面元数据 + 标题路径 + 正文结构
      |
      v
Parent-Child Chunking
      |
      v
Elasticsearch 私有派生索引
```

Notion provider 负责以下工作：

- 分页读取数据库页面；
- 读取页面下的 block，并递归处理 `has_children`；
- 统一处理段落、标题、列表、引用、代码、待办、callout、toggle 和 table row 等结构；
- 维护页面标题、页面 ID、编辑时间和内容 hash；
- 在 provider 和同步边界分别校验 `owner_id` 与 `notion_database_id`；
- 发现重复 block、递归异常、分页异常或 scope 不一致时 fail-closed。

这里的关键不是把 Notion 变成一段纯文本，而是在转换过程中保留文档结构。后面的标题感知切分依赖这些结构信息。

## 3. Parent-Child Chunking 设计

### 3.1 Parent 的职责

Parent 表示一个可以交给 LLM 阅读的完整章节上下文，包含：

- 页面标题；
- 标题路径 `heading_path`；
- 章节标题和标题层级；
- 章节正文；
- `parent_id`、页面 ID、编辑时间和内容 hash。

Parent 不写 embedding。它的职责不是参与向量检索，而是被 child 命中后回填上下文。

### 3.2 Child 的职责

Child 是真正参与检索的细粒度片段，包含：

- 页面标题和标题路径；
- 当前片段正文；
- `parent_id`；
- 稳定的 `chunk_index` 和 citation source key；
- `search_text`；
- 1536 维 embedding。

Child 的 embedding 文本由标题路径和正文组成：

```text
标题路径
当前 child 正文
```

这样做可以避免只对孤立正文建向量。即使正文中没有重复章节标题，向量仍然可以利用它所属的标题语义。

### 3.3 无标题页面

没有显式标题的页面不能直接退化成旧的 `char-v1` child，否则 v2 strict mapping 无法保证 parent hydration。

处理方式是使用页面标题作为唯一的逻辑 parent 路径：

```text
页面标题
  -> parent
      -> child 1
      -> child 2
```

只有显式选择旧版 `char-v1` 时，才保留固定字符切分兼容逻辑。

## 4. Elasticsearch 检索链路

### 4.1 v2 索引结构

v2 使用独立物理索引和 strict mapping，避免旧 v1 文档混入新结构。核心字段包括：

- `doc_kind`：`parent` 或 `child`；
- `parent_id`：child 到 parent 的关联 ID；
- `heading_path`、`heading_path_text`；
- `section_title`、`heading_level`；
- `search_text`；
- `chunking_version` 和 `index_version`；
- `embedding`。

### 4.2 检索流程

```text
用户问题
   |
   v
生成 query embedding
   |
   v
BM25 + kNN 混合检索
   |
   v
强制过滤 owner/database/doc_kind=child
   |
   v
返回 child
   |
   v
根据 parent_id 批量 mget parent
   |
   v
child citation + parent context
```

检索层的几个约束：

- BM25 和 kNN 两条分支都必须带 owner/database 过滤；
- v2 只能返回 child，parent 不能直接成为召回候选；
- parent hydration 使用批量 `_mget`，避免逐条请求；
- parent 缺失、越权、ID 不一致或版本过期时，整次检索返回 `unavailable`；
- citation 仍然绑定 child 的稳定 source key，parent 只负责提供阅读上下文。

这样可以同时满足两种需求：模型获得完整上下文，引用仍然能精确回到实际命中的 child。

## 5. 索引发布与回滚

v2 没有直接写入旧生产 alias，而是先建立独立的 `private_notion_chunks_v2` 物理索引，完成以下验证后再切换 alias：

- parent/child 数量和关联关系正确；
- parent 不包含 embedding；
- child 全部包含 embedding 和 `search_text`；
- owner/database scope 正确；
- child 的 `parent_id` 集合与 parent ID 集合一致；
- child-only 检索和 parent hydration smoke 通过；
- 错误 owner 返回 0 命中。

最终通过 Elasticsearch `_aliases` 请求原子切换：

```text
private_notion_chunks_current -> private_notion_chunks_v2
```

旧的 `private_notion_chunks_v1` 保留，因此出现问题时可以切回 v1。A/B 评测阶段没有再次修改这个 alias。

## 6. 为什么第一次真实 A/B 没有直接通过

最初的真实评测 runner 读取的是旧 v1 alias snapshot，并将它与当前 Notion 页面集合配对。检查发现两者不是同一批语料，因此正确地输出了：

```text
stale_corpus
```

这次失败很重要，因为如果忽略 baseline freshness，A/B 指标可能同时受到数据新增、删除或编辑的影响，最终无法证明指标变化来自 Chunk 切分。

后续没有回滚生产 alias，而是新增独立的：

```text
private_notion_chunks_v1_eval
```

评测流程改为：

1. 从当前 Notion 拉取一份页面集合；
2. 使用这份页面集合重新生成 v1 `char-v1` baseline；
3. 读取当前 v2 child snapshot；
4. 校验 v2 与当前 Notion 的页面集合、编辑时间、chunk 集合和 chunk hash 一致；
5. 使用同一批 query、同一 embedding、同一 top-k 分别检索 v1 和 v2。

这才构成可解释的 paired A/B。

## 7. 评测问题与指标

### 7.1 Query 设计

评测 query 不把 Notion 正文写入仓库，而是运行时从真实元数据生成：

- page title probe；
- heading path probe；
- section title probe；
- no-match probe。

同一 query 会同时进入 v1 和 v2，确保对比条件一致。

### 7.2 质量指标

- 页面 Recall@1/3/5：是否命中正确页面；
- 章节 Recall@1/3/5：是否同时命中正确页面和标题路径；
- MRR@5：第一个相关结果的排名倒数；
- nDCG@5：考虑不同相关等级的排序质量；
- 标题路径准确率；
- no-match 误命中率。

### 7.3 工程指标

- parent hydration 成功率；
- citation traceability；
- child embedding 覆盖率；
- retrieval failure 数量；
- P50/P95 延迟；
- 错误 owner/database 隔离。

no-match 有一个需要特别注意的口径：如果 query 仍然生成 embedding，kNN 分支对任意合法向量都可能返回最近邻。因此本次 no-match probe 使用同一 retriever 的 lexical-only 路径，专门检查词法边界；hybrid query 仍然使用相同的 BM25 + kNN 路径。这个指标不能被解释为完整线上 hybrid no-match 率。

报告只保留脱敏聚合字段，不保存正文、完整 query、URL、source key、embedding、原始 ES response 或凭据。

## 8. 最终评测结果

最终结果文件位于工作区外：

```text
/private/tmp/notion-parent-child-eval.json
```

评测状态为 `passed`，评测门禁 `rolloutEligible=true`。

### 8.1 数据与索引规模

| 项目 | v1 baseline | v2 Parent-Child |
|------|-------------|-----------------|
| 页面 | 相同语料 | 相同语料 |
| 可检索 chunk | 193 | 353 child |
| Parent | 不适用 | 238 |
| 物理文档总数 | 193 | 591 |

### 8.2 检索质量

| 指标 | v1 | v2 | 变化 |
|------|----:|----:|----:|
| 页面 Recall@1 | 61.54% | 100.00% | +38.46 个百分点 |
| 页面 Recall@3 | 84.62% | 100.00% | +15.38 个百分点 |
| 页面 Recall@5 | 89.74% | 100.00% | +10.26 个百分点 |
| 章节 Recall@5 | 0.00% | 76.92% | +76.92 个百分点 |
| MRR@5 | 0.231 | 1.000 | +0.769 |
| nDCG@5 | 0.203 | 0.761 | +0.557 |
| 标题路径准确率 | 0.00% | 100.00% | +100 个百分点 |

### 8.3 工程质量

- parent hydration 成功率：100%；
- citation traceability：100%；
- child vector coverage：100%；
- retrieval failures：0；
- 错误 owner 隔离：通过；
- no-match lexical-only false positive rate：0；
- 查询 P50/P95：15.498ms / 20.699ms。

## 9. 自动化验收

本次实现和评测最终通过：

- Agent 全量 unittest：195/195；
- Notion A/B 相关定向测试：26/26；
- `npm run type-check`；
- `npm run harness:check`：7 项通过、0 errors；
- Elasticsearch v1 eval/v2 mapping bootstrap；
- shell syntax；
- `git diff --check`；
- 真实 Notion fetch、v1 eval rebuild、v2 freshness、paired A/B 和脱敏报告扫描。

## 10. 这次优化真正解决了什么

这次优化不是简单地“把 chunk 切小”，而是重新划分了检索和生成的职责：

- child 负责精确定位；
- parent 负责上下文完整性；
- heading path 负责结构语义；
- stable source key 负责引用追踪；
- strict mapping 和版本字段负责索引契约；
- alias 和回滚机制负责上线安全；
- paired A/B 负责验证切分变化本身，而不是混杂数据变化。

从结果看，最明显的收益是章节级定位和排序质量：旧版能够命中页面，但无法稳定表达正确的标题路径；新版通过 child 的标题路径增强和 parent hydration，同时改善了定位和上下文恢复。

## 11. 局限与后续计划

当前评测仍有边界：

1. query 是 metadata-driven probe，不是完整的真实用户问题集；
2. 语料规模有限，不能直接代表大规模知识库或长期线上流量；
3. no-match 指标是 lexical-only 边界测试，不等同于 hybrid 全链路的线上误命中率；
4. 当前主要验证 retriever 和 hydration，没有把 LLM 生成质量、Rerank 和最终答案质量纳入本次 A/B。

后续如果要进一步增强证据，应在不暴露私有正文的前提下补充人工标注的真实问题集，并持续记录线上 query 的脱敏指标、citation 命中率和 p95 延迟。

## 12. 面试时如何讲

可以按下面的顺序回答：

1. 原始固定字符切分导致检索粒度和阅读上下文互相牵制；
2. 我把文档按标题层级切成 parent 和 child，child 建向量，parent 通过 ID 回填；
3. 检索只返回 child，避免 parent 污染向量召回；生成上下文使用 parent，引用仍绑定 child；
4. 上线前使用独立 v1 baseline 做同语料 A/B，避免旧索引过期造成错误结论；
5. 最终页面 Recall@5 从 89.7% 提升到 100%，章节 Recall@5 从 0 提升到 76.9%，MRR@5 从 0.231 提升到 1.000；
6. 同时通过了 parent hydration、citation traceability、scope isolation 和回滚能力验证。

这比只说“优化了 RAG 切分”更完整，因为它覆盖了数据源、切分策略、索引结构、运行时链路、评测方法和上线安全。
