# 研发 Harness 踩坑记录

## 2026-07-27：Railway migration 顺序与 Vercel API 地址

### 场景

Railway 测试库按文件名顺序执行全量 SQL 时，`0007_interview_review.sql` 可能早于 `knowledge_suggestion` 基础表执行；后续删除字段的 migration 也可能在已有环境中重复执行。与此同时，Vercel 构建环境没有本机 `localhost:8080`，未配置 `NEXT_PUBLIC_API_BASE` 时公开页会静默降级成 fallback。

### 解决方案

- 对跨阶段字段和索引扩展使用 `information_schema` 检查，并把基础表创建后的补充字段放到带时间戳的独立 migration；删除字段同样做存在性检查。
- 将公开 profile 作为独立、幂等的 `seed_007_public_profile.sql`，避免线上数据库只剩联系人、技能和项目数据。
- `lib/api/client.ts` 继续允许 `NEXT_PUBLIC_API_BASE` 覆盖；当 Vercel 未注入该变量时，生产构建临时回退到 Railway 测试 API，本地开发仍回退到 `http://localhost:8080`。

### 下次如何避免

部署前先在空库和已有库分别执行 migrations，再检查 profile、contact、skill、project、timeline 的条数；Vercel 每次更换后端地址时优先配置 `NEXT_PUBLIC_API_BASE`，迁移到自有服务器时只改环境变量，不改页面代码。

## 2026-07-27：本地后台与 Railway 测试库数据漂移

### 场景

本地后台使用本机 MySQL，Railway 公开页使用 Railway MySQL。两边 API 契约一致，但本地后台已经新增百度实习经历，Railway 仍只有旧的 5 条时间线数据，因此 About 页只显示两段实习。

### 解决方案

- 先分别请求本地和 Railway 的 `GET /api/public/about/timeline`，按 `entryId`、标题、组织和公开状态比对，不凭页面截图猜测缺失原因。
- 对新增的公开条目使用独立的增量 seed `seed_008_about_timeline_baidu.sql`，按 owner + entryId 幂等 upsert，不重灌或覆盖现有时间线。
- 同步后同时验收 Railway API 和 Vercel About SSR HTML，确认公开接口过滤和前端分组都生效。

### 下次如何避免

后台新增公开内容后，部署前执行一次本地 / 测试库内容对账；数据迁移到自有服务器时，按增量 seed 文件顺序执行，避免只迁移 schema 而漏掉后台新增内容。

## 2026-07-27：本地后台切换远程 API 的边界

### 场景

前端只有一个 `NEXT_PUBLIC_API_BASE`，把本地后台切到 Railway 后，公开资料、学习数据和其他后台接口都会请求 Railway Go API；本地 Go API 和本地 Agent 仍连接本机 MySQL，不会自动看到 Railway 的私有数据。

### 解决方案

- 当前测试阶段把 Railway 作为本地后台的统一 API 目标，确保公开数据修改不再产生双库漂移。
- 本地 Go API、Agent、MySQL、Elasticsearch 仍可运行，用于本地 Agent 与私有功能调试；涉及私有数据时先确认请求目标，不能把“本地服务运行”误认为“本地数据库与 Railway 已同步”。
- 后续迁移到自有服务器时，只需要把 `NEXT_PUBLIC_API_BASE` 指向新的 Go API，并重新执行公开数据对账。

### 下次如何避免

如果需要同时维护本地私有数据和 Railway 私有数据，应拆分 API base 或增加显式同步工具；不要仅靠一份全局 `.env.local` 在两套数据库之间隐式切换。

## 2026-07-27：NEXT_PUBLIC_API_BASE 切换后的旧浏览器脚本

### 场景

`NEXT_PUBLIC_API_BASE` 在 Next.js 构建的客户端脚本中会被注入。重启开发服务器后，已经打开的后台页面仍可能继续使用旧 bundle，导致用户以为已切到 Railway，实际写入了本地 Go API。

### 解决方案

- 修改 `.env.local` 或重启 Next.js 后，刷新后台页面并重新登录，再执行数据修改。
- 用 Railway API 的 GET 接口和 Vercel 页面同时核对保存结果；不能只看本地后台的成功提示。

## 2026-07-26：定时同步的容器地址与 Elasticsearch refresh 窗口

### 场景

宿主机执行 Agent CLI 时，`ELASTICSEARCH_URL=http://localhost:9200` 是正确的；但把同一个 `.env` 传给 Compose 后，容器内的 `localhost` 指向同步容器自身，导致 v2 snapshot reader 报 `notion_snapshot_unavailable`。另外，ES bulk 成功后立即 search 可能暂时读到旧的、但结构仍然合法的 scope，单纯检查“查询成功”会产生过时聚合计数。

### 解决方案

- `notion-sync` 在 Compose 中使用独立的 `ELASTICSEARCH_SYNC_URL`，默认 `http://elasticsearch:9200`；宿主机配置可以保留 localhost，不能直接覆盖容器内部地址。
- 增量同步结果携带本轮规划出的 parent/child 总数；bulk 后验证必须比较目标总数，对数量不一致做有限重试，最终仍不一致则 fail-closed。
- 页面更新采用“先写新文档，再用 owner/database/page 过滤并排除本批次稳定 ID 的旧文档”；这样 bulk 失败不会先把变化页面删空，且 chunk 数减少时能清理多余旧文档。

### 下次如何避免

容器化同步任务至少要验证三件事：容器内 ES DNS/URL、首轮聚合日志和容器重启后的循环入口；不要只在宿主机执行一次 CLI 就宣称定时任务已上线。

## 2026-07-26：真实 A/B 的 baseline refresh 与 no-match 语义

独立 v1 eval baseline bulk 写入后，Elasticsearch 可能在短时间内仍返回旧的 scope 数量。若验证只检查“查询成功”，报告可能把 `0` 文档误记为成功，随后又在检索阶段看到新文档，造成报告计数与实际结果不一致。

- v1 eval rebuild 必须把预期写入数量带入验证，数量不一致时短暂重试；同时验证所有文档都有 v1 embedding。
- v2 已在线时，A/B 不应 reset 当前 v2；应从当前 Notion 规划出的 parent-child chunk metadata 与 v2 child snapshot 比较 page set、编辑时间、chunk set 和 hash。

混合检索的 kNN 分支对任意合法 query vector 都会返回最近邻，因此 no-match query 如果仍生成 embedding，会稳定产生 false positive。这不能直接解释为 lexical/业务误命中。

- no-match 边界评测使用同一 retriever 的 lexical-only 请求，单独检验词法 gate；hybrid 质量 query 继续使用同一 embedding 和 hybrid 路径。
- 报告必须明确 no-match 指标的请求模式，不能把 lexical-only 结果宣称为完整 hybrid no-match 召回率。

## 2026-07-26：真实 A/B 先校验 baseline freshness

### 场景

真实 Notion 页面集合可能在上次 v1 同步后发生新增、删除或编辑。若直接把当前 v1 alias 与新建 v2 结果计算成 paired Recall/MRR，两个版本实际不是同一语料，指标 delta 没有解释意义。

### 解决方案

- 在任何 v2 reset 或 A/B 查询前，从真实 Notion 和 v1 snapshot 分别计算页面集合、编辑时间和内容 hash 的 metadata fingerprint。
- page set、last edited time 或 content hash 不一致时输出 `stale_corpus`，停止重建和 A/B；不通过参数绕过 stale 检查。
- 保留 current alias 指向 v1，并把刷新 v1 或建立独立 v1 shadow baseline 作为新的高影响决策。

### 下次如何避免

将“真实源读取 → v1 baseline freshness → v2 rebuild → hydration → A/B”作为固定顺序；不能把当前 alias 的存在误认为它与真实 Notion 已经同步。

## 2026-07-26：v2 重建目标必须先脱离生产 alias

### 场景

全量重建需要清理目标 scope 的旧文档。如果目标物理索引已经被 `private_notion_chunks_current` 使用，reset 过程会让线上检索在 bulk 完成前暴露空或不完整数据。

### 解决方案

- 重建 CLI 在目标索引被当前 alias 指向时直接 fail-closed。
- 只有传入显式 `--reset-target` 才允许清理已存在的 v2 scope，并且 delete-by-query 始终带 `owner_id + notion_database_id`。
- 重建完成后先做 parent/child、版本、embedding 和 scope 校验，再由独立脚本使用一次 `_aliases` 请求切换；旧 v1 索引不自动删除。

### 下次如何避免

将“重建目标不在线 → scope reset → 结构验收 → A/B smoke → alias 原子切换”作为固定顺序；不要把 alias 切换隐含在同步或 bootstrap 命令中。

## 2026-07-26：无标题页面也必须遵守 parent-child 写入契约

### 场景

旧兼容逻辑把无标题页面降级为 `char-v1` child。若全量重建直接把这些结果送入 strict v2 mapping，writer 会拒绝缺少 parent-child 版本契约的文档，导致整批重建失败。

### 解决方案

显式 `parent-child-v1` 模式下使用页面标题作为唯一 heading path，生成完整 parent/child；只有显式 `char-v1` 同步才保留固定字符切分。这样空标题页面仍可被 v2 检索和 hydration 覆盖。

### 下次如何避免

切分版本和物理 mapping 必须一一对应；对无标题、空正文页面分别测试，不能把兼容 fallback 混入 strict v2 bulk。

## 2026-07-26：Bash strict mode 下空参数数组仍会失败

### 场景

重建包装脚本使用 `set -u`，在没有传 `--reset-target` 时展开空数组，导致 v2 bootstrap 成功后、Python 重建命令启动前退出。

### 解决方案

按有参数和无参数分别构造完整命令数组，再统一执行；不要在 `set -u` 下展开可能为空的数组。

### 下次如何避免

对脚本的默认路径、显式 reset 路径和非法参数路径分别执行 dry-run 或真实前置检查。

## 2026-07-26：ES 验证查询不要默认按 `_id` 排序

### 场景

重建后的聚合验证只需要读取 scope 内全部文档，却使用了 `_id` 排序。当前 Elasticsearch mapping 对 `_id` 排序不兼容，查询返回 `all shards failed`，导致已成功写入的 v2 被误判为验证不可用。

### 解决方案

验证查询移除不必要的 `_id` sort；通过 `track_total_hits` 和固定上限校验返回数量，结构校验不依赖文档顺序。

### 下次如何避免

对 Elasticsearch 验证请求单独执行真实 mapping smoke，不要只依赖 fake transport；排序字段必须是明确的 keyword/integer 字段。

## 2026-07-26：ES bulk 后验证要考虑 refresh 窗口

### 场景

Elasticsearch bulk 成功响应不代表文档已经立即出现在普通 search 的 near-real-time reader 中。重建命令在 bulk 后立即做 parent/child 集合校验时，可能暂时看到不完整的集合。

### 解决方案

重建仍以校验为准，但对 parent-child scope mismatch、child embedding 暂不可见和验证 transport 短暂失败做有限次数轮询；永久结构错误仍立即 fail-closed。

### 下次如何避免

真实索引 smoke 必须覆盖“bulk 返回成功 → refresh 后可检索”的时序，不要把单次立即 search 当作强一致读取。

## 2026-07-25：并行 dirty worktree 合并前必须按文件审查

### 场景

隔离 worktree 的 ES v2 实现与主工作区已有的 parent hydration 改动同时存在时，多个同名文件都可能有未提交内容。直接 merge 会覆盖用户或并行任务的实现，且很难区分版本兼容边界。

### 解决方案

- 合并前分别检查主工作区和 worktree 的 `git status`、文件级 diff 与测试 fixture，不用整文件复制或强制 checkout。
- 保留主工作区已有的 v1/v2 兼容和 hydration，只把缺失的 mapping、版本 stale 校验和定向测试按现有接口整合。
- 生产 writer 默认保持 v1，v2 必须通过显式 `index_version` 和 parent/child batch 开启；这样可以避免默认 char-v1 同步误写新 mapping。

### 下次如何避免

任务提示中明确“只改哪些文件”和“主工作区已有改动不可覆盖”；subagent 完成或关闭后再次检查 worktree，避免把延迟落盘的 diff 当成没有产出。

## 2026-07-26：Parent-Child v2 必须与生产 alias 隔离 rollout

### 场景

Parent 文档和 child 文档共用 v2 物理索引，但旧 `private_notion_chunks_current` 仍使用 char-v1 mapping。若直接把 parent 字段写入旧 alias，strict mapping 会失败；若先切 alias 再重建，hydration 或 owner 隔离问题会直接影响线上检索。

### 解决方案

- v2 只允许写入固定物理索引 `private_notion_chunks_v2`，不允许用 `index_version=v2` 指向生产 alias。
- bootstrap 脚本只创建/校验 v2 mapping，不执行 alias 切换；旧 char-v1 writer 和默认同步入口保持不变。
- 完成 child-only 检索、parent hydration、scope 负例和脱敏 A/B 证据后，才单独设计 alias 原子切换与回滚。

### 下次如何避免

索引 schema 变更统一采用“新物理索引 → 脱敏重建 → 隔离与质量验收 → 原子 alias 切换 → 保留旧索引回滚”的顺序，不把 mapping 静态检查当作线上迁移完成。

## 2026-07-26：Parent hydration 失败必须整次检索 fail-closed

### 场景

child 命中但 parent 缺失、scope 不一致或 chunking version 过期时，如果继续把 child 当完整上下文交给 LLM，模型可能基于不完整章节生成个人证据，破坏 citation 与事实边界。

### 解决方案

- v2 检索只解析 `doc_kind=child`，并要求 child 带稳定 `parent_id`。
- 命中后通过同一 owner/database scope 的 `_mget` 批量回填 parent；任一 parent 缺失、越权、ID 不一致或版本错误，整体返回 `unavailable`。
- child 正文继续保留为 citation/排序依据，hydrated parent 只作为模型上下文，不改变 source key。

### 下次如何避免

任何 parent/child RAG 读取都要同时测试成功、缺 parent、跨 owner、跨 database、错误 doc_kind 和过期版本，不能只验证 happy path。

## 2026-07-25：虚拟环境 pip 与测试解释器可能不是同一个 Python

### 场景

项目 `.venv/bin/pip` 指向 Python 3.14，而实际测试使用的 `.venv/bin/python` 是 Python 3.9。依赖用 `pip` 安装后，测试解释器仍然可能报告模块缺失或加载到另一份 site-packages。

### 解决方案

- 先分别检查 `.venv/bin/pip --version` 和 `.venv/bin/python --version`，不要假设二者指向同一运行时。
- 给测试环境安装依赖时统一使用 `.venv/bin/python -m pip install ...`，验证也统一使用 `.venv/bin/python`。
- 用 `PYTHONDONTWRITEBYTECODE=1` 运行全量测试，避免系统 Python 3.9 的 pyc 写入权限干扰结果。

### 下次如何避免

任何新增 Python 依赖先用“测试解释器 `python -m pip` 安装 → 同一解释器 import/全量测试”完成闭环；不要直接调用环境中版本来源不明的 `pip`。

