# Notion 标题感知 Parent-Child 切分与对比评测设计

> 日期：2026-07-25
> 状态：Parent-Child 方案已确认，待实现与评测
> 范围：Stage 13 私有 Notion RAG 维护迭代

## 1. 背景与问题

当前私有 Notion RAG 先把一个页面的顶层 block 文本拼接成纯文本，再按固定 1200 字符无重叠切分。这个策略实现简单，但存在三个问题：

- chunk 可能从任意字符位置开始或结束，章节语义容易被截断。
- 标题层级没有保留，检索结果只能回溯到页面，不能准确定位到页面章节。
- 一个问题需要的证据可能被分散到多个 chunk，导致检索和 citation 质量不稳定。
- 同一个 chunk 同时承担“高精度检索”和“完整上下文阅读”两个目标，粒度难以兼顾。

Notion API 原生返回 block JSON，不返回 Markdown 或 HTML。公开博客路径可以使用 `notion-to-md`，但私有 RAG 路径应直接解析 Notion block JSON，避免 Markdown 转换后丢失层级和 block 类型。

## 2. 目标与非目标

### 2.1 目标

- 使用 `heading_1` / `heading_2` / `heading_3` 识别章节层级。
- 以标题感知的章节作为逻辑父 chunk，再按段落/列表边界生成更小的子 chunk。
- 只给子 chunk 建向量索引；命中子 chunk 后通过 `parent_id` 回填父 chunk 给 LLM 阅读。
- 递归读取 `has_children` block，避免嵌套内容丢失。
- 标题路径同时进入 parent/child metadata、BM25 检索文本和 child embedding 输入。
- 保持 owner/database 隔离、页面级增量同步、citation allowlist 和私有 ES 边界。
- 用固定评测集和同语料 A/B benchmark 给出旧版与新版的实际差异。

### 2.2 非目标

- 不迁移 Notion 博客，不修改公开博客读取链路。
- 不把 Notion 正文写入 MySQL。
- 不在本轮引入新的 LLM 语义分块模型。
- 不改变公开 API、面试复盘 API 或 MySQL 表结构。
- 不把未经评测的指标写成收益结论。

## 3. 已确认的核心决策

### 3.1 Parent-Child 章节切分规则

采用“标题感知父章节 + 段落级子 chunk”。这里的 parent 是给 LLM 阅读的完整上下文父块，不等同于 Notion 标题树中的父节点；每个有直接正文的章节都可以成为一个逻辑 parent。

1. 按 Notion block 的文档顺序深度优先展开。
2. 维护当前标题栈。遇到 `heading_N` 时，弹出所有 level 大于或等于 `N` 的标题，再追加当前标题。
3. 当前标题后的直接正文，直到下一个标题，组成一个逻辑 parent；parent 不复制子标题正文。
4. 如果标题后没有直接正文、直接进入子标题，则不生成空 parent；子标题按自己的标题路径生成 parent。
5. 每个 parent 再按段落、列表项和其他正文 block 边界生成 child；child 继承 parent 的完整标题路径和 `parent_id`。
6. H1 直接跳到 H3 时不补虚拟 H2，保留实际路径。
7. 重复标题不合并，依靠页面顺序和 parent/child index 区分。
8. parent 内容只用于上下文回填，child 内容用于精确检索和 citation 证据定位。

示例：

```text
# 产品手册
介绍正文                         -> 产品手册
## 退款政策
政策概述                         -> 产品手册 > 退款政策
### 申请流程
申请步骤                         -> 产品手册 > 退款政策 > 申请流程
### 例外情况
例外说明                         -> 产品手册 > 退款政策 > 例外情况
```

父级不会重复包含子标题的全文；检索命中 child 后只回填它所属的 parent。

### 3.2 Notion block 读取与文本规范化