## 2026-07-25：离线质量指标必须绑定标准证据标注

### 场景

固定评测原先只有状态和 citation 断言，`hit` 只能证明检索返回了结果，不能证明候选真的与面试题相关。

### 解决方案

- 只对带 `relevant.notion` / `relevant.resume` 标注的合成 case 计算 Recall@K、MRR 和 citation precision。
- 普通技术题、no-match 和 unavailable case 仍保留行为回归，但不参与个人证据质量聚合。
- 标注在加载阶段校验来源前缀、重复值和未知来源，错误标注直接让评测失败。
- 线上 trace 继续只保存脱敏计数，不写入标准答案、source key 或正文。

### 下次如何避免

新增检索评测 case 时，先决定它是否有可验证的相关个人证据；没有标准答案时只添加行为断言，不把 `hit` 直接解释成 Recall。

## 2026-07-25：Parent-Child 切分应先隔离数据模型与 ES hydration

### 场景

Parent-Child 不只是把一个 chunk 拆成两个字符串，还同时涉及 Notion block 解析、parent/child ID、embedding 文本、ES mapping、命中后的 parent 回填和 citation 兼容。如果一次把这些层全部改动，失败时很难判断是切分、索引还是上下文组装导致的。

### 解决方案

- 第一闭环只实现 Notion block 递归解析、parent/child 数据模型、确定性 chunker 和单元测试。
- 第二闭环再实现 ES `doc_kind=parent/child`、child-only 检索和 parent hydration。
- child 继续使用 `notion:<page_id>:<chunk_index>` source key，parent 只负责上下文，不让模型自行生成 citation 元数据。
- 先验证 parent/child 结构和 hash/version，再进行 v2 alias 重建与 A/B 评测。

### 下次如何避免

设计 Parent-Child RAG 时先拆成“解析/切分 → 索引/回填 → 评测”三个可验收闭环，不要把新增索引字段和切分算法放进同一个未验证提交。

## 2026-07-24：delegated worktree 在线验收不能假设运行时依赖齐全

### 场景

Rerank 真实在线验收在 delegated worktree 中执行时，worktree 没有独立 .venv，第一次命令在启动 Python 前失败；主工作区的 Agent 虚拟环境可复用，但不能把 worktree 路径当成完整运行时环境。

### 原因

Git worktree 只隔离源码和 Git 状态，不自动复制虚拟环境、未跟踪 .env 或其他本地运行时依赖。

### 解决方案

- 先分别检查 worktree 的解释器、依赖和环境配置是否存在，不打印密钥。
- 缺少依赖时使用已验证的主工作区解释器加载 delegated worktree 源码，或显式请求最小权限执行。
- 在线验收只使用合成数据，并只记录状态、耗时、候选 ID 归属和分数范围；不记录 API key、请求、响应正文或真实材料。
- subagent 若继续启动超出当前闭环的任务，立即停止并不合并其 worktree 改动。

### 下次如何避免

分配在线验收任务时，把运行时路径、环境来源、只读数据范围、禁止改文件/提交和脱敏输出格式写入首条命令，并在验收结束后复核主工作区与 worktree 的双目录状态。

## 2026-07-24：retrieval trace 先做来源级摘要

- 现有 Go/Python trace 只有整场聚合计数；直接加入逐题候选、source key 或正文会扩大隐私和契约范围。第一版只保留固定 query 版本、Notion/简历来源状态计数和最终选中数，并由 Go typed builder 生成持久化 JSON，不能把缺失历史字段解释成 0 命中。

## 2026-07-24：离线 fake retriever 的 top_k 会掩盖候选池边界

- 固定评测如果让 fake retriever 直接按生产 `top_k` 截断，超量结果永远到不了 analyzer，无法验证同页去重和来源 Top 3 是否在 citation allowlist 前生效。需要使用显式、仅限边界 fixture 的全量返回开关，避免改变普通 case 的检索契约。

## 2026-07-24：检索 query 入口不止一个

- 面试复盘检索除了主 `analyze_interview_review`，还存在 legacy 分析 helper 和 `generate_reference_answer` 两条路径；固定 query 变更必须统一替换全部调用点并用调用记录测试锁定字段，否则不同入口会产生不同召回结果。

## 2026-07-24：候选去重必须早于 citation allowlist

- Notion 同页多 chunk 和简历超量候选必须在三条分析入口构造 allowlist、evidence 和 Prompt 之前统一截断；只在 ES retriever 层去重仍无法约束注入的 fake/fixture retriever，只有共享候选选择 helper 才能保证边界一致。

## OWNER_REBUILD 必须先校验历史再清理 ES

### 场景

Correction 的 `OWNER_REBUILD` 需要删除一个 owner 的 ES 派生文档，再按 MySQL events + corrections 重建。如果先执行 `delete_by_query`，之后 MySQL 历史 payload 解码或 replay 失败，会让当前 owner 在 retry 等待期间失去可检索副本。

### 原因

ES 是可重建副本，但删除和重建不是同一个 Elasticsearch 原子操作；source validation 失败属于源数据问题，不应先破坏当前可用索引。

### 解决方案

- 先按 owner 读取并校验全部 events/corrections，使用现有 `memory.Replay` 生成并过滤当前 facts。
- source validation 通过后再执行 owner-scoped `delete_by_query`，最后 bulk upsert 稳定文档 ID。
- delete 成功但 bulk 失败仍进入 outbox retry；MySQL 真源不受影响，下一次 retry 可以完整恢复。

### 下次如何避免

任何全量索引重建都按“读取 → 校验 → 生成 payload → 删除旧副本 → 写入新副本”顺序实现，并测试 source 错误时不会发出 delete 请求。

## subagent worktree 已创建但未进入编辑阶段

### 场景

为 Phase 3 Day 2 创建了两个独立 worktree 并启动 subagent。两个 agent 在多次等待和进度提醒后仍保持运行状态，但 worktree 没有文件变更、提交或可审查产出。

### 原因

subagent 启动成功不等于已经开始编码；任务提示过宽、上下文阅读成本高或 agent 执行环境未进入编辑阶段时，单纯延长等待不会产生可验收结果。

### 解决方案

- 先用窄写入边界分配任务，并明确 worktree、文件范围、测试命令和提交要求。
- 经过两轮无变更检查后关闭无产出 agent，不把 agent 状态当作完成证据。
- 保留隔离 worktree，由主线程在相同分支边界完成实现、测试、review 和合并，最终日志明确记录 subagent 未交付。

### 下次如何避免

subagent 启动后短时间检查 worktree 是否有实际变更；连续两次无变更就缩小任务或切换执行方式，不要无限等待。

## 同级 worktree 在受限沙箱中可读但不可写

### 场景

按照隔离分支规范把 worktree 创建在仓库同级目录后，读取和测试可以执行，但 `gofmt`、Git index 写入或提交可能因同级目录和 `.git` 元数据不在当前 writable root 而失败。

### 原因

沙箱权限按路径授予。主仓库目录可写不代表同级 worktree 和主仓库的 Git 元数据也可写；本轮首次 `gofmt` 报 `operation not permitted`，主分支默认运行带 `httptest.NewServer` 的测试也可能禁止本地端口绑定。

### 解决方案

- worktree 仍按项目规范创建在主仓库同级，避免把隔离目录放进仓库内部。
- 只对目标 worktree 的格式化、Git 提交、合并和本地服务验收请求提升权限；不扩大到其他目录。
- 把默认沙箱下的端口绑定失败与 Go 代码测试失败分开记录；必要时在提升权限环境重跑，并保留真实输出。

### 下次如何避免

创建 worktree 后先做一次“读取 + 写入权限”探测，再决定是否请求提升权限；不要因为 agent 状态为 running 就假定它已经产生了可审查文件。

## 真实 DeepSeek 报告成功落库不代表逐题字段完整

### 场景

真实 DeepSeek 可以返回合法 JSON、正确的题目 ID、可读 finding 和可执行的 pending action，因此 Go 状态机会将报告标记为 `completed`；但模型仍可能省略逐题的独立理解判断、优点、缺点和遗漏关键点。兼容层用默认值补齐后，报告表面成功，语义质量却不一定满足产品要求。

### 解决方案

- 把“JSON 合法并可落库”和“逐题语义字段完整”作为两类验收指标分别记录。
- 保留默认值提示，不能把缺失内容伪装成模型判断。
- 后续优先在 prompt / schema / repair 中要求每题都输出 `understanding`、`strengths`、`weaknesses` 和 `missingKeyPoints`，并为真实返回增加非空断言。
- action 进入 `pending` 只证明建议可保存，不证明 accept payload 已能正确映射到学习目标、计划和任务；accept 必须另做在线验收。

### 下次如何避免

真实 LLM 回归至少同时检查：状态机完成、逐题必填语义字段、citation allowlist、finding 可读性、action payload 规范以及 action accept 事务结果；不要只看 `status=completed`。

## 历史复盘报告不能按新字段假设渲染

### 场景

复盘详情页升级逐题评分、优缺点和改进建议后，历史 `report_payload` 仍可能只保存旧版 `summary/findings/keyPoints`。前端如果把缺失的 `score` 默认成 `0.0`，会把“没有评分”误显示成“零分”；Markdown 也可能把同一套逐题内容与新结构化区域重复展示。

### 原因

报告结果是持久化快照，前端字段升级不会回填历史 JSON；旧 Agent 输出还可能通过兼容层正常落库，因此“请求成功”不代表历史字段已经补齐。

### 解决方案

- 对历史 Markdown 在展示层截断逐题段落，保留下方结构化逐题区域作为唯一交互入口。
- 缺少数值字段时展示“未评分”，不伪造默认分数。
- 新报告在 Agent 和 Go 两层校验逐题语义字段；旧格式只补充明确的缺失说明，不能冒充模型判断。

### 下次如何避免

任何报告字段升级都同时检查：新报告契约、历史快照渲染、空字段语义和重新分析路径；不要用 UI 默认值掩盖历史数据版本差异。
## 真实 LLM 接入时不能把确定性分析当静默 fallback

### 场景

面试复盘原先用确定性规则生成评分和报告；接入 DeepSeek 后，如果模型失败仍继续返回规则评分，用户无法区分真实模型分析和降级结果。

### 原因

第一阶段文档解析允许回退到确定性 parser，但第二阶段输出的是带评分、个人证据和行动建议的判断，静默回退会造成产品语义和验收结果不真实。

### 解决方案

只在 Agent 内对结构化 JSON 做一次 repair。两次都失败就抛出明确错误，由 Go 现有分析状态机保存 `failed/analysis`，并允许基于草稿 retry；确定性分析函数只保留为显式 legacy 实现，不进入默认路径。

### 下次如何避免

区分“输入解析降级”和“模型判断降级”：前者可以回退 parser，后者必须失败可见、可重试。

## 真实 LLM 的 finding 标识和 action payload 必须做语义校验

### 场景

真实 DeepSeek 曾返回 f1、f2 一类序号 finding，以及没有可执行内容的空训练行动。仅做 JSON/Pydantic 校验会让这些数据进入报告或 pending action，用户看到的发现不可读，确认后的行动也无法稳定写入学习计划。

### 原因

结构合法不等于语义可执行：fingerprint 需要跨重试保持稳定并能对应同一个观察，goal_update / plan_update 还必须满足后端确认事务所需的 payload 结构。

### 解决方案

- prompt 明确禁止序号型标识，要求 finding 标题、观察和新发现使用可读描述。
- 兼容已知旧形状时，把旧 id 映射为基于语义文本的稳定 fingerprint，并把 newFindings 中的占位标识转换为观察描述。
- Agent 对 action payload 做字段白名单和必填字段校验；Go repository 在落库前再次校验描述、来源、状态和任务标题。
- 任一语义校验失败只允许一次 repair；repair 仍失败则进入可见的 failed/analysis，不创建不可执行 pending action。

### 下次如何避免

真实模型验收不能只断言 HTTP 200、JSON 可解析或 session completed；至少要检查 finding 是否可读、重试前后 fingerprint 是否稳定、action payload 是否能通过 accept 校验并生成正式学习数据。

## LLM 引用必须是 source key，元数据由服务端补齐

### 场景

复盘模型需要引用简历和 Notion 证据，但模型可能生成伪造 URL、页面 ID 或跨题引用。

### 原因

把完整引用元数据交给模型会扩大隐私暴露和信任边界，且难以验证引用是否属于当前题目。

### 解决方案

服务端按题检索后建立 citation allowlist，只把 source key、证据文本和允许的 key 发送给模型。模型只返回 key；Agent 和 Go 再校验题目 ID、key、finding/action 证据，最终的标题、URL、Notion 页面元数据始终从服务端 allowlist 生成。

### 下次如何避免

任何 RAG 输出都采用“模型选 key，服务端解析元数据”的两段式引用协议。

## 索引
- 流程类：范围控制、学习发散、文档同步、阶段切换标题、Gate C 勾选权、多 Track 当前阶段游标、subagent 漏路由注册、全局接线漏检
- Go 工程：go.mod 位置、GOPROXY、response 包
- 工具链：进入新栈前置检查、MySQL formula 版本、前后端开发端口 CORS、MySQL 中文编码、Next.js middleware 缓存
- 前后端联调：API 响应字段命名风格变更、iconMap 大小写不匹配、camelCase 与 snake_case 契约不一致、伪流式 SSE、StreamingResponse 外层关闭 DB session、SSE 连接和 Agent run 未解耦、Python 类型语法与运行时版本不兼容、图谱上下文层与业务真源漂移、内部图谱术语泄漏到用户侧、AI 上下文写入绕过用户确认、AI 建议类型缺少写入边界、AI 待确认建议触发词过窄、AI 工具开放不等于工具实际调用、AI 生成计划正文未参与待确认建议兜底、写入型 curl 验收污染本地业务数据、契约升级后历史 pending 数据未迁移、跨服务代理未统一响应包装、保存聊天记录不等于注入模型上下文、短期计划误写入学习画像
- Antd：Modal destroyOnClose 导致 setFieldsValue 失效

## 使用原则

只记录未来会复用或需要避免的问题，不记录一次性琐事。

## 记录模板

```md
## 问题标题

### 场景

### 原因

### 解决方案

### 下次如何避免
```

## 范围控制：Harness 不等于产品内 Agent 框架

### 场景

在讨论 Harness 时，最开始容易把它理解成产品里的 Agent 运行框架，例如 `ContextLoader`、`ToolRegistry`、`OutputParser` 等。

### 原因

Harness 一词既可以指 Agent 运行外壳，也可以指研发流程控制系统。当前阶段真正需要的是开发过程中的研发 Harness。

### 解决方案

将当前 Harness 明确定义为“研发过程控制系统”，用于约束需求、学习、设计、编码、验证和沉淀。

### 下次如何避免

每次提到 Harness 时先确认语境：
- 产品内 Harness：服务于 Agent 运行。
- 研发 Harness：服务于开发过程控制。

当前项目优先落地研发 Harness。

## subagent worktree 路径必须在 worker 完成后复核

### 场景

本轮 Stage 13 Day 7 已创建 API/UI 隔离 worktree 并启动 subagent，但 worker 未提交可用代码；其中一个 worker 的未提交改动出现在主工作区，不能仅依据初始 prompt 假设修改一定发生在指定 worktree。

### 原因

subagent 可能继承主线程 cwd，或在执行过程中没有实际切换到 prompt 指定的 worktree；隔离目录和分支只在 Git 层存在，不等于 worker 命令已经使用正确 cwd。

### 解决方案

每个 worker 返回后立即检查主工作区与目标 worktree 的 `git status --short --branch`、`git log` 和 `git diff --stat`；合并前确认改动归属和提交 SHA。发现主工作区被意外修改时，先审查并决定是否保留，不能直接覆盖或丢弃。

### 下次如何避免

把 worktree 路径写入 worker 的首条命令和最终验收输出；worker 完成后先做双目录状态检查，再开始 review/merge。

## 学习范围发散风险

### 场景

项目同时涉及 Go、Gin、MySQL、权限、后台管理、LangChain、Next.js，容易陷入“先系统学完再开发”的状态。

### 原因

技术栈跨度大，且部分内容此前没有系统学习经验。

### 解决方案

采用项目驱动学习，每个阶段只学当前闭环所需的最小知识。

### 下次如何避免

编码前先回答：
- 当前小闭环是什么？
- 它缺哪 1-2 个最小知识点？
- 哪些知识先不学？

## 技术栈切换后的文档同步风险

### 场景

后端技术栈从 Java / Spring Boot 调整为 Go / Gin 后，如果只改实现计划，不同步 SDD 和研发 Harness 文档，后续 Agent 可能继续按 Java 路线推进。

### 原因

研发 Harness 依赖文档作为执行入口，技术栈信息分散在 SDD、阶段计划、进度日志、踩坑记录中。

### 解决方案

技术栈变更时必须同步更新：
- `tech_design/ai-learning-platform/SDD-AI学习规划与成长记录平台.md`
- `docs/dev-harness/stage-plan.md`
- `docs/dev-harness/progress-log.md`
- `docs/dev-harness/pitfalls.md`

### 下次如何避免

任何技术栈变更都先做一次全局搜索，确认旧技术栈关键词不再出现在当前执行文档中。

## 进入新技术栈阶段前未做工具链前置检查

### 场景

Stage 1 Day 1 决定后端走 Go，准备 Day 2 初始化 `go.mod` 时才发现本机 `go` 命令不存在，导致 Day 2 第一步必须先去安装 Go 才能继续。

### 原因

Harness 阶段计划只列了"做什么"，未把"工具链可用性"作为进入闸门的前置项。

### 解决方案

进入任何涉及新技术栈的阶段前，先在终端验证关键命令可用：
- Go 阶段：`go version`、`gofmt`。
- Node / 前端：`node -v`、`npm -v`。
- 数据库：`mysql --version` 或确认容器可启动。

### 下次如何避免

把"工具链验证"写进每个阶段的 Gate D（编码闸门）：编码前必须先在终端跑通对应命令，未通过则在 progress-log 中先记录工具链准备步骤，再进入 Day 2。

## monorepo 中 `go.mod` 误放在仓库根目录

### 场景

Stage 1 Day 2 初始化 Go 后端时，`go mod init` 在仓库根目录执行，导致 `go.mod` 出现在 `/personal-profile/go.mod`，而不是 `/personal-profile/backend/go.mod`。

### 原因

monorepo 下既有 Next.js（前端）又有 Go（后端），`go mod init` 默认在当前目录创建 `go.mod`，没有先 `cd backend/`。

### 解决方案

将 `go.mod` 移动到 `backend/` 内，确保 Go 工具链只扫描 `backend/`，不污染前端 `node_modules`、`scripts/*.ts` 等文件。

### 下次如何避免

涉及多技术栈的子目录（`backend/`、`worker/` 等）初始化时，**先 `cd <子目录>` 再执行 `go mod init` / `npm init` / `cargo init`**，并在 PR 自检里检查根目录是否多出语言级配置文件（`go.mod`、`Cargo.toml`、`pom.xml` 等）。

## 国内网络下 Go 模块下载超时

### 场景

Stage 1 Day 2 执行 `go get github.com/gin-gonic/gin` 时报 `Get "https://sum.golang.org/lookup/...": dial tcp ... i/o timeout`，依赖无法下载。

### 原因

Go 默认的 `GOPROXY=https://proxy.golang.org` 与 `GOSUMDB=sum.golang.org` 在国内网络下不可达。

### 解决方案

```bash
go env -w GOPROXY=https://goproxy.cn,direct
go env -w GOSUMDB=sum.golang.google.cn
```

设置后 `go get` 走七牛代理，校验走 `sum.golang.google.cn`，无需关闭 GOSUMDB。

### 下次如何避免

新机器或新阶段第一次 `go get` 之前，先用 `go env GOPROXY GOSUMDB` 检查代理配置；如果是国内网络且仍是默认值，先按上述命令切换，再开始拉依赖。

## Homebrew 默认 mysql formula 版本与计划文档不一致

### 场景

Stage 2 Day 1 执行 `brew install mysql`，预期装 MySQL 8（stage-plan 写的是 MySQL 8），实际装到了 9.6.0。

### 原因

Homebrew 的 `mysql` formula 始终跟随上游最新主版本，目前已经是 9.x。要锁定 8.x 必须显式装 `mysql@8.4`（且 9 → 8 是降级，不能直接切换，需先停服务并迁移 datadir）。

### 解决方案

评估对项目的实际影响：

- GORM 默认 driver `go-sql-driver/mysql` 完全兼容 8.0+/9.x（协议未变）。
- 9.x 默认认证插件 `caching_sha2_password`，driver 自动协商，无需特殊处理。
- 9.x 移除了一些 deprecated 关键字 / SQL 模式，本项目 4 张表未触发。
- 影响可忽略时，直接采用 9.x，并把计划中"MySQL 8"统一改为"MySQL 8/9"。

### 下次如何避免

涉及 DB / 运行时大版本时，stage-plan 不要写死单一主版本号；写"≥8.0"或"8/9"等区间。安装前先 `brew info <formula>` 确认实际默认版本，再决定是否锁版本。

## middleware 与 handler 响应构造重复导致维护隐患

### 场景

Stage 1 Day 5 实现 JWT 中间件时，`middleware/auth.go` 的 `abortUnauthorized` 函数手动用 `gin.H{...}` 拼装统一响应结构，而 `handler/response.go` 已经有 `Fail()` 做同样的事。两处代码结构相同但互不引用。

### 原因

Go 不允许循环 import。middleware 包无法直接 import handler 包（handler 未来可能 import middleware 下的工具），所以中间件里"另起炉灶"手动拼了响应 JSON。

### 解决方案

提取公共 `internal/response` 包，暴露 `OK()`、`Fail()`、`Abort()` 三个函数：
- `OK` / `Fail`：写响应但不中断请求链（handler 用）。
- `Abort`：写响应并调用 `c.Abort()`（middleware 用）。

handler 包的 `response.go` 改为代理层，内部转发调用 `internal/response`。middleware 直接 import `internal/response`。

### 下次如何避免

涉及多包共用的工具函数（响应构造、错误码、traceID 生成等），第一次写时就放在独立的公共包中，不要先写在业务包里再事后提取。判断标准：如果这个函数未来可能被 handler 和 middleware 同时调用，直接放 `internal/response` 或 `internal/pkg`。

## Gate C（学习闸门）的责任主体是用户，AI 不得代勾

### 场景

Stage 2 Day 3 编码前只显式过了 Gate A/B/D，跳过了 Gate C 直接写 GORM/连接池代码。Day 3 结束后用户问"是不是漏过了 Gate C"，AI 把"代码里已经用到了 GORM `Open/First/Create/Save` 等 API"等同于"Gate C 已通过"，把三项勾上。用户随即指出"我自己还没完成学习"，AI 才意识到搞错了主体。

### 原因

两层错误叠加：
1. **流程层**：Gate A/B/D 偏决策（范围、契约、目录），容易被当成"必过"项；Gate C 偏学习清单，AI 主观感觉"代码能跑就行"于是跳过，未在编码前显式确认。
2. **主体层**：Gate C 的目的是确保**用户**能看懂、能维护、能独立写下一段代码，主体是用户。AI 写出可运行代码 ≠ 用户学过这些知识；AI 没有勾选 Gate C 的权限。

### 解决方案

- Gate C 只能由用户自己勾选，AI 不得代勾。
- AI 推进每个 Day 编码前必须先问"Gate C 这几条你学过/查过文档了吗？"用户没确认就停下，可以提供精简学习材料（API 列表 + 一段最小可运行示例 + 几行解释），但不替用户走完学习。
- Day 编码完成后，AI 可以在产出物里列出"本 Day 实际用到了 Gate C 的哪些 API、出现在哪个文件哪行"，作为用户对照学习的索引；勾选动作仍由用户完成。

### 下次如何避免

把 Gate 勾选权显式记入工作流：
- A / B / D：AI 协助起草、用户确认勾选。
- **C：AI 不得勾选，必须由用户在学习后自己勾。**
- E：由 curl / 测试结果共同确认。
- F：AI 起草 progress-log 与 pitfalls，用户复核。

每次进入新 Stage 时，复制一份当 Stage 的 Gate A-D 到 progress-log 第一天开头作为硬阻断；中途引入新依赖或新工具，先停下来补一条 Gate C 再继续。

## Next.js Server Component 调用外部 API 时后端未启动导致白屏

### 场景

FB-1 Day 2 把首页 `app/page.tsx` 改为 Server Component 后，`await getPublicContacts()` 在服务端执行。后端未启动时 fetch 抛出 `fetch failed`，Next.js 将错误传递给客户端，触发全局 error boundary，整个首页白屏。

### 原因

Server Component 的 fetch 失败会向上冒泡，如果没有 try/catch 或 `.catch()` 兜底，Next.js 会把错误传给最近的 error boundary（全局 `app/error.tsx`），导致整页替换为错误 UI。

### 解决方案

对"后端不可用时页面仍应正常渲染"的接口调用加 `.catch(() => [])` 降级：

```ts
const contacts = await getPublicContacts().catch(() => [])
```

### 下次如何避免

公开展示页的 API 调用一律加降级默认值，后端挂了不应影响页面基本可访问性。只有"无数据则页面无意义"的场景才允许让错误冒泡到 error boundary。

## 全局接线漏检：功能文件写了但入口未注册

### 场景

阶段 9 中，`/admin/learning/chat` 页面文件和 agent 对话相关 handler / repo 已经落地，但浏览器侧左侧菜单没有 `AI 教练` 入口，同时 Go 侧 `/api/private/agent/conversations` 初次联调返回 404。

### 原因

实现时过度相信 subagent 的“已完成”结果，只检查了功能文件本身是否存在，没有把 `app/admin/layout.tsx` 和 `backend/internal/router/router.go` 这类全局入口文件当成必查验收项。

### 解决方案

新增页面后，必须同步检查后台菜单注册；新增接口后，必须同步检查 router 注册，并用实际运行结果验证，而不是只看代码文件存在。

### 下次如何避免

每次新增以下能力后都执行“全局接线检查”：
- 新页面 → 检查 `app/admin/layout.tsx`
- 新接口 → 检查 `backend/internal/router/router.go`
- 新能力 → 用浏览器 / curl 实测入口是否可达

## 前后端契约字段命名不一致：`goalId` vs `goal_id`

### 场景

阶段 9 联调时，Go 代理 `POST /api/private/learning/plans/generate` 已经正确转发到 Python agent-service，但 Python `generate/plan` 接口返回 422，因为请求体使用 `goalId`，而 Python Pydantic schema 只接受 `goal_id`。

### 原因

前端 / Go 侧沿用 camelCase 契约，Python schema 按 snake_case 定义，双方没有在接口层做兼容。

### 解决方案

在 Python `GeneratePlanRequest` schema 上为 `goal_id` 增加 `goalId` 别名兼容，避免为了单个字段改动整条调用链。

### 下次如何避免

涉及跨语言接口（TS/Go/Python）时，冻结契约后必须在联调前逐个核对：
- 字段名风格（camelCase / snake_case）
- 必填 / 选填
- 错误码与错误体

## 伪流式 SSE：接口是 SSE，但用户感知仍然“一次性输出”

### 场景

阶段 9 浏览器验收时，`/api/chat` 已返回 `text/event-stream`，但用户观察到回复并不是逐步出现，而是“一下子就输出”，体验上不像流式。

### 原因

后端虽然用了 `StreamingResponse`，但内部先 `agent.invoke(...)` 完整生成最终结果，再统一 `yield`，本质上只是“用 SSE 包了一次性结果”，不是真正的生成中流式。

### 解决方案

先将最终回复拆成小块分段输出，修复用户可见的流式体验；后续如果继续优化，再把 LLM / LangGraph 改为真正的 token 级流式事件链。

### 下次如何避免

验收“流式输出”时不要只看响应头或接口协议，要直接在浏览器里确认：
- 文本是否逐段出现
- 首 token 延迟是否明显短于整段完成时间
- 用户感知是否真的是流式

## Markdown 原样展示导致大量 `*` 号

### 场景

阶段 9 浏览器验收时，AI 教练回复已经有内容，但因为模型返回的是 Markdown，前端按纯文本渲染，导致 `**加粗**`、列表等格式原样显示成很多 `*` 号。

### 原因

首版聊天 UI 为了快速闭环只做了纯文本展示，没有按 assistant 消息类型区分 Markdown 渲染。

### 解决方案

对 assistant 消息使用 `react-markdown` 渲染，用户消息仍保留纯文本显示。

### 下次如何避免

凡是 LLM 直接产出的自然语言内容，默认按 Markdown 能力设计展示；除非明确只允许纯文本，否则不要直接裸渲染字符串。

## Next.js 博客页构建时调用 Notion API 失败

### 场景

FB-1 Day 4 `npm run build` 时，`/blog/page.tsx` 和 `/blog/[slug]/page.tsx` 在构建阶段被静态预渲染，调用了 `getPublishedPosts()`，但构建环境没有 `NOTION_TOKEN`，导致 build 失败。

### 原因

Next.js 默认会尝试静态预渲染所有 Server Component 页面。依赖运行时外部 API（Notion、数据库）的页面必须显式声明为动态渲染，否则构建时会实际发起请求。

### 解决方案

在依赖运行时 API 的页面顶部加：

```ts
export const dynamic = 'force-dynamic'
```

同时给 `generateStaticParams` 加环境变量守卫，避免构建时调用：

```ts
export async function generateStaticParams() {
  if (!process.env.NOTION_TOKEN) return []
  ...
}
```

### 下次如何避免

任何依赖运行时环境变量（Notion、数据库 DSN、第三方 API Key）的页面，在创建时就加 `export const dynamic = 'force-dynamic'`，不要等到 build 失败再加。