- database query 和 block children API 都继续使用分页，单页请求最多 100 条。
- 带 `has_children` 的 block 递归读取，设置最大递归深度 24，并检测重复 block/cycle 风险。
- 段落、标题、列表、引用、代码、待办和 callout 提取其 `rich_text`。
- table row 按 cell 顺序拼接；嵌套列表和 toggle 按深度优先顺序展开。
- 每个正文 block 规范化为空白收敛后的文本，保留 block 之间的换行。
- 空文本 block 不产生正文，但其 children 仍继续处理。
- 不认识但结构合法的 block 只忽略自身文本，不阻断其 children；结构非法或分页响应非法时整页 fail-closed。

### 3.3 无标题、超长 parent 和 child fallback

- 页面没有任何标题时，以页面标题作为逻辑 parent 路径；在显式 `parent-child-v1` 模式下仍生成 parent/child，页面标题作为唯一标题路径，保证可以写入 strict v2 mapping。只有显式 `char-v1` 同步才使用固定字符切分兼容旧索引。
- 第一个标题前的正文归入页面标题路径；如果页面标题为空，使用 `Untitled`。
- 默认单个 parent 最大长度为 4000 字符，配置可覆盖。
- parent 超过最大长度时，先按段落边界拆成 parent segment；单个段落仍超长时才使用固定字符切分。
- parent 内 child 默认按较小的段落组切分，目标是约 200-400 token；实际字符阈值由配置和 A/B 评测校准。
- 同一 parent segment 的所有 child 共享 `parent_id`；parent segment 使用 `parent_segment_index`，child 使用 `segment_index`，页面级 citation 继续使用 `chunk_index`。

## 4. Chunk 数据契约

逻辑 parent 和 child 使用以下数据契约：

```python
NotionKnowledgeParent(
    owner_id=1,
    notion_database_id="db-private",
    page_id="page-1",
    title="产品手册",
    url="https://notion.so/page-1",
    last_edited_time="2026-07-23T00:00:00Z",
    content_hash="...",
    parent_id="interview-notion-parent:1:db-private:page-1:0:0",
    parent_index=0,
    parent_segment_index=0,
    content="申请流程的完整章节正文",
    heading_path=("产品手册", "退款政策", "申请流程"),
    heading_path_text="产品手册 > 退款政策 > 申请流程",
    section_title="申请流程",
    heading_level=3,
    chunking_version="parent-child-v1",
)

NotionKnowledgeChunk(
    owner_id=1,
    notion_database_id="db-private",
    page_id="page-1",
    title="产品手册",
    url="https://notion.so/page-1",
    last_edited_time="2026-07-23T00:00:00Z",
    content_hash="...",
    parent_id="interview-notion-parent:1:db-private:page-1:0:0",
    parent_index=0,
    parent_segment_index=0,
    chunk_index=0,
    content="申请流程的一个精确检索片段",
    heading_path=("产品手册", "退款政策", "申请流程"),
    heading_path_text="产品手册 > 退款政策 > 申请流程",
    section_title="申请流程",
    heading_level=3,
    segment_index=0,
    chunking_version="parent-child-v1",
)
```

约束如下：

- parent 的 `content` 保存完整章节上下文；child 的 `content` 只保存精确检索片段，citation 展示不混入检索前缀。
- child 必须带 `parent_id`；`parent_id` 由 owner、database、page、parent 顺序和 parent segment 顺序稳定生成。
- `heading_path` 用于祖先标题过滤。
- `heading_path_text` 用于 BM25，并作为可读的溯源 metadata。
- child embedding 输入为 `heading_path_text + "\n" + child.content`。
- `content_hash` 基于规范化后的 block 类型、层级、标题路径和正文计算；仅改变标题层级也必须触发重建。
- `chunking_version` 区分旧版固定字符 chunk 和新版 parent-child chunk。
- parent 文档 ID 使用 `interview-notion-parent:<owner>:<database>:<page>:<parent_index>:<parent_segment_index>`，同时作为 child 的 `parent_id`。
- child 文档 ID 继续使用 `interview-notion:<owner>:<database>:<page>:<chunk_index>`，保持 citation source key 兼容。

## 5. Elasticsearch 与增量迁移