### 场景

Stage 1 全部 Gate 通过、已实际进入 Stage 2 后，`stage-plan.md` 第 11 行的标题仍是 `## 当前阶段：阶段 1 ...`。`scripts/harness-check.js` 通过这个标题正则定位"当前阶段"块，再读其 Gate E 勾选率。结果脚本一直读到 Stage 1 的 Gate E（5/5 全勾），输出 "可进入下一阶段"，掩盖了 Stage 2 实际只完成 0-1/5 的真实进度。

### 原因

`stage-plan.md` 用一个特殊的 `## 当前阶段：xxx` 标题作为"游标"，其它阶段则是 `## 阶段 N: xxx`。阶段切换时必须手动把游标从旧阶段挪到新阶段，但流程清单里没显式列这一步。

### 解决方案

切换时同时改两行标题：
- 旧阶段：`## 当前阶段：阶段 N ...` → `## 阶段 N ...（已完成）`
- 新阶段：`## 阶段 N+1 ...` → `## 当前阶段：阶段 N+1 ...`

之后立即跑 `npm run harness:check`，确认报告里 `阶段 [...]` 的名字变成了新阶段，Gate E 进度也变成新阶段的真实分子分母。

### 下次如何避免

把"挪动 `## 当前阶段：` 游标"写进阶段切换 SOP（progress-log "进入下一阶段" 的检查项里），并在 `harness-check.js` 后续考虑增强：当 Gate E 全勾且 stage-plan 中存在下一阶段段落时，输出 WARN 提示"该挪游标了"，而不是单纯报喜。

## 多 Track 文档同时维护时当前阶段游标不同步

### 场景

前端 Track 启动后，`stage-plan.md`、`stage-plan-frontend.md`、`progress-log.md` 同时记录阶段状态。FB-2 已经开始开发，但主计划仍停在 FB-1，前端计划里同时存在两个 `## 当前阶段：` 标题，progress-log 则已经记录 FB-2 小闭环。

### 原因

阶段切换只更新了部分文档，没有把"主计划游标、Track 计划游标、progress-log 事实记录"作为一个原子操作一起维护。`harness:check` 当前只扫描 `stage-plan.md`，无法发现 `stage-plan-frontend.md` 中的双当前阶段问题。

### 解决方案

切换前端或后端 Track 阶段时，同步检查三类文件：
- `stage-plan.md`：全局当前阶段必须指向实际推进中的阶段。
- `stage-plan-frontend.md`：只能有一个 `## 当前阶段：`。
- `progress-log.md`：最近日志的"明日第一步"必须与计划游标一致。

### 下次如何避免

阶段切换后立即搜索 `## 当前阶段：`，确认每个计划文件最多只有一个当前阶段，且多个计划文件之间没有互相矛盾。跑 `npm run harness:check` 之外，还要人工核对 Track 计划文件；后续可增强脚本，把 `stage-plan-frontend.md` 也纳入当前阶段数量检查。

## 前后端开发端口不一致导致 CORS 预检失败

### 场景

FB-2 浏览器验收后台登录时，前端 dev server 实际运行在 `http://localhost:3001`，但后端 CORS 只允许 `http://localhost:3000`。浏览器调用 `POST http://localhost:8080/api/auth/login` 时先发 OPTIONS preflight，后端响应缺少 `Access-Control-Allow-Origin`，登录请求被浏览器拦截。

### 原因

Next.js 默认端口 3000 被占用时会自动切到 3001，但后端 CORS 白名单写死为单一 origin。curl 能成功不代表浏览器能成功，因为 curl 不执行浏览器 CORS 策略。

### 解决方案

后端 CORS 使用动态 origin 判断：
- 明确白名单：优先匹配 `BACKEND_CORS_ALLOWED_ORIGINS`，多个 origin 用逗号分隔。
- 本地开发兜底：允许 `http://localhost:3000-3009` 与 `http://127.0.0.1:3000-3009`。
- 不使用 `AllowAllOrigins`，避免把带 `Authorization` 的后台接口暴露给任意来源。

### 下次如何避免

前后端联调前先确认浏览器地址栏中的实际 origin，并把它加入后端 CORS 白名单。凡是后台接口需要 Authorization header，都必须验证 OPTIONS preflight，而不能只用 POST curl 验证。

## 后端 API 响应字段命名风格变更导致前端运行时错误

### 场景

FB-3 改造 login 接口时，后端新 handler 返回 camelCase 字段（`accessToken`、`expiresIn`），但前端 `lib/api/admin.ts` 的 `LoginResponse` 仍定义为 snake_case（`access_token`、`expires_in`）。TypeScript 类型检查不会报错（类型是手写 interface，与运行时 JSON 无关），但运行时 `res.access_token` 为 `undefined`，导致登录后 token 为空、后续所有 admin 请求 401。

### 原因

Go 的 `gin.H{}` 返回 JSON 时 key 是代码里写的字面量；Stage 1 用的是 snake_case（`access_token`），Stage 3 重写时改为 camelCase 与前端命名习惯对齐，但忘记同步更新前端类型定义。TS 编译不会检查运行时 JSON 字段名是否匹配 interface。

### 解决方案

改后端响应字段时，必须全局搜索前端中对旧字段名的引用并同步更新。

### 下次如何避免

改造涉及请求/响应结构变更的接口时，执行以下检查：
1. `grep -r "旧字段名" app/ lib/ components/` 确认没有残留。
2. 前端 `LoginResponse` 类型字段名必须与后端实际返回的 JSON key 严格一致。
3. 如果有 OpenAPI / Swagger 文件，以它为唯一真相源生成前端类型。

## Antd Modal 使用 `destroyOnClose` 时 `form.setFieldsValue` 失效

### 场景

Stage 6 的 `/admin/projects` 页面，点击"编辑"按钮后 Modal 弹出，但表单所有字段都是空的。同样的问题出现在 `/admin/contacts`、`/admin/skills`、`/admin/site-config` 页面。

### 原因

Modal 使用了 `destroyOnClose`（关闭时销毁内部 DOM 节点），而 `form.setFieldsValue()` 在 Modal 打开动画完成**之前**就被调用。此时 Form 还未挂载到 DOM，`setFieldsValue` 直接失效，Form 保持 initialValues 状态，导致所有字段为空。

### 解决方案

将 `form.setFieldsValue()` 移入 Modal 的 `afterOpenChange` 回调中执行：

```tsx
const handleAfterOpenChange = useCallback((open: boolean) => {
  if (!open) return
  const project = editingProject
  if (!project) {
    form.setFieldsValue({ slug: '', title: '', ... })
    return
  }
  form.setFieldsValue({
    slug: project.slug,
    title: project.title,
    ...
  })
}, [form, editingProject])

<Modal afterOpenChange={handleAfterOpenChange} destroyOnClose>
```

### 下次如何避免

任何使用了 `destroyOnClose` 的 Modal，且有"点击行数据后弹出编辑"逻辑时，必须用 `afterOpenChange` 而非在 `setModalOpen(true)` 之前调用 `setFieldsValue`。如果 Modal 只用于新建（无需预填数据），则不受此问题影响。

## iconMap 大小写不匹配导致 icon 不显示

### 场景

FB-4 验收首页时，联系方式 icon 全部显示为默认的 LinkOutlined，而非预期的 GitHub/微信等平台图标。

### 原因

`components/icons/SocialIcons.tsx` 中的 iconMap 只定义了大写键（`GitHub`、`WeChat`），而数据库中 `public_contact.icon` 字段存储的是小写（`github`、`wechat`）。JavaScript 对象键名区分大小写，导致查找失败。

### 解决方案

iconMap 同时定义大写、小写和中文键：

```tsx
export const iconMap = {
  // 大写版本
  GitHub: GithubIcon,
  WeChat: WeChatIcon,
  // 小写版本（兼容数据库存储）
  github: GithubIcon,
  wechat: WeChatIcon,
  // 中文映射
  微信: WeChatIcon,
  掘金: JuejinIcon,
}
```

### 下次如何避免

定义 icon 映射表时，同时覆盖常见的大小写和中文变体。数据库存储时统一使用小写（或约定一种风格），并在 api-contract.md 中明确 icon 字段的推荐值列表。

## subagent 漏路由注册

### 场景

FB-6 使用 subagent 并行开发后端，后端 agent 创建了 handler 文件，但漏了在 router.go 注册路由。启动后端服务后发现新接口全部 404。

### 原因

subagent 对任务的理解不完整，可能只关注了 handler 代码生成，忽略了路由注册这一关键步骤。

### 解决方案

手动在 `internal/router/router.go` 中添加了 11 条学习计划路由。

### 下次如何避免

subagent 任务描述中明确要求"修改 router.go 注册路由"，并在验收时检查路由是否出现在启动日志中。

## MySQL 种子数据中文乱码

### 场景

FB-6 执行种子 SQL 后，API 返回的中文任务标题显示为乱码（如 `é˜…è¯» RSC`）。

### 原因

mysql 命令行客户端默认连接编码可能不是 utf8mb4，导致插入的中文数据被错误编码。

### 解决方案

执行种子 SQL 时指定字符集：
```bash
mysql -u pp_app -p --default-character-set=utf8mb4 personal_profile < seed.sql
```

### 下次如何避免

所有 MySQL 命令行操作统一加 `--default-character-set=utf8mb4` 参数，或在 `~/.my.cnf` 中配置默认字符集。

## Next.js middleware module not found 导致白屏

### 场景

FB-6 验收时浏览器控制台报错 `Cannot find the middleware module`，所有页面无法加载。

### 原因

Next.js 的 `.next` 缓存目录中存有旧的 middleware 编译产物，但实际代码或配置已变化，导致运行时找不到模块。常见于：
- 删除或重命名了 `middleware.ts`
- 切换分支后 `.next` 残留旧缓存
- node_modules 依赖升级

### 解决方案

```bash
rm -rf .next && npm run dev
```

### 下次如何避免

在 harness CODING 阶段的前端验收步骤前，先清理缓存后再启动：

```bash
rm -rf .next && npm run dev
```

如果连续两次验收都报 middleware 错误，首先怀疑缓存问题而非代码问题。

## Python 类型语法与运行时版本不兼容

### 场景

阶段 10 为历史分页接口添加 `before_id` 参数时，代码写成了 `before_id: int | None = Query(...)`。`py_compile` 可以通过，但 agent-service 在本机 Python 3.9 环境导入 `app.main` 时直接报错，导致 `uvicorn` 无法启动，历史接口验收卡住。

### 原因

`int | None` 是 Python 3.10+ 的 PEP 604 语法；当前本地运行时是 Python 3.9。仅做语法编译不足以覆盖“模块导入时执行类型注解”的兼容性问题，因此出现了“编译通过但服务启动失败”的假象。

### 解决方案

- 将参数改为 `Optional[int]`，并补充 `from typing import Optional`。
- 在验收中增加 `python3 -c "import app.main; print('ok')"`，确保不仅源码可编译，而且应用入口可在当前解释器版本下成功导入。

### 下次如何避免

- 写 Python 类型注解前先确认项目运行时版本，不要默认使用 3.10+ 语法。
- 对 FastAPI / Pydantic 项目，除了 `py_compile`，还要至少做一次“入口 import 验证”或直接启动服务验证。
- 只要改动发生在模块顶层定义（路由、schema、settings、类型注解），就把“能否 import app.main”视为必跑检查项。

## Homebrew MySQL 9 默认 root 无密码，旧文档密码会误导排障

### 场景

补跑 `about_timeline` migration / seed 时，先按文档中的 `pp_app / pp_dev_pwd` 与 `root / root_pwd` 尝试登录，均返回 `Access denied`。一度误以为用户改过密码或数据实例不一致，导致数据库落库验收卡住。

### 原因

当前机器实际运行的是 Homebrew `mysql 9.6`，`brew info mysql` 明确说明默认安装后的 root 用户**没有密码**，可直接 `mysql -u root` 登录。项目文档中的历史凭据来自更早阶段的业务账号 / docker 方案，与当前本机实例不一致。

### 解决方案

- 先用 `brew info mysql` 确认当前安装模型，再用 `mysql -u root` 实测登录。
- 使用无密码 root 执行 `about_timeline` 的 migration 与 seed，确认表存在且共有 5 条记录。

### 下次如何避免

- 当文档里的 MySQL 密码失效时，先确认当前跑的是哪套实例（Homebrew、本机 datadir、Docker），不要默认是“密码被改了”。
- Homebrew MySQL 9 首次排障时优先尝试 `mysql -u root`，再决定是否需要重置业务账号。
- `progress-log.md` 中记录凭据时同时标注“适用实例来源”（docker / Homebrew / 远端）。

## 删除静态 JSON 前要先检查是否还承担“兜底数据源”职责

### 场景

about 时间线已经完成数据库化，但首轮清理时只看到了 `timeline.json` 被前台页面和 AI 知识库引用，容易直接删文件。若不先把 `/about` 页 fallback 和 `knowledge-base` 的静态 import 一起切到后端接口，删除文件后会立即触发运行时/构建错误。

### 原因

静态 JSON 在迁移后可能不再是“主数据源”，但仍暂时承担两类职责：
- 页面失败兜底
- 内部脚本 / 知识库构建输入

如果只按“主链路已切 API”判断，就会漏掉这些残余依赖。

### 解决方案

- 先全局搜索 `timeline.json` 与相关读取工具函数。
- 先把所有业务引用切到后端接口，再删除静态文件。
- 删除后必须至少跑一次构建，确认没有遗留类型/导入依赖。

### 下次如何避免

- 删除任何静态数据文件前，先区分它是“主数据源”“fallback”还是“脚本输入”。
- 对残余引用执行一次全局 grep，而不是只看页面入口。
- 把“删文件后重跑 build”视为必做验收，而不是可选项。

## 旧后端进程仍占用 8080，会把新路由误判成未实现

### 场景

`about_timeline` 代码、router 注册和 `go build ./...` 都已完成，但访问 `GET /api/public/about/timeline` 仍然返回 404。最初看起来像是路由没注册，实际是 8080 端口上仍跑着旧的 Go 编译产物。

### 原因

开发时直接运行过旧的 `go run` 产物，新的代码虽然已经编译通过，但服务进程没重启，导致线上行为仍然来自旧版本二进制。

### 解决方案

- 用 `lsof -ti:8080` 和 `ps -p <pid> -o command=` 确认端口占用进程。
- 杀掉旧进程后重新 `go run ./cmd/server`，再从启动日志里确认新路由确实已注册。

### 下次如何避免

- 新增路由后，先看启动日志里是否出现对应路径，再做 curl 验收。
- 如果代码里明明注册了路由但接口仍返回 404，优先怀疑“旧进程未重启”，不要先怀疑实现本身。
- 把“查看启动日志中的路由清单”纳入后端 Gate E 验收习惯动作。

## Next.js build 与 dev 共用 `.next` 会造成缺失 chunk

### 场景

先执行 `npm run build`，再复用旧的 `next dev` 进程进行浏览器验收时，登录页报 `Cannot find module './8948.js'`，堆栈指向 `.next/server/webpack-runtime.js`。

### 原因

生产构建和开发热更新都写入 `.next`。旧 dev bundler 仍持有上一轮 chunk manifest，而 build 或另一次重启替换了生成目录，导致 runtime 引用了已经不存在的 chunk。

### 解决方案

- 验收前不要让 `next build` 和旧 `next dev` 进程同时复用同一个 `.next`。
- 发现缺失 chunk 时，先停止占用 3000 的旧 Next 进程，再清理或移动整个 `.next` 目录，最后只启动一个 `npm run dev`。
- 重启后用 `curl http://127.0.0.1:3000/admin/login` 确认返回 200，不能只看端口处于监听状态。

### 下次如何避免

本地浏览器验收阶段保持 dev server 单实例；需要跑生产构建时，构建完成后重新启动 dev server，或为 build/dev 使用隔离的构建目录。

### 2026-07-21 复现补充：IPv6/IPv4 listener 和 standalone 产物也会放大误判

- 多个本地 Next 进程可能分别监听 `localhost` 的 IPv6 和 `127.0.0.1` 的 IPv4；浏览器使用 `localhost` 时可能命中旧进程，而 curl 使用 `127.0.0.1` 命中新进程，造成“curl 200、浏览器 chunk 404/500”的假象。
- `output: 'standalone'` 项目不能用 `next start` 代替最终运行方式；本地模拟部署应使用 `.next/standalone/server.js`，并把 `.next/static`、`public` 复制到 standalone 目录。
- 验收顺序固定为：停止当前工作区所有 dev 进程 → 移走损坏的 `.next` 生成目录 → `npm run build` → 补齐 standalone 静态目录 → 用同一个 `127.0.0.1` listener 做 HTTP 和浏览器验证。

## brainstorming 临时视觉草图目录未忽略导致 git 状态污染

### 场景

使用 brainstorming visual companion 做 Daily 日历布局草图时，服务会在项目根目录创建 `.superpowers/brainstorm/...` 临时目录。项目原本没有忽略 `.superpowers/`，导致多个草图目录出现在 `git status` 的未跟踪文件中。

### 原因

visual companion 为了持久化草图，会把 HTML 片段和状态文件写进项目目录。该目录属于协作过程产物，不是产品代码或设计文档；如果未加入 `.gitignore`，容易在后续 `git add` 时被误提交。

### 解决方案

在 `.gitignore` 中加入：

```gitignore
.superpowers/
```

### 下次如何避免

首次使用 visual companion 后立即检查 `git status`。如果出现 `.superpowers/brainstorm/...`，先确认 `.gitignore` 已忽略 `.superpowers/`，只提交最终 spec 或代码产物。

## Harness 闸门检查过严会变成流程负担

### 场景

优化 `harness:check` 时，最初把 Gate A-F 都纳入检查，但脚本解析 bug 导致当前阶段正文被读成空，产生 6 条“未定义 Gate”的误报。即使解析正确，如果把所有未完成 Gate 都做成硬错误，也会让日常小闭环很难推进。

### 原因

Harness 的目标是防止方向漂移和返工，不是把每个提醒都变成阻断。当前项目的 Gate E/F 经常会在阶段中间处于未完成状态，如果脚本把这些状态当成失败，会制造额外心理负担。

### 解决方案

- 明显漂移做硬错误：多个当前阶段、`state.json` 与 `stage-plan.md` 不一致、关键约束缺失。
- 正常未完成做 warning：Gate E/F 未全勾、浏览器验收待补、progress-log 待归档。
- `harness:check` 输出要收敛到真实行动项，避免噪音掩盖真正问题。

### 下次如何避免

新增 Harness 检查项时先跑一次实际项目状态，确认 warning 数量可控。默认把新增规则做成 warning，只有确认会导致写错方向或破坏契约时，再升级为 error。

## package-lock.json 残留冲突标记会被 build 掩盖

### 场景

收工审计时，`npm run build` 最终可以完成，但 Next.js 在构建开头输出 `SyntaxError: Expected double-quoted property name in JSON`。进一步检查发现 `package-lock.json` 中残留了 `<<<<<<< Updated upstream` / `=======` / `>>>>>>> Stashed changes` 冲突标记。

### 原因

Next.js 的 lockfile 修补逻辑读取 `package-lock.json` 失败后没有直接终止整个构建，导致“页面构建成功”容易掩盖“锁文件不是合法 JSON”的仓库完整性问题。锁文件里还残留了 `zustand` 同时存在于 `dependencies` 与 `devDependencies` 的历史冲突语义。

### 解决方案

- 用 `rg -n "^<<<<<<<|^=======|^>>>>>>>" package-lock.json package.json` 检查冲突标记。
- 用 `node -e "JSON.parse(require('fs').readFileSync('package-lock.json','utf8'))"` 检查锁文件合法性。
- 修正 `package.json` 的真实依赖归属后，执行 `npm install --package-lock-only --ignore-scripts` 重新生成 lockfile。

### 下次如何避免

收工前不要只看 `npm run build` 的最终 exit code，也要扫描构建日志中的早期异常。凡是 lockfile / package manifest 出现 JSON parse 错误，都按交付阻断处理，即使构建最终成功。

## Vercel 构建期访问外部运行时 API 导致部署失败

### 场景

GitHub checks 中两个 Vercel 部署均失败。本地将 `NEXT_PUBLIC_API_BASE` 指向不可用地址后，`npm run build` 复现为 `Failed to collect page data for /portfolio/[slug]`；继续排查发现博客详情页也会在 `generateStaticParams()` 中访问 Notion API，网络不可用时会在构建期失败。

### 原因

`app/portfolio/[slug]/page.tsx` 的 `generateStaticParams()` 会在构建阶段调用 Go 后端 `/api/public/projects`。Vercel 构建环境没有本机 Go 服务，`localhost:8080` 或不可访问的 API Base 会直接让构建失败。`app/blog/[slug]/page.tsx` 已经声明 `force-dynamic`，但仍保留 `generateStaticParams()`，导致构建期依赖 Notion API。

### 解决方案

- 公开页列表数据允许构建/运行时降级：`getPublicProjects().catch(() => [])`、`getPublicTimeline().catch(() => [])`。
- portfolio 详情页的 `generateStaticParams()` 失败时返回空数组，避免构建期依赖 Go 后端。
- blog 详情页删除不必要的 `generateStaticParams()`，让 `force-dynamic` 页面在运行时读取 Notion。
- 用不可用 API 地址做验证：`NEXT_PUBLIC_API_BASE=http://127.0.0.1:59999 npm run build` 必须通过。

### 下次如何避免

凡是部署在 Vercel 的 App Router 页面，`generateStaticParams()` 和构建期静态数据收集不能依赖本机服务或不稳定外部 API。需要动态数据时优先使用 `force-dynamic` + 运行时 fetch，并给公开页面提供空态降级。

## Dockerfile 复制 standalone 但 Next 未开启 standalone 输出会导致静态资源 404

### 场景

生产/容器运行页面时，浏览器控制台连续报 `main-app.js`、`webpack.js`、`layout.js`、`page.js`、`error.js`、`layout.css` 等 `_next/static` 资源 404。根目录 `Dockerfile` 里复制了 `/app/.next/standalone`、`/app/.next/static` 和 `/app/public`，但本地 `npm run build` 后没有 `.next/standalone` 目录。

### 原因

Next.js 只有在 `next.config.js` 配置 `output: 'standalone'` 时才会生成 `.next/standalone/server.js`。如果 Dockerfile 按 standalone 模式组织运行镜像，但 Next 配置没有开启 standalone 输出，容器内的服务端产物和静态资源布局会不一致，最终表现为 `_next/static` chunk 请求 404 或服务无法按预期启动。

旧 `.next` 增量产物还可能放大误判：切换 `output` 配置后，未清理的 `.next/server` 可能出现 runtime 按旧路径找 chunk 的情况。

### 解决方案

- 在 `next.config.js` 增加：

```js
const nextConfig = {
  output: 'standalone',
  // ...
}
```

- 清理旧 `.next` 后重新 `npm run build`。
- 确认 `.next/standalone/server.js` 存在。
- 本地模拟 Dockerfile 最终布局时，需要把 `.next/static` 复制到 `.next/standalone/.next/static`，把 `public` 复制到 `.next/standalone/public`，再运行 `node server.js`。
- 用 `curl -I` 验证首页和关键 `/_next/static/chunks/...` / `/_next/static/css/...` 返回 200。

### 下次如何避免

- Dockerfile 使用 `.next/standalone` 时，同步检查 `next.config.js` 是否有 `output: 'standalone'`。
- 修改 `next.config.js` 的构建输出模式后，先清理 `.next` 再构建，避免旧产物干扰判断。
- 如果只有浏览器仍报旧 chunk 404，但 curl 新 chunk 已 200，优先检查 PWA service worker / 浏览器缓存，执行 hard reload 或 unregister service worker。

## 知识图谱上下文层可能残留已删除业务真源

### 场景

Stage 12 Agent 端到端验收时，`GET /api/private/learning/goals` 返回空数组，但 `GET /api/private/learning/knowledge/summary` 仍显示 `goalCount=2`，`knowledge_node` 中也存在 `metadata.source=learning_goal`、`sourceId=6/7` 的 goal 节点。继续访问 `GET /api/private/learning/knowledge/goals/6/graph` 返回 `40400 目标不存在`。

### 原因

`knowledge_node` / `knowledge_edge` 是图谱上下文层，不是业务真源。当前 `initialize` 只新增或更新系统生成节点和关系，不删除用户手工维护数据，也不会自动清理已经从 `learning_goal` 软删除的旧目标节点。`goal graph` 接口又会先校验 `learning_goal` 真源是否存在，所以 summary 和 graph 查询可能出现“图谱里有旧节点，但真源已不存在”的漂移。

### 解决方案

- 做 Agent 或前端图谱验收前，先同时检查 `GET /api/private/learning/goals` 和 `GET /api/private/learning/knowledge/nodes?nodeType=goal`。
- 如果需要真实 goal graph 验收，必须先确保目标真源存在，再执行 `POST /api/private/learning/knowledge/initialize`。
- 临时验收数据用正式 API 创建，并在验收后清理 learning_goal、knowledge_node、knowledge_edge 和临时 agent conversation。
- 后续可以考虑给 `initialize` 增加“清理失效系统节点”的显式选项，但默认仍不要静默删除用户手工维护节点。

### 下次如何避免

不要把 `summary.goalCount` 等同于“可访问的学习目标数”。涉及目标子图、next path、Agent 图谱工具验收时，始终以业务真源 `learning_goal` 是否存在为前置条件，再看图谱节点和关系是否覆盖。

## 内部图谱术语泄漏到用户侧会降低 AI Coach 可理解性

### 场景

Stage 12 前端验收时，用户看到“目标尚未关联图谱节点”“缺失信号：该目标尚未关联 recommended_resource / has_weakness”等提示，不理解这些字段含义，也不清楚这和 AI 教练建议有什么关系。

### 原因

`knowledge_node` / `knowledge_edge` 是给系统和 Agent 使用的内部上下文层，`recommended_resource` / `has_weakness` 是关系类型，不是用户任务语言。第一版前端把 API 返回和内部建模直接展示出来，导致页面看起来像数据库/图谱管理工具，而不是“给 AI 教练提供背景”的用户工作台。

### 解决方案

- 用户侧页面命名改为“AI 教练上下文”，先回答：
  - AI 已知道什么。
  - AI 还缺少什么背景。
  - AI 会如何使用这些信息。
- 将内部枚举翻译成用户语言：
  - `recommended_resource` -> “AI 还不知道这个目标适合参考哪些资料”。
  - `has_weakness` -> “AI 还不知道你在这个目标上具体卡在哪里”。
- 节点/关系 CRUD 保留为内部调试/API 能力，不作为本阶段用户验收入口。

### 下次如何避免

凡是 Agent 上下文、RAG、图谱、工具调用等内部能力进入 UI，都先定义用户侧任务语言。API 字段名可以保留工程语义，但页面主视角必须围绕用户能判断和操作的问题，而不是围绕内部数据结构。

## AI 上下文写入不能绕过用户确认

### 场景

Stage 12 讨论 AI 教练上下文时，用户指出“参考资料应该是 AI 教练提供，具体卡在哪里也可以通过和 AI 教练对话写入”，但同时选择了 A 方案：每一次 AI 生成的上下文写入都必须由用户确认。

### 原因

AI 从对话中归纳出的“薄弱点”“推荐资料”“目标背景”本质上是模型推断，不一定是事实。如果直接写入 `knowledge_node` / `knowledge_edge`、学习画像或长期记忆，后续 Learning Coach 会把未经确认的推断当作正式背景，导致建议依据污染。另一方面，如果把这些缺失信息设计成用户手工填写图谱字段，又会把内部建模成本转嫁给用户。

### 解决方案

- AI 可以提出上下文建议，但只能写入 `pending` 状态的建议记录。
- 用户可以确认、编辑后确认或忽略；只有确认后，Go 后端才把建议转换为正式上下文。
- 被忽略或拒绝的建议要保留状态，避免同一建议在相同上下文下反复出现。
- Agent 工具命名要区分读取正式上下文和提出建议，例如 `get_goal_related_graph` 读取正式上下文，`propose_context_suggestion` 只创建建议草稿。

### 下次如何避免

凡是涉及 AI 记忆、上下文、画像、图谱、RAG 索引的写入，都先判断“这是已确认事实，还是 AI 推断”。已确认事实可以走正式写入；AI 推断必须进入“建议草稿 → 用户确认 / 编辑后确认 / 忽略 → 保存或拒绝”的流程。实现前先在 `schema.md` 和 `api-contract.md` 冻结建议表与确认接口，禁止直接给 Agent 暴露正式上下文写入工具。

## AI 建议类型必须先冻结写入目标和字段边界

### 场景

Stage 12 建议确认流实现后，`context_update` 能创建 pending 建议，但 accept 被临时禁用，前端只能提示“这类背景暂时只能忽略”。用户指出学习画像本身已经是固定表和固定字段，如果不支持确认写入，就无法通过 AI 教练对话自然改变画像。

### 原因

`knowledge_suggestion` 先定义了建议类型，却没有同步冻结每个类型的正式写入目标和字段边界。为了避免任意长期记忆或任意 JSON 写入污染上下文，实现时只能把 `context_update` 全部关掉。结果是安全边界保住了，但合理的学习画像更新路径也被挡住。

### 解决方案

给每类建议单独冻结 accept 边界：

- `weakness` / `resource`：写入 `knowledge_node` 并关联目标。
- `edge`：只连接当前 owner 已存在节点。
- `context_update/profile_update`：只写 `learning_profile` 白名单字段。