新版私有索引增加以下字段：

| 字段 | 类型 | 用途 |
| --- | --- | --- |
| `heading_path` | `keyword[]` | 按祖先标题过滤 |
| `heading_path_text` | `text` + `keyword` | 标题路径全文检索和精确过滤 |
| `section_title` | `text` + `keyword` | 当前章节检索和展示 |
| `heading_level` | `integer` | 层级排序和调试 |
| `segment_index` | `integer` | 超长章节片段顺序 |
| `doc_kind` | `keyword` | `parent` 或 `child`，检索只使用 child |
| `parent_id` | `keyword` | child 回填父章节的关联 ID |
| `parent_index` | `integer` | 页面内 parent 顺序 |
| `parent_segment_index` | `integer` | 超长 parent segment 顺序 |
| `chunking_version` | `keyword` | 旧版/新版重建识别 |
| `search_text` | `text` | 标题路径 + 正文的 BM25 文本 |

写入文档时：

- `content` 保存正文。
- parent 文档保存完整上下文但不生成 embedding；child 文档保存精确片段并生成 embedding。
- child 的 `search_text` 保存标题路径和 child 正文组合文本。
- `embedding` 只对 child 的 `search_text` 生成。
- ES 检索字段包含 `page_title`、`heading_path_text`、`section_title`、`search_text`。
- 检索请求必须过滤 `doc_kind=child`；命中后按 `parent_id` 批量回填 parent 文档。
- 所有请求继续强制过滤 `owner_id + notion_database_id`。

迁移采用新物理索引和 alias 切换：

1. 创建 `private_notion_chunks_v2` 及新版 mapping。
2. 使用 `parent-child-v1` 对当前 Notion 页面全量构建 parent/child 文档，只对 child 生成 embedding。
3. 在 v2 上执行结构、检索、citation 和 owner 隔离验收。
4. 验收通过后，将 `private_notion_chunks_current` 原子切换到 v2。
5. 保留旧 v1 索引作为短期回滚依据，不在本轮自动删除。

第一闭环只提供显式 `chunking_version="parent-child-v1"` 的解析/切分结果；现有生产同步入口在 v2 writer、mapping 和 hydration 完成前必须显式使用 `char-v1`，避免新数据写入旧 v1 mapping。

如果走原索引增量更新，snapshot reader 遇到缺少 `doc_kind` / `parent_id`、缺少 `chunking_version` 或版本不是 `parent-child-v1` 的文档时，必须判定为 stale，不能错误跳过。

## 6. 检索与 citation

- BM25 和 kNN 只检索 child，使用页面标题、标题路径、当前章节标题和 child 正文。
- 有 query embedding 时继续使用 BM25 + kNN 混合检索；RRF 不可用时保留现有 hybrid fallback。
- 命中 child 后按 `parent_id` 回填完整 parent，再构造模型上下文；同一 parent 只保留一个最高排名 child。
- 返回结果增加标题路径、当前章节标题、parent 标识和 child 片段顺序。
- citation source key 继续使用 `notion:<page_id>:<chunk_index>`，避免改动报告和 allowlist 契约。
- 页面标题、页面 URL、标题路径和内容 hash 由服务端从命中结果生成，模型不能自行编造。

## 7. 错误处理与安全边界

- Notion 分页、block 结构、递归深度或 scope 校验失败时，当前同步返回 unavailable，不删除旧索引。
- 页面内容为空时，删除该页面旧 chunks，不写入空 chunk。
- 页面消失时按 owner/database/page 条件删除旧 chunks。
- parent 回填失败时当前检索结果判定为 unavailable，不把缺少上下文的 child 伪装成完整个人证据，也不回退到公开索引。
- 解析、embedding 或 ES bulk 失败时保持旧 alias 数据可用，不报告同步成功。
- 不把 Notion 正文、token、完整 query 或私有 URL 写入评测报告和 git。
- 公开知识库和私有 Notion 索引继续物理隔离。

## 8. A/B 评测设计

### 8.1 对比对象

在完全相同的语料、问题、embedding provider、ES 版本、过滤条件和 top-k 下比较：

- `char-v1`：旧版 1200 字符无 overlap 固定切分。
- `parent-child-v1`：标题层级 parent、段落级 child、parent 回填、标题路径 metadata 和路径增强 child search text。

为避免只测单一路径，评测同时输出 BM25-only 和 hybrid 两组结果。

### 8.2 固定脱敏评测集

新增版本化 fixture `notion-chunking-v1`，至少包含：

- 10 个脱敏页面。
- 40 个带 gold label 的问题。
- H1/H2/H3、跳级标题、重复标题、标题前正文、无标题页面、嵌套列表、toggle、代码块、表格和超长章节。
- 每个问题标注 expected page、expected heading path 和可接受的 top-k 范围。

固定评测集不保存真实 Notion 正文、token 或敏感 URL。真实 Notion corpus 只做本地 shadow benchmark，仓库只保留聚合指标。

### 8.3 检索质量指标

- 页面级 `Recall@1`、`Recall@3`、`Recall@5`。
- 章节级 `Recall@1`、`Recall@3`、`Recall@5`。
- `MRR@5`。
- `nDCG@5`。
- 正确标题路径命中率。
- citation 可回溯率。

章节级指标要求命中正确 page 和正确 `heading_path`，仅命中同页其他章节不算完全命中。

### 8.4 Chunk 质量与工程指标

- 标题路径准确率。
- 章节边界完整率。
- 无标题/孤立正文比例。
- 重复文本比例。
- 平均和最大 chunk 字符数。
- parent/child 字符数分布和 parent hydration 成功率。
- 平均 chunks/page。
- embedding 文档数量和索引大小。
- ES 检索 P50/P95 延迟。
- 一个问题所需证据是否集中在同一 chunk。
- child 命中后完整 parent 是否包含所需证据。

### 8.5 报告要求

`docs/evals/notion-chunking-report.md` 必须同时记录旧版绝对值、新版绝对值、百分点变化、相对变化、样本量、评测时间、provider、ES 版本和失败 case ID。

检索指标使用同一问题集的 paired comparison；数据集达到最小规模后，对主要指标补充 bootstrap 置信区间。报告可以支持简历表述，但只有真实运行结果才能作为收益数字。

### 8.6 通过标准

- 固定脱敏评测集上的新版标题路径准确率为 100%。
- 新版页面级 Recall@5 不得低于旧版。
- 新版章节级 Recall@5、MRR@5 或 nDCG@5 至少有一项明确提升，且其他主要检索指标无明显回退。
- parent hydration 成功率为 100%，citation 仍能回溯到真实 child source key。
- 无标题页面、嵌套 block、超长章节和页面删除回归通过。
- owner/database 负例仍为 0 命中。
- 评测报告包含可复现命令和完整聚合数据。

## 9. 实现范围与验收产物

预计修改范围：

- `agent-service/app/services/notion_retrieval.py`
- `agent-service/app/services/notion_index_sync.py`
- `agent-service/app/services/elasticsearch_notion_index.py`
- `agent-service/app/services/elasticsearch_notion.py`
- Elasticsearch mapping/bootstrap 配置
- Notion、同步、ES、检索和评测测试
- `docs/evals/notion-chunking-v1.json`
- `docs/evals/notion-chunking-report.md`

不修改 Go handler、MySQL migration、公开博客页面和公开聊天知识库。

验收必须包含：

1. Python 单元测试和结构化 block fixture 测试。
2. 旧版/新版同语料 A/B 评测报告。
3. ES v2 mapping、alias、全量重建和回滚前 smoke。
4. 真实或脱敏数据的 owner/database 隔离负例。
5. `npm run harness:check`、Agent 测试、`git diff --check`。
6. 更新 `docs/dev-harness/progress-log.md`；如实现中发现可复用的 Notion block 解析或评测问题，再补充 `pitfalls.md`。