第一版 `profile_update` 的白名单固定为 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。用户确认后只做 patch/merge，不整条替换画像；其他 target、updateType 或字段名都返回 `40001`。

### 下次如何避免

新增任何 AI 建议类型时，不只冻结“能不能创建 pending”，还要同时冻结：

- accept 后写哪张表。
- 哪些字段允许写。
- 是 patch/merge 还是 replace。
- 哪些 target 或字段必须拒绝。
- 前端对不可确认类型如何展示。

没有写入边界的建议类型可以先不开放创建，避免用户看到无法处理的待确认卡片。

## 写入型 curl 验收污染本地业务数据

### 场景

Stage 12 Day 12 验收 `context_update/profile_update` 时，curl 创建并确认了一条画像更新建议，真实写入了本地 `learning_profile.learning_preference` 和 `learning_profile.skill_summary`。

### 原因

为了验证事务闭环，必须使用真实 owner token、真实 MySQL 和真实接口。写入型验收如果直接操作业务表，会把测试字段留在本机开发数据里。

### 解决方案

写入型 curl 验收前先记录原值，验收后根据用户确认决定是否恢复；若只是验证 handler 行为，优先使用临时测试字段值并在 progress-log 中明确记录。

### 下次如何避免

凡是会修改 `learning_profile`、目标、计划、图谱节点/关系等业务真源的验收，都先准备“备份原值 / 执行验收 / 可选恢复”的三段脚本。不要在未告知的情况下悄悄恢复或覆盖用户真实数据。

## 契约升级后历史 pending 数据未迁移

### 场景

Stage 12 Day 12 将 `context_update` 契约升级为 `{ target: "learning_profile", updateType: "profile_update", patch: {...} }` 后，用户点击之前已创建的 pending 建议仍报 `context_update.target 只支持 learning_profile`。

### 原因

数据库里已经存在旧格式 pending 建议：`payload.targetNode.type=profile`，`payload.edge.type=has_preference/has_attribute`。创建接口已经按新契约校验，但 accept 流程没有兼容或迁移旧 pending 数据，导致用户看到“确认记下”按钮却无法确认。

### 解决方案

- 新建建议继续严格要求新契约，避免旧格式继续进入库。
- accept 流程兼容旧 pending，只把可安全映射的旧格式转换为新 `learning_profile` patch：
  - `has_preference` -> `learningPreference`。
  - `has_attribute` -> 从“背景摘要：...；技能摘要：...”提取 `backgroundSummary` / `skillSummary`。
- Agent 工具和系统 prompt 明确 `context_update` payload 模板，并在工具本地做字段白名单校验。
- 增加单元测试锁定旧格式兼容，防止后续误删。

### 下次如何避免

只要契约升级影响已落库的 `pending` / `draft` / `queued` 数据，就必须同时选择一种策略：写 migration 迁移旧数据、accept/read 路径兼容旧格式、或在 UI 中明确标记旧数据不可确认并提供重新生成入口。不能只改创建接口和前端按钮。

## 跨服务代理未统一响应包装

### 场景

Stage 12 聊天页历史回放时，历史对话列表通过 Go 后端 `/api/private/agent/conversations` 加载成功，但点击某个历史对话后提示“加载历史消息失败”。

### 原因

前端 `adminFetch` 统一期望 Go API 返回 `{code,message,data,traceId}`。历史消息回放却直接请求 Python Agent `localhost:8000/api/chat/history/:id`，或由 Go 代理后直接透传 Python 原始 JSON。结果响应结构不是统一响应，前端会把 `json.code !== 0` 判成错误；同时直连 Python 还会放大 CORS、鉴权入口和服务端口不一致的问题。

### 解决方案

- 对非 SSE 的 Python Agent JSON 接口，优先由 Go 后端提供 `/api/private/...` 代理。
- Go 代理先完成 owner 鉴权和资源归属校验，再透传 Bearer token 调 Python 服务。
- Go 代理必须把 Python JSON 成功响应包装到统一响应的 `data` 字段里；失败响应映射为项目错误码。
- 前端继续使用 `adminFetch` 调 Go 私有接口，不在同一页面混用 Go 统一响应和 Python 原始 JSON。

### 下次如何避免

新增跨服务接口时先决定响应边界：
- SSE / 流式接口可以直接保留原始流，但要单独处理鉴权和错误。
- 普通 JSON 接口必须经过 Go 统一响应包装，或者前端显式使用独立 client 并在调用处清楚区分。

## AI 画像更新建议必须覆盖用户期望字段并给出写入反馈

### 场景

用户让 AI 完善学习画像，并在聊天页点击“确认记下”后，最初感觉画像没有同步更新。后续排查发现后端写入链路本身可用，`context_update/profile_update` 建议确认后能 patch `learning_profile`；但早期建议 payload 没有包含用户期望的 `resumeSnapshot`，而用户看的“画像”也可能混淆为公开个人资料 `public_profile`。

### 原因

这个闭环里有三层容易混淆：

- **数据真源混淆**：学习画像是 `learning_profile`，公开个人资料是 `public_profile`。AI 教练画像更新只写学习画像，不会改变首页或 `/admin/profile`。
- **patch 语义误解**：`context_update/profile_update` 只更新 payload.patch 中显式出现的字段。字段在白名单中不代表每次建议都会写入该字段。
- **用户反馈不足**：前端确认成功后只提示“已更新学习画像”，没有展示具体写入了哪些字段和值，用户很难判断 `resumeSnapshot`、`weaknessSummary` 等字段是否真的变化。

### 解决方案

- Agent prompt 和 `propose_context_suggestion` 工具说明中明确：当用户要求“完善画像 / 简历画像 / 根据背景补全画像”时，应尽量生成包含 `resumeSnapshot` 的 `context_update/profile_update` patch。
- 后端继续保持白名单与 patch/merge 语义：只允许 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`，未出现字段不变。
- 调试时优先查三处事实：
  - `knowledge_suggestion.status` 是否从 `pending` 变为 `accepted`。
  - accept 响应中的 `applied.profileUpdates` 是否包含用户期望字段。
  - `GET /api/private/learning/profile` 是否返回更新后的 `learning_profile` 字段。
- 前端后续应在确认成功后展示“已写入字段”，并提供跳转 `/admin/learning/profile` 的入口，避免用户去 `/admin/profile` 或首页看公开资料。

### 下次如何避免

凡是 AI 生成 patch 型写入建议，都要在验收用例里显式覆盖用户最关心的字段，而不是只验证任意字段能写。开发时按“建议创建 payload → 用户确认 accept → profileUpdates 返回 → 业务真源 GET → 对应页面可见”五段闭环验收；如果字段是可选写入字段，prompt、工具参数说明和前端摘要必须让用户知道它是否会在本次确认中被写入。

## 保存聊天记录不等于注入模型上下文

### 场景

AI 教练聊天页可以展示历史消息，`agent_message` 表也已经持久化 user / assistant / tool 消息，但用户继续同一个历史会话追问“刚才我说过什么”时，模型仍可能回答“当前会话没有聊过”。服务重启后问题更明显，因为 LangGraph 进程内 `MemorySaver` 无法恢复 DB 里的历史。

### 原因

历史回放 UI 和模型输入链路是两件事。前端能看到历史，只说明 `agent_message` 可查询；如果 `/api/chat` 每轮只把当前 `body.message` 传给 Agent，模型仍然看不到同一 `conversation_id` 下的前文。`MemorySaver` 只能保存当前 Python 进程内的 checkpoint 状态，既不等价于数据库历史，也不适合作为生产级跨轮记忆真源。

### 解决方案

- 每轮 Agent 调用前，先按 `conversation_id` 从 `agent_message` 读取最近 N 条 `user` / `assistant` 消息。
- 保存当前用户消息前先读取历史，避免当前消息重复注入。
- Agent 输入固定构造为 `recent_history + current_user_message`，不要依赖用户是否提到“刚才/之前”。
- 已有 `conversation_id` 必须校验 owner，避免跨用户读取历史。
- LangGraph `thread_id` 使用 `conversation_id:user_message_id`，让 `MemorySaver` 只服务单轮 tool loop，跨轮短期上下文以 DB 历史为准。
- 第一版不要注入历史 tool 消息，除非能保证 assistant tool_calls 与 tool result 成对且长度可控。

### 下次如何避免

凡是新增或改造聊天历史、会话恢复、Agent 记忆能力时，验收必须包含三类用例：同一会话第二轮引用前文、刷新页面后继续同一会话引用前文、重启 Agent 服务后继续同一会话引用前文。不要只验收“消息已落库”或“历史列表能回放”。

## 短期计划误写入学习画像

### 场景

用户在 AI 教练对话中同时表达阶段目标和具体月计划，例如“秋招后端岗冲刺，Go 主学 Java 辅学，7 月周中每天 2h，W1 Go 并发，W2 MySQL...”。如果 Agent 只靠 `context_update/profile_update` 兜底，容易把“7 月计划、周频率、任务列表”写进 `learning_profile.learning_preference`。

### 原因

学习目标、学习计划、学习画像和知识图谱上下文的生命周期不同：

- 目标是结果导向或阶段导向，应该写入 `learning_goal`。
- 计划有时间安排、频率、周次和任务列表，应该写入 `learning_plan` / `learning_task`。
- 画像只保存稳定背景、长期偏好、技能现状和长期弱点。
- 图谱上下文保存 AI 推断出的卡点、资源和依赖关系。

把短期计划塞进画像会污染长期上下文，后续计划生成也难以区分“这个月安排”和“长期偏好”。

### 解决方案

- Agent 生成建议前必须按写入目标做语义分流，分类优先级为计划 > 目标 > 画像。
- 明确时间、频率、周次或任务列表优先生成 `plan_update`。
- 结果导向、职业方向、阶段目标、截止时间或主攻技术栈生成 `goal_update`。
- 只有稳定长期特征才生成 `context_update/profile_update`。
- 前端按类型显示“新增学习计划 / 更新学习目标 / 更新学习画像”，让用户确认时能看懂写入位置。

### 下次如何避免

新增 AI 建议类型或调整 Agent prompt 时，先列清楚“识别标准 -> suggestion_type -> accept 写入表”。包含时间安排、频率、周次或任务列表的输入必须有 `plan_update` 验收用例；包含职业/阶段目标的输入必须有 `goal_update` 验收用例；`learningPreference` 验收只覆盖长期稳定偏好。

## AI 待确认建议触发词过窄导致没有卡片

### 场景

用户和 AI 已经讨论出可跟踪的具体目标和计划，例如“秋招后端岗冲刺、2026 年 7 月周中每天 2h、W1-W4 任务安排”，但用户问的是“这个版本怎么样，方便后续跟踪进度吗？”而不是“帮我保存/记下来”。如果 Agent 的写工具开关只匹配“保存、写入、记下来”等显式词，模型只能回复“要不要我把这些内容保存到系统里”，前端不会出现待确认卡片。

### 原因

`propose_context_suggestion` 创建的是 pending 待确认建议，不是正式写入。把它和正式写入工具共用同一套显式保存触发词，会把“生成待确认卡片”误当成“直接保存数据”，导致已经足够明确的目标/计划仍无法进入用户确认流。

### 解决方案

- 写工具开关需要区分正式写入和 pending 建议：出现明确写入词时开放；出现“具体目标/计划 + 后续跟踪/版本评审/进度语境”时也开放 `propose_context_suggestion`。
- Agent prompt 必须明确：信息足够生成待确认卡片时，不要回复“要不要保存到系统里”，而是创建 pending 建议并说明用户确认后才正式写入。
- 语义分流仍按计划 > 目标 > 画像执行，避免因为触发条件放宽而把短期计划塞回 `learningPreference`。

### 下次如何避免

每次调整 Agent 写入边界时，都要验收两类用例：
- 显式保存型：“帮我记下来”必须生成 pending 卡片。
- 隐式跟踪型：“这个计划/版本怎么样，方便后续跟踪进度吗？”只要含明确时间、频率、周次或任务列表，也必须生成 pending 卡片。

同时保留纯问答负例，如“这个版本怎么样？”、“Go 并发怎么学？”不能开放写工具。

## AI 工具开放不等于工具实际调用

### 场景

用户提供了高置信结构化目标和计划，例如“秋招后端岗冲刺、2026-07-13 到 2026-08-09、周中每天 2h、W1-W4 任务”，并询问是否方便后续跟踪。代码已经放宽 `allow_write_tools`，允许 Agent 调用 `propose_context_suggestion`，但模型仍可能只输出评估和追问，没有真正调用工具，导致聊天页没有待确认卡片。

### 原因

“工具可用”只是给模型一个选择，不是强制执行。即使 prompt 写明“信息足够时创建 pending 建议”，模型仍可能选择自然语言回复。对需要稳定验收的产品闭环，不能只用 prompt 和工具绑定作为唯一保障。

### 解决方案

- 对高置信结构化输入增加确定性兜底：本轮允许创建 pending 建议，且模型没有调用 `propose_context_suggestion` 时，由服务端按规则创建待确认 `goal_update` / `plan_update`。
- 兜底只创建 `pending` 建议，不写正式目标、计划或画像；正式落库仍由用户点击卡片确认。
- 兜底条件必须同时校验结构化信号：目标语义、时间范围或相对周期、频率、阶段/任务清单、跟踪/计划语境，避免普通问答误转卡片。
- 如果模型已经创建某类建议，兜底按 suggestion type 去重，不重复创建同类卡片。

### 下次如何避免

凡是“必须出现卡片 / 必须创建草稿 / 必须触发工具”的验收项，都要区分：
- LLM 是否被允许调用工具。
- LLM 是否真的调用了工具。
- 如果没有调用，是否有确定性兜底。

验收时必须覆盖正例和负例：结构化计划要生成 pending 卡片，普通问题不能生成卡片。

## AI 生成计划正文未参与待确认建议兜底

### 场景

用户只说“可以的，写一个总体计划，再写一个本周计划”，AI 已经在回复中生成了完整计划正文，包括总目标、日期范围、周次任务和每日任务，但聊天页下方没有出现“确认记下”的待确认卡片。

### 原因

旧兜底逻辑只解析用户当前输入。用户当前输入可能只是“写计划”这类短指令，真正可落成 `goal_update` / `plan_update` 的结构化信息在 AI 最终回复中。若模型没有成功调用 `propose_context_suggestion`，服务端兜底也无法从短输入中提取目标、日期和任务，最终没有 pending 建议可供前端展示。

### 解决方案

- 待确认建议兜底必须把“最近历史 + 用户输入 + AI 最终回复”一起作为候选来源。
- 计划请求类输入（制定计划、生成计划、总体计划、本周计划、周计划、月计划）可以开放 pending 建议能力，但仍不能直接写正式计划。
- 解析规则面向通用结构，而不是面向某一段文本：日期范围、相对周期、W1/W2、Phase、表格行、周一到周日任务、总目标。
- 前端对建议工具的真实错误给出 warning；但“相同建议已存在”不应误报失败，因为已有 pending 卡片可以继续展示。

### 下次如何避免

凡是 AI 先生成草案、用户再确认的功能，都要把“AI 输出内容”纳入草稿/待确认对象的候选来源。验收不能只测“用户输入本身就是结构化 JSON/清单”的场景，还必须测“用户短指令 -> AI 生成结构化回复 -> 系统生成确认卡片”的场景。

## 补充业务数据不等于图谱上下文生效

### 场景

Stage 12 中，用户已经通过 AI 教练补充了当前目标的薄弱点和学习资料，也确认了 `plan_update` 建议生成学习计划。但再次询问“基于当前目标的知识图谱节点、关系、薄弱点和 next path 说明差距”时，系统仍返回当前目标缺少 `has_weakness`、`recommended_resource` 或 next path 顺序异常。

### 原因

学习目标、学习计划、任务描述、待确认建议和知识图谱是不同生命周期的数据：

- `learning_goal` / `learning_plan` / `learning_task` 是业务真源。
- `knowledge_suggestion.accept` 确认的是用户认可的事实或业务写入。
- `knowledge_node` / `knowledge_edge` 是 AI Coach 读取的内部上下文层。

如果 `plan_update.accept` 只写业务计划，不把任务、资料和弱点同步成图谱节点/关系，AI Coach 读取 goal graph 时仍看不到这些内容。用户感知上是“我明明补充了”，系统事实却是“图谱关系没有建立”。

### 解决方案

- 增加只读 `integrity` 检查，明确指出当前目标缺少哪些图谱节点/边，以及证据来自哪个 goal/plan/task/suggestion。
- 增加目标级 `sync`，按 `goalId` 幂等补齐任务节点、`supports_goal`、资料节点、`recommended_resource` 和已确认薄弱点关系。
- `plan_update.accept` 成功后必须自动同步当前目标图谱，不能只写 `learning_plan` / `learning_task`。
- 任务描述中的资料只有出现明确前缀（如 `资料：`、`参考资料：`、`资源：`）才解析为 resource，避免把普通描述误写成资料。
- `next-path` 排序必须结合计划开始时间和任务 `sortOrder`，不能只按图谱边返回顺序。

### 下次如何避免

凡是新增“业务真源 -> AI 上下文层”的能力，都要同时定义：

- 业务表写入后如何同步到 AI 可读上下文。
- 如何幂等 upsert，避免重复节点/边。
- 如何检查已确认数据是否真的进入当前目标子图。
- 接口验收必须覆盖“写入业务数据后，下一轮 AI 工具能读到”的闭环，不能只验收业务表本身。

## Notion 证据库不等于本次复盘上传材料

### 场景

设计面试复盘时，用户说明项目和实习经历长期写在 Notion，希望报告能引用这些内容。初版流程把“新建复盘时增量同步 Notion”写成了用户可见步骤，造成 Notion 像是每次复盘需要上传或同步的一份材料。

### 原因

把数据源维护、检索索引刷新和用户业务流程混在了一起：

- 问答文档、简历和 JD 是本次复盘输入。
- Notion 专用数据库是长期个人证据真源。
- Supabase 向量表只是后台可重建的检索缓存。

如果把后台索引维护暴露成“同步材料”，用户会误以为每次复盘都要管理 Notion 导入状态，也会模糊 Notion 真源和本次材料的事实边界。

### 解决方案

- 用户流程只展示上传本次问答、可选简历/JD、校正和分析。
- Notion 只作为分析阶段自动检索的长期证据库，不展示同步按钮。
- 后台可以按 `last_edited_time + content_hash` 维护私有派生索引，但这是实现细节。
- 报告明确区分本次回答、本次简历、Notion 页面和 AI 通用建议。
- 私有 Notion 索引与公开聊天索引物理隔离，服务不可用时不能用公开索引兜底。

### 下次如何避免

设计外部知识源时先画清三层：用户输入、长期事实真源、派生检索缓存。只有用户需要主动操作的内容才进入产品流程；索引构建、增量刷新和缓存降级留在系统数据流中。文案避免把后台 index refresh 叫成用户“同步材料”。

## StreamingResponse 外层关闭 DB session

### 场景

AI Coach `/api/chat` 使用 FastAPI `StreamingResponse` 返回 SSE。早期实现先在 endpoint 外层创建 SQLAlchemy session，再在 `finally` 中关闭 session；真正读写消息、保存 tool result 和更新会话时间发生在内部 async generator 里。

### 原因

`StreamingResponse` 会立即把 generator 交给 ASGI 运行，endpoint 函数本身先返回。外层 `finally` 会在流式内容实际迭代前执行，导致 generator 继续使用已经关闭或状态不可控的 DB session。伪流式时问题不明显，一旦改为真实事件流，持久化和错误处理会变得不稳定。

### 解决方案

- 流式接口需要在 generator 内部创建和关闭 session。
- endpoint 外层只做鉴权、参数校验和构造 `StreamingResponse`。
- generator 内按顺序完成会话归属校验、历史读取、用户消息保存、事件流执行、assistant/tool 落库和会话更新时间。
- generator 的 `except/finally` 负责 rollback 和 close，并通过 SSE `error` 事件返回可读错误。

### 下次如何避免

只要响应体是 generator、SSE、文件流或 chunked response，任何会被 generator 使用的资源都要跟 generator 生命周期绑定。不要把 DB session、文件句柄或网络连接放在 endpoint 外层 `finally` 里关闭。

## SSE 连接和 Agent run 未解耦会导致断线即取消

### 场景

AI Coach 早期的 `/api/chat` 把 LangGraph 运行、SSE 输出和客户端长连接放在同一个 generator 里。只要浏览器刷新、网络抖动或请求被代理中止，generator 就会停止，Agent run 也随之中断。

### 原因

把“生成事件”与“把事件发给当前连接”混成了一件事。这样虽然实现最短，但客户端生命周期实际上控制了 Agent run 生命周期，无法做到断线续接或刷新后补流。

### 解决方案

- 把 Agent 执行放到后台 task。
- 把事件先落到 `agent_stream_event`，再推给当前订阅者。
- SSE 连接只负责消费事件日志和实时队列，断开后只移除订阅，不取消 run。
- 补流接口必须支持按 `run_id + seq` 重放，不依赖当前这条 HTTP 连接是否还活着。

### 下次如何避免

凡是要支持重连、续接或回放的流式接口，先问自己一句：**客户端断开后，服务端这轮任务还要不要继续跑？** 如果答案是要，就不要把执行器直接挂在响应 generator 上。

## GORM 软删除计数绕过默认过滤

### 场景

面试复盘校正通过软删除替换旧的 `interview_review_question` 记录。列表接口最初使用 `Table(...).Scan(...)` 聚合问题数量，导致旧版本问题也被计入 `questionCount`。

### 原因

直接使用 GORM `Table` 查询不会自动附加模型的 `deleted_at IS NULL` 条件；GORM 默认软删除过滤只在基于带 `gorm.DeletedAt` 模型的查询中生效。

### 解决方案

- 所有 `Table` 聚合查询显式添加 `deleted_at IS NULL`。
- 计数、列表和详情的软删除语义必须使用同一套过滤规则。
- 草稿替换后的真实列表验收要检查旧问题不会增加计数。

### 下次如何避免

只要查询绕过 GORM model（`Table`、原生 SQL、聚合扫描），都要显式复核软删除、owner 和租户过滤条件，不能依赖 ORM 默认行为。

## Python 虚拟环境入口与旧 Agent 进程

### 场景

新增 `pypdf` 后，直接运行旧的 `uvicorn` 入口时，8002 端口上的 Agent 仍返回旧的 `.docx/.md/.txt` 白名单；另一个入口还使用了不同 Python 解释器，报告 `ModuleNotFoundError: pypdf`。

### 原因

虚拟环境中的脚本 shebang、项目实际测试解释器和已经监听端口的旧进程不是同一个运行时。仅修改依赖文件不会自动替换已启动进程，也不能保证直接调用脚本时使用的解释器与测试命令一致。

### 解决方案

- 依赖安装、测试和启动统一使用 `./.venv/bin/python`。
- 启动前确认端口对应的进程已加载当前源码和依赖；服务重启后再做真实 curl。
- 端口被占用时先区分旧项目进程和其他服务，不能用旧进程结果代替当前代码验收。

### 下次如何避免

Python 依赖变更后，把“导入验证 + 服务重启 + health + 真实接口”作为一个连续步骤；不要只看单元测试通过就认为已启动服务生效。
## 面试复盘 action 与知识图谱建议混用会破坏确认边界

### 场景

Stage 13 需要把候选待加强项接回学习训练，但用户不希望它变成未经确认的长期事实或图谱节点。若直接复用 Stage 12 的 `knowledge_suggestion`，后续很容易把复盘观察、知识上下文和正式学习数据混在同一条 accept 路径里。

### 解决方案

- 使用独立的 `interview_review_action` 保存复盘专用 pending 行动。
- `report.findings[]` 只保留带证据的候选观察；只有用户确认 action 后，事务才写 `learning_goal` / `learning_plan` / `learning_task`。
- action accept 不调用任何知识图谱同步或节点/关系写入。
- 下一次复盘根据新的回答证据重新判断，不因任务完成自动改变历史 finding 状态。

### 下次如何避免

在设计 AI 输出时先分开“观察、待执行行动、正式事实”三层，并为不同确认边界使用不同存储和事务入口；看到已有建议表时，先检查它是否承担了不相容的业务语义。

## Go JSON payload 进入数据库前必须覆盖 map 数字类型

### 场景

复盘 action 的 payload 经过 `encoding/json` 解析后，数字默认是 `float64`，但测试或内部调用也可能直接传入 `int`、`int64` 或 `uint64`。只处理一种数字类型会导致 `goalId`、priority 等字段在不同调用路径下行为不一致。

### 解决方案

- 统一在 action repository 中做严格的数字转换和正数校验。
- 对 `goalId` 明确 owner 条件查询；不能只凭客户端传入 ID 写入计划。
- 对 payload 做字段白名单和必填字段校验后，才进入事务写入。

### 下次如何避免

为 map-based JSON payload 同时准备 HTTP 解码测试和直接函数调用测试，并覆盖未知字段、类型错误、越权 ID、重复 action 和空 payload。

## 候选待加强项为空时不应出现训练行动

### 场景

面试复盘报告没有生成 `candidate` finding，详情页自然显示“暂无训练行动”，用户也不会看到确认/拒绝按钮。这不是前端漏渲染，而是报告没有进入待确认行动分支。

### 原因

`interview_review_action` 是由 Agent 的 `report.findings[]` 和 `suggestions[]` 一起生成的。没有候选观察时，后端不应创建 pending action，更不能让前端凭空生成确认操作。

### 解决方案

- 验收确认/拒绝时，测试回答必须明确触发候选观察，或使用专门的固定测试 fixture。
- 先检查详情接口的 `report.findings`，再检查 `actions`，不要只看页面按钮。
- 页面空状态要明确说明本次没有需要确认的训练行动。

### 下次如何避免

验收脚本拆成两个用例：一个验证“无候选项 → 空状态”，另一个验证“candidate → pending action → accept/reject”。

## 浏览器文件上传能力需要先探测

### 场景

Stage 13 浏览器验收需要在复盘新建页选择 `.pdf` / `.docx` / `.md` / `.txt`。此前使用的 in-app browser 会话无法向原生 file chooser 注入本地文件，但当前运行时文档提供了 `waitForEvent("filechooser")` 和 `chooser.setFiles(...)`，能力会随运行时/会话变化，不能只依据历史记录判断阻塞。

### 解决方案

- 用 Agent parser 测试和真实 parse API 验证四种格式及非法输入边界。
- 用 Go + Agent 联调验证上传解析后的草稿、分析、报告和 action 闭环。
- 浏览器部分继续验收列表、报告、来源链接、参考答案和 action 空状态；不要把 API 证据伪装成浏览器上传证据。
- 进入 Gate E 前先读取当前浏览器的上传能力文档，并用脱敏 fixture 做一次真实 chooser 注入；若能力确实不可用，再拆分为 API/服务闭环与浏览器详情闭环。不要把 API 证据伪装成浏览器上传证据，也不要绕过浏览器安全限制。

### 下次如何避免

在 Stage 13 进入浏览器 Gate E 前，先确认浏览器支持 file chooser 和本地文件传输，再启动“上传 → 解析 → 校正”脚本；不要假设不同会话的能力一致。

## Next 类型检查不能和 build 并行运行

### 场景

`npm run type-check` 会读取 `.next/types/**/*.ts`，而 `npm run build` 会清理并重新生成 `.next`。两者并行执行时，type-check 可能在生成过程中读取到缺失的路由类型文件，产生误报。

### 解决方案

先等待 `npm run build` 完成，再单独执行 `npm run type-check`；不要把两条命令并行作为前端验收证据。

## Elasticsearch 混合检索的 owner 过滤不能只放在 BM25 分支

### 场景

私有 Notion 索引切换到 Elasticsearch 后，查询同时包含 BM25 和 kNN 两条检索分支。若只在 standard/BM25 查询中添加 `owner_id` / `notion_database_id` 过滤，kNN 分支仍可能召回其他 owner 或公开索引中的文档。

### 解决方案

- `owner_id + notion_database_id` 必须同时出现在 standard retriever 和 kNN retriever 的 filter 中。
- provider 解析 `_source` 时再次校验 owner/database，发现 scope mismatch 直接 fail closed。
- index alias 由服务端配置，拒绝公开 `knowledge_vectors` alias 和带路径的动态 index 参数。
- Elasticsearch 只作为可重建检索缓存，命中结果仍需经过 citation allowlist；ES 不可用时不能回退公开知识库。

### 下次如何避免

为每种检索模式分别断言查询 body 的隔离条件，并增加“其他 owner 命中 → unavailable/不泄漏”的测试；不要只测试最终返回结果，因为过滤条件缺失可能被当前 fixture 数据掩盖。

## Docker Compose 中的 ES profile 不应让默认离线开发被基础设施绑死

### 场景

Stage 13 的默认 Agent 测试和本地开发仍依赖 fixture，但 ES/IK 镜像需要额外下载、较大内存和独立数据卷。如果把 ES 直接设为默认服务，网络或 Docker 不可用时会阻塞 MySQL、Go 和 Agent 的基础验证。

### 解决方案

- Elasticsearch 使用 opt-in `es` Compose profile；默认 `docker compose up` 保持 fixture fallback。
- `ELASTICSEARCH_ENABLED` 默认 `false`，只有显式配置 URL 和启用开关后 Agent 才切换 retriever。
- IK 插件在专用 Dockerfile 构建阶段安装；基础镜像或插件下载失败必须让构建失败，不能静默使用不匹配的 analyzer。
- 记录“Compose 配置通过”和“镜像/IK 实际启动通过”是两种不同证据。

### 下次如何避免

先跑 `docker compose config` 和 profile 静态检查，再单独验证镜像拉取、插件安装、`_cluster/health`、analyzer 和 mapping；网络失败时保留离线测试证据，不把静态配置当作运行验收。

## Elasticsearch 基础镜像和 IK 插件是两条独立下载链路

### 场景

Elasticsearch 基础镜像成功拉取后，Dockerfile 仍可能因为 IK 插件 URL 不存在而构建失败。`release.infinilabs.com` 根目录可访问，不代表具体插件文件路径正确。

### 原因

IK 官方发布目录使用 `analysis-ik/stable/` 目录，并以 `elasticsearch-analysis-ik-<version>.zip` 命名文件；将版本号误放在目录位置会得到 404。基础镜像的 Registry/CDN 下载和插件 ZIP 下载也可能经过不同的网络节点，必须分别验证。

### 解决方案

- 基础镜像使用固定 Elasticsearch 版本并记录 digest。
- IK 插件使用官方 `https://release.infinilabs.com/analysis-ik/stable/elasticsearch-analysis-ik-${IK_VERSION}.zip` 路径。
- 构建成功后仍需验证 `/_cat/plugins`、`/_cluster/health` 和 `/_analyze`，不能只看 Docker build 成功。

### 下次如何避免

修改 ES 版本时，先检查官方 IK stable 目录是否存在同版本 ZIP，再执行镜像构建；将“镜像拉取通过”和“插件安装/运行通过”作为两个独立验收点。

## Bash 严格模式下不要展开可能为空的认证参数数组

### 场景

私有 Elasticsearch bootstrap 使用 `set -u`，当本地没有 `ELASTICSEARCH_API_KEY` 时，直接展开空数组会触发 `unbound variable`，导致首次创建在真正请求 ES 前失败。

### 解决方案

将认证参数封装为 `curl_request` 函数：有 API key 时追加 Authorization header，没有时直接调用 curl；不要依赖空数组展开。

### 下次如何避免

对无 API key 和有 API key 两条启动路径都执行 dry-run/真实请求测试，并在启用 `set -u` 的脚本中避免展开可能未初始化或为空的数组。

## Elasticsearch mapping 幂等比较要忽略服务端派生字段

### 场景

使用相同 mapping 创建 dense vector 后，Elasticsearch 会在返回 mapping 中补充 `embedding.index_options`。直接比较整段 JSON 会让第二次 bootstrap 误报 mapping 不一致。

### 解决方案

用 jq 做结构化比较，并只删除 Elasticsearch 自动派生的 `index_options` 后与仓库 mapping 比较；业务字段、维度、相似度和 analyzer 仍严格校验。

### 下次如何避免

幂等脚本不能用原始 JSON 字符串比较服务端响应；先区分契约字段和服务端派生字段，再为“首次创建 + 重复执行”各跑一次真实验收。

## Notion 增量同步必须把删除页面与未变页面分开

### 场景

同步 provider 返回当前页面集合，而 ES writer 需要同时处理新增/变更页面和已经从 Notion 消失的页面。若直接把所有现有 chunks 重写，会放大 bulk 写入并破坏增量语义；若只处理返回页面，则会遗留已删除页面的 chunks。

### 解决方案

编排层用 owner/database scope 下的现有 page IDs 减去本次 provider 返回的 page IDs，得到 delete-only 集合；只把 created/updated page 的 chunks 和删除集合交给 writer。skipped 页面不调用 writer。

### 下次如何避免

为新增、内容变化、未变化、页面删除和 provider scope mismatch 分别测试，并确认没有变化时不会发送 delete 或空 bulk。

## Notion 合法的空标题页面不能阻断整批同步

### 场景

真实 Notion database 的 title 属性可能存在，但 title 数组为空。若把“标题为空”和“标题属性缺失/结构非法”都视为解析错误，会让单个未命名页面使整个 database fetch fail-closed，阻断其余页面同步。

### 解决方案

- title 属性存在且结构合法但没有文本时，使用稳定的 `Untitled` fallback，继续保留页面 ID、URL、编辑时间和正文。
- title 属性缺失或 title 字段不是数组时仍 fail-closed，避免把格式错误响应伪装成有效页面。
- 用离线 transport 测试覆盖空标题页面，再用真实 database fetch 验证实际响应形状。

### 下次如何避免

真实 Notion 验收先统计页面属性形状和空标题数量，再区分“合法空值兼容”与“非法响应拒绝”；不要因为一个空展示字段丢弃整批私有知识。

## Elasticsearch snapshot 分页必须防止重复游标和重复 chunk

### 场景

跨进程增量同步需要从 ES 重建当前 owner/database scope 的 chunks。仅使用 `search_after` 不能保证响应一定前进；异常 transport、错误 sort 或重复文档可能让同步死循环或把同一 chunk 多次交给 chunker。

### 解决方案

- 查询固定 `owner_id + notion_database_id` scope，并按 `notion_page_id + chunk_index` 排序。
- 每页使用最后 hit 的 sort 值作为 `search_after`；下一页 token 不严格前进时直接 fail closed。
- 对 `(page_id, chunk_index)` 去重键做整次 snapshot 校验，重复时拒绝整批快照，不返回部分结果。
- 同步编排边界再次校验 reader 返回的每个 chunk 的 owner/database，避免可替换 reader 绕过隔离。

### 下次如何避免

增量同步的 ES 读取测试至少覆盖空 scope、超过一页分页、重复 chunk、scope mismatch、非法 sort 和 transport 异常；不要只验证第一页能读到数据。

## 本地确定性 embedding 只能作为链路占位

### 场景

为了先验证私有 Notion chunk -> dense vector -> kNN/RRF -> analyze 全链路，可以使用本地 feature hashing 生成 1536 维向量。但这种向量不具备真正的语义理解能力，不能把“检索命中”误判为最终 embedding 质量达标。

### 解决方案

- provider 使用标准库稳定哈希，不调用外部服务，不把私有正文出境。
- 固定算法版本、维度和归一化规则；算法变化必须重新回填索引。
- 先验收写入维度、query embedding、owner/database 过滤、citation allowlist 和 analyze 状态，再单独评估真实 embedding 召回质量。
- 后续 Alibaba provider 只替换 provider，不改变同步器、writer、retriever 和 citation 边界。

### 下次如何避免

链路稳定前不要同时更换分块策略和 embedding 模型；真实 provider 切换时记录模型、维度、版本和私有数据出境范围，并对同一 eval set 做前后对比。

## Elasticsearch RRF 需要保留 license 兼容 fallback

### 场景

Elasticsearch 8.15 本地节点可以支持 dense vector 和 top-level query + knn，但当前 license 对 Reciprocal Rank Fusion 返回 HTTP 403。若只实现 RRF，向量已经写入成功但真实检索会整体 unavailable。

### 解决方案

- RRF 仍作为生产首选，保持标准查询和 kNN 分支的过滤契约。
- 仅识别明确的 RRF license 403 时降级到 top-level query + knn hybrid。
- 普通网络错误、非法响应、scope mismatch 不做宽泛 fallback，继续 fail-closed。

### 下次如何避免

本地 ES 验收同时测试 RRF、license fallback 和错误 scope；不要用离线 fake transport 的 RRF 通过结果替代真实节点能力检查。

## Agent 的 Notion 配置不会自动读取根目录 `.env.local`

### 场景

根目录 `.env.local` 中存在真实 Notion 配置，但 Agent 的 `Settings` 配置文件是 `agent-service/.env`。如果只启动 Agent 而不显式导出变量，服务会继续使用 `fixture-private`、关闭 Elasticsearch，并导致真实 API E2E 实际走 fixture 或不可用分支。

### 解决方案

启动真实验收会话时显式设置 `NOTION_TOKEN`、`NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID`、`ELASTICSEARCH_ENABLED=true`、`ELASTICSEARCH_URL`、`ELASTICSEARCH_INDEX_ALIAS`、`EMBEDDING_PROVIDER` 和内部服务 token；验收前只检查“已设置/未设置”或非敏感配置名，不输出 token。

### 下次如何避免

把“Agent 实际生效环境”作为启动后的第一项验收：检查 `/health`、读取非敏感配置状态，并用真实 ES citation 的 `knowledgeStatus=fresh` 证明运行时没有误用 fixture。

## Hybrid 检索不能把 dense 随机近邻直接当作个人证据

### 场景

Elasticsearch 的 kNN 查询在有 owner/database 过滤时仍会返回最相近的若干文档；即使问题与个人经历无关，也可能得到非空结果。若分析器只判断返回列表是否为空，就会把随机近邻生成成 Notion citation，并把个人证据状态误判为 `supported`。

### 解决方案

在进入 RRF 或 top-level hybrid 前先执行同 scope 的 BM25 lexical gate，并要求 `minimum_should_match=30%`；没有词法候选时直接返回 `no_match`，不发起 dense 检索。正例仍需通过 gate 后再由 hybrid 排序，citation allowlist 继续只接受检索层返回的页面元数据。

### 下次如何避免

真实验收至少包含一条确定命中的个人经历问题和一条明显无关问题，分别断言 Notion citation 与 `missing + ai_general`；不要只用“HTTP 200 + hits 非空”证明 RAG 命中质量。

## 不要把 TechSpar 的交互式音频编排迁入一次性文档复盘

## 契约重冻后必须同步清理示例和旧字段

### 场景

Stage 13 的 API/schema 可能已经重冻，但示例 DTO、旧注释或旧字段仍保留“无数值评分”“每次复盘上传简历”等描述，subagent 会按错误示例继续实现。

### 解决方案

- 重冻时同时检查示例 JSON、接口参数表、DDL 注释、Gate B 和变更记录。
- 简历独立资源必须从 parse multipart 中移除，并在契约中明确 resume_document 与 resume_chunk 的 owner/version 清理边界。
- 评分字段必须在 API 示例、MySQL JSON schema 和 Agent 结构化输出中保持同名。

### 下次如何避免

契约变更后先用 `rg` 搜索旧关键词，再运行 `git diff --check` 和 `npm run harness:check`；只有两份契约、阶段计划和 progress-log 一致后才开始写业务代码。

### 场景

TechSpar 同时包含录音、说话人识别、语音转写、模拟面试和多轮 Agent 编排。当前产品只接收一份自由格式的面试问答文本，因此直接迁移双人/单人模式或 LangGraph 交互流程会扩大输入、状态和验收范围，也会把不需要的实时能力带入一次性批处理。

### 解决方案

- 只复用创建持久化 session、异步任务、前端轮询、失败重试/stale task 恢复和结构化 JSON 阶段契约。
- 保留原话证据、简历/Notion 按题检索、评分理由以及画像 `ADD / UPDATE / IMPROVE / NOOP` 合并思路。
- Agent 只产生结构化候选发现和 pending 行动；Go 后端负责文件校验、owner 隔离、幂等、状态机、事务和最终确认写入。
- 当前一次性 pipeline 不引入 LangGraph；只有未来出现多轮追问或长流程中断恢复需求时再重新评估。

### 下次如何避免

先按“文档提取 → 自由文本 Q&A 校正 → 简历/Notion 检索 → 逐题分析 → 整体总结 → pending 行动”的最小闭环冻结 API/schema，再评估是否存在足够复杂的交互状态需要图编排；不要因为参考项目使用了 Agent 图就复制其全部运行时模型。
## Docker Hub 不可达时不要将镜像拉取失败误判为 Compose 配置错误

### 场景

本地 Docker Desktop 拉取 `nginx:1.27-alpine` 时，`registry-1.docker.io:443` 连接超时；
`docker compose up -d --build` 因此无法创建 Nginx 容器，但 `docker compose config` 已通过。

### 原因

Compose 配置解析、镜像构建和镜像仓库网络连通性是三个独立步骤。Docker Hub 国际网络不可达时，
即使 Nginx 配置和 Compose 语法正确，镜像仍无法拉取。

### 解决方案

- 先运行 `docker compose config` 验证 YAML 与资源引用，再单独 `docker pull` 验证镜像来源。
- 本机使用可达镜像站 `docker.m.daocloud.io/library/nginx:1.27-alpine`，并将已验证的
  `sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10` 固定在 Compose 中。
- 服务器部署前单独验证该服务器可访问的镜像源；不要假定本机和服务器具有相同网络条件。

### 下次如何避免

部署前先验证所有新增基础镜像的拉取路径，并记录来源与 Digest。出现拉取失败时，先排查网络和
镜像仓库，再排查应用配置。

## 服务器原地升级时不要用远程构建结果替代旧服务验收

### 场景

OpenCloudOS 上已有运行中的 Compose 容器和未提交修改。执行 `docker compose up -d --build`
时，服务器构建过程长时间停留在依赖下载，旧容器仍正常运行。

### 解决方案

- 构建前先备份远程 Compose 文件和 MySQL 逻辑数据，保持旧服务继续提供流量。
- 构建超时只终止构建进程，不执行 `down -v` 或停止旧数据库。
- 在兼容的同架构环境构建并验证镜像后，通过 `docker save | ssh docker load` 导入服务器，
  再执行 `docker compose up -d --no-build` 完成可控切换。
- 切换后同时验证新入口、健康接口、旧端口关闭情况和宿主机既有站点，不能只看容器状态。

### 下次如何避免

将镜像构建与服务器部署解耦：本地/CI 产出固定镜像，服务器只负责拉取或导入镜像和运行；
生产 Compose 保留可回滚的配置备份与数据备份。

## Nginx 同源入口仍需配置后端 CORS 白名单

### 场景

Nginx 将页面和 `/api` 统一到同一地址后，浏览器请求仍可能携带 `Origin`。如果 Go 后端的 CORS
中间件主动校验 Origin 且未包含该入口地址，会返回无响应体的 403，前端解析响应时显示
`Unexpected end of JSON input`。

### 解决方案

在部署环境的 Compose override 中设置 `BACKEND_CORS_ENABLED=false`，让仅暴露 Nginx 的同源部署
跳过后端跨域拦截；本地直连开发保持默认开启，并继续使用明确的 `BACKEND_CORS_ALLOWED_ORIGINS`。

## Docker MySQL 初始化中文 SQL 必须在文件内声明 utf8mb4

### 场景

Docker MySQL 首次创建空数据卷时自动执行 `docker-entrypoint-initdb.d` 中的 migration/seed。
表列虽然是 `utf8mb4`，但未声明连接字符集的中文 SQL 会被默认 `latin1` 客户端错误解析，最终 API
和页面显示 `è…` 形式的乱码。

### 解决方案

- 每个包含中文 SQL 字面量的 migration/seed 在第一条可执行语句使用 `SET NAMES utf8mb4;`。
- 重建前先用 `mysqldump --default-character-set=utf8mb4 --single-transaction --no-tablespaces` 备份。
- 空卷重建后同时验证表列、`HEX(中文字段)`、API JSON 与浏览器页面；仅看表默认字符集不够。

### 下次如何避免

不要依赖 Docker MySQL entrypoint 客户端的默认字符集。新增中文种子数据时，将 `SET NAMES utf8mb4;`
作为 SQL 文件固定模板的一部分，并在干净数据卷上验证一次。
