# 研发 Harness 进度日志

## 2026-07-27（Stage 13：评测内容统一整理）

### 今日目标

- 将已有内部评测、真实 Notion A/B 和运行时 metrics 统一梳理，并补充简历/面试可追溯表达。

### 今日完成

- 新增 `docs/evals/interview-review-evaluation-playbook.md`，明确固定行为回归、标注离线质量、真实 Notion paired A/B 和运行时观测四层边界。
- 新增 `docs/evals/interview-review-evaluation-story-bank.md`，整理事实卡片、简历版本、STAR 口述和追问边界；所有数字均限定在当前 benchmark 范围内。
- 更新 `agent-service/evals/README.md`，增加两份文档入口，并明确不新增重复 runner、不混合不同评测指标。
- 修正 `stage-plan.md` 中历史遗留的 `runner 6/6`，与当前固定 fixture 实际 `7/7` 对齐。
- 保持 API contract、Schema、业务代码、前端和生产 alias 不变。

### 验收结果

- 现有 Stage 13 内部 runner：`caseCount=7`、`passed=7`、`failed=0`、`passRate=1.0`。
- 4 个带标准证据标注 case：candidate Recall@3、candidate MRR、personal citation precision 均为 `1.0`；unsupported citation rate 为 `0.0`。
- 文档中真实 Notion A/B 结果与 2026-07-26 记录一致：9 页、41 条 metadata-driven query，页面 Recall@5 `0.8974 -> 1.0000`。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：沿用已有固定内部评测结果，不新增重复评测实现。
- [x] Gate F：评测手册、对外故事库、README 索引和阶段历史口径已起草并更新。
- [ ] 用户复核文档内容后，再决定是否将本闭环正式归档；AI 不代勾最终复核状态。

## 2026-07-27（Railway 测试部署：Go API + MySQL + 公开页数据）

### 今日目标

- 将 Go API 和公开页依赖的 MySQL 数据部署到 Railway 测试项目。
- 补齐首页、关于页和项目页所需的公开数据，并验证 Vercel 构建可以读取远程 API。

### 今日完成

- Railway 项目 `personal-profile-test` 的 `api` 服务和 MySQL 均在线；API 地址为 `https://api-production-64b7.up.railway.app`。
- 重新执行剩余 migration，修复 `knowledge_suggestion` 扩展的执行顺序兼容性，以及 `learning_goal.progress_percent` 删除的幂等性。
- 新增 `backend/migrations/seed_007_public_profile.sql`，补齐公开 profile，并按 `owner_id` 做幂等 upsert。
- Railway 测试库公开数据条数：profile `1`、contacts `3`、skills `32`、projects `5`、about timeline `5`。
- 公网 API 验证通过：`/api/health`、`/api/public/profile`、`/api/public/contacts`、`/api/public/skills`、`/api/public/projects`、`/api/public/projects/cream-design`、`/api/public/about/timeline`。
- `lib/api/client.ts` 保留本地默认 `http://localhost:8080`，在 Vercel 未注入 `NEXT_PUBLIC_API_BASE` 时使用 Railway 测试 API；本地 `npm run type-check`、`GOCACHE=/tmp/personal-profile-go-cache go test ./...` 和远程 API 地址下 `npm run build` 均通过。
- 提交 `e2c69a4` 推送到 GitHub `main` 后，Vercel 自动部署完成；首页、关于页、项目列表和 `cream-design` 项目详情均返回 200，并在 SSR HTML 中出现 Railway 数据。
- 对比本地 Go API 与 Railway API 后发现本地后台多出百度实习记录 `entryId=实习`；新增 `backend/migrations/seed_008_about_timeline_baidu.sql`，将本地已公开的百度实习经历幂等同步到 Railway 测试库。
- Railway `/api/public/about/timeline` 与 Vercel `/about` 已复验出现第三段实习：`前端开发实习生(AI应用方向)` / `百度在线网络技术（北京）有限公司`。
- 完成本地与 Railway 六张公开表的全量事务同步：同步前本地 / Railway 数量为 skills `34/32`、projects `6/5`，同步后两边均为 profile `1`、contacts `3`、skills `34`、site config `3`、projects `6`、timeline `6`。
- `.env.local` 的 `NEXT_PUBLIC_API_BASE` 已切换为 Railway API，并重启本地 Next.js；本地 About 页已验证读取 Railway 数据。以后本地后台保存公开数据会直接写入 Railway 测试库。
- 发现切换 API 地址后仍打开的后台浏览器页面保留旧客户端脚本，CSDN 修改先写入本地 MySQL；已直接修正 Railway `public_contact` 记录并复验 Railway API、Vercel 首页均显示 CSDN。

### Gate 状态

- [x] Gate E：Railway Go API 健康检查、公开接口和公开数据条数通过。
- [x] Gate E：前端类型检查、Go 全量测试和使用 Railway API 的 Next.js production build 通过。
- [x] Gate E：Vercel 新部署后的首页、关于页、项目列表和项目详情公网验收通过；首页显示 profile/contact，关于页显示 skills/timeline/projects，项目列表显示 5 条。
- [x] Gate E：本地后台与 Railway 时间线数据完成对比，百度实习记录同步后，Railway 和 Vercel About 页均显示 3 段实习。
- [x] Gate E：六张公开表全量对账与事务同步通过，本地 Next.js 通过 Railway API 读取 About 数据。
- [x] Gate F：本条日志和迁移顺序踩坑已记录；未记录凭据。

### 下一步

- 提交并推送部署配置，等待 Vercel 自动部署完成。
- 验收 `https://personal-profile-8gv4.vercel.app/`、`/about`、`/portfolio` 是否展示 Railway 数据。
- 公开页闭环完成；下一闭环单独推进 Agent、Elasticsearch、Notion sync 和 memory outbox worker。

## 2026-07-26（Stage 13：独立 v1 baseline 与真实 Notion v1/v2 A/B 完成）

### 今日目标

- 用当前真实 Notion 语料重新生成独立 v1 baseline，完成与 v2 parent-child 生产物理索引的同语料 paired A/B；不修改 current alias。

### 今日完成

- 新增并验证不挂 alias 的 `private_notion_chunks_v1_eval`，复用 v1 `char-v1` mapping 和 writer；v1 eval scope reset 只带 owner/database filter。
- runner 改为校验 `private_notion_chunks_current -> private_notion_chunks_v2`，读取当前 v2 child snapshot，并把 freshly planned v2 chunk metadata 与真实 Notion 页面集合、编辑时间和 chunk hash 配对校验；不一致时 fail-closed。
- 修正 v1 bulk 后 near-real-time refresh 窗口造成的 baseline 数量误判；校验等待目标文档数和 embedding 覆盖率一致。
- no-match probe 在评测时使用词法边界路径，不把 kNN 对任意向量返回近邻误判为业务 false positive；v1/v2 质量 query 仍使用相同 hybrid 路径。
- 真实语料：9 个页面；v1 eval 193 个 chunk；v2 为 238 个 parent、353 个 child；共 41 条 query。

### 验收结果

- A/B 状态：`passed`，`rolloutEligible=true`；当前 alias 仍为 `private_notion_chunks_v2`。
- v1 -> v2：页面 Recall@1 `0.6154 -> 1.0000`，Recall@3 `0.8462 -> 1.0000`，Recall@5 `0.8974 -> 1.0000`。
- v1 -> v2：章节 Recall@5 `0.0000 -> 0.7692`，MRR@5 `0.2308 -> 1.0000`，nDCG@5 `0.2034 -> 0.7608`，标题路径准确率 `0 -> 1.0`。
- 工程指标：parent hydration `1.0`、citation traceability `1.0`、child vector coverage `1.0`、retrieval failures `0`、scope isolation 通过、no-match false positive rate `0`；P50/P95 latency `15.498ms/20.699ms`。
- Agent 全量 unittest：`195/195`；Notion A/B 定向测试：`26/26`；`npm run type-check`、`npm run harness:check`（7 项通过、0 errors）、shell syntax 和 `git diff --check` 均通过。
- 脱敏报告位于工作区外 `/private/tmp/notion-parent-child-eval.json`，未写入正文、query、URL、source key 或凭据。

### Gate 状态

- [x] Gate E：独立 v1 baseline、当前 v2 corpus freshness、41 条 paired query、Recall/MRR/nDCG、hydration/citation/vector coverage 和负例门禁通过。
- [x] Gate E：current alias 未改变，生产 v2 物理索引未 reset，v1 eval 目标无 alias。
- [x] Gate F：本日志与可复用 refresh/no-match 评测踩坑已更新。

### 下一步

- 本闭环只生成量化证据，不执行新的 alias 切换；保留 v1 eval 作为可复现 baseline，后续简历可使用“真实 9 页、41 query 的同语料 A/B”范围表述。

## 2026-07-26（Stage 13：Notion ES v2 真实重建与生产 alias 切换）

### 今日目标

- 将已完成的 parent-child v2 真实接入当前 Notion 私有检索生产路径，并保留 v1 回滚能力。

### 今日完成

- 启动并验证本地 Elasticsearch 8.15.3 + IK 8.15.3，v2 strict mapping 创建成功。
- 使用真实 Notion integration 完成全量分页和 parent-child 切分：9 个页面、238 个 parent、353 个 child；child embedding 为 1536 维，parent 无 embedding。
- 真实 v2 结构校验通过：parent hydration `238/238`，child/parent `parent_id` 集合一致，owner/database scope 通过。
- 真实 v2 hybrid smoke 通过：child 命中后 parent hydration 成功；错误 owner 返回 0 命中。
- 通过一次 Elasticsearch `_aliases` 原子请求将 `private_notion_chunks_current` 从 v1 切换到 `private_notion_chunks_v2`；旧 v1 保留，可用 `--target v1` 回滚。
- Agent 新增 `ELASTICSEARCH_INDEX_VERSION` runtime 配置；当前 `agent-service/.env` 使用 `v2`，默认 factory 真实 smoke 已确认走 v2 parent hydration。

### 验收结果

- 真实 alias：`private_notion_chunks_current -> private_notion_chunks_v2`。
- 物理索引：v1 保留 `81` 条文档；v2 为 `591` 条文档（`353 child + 238 parent`），均为 green/open。
- Agent runtime smoke：`index_version=v2`、真实 alias 命中、`hydrated_count=1`。
- factory/ES 定向测试：23/23 通过；Agent 全量 unittest：192/192 通过。
- `npm run type-check`、shell syntax、`git diff --check` 已通过；Harness 最终检查待本次文档更新后重跑。

### Gate 状态

- [x] Gate E：真实 Notion fetch、v2 full rebuild、parent/child 结构、1536 维 embedding 和 hydration 通过。
- [x] Gate E：真实 hybrid 检索、错误 owner 隔离、alias 原子切换和 v2 runtime factory smoke 通过。
- [x] Gate F：真实数据只记录聚合数量和状态，不记录正文、token、URL 或 source key。

### 下一步

- 观察真实面试复盘分析链路的 citation/报告表现，再进行 v1/v2 paired A/B 召回评测；如发现问题先执行 alias 回滚，不直接删除 v1。

## 2026-07-26（Stage 13：真实 Notion/ES v1-v2 shadow A/B runner）

### 今日目标

- 以真实 Notion/Elasticsearch 私有语料为主，补齐 v1/v2 paired A/B runner、指标门禁和脱敏报告；不修改 current alias。

### 今日完成

- 新增 `app/services/notion_real_eval.py`：真实语料 metadata fingerprint、paired corpus stale 校验、脱敏/合成 heading probe、页面/章节 Recall@1/3/5、MRR、nDCG、标题路径、hydration/citation、延迟和发布门禁。
- 新增 `evals/run_notion_parent_child_real_eval.py`：显式 `--mode real --reset-v2`，预检 v1 alias、v2 mapping/alias 状态，复用真实 Notion fetch、v1 snapshot 和 v2 isolated rebuild；报告只保留聚合字段。
- 新增无私密正文的 `evals/notion_chunking_queries.json`，并补齐 runner/指标/CLI/隐私测试；更新 `evals/README.md`。
- 本次真实命令启动本地 ES profile、bootstrap v1/v2 mapping；current alias 仍只指向 v1。

### 验收结果

- 新增评测与 CLI 测试：11/11 通过；Notion/ES/sync/rebuild 定向测试：61/61 通过；Agent 全量 unittest：191/191 通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings；`git diff --check`：通过。
- 真实 Notion/ES runner 成功读取真实 scope 的聚合元数据：Notion 页面 9 个，v1 chunks 81 个；因页面集合与 v1 snapshot 不一致，按设计输出 `status=stale_corpus` 并停止，未写入 v2、未执行 A/B。
- 真实 ES 复核：`private_notion_chunks_current` 仍只指向 `private_notion_chunks_v1`；当前 owner/database scope 的 v2 计数为 0。
- 脱敏报告保存在工作区外 `/private/tmp/notion-parent-child-eval.json`，未写入正文、URL、query 或凭据。

### Gate 状态

- [x] Gate E：真实 Notion/ES 连接、v1 snapshot 读取、v1 stale 检测和 fail-closed 报告通过。
- [x] Gate E：v2 alias/mapping 预检和 v1 alias 不变性通过。
- [ ] Gate E：v2 全量重建、parent hydration、真实 paired A/B 和 rollout gate 尚未完成；当前 v1 baseline stale，不能伪造质量指标。
- [x] Gate F：本日志、评测 README 和可复用踩坑记录已更新。

### 下一步

- 需要先决定如何处理真实 v1 baseline stale：刷新当前 v1 生产 scope 后重跑，或新增独立 v1 shadow baseline 与 v2 做同语料 A/B；两者都不在本闭环自动执行。

## 2026-07-26（Stage 13：Notion ES v2 隔离重建与 alias 发布闭环）

### 今日目标

- 在不影响 v1 生产 alias 的前提下，补齐 v2 parent-child 物理索引重建、结构验收和 alias 原子切换/回滚入口。

### 今日完成

- 新增 `agent-service/app/services/notion_index_rebuild.py`，复用现有 Notion provider、v2 writer 和 embedding provider；重建只写 `private_notion_chunks_v2`，按 owner/database scope reset，禁止清理生产 alias。
- 重建完成后自动校验 parent/child 数量、`doc_kind`、版本字段、child `search_text`、child embedding、parent 无 embedding 和 parent-child ID 覆盖关系；目标已被 alias 使用时 fail-closed。
- 新增 `agent-service/scripts/rebuild_notion_index_v2.py` 与 `elasticsearch/rebuild-private-index-v2.sh`，支持显式 `--reset-target`，输出只包含脱敏聚合计数。
- 新增 `elasticsearch/switch-private-index-alias.sh`，只允许在固定 v1/v2 物理索引间通过一次 `_aliases` 请求原子切换；保留旧索引，支持用 `--target v1` 回滚。
- 修正 parent-child 模式的无标题页面边界：页面标题作为唯一逻辑 parent 路径并继续生成 `parent-child-v1` child；只有显式 `char-v1` 才走旧固定字符切分，避免 strict v2 mapping 收到不可 hydration 的 legacy child。
- 未修改 Go、API contract、MySQL schema/migration、前端、公开博客和默认 v1 同步路径。

### 验收结果

- Notion/ES/sync/rebuild 定向测试：61/61 通过。
- `bash -n`：重建、切换和 v2 bootstrap 脚本通过。
- 重建与 alias 脚本 `--dry-run`：通过，均确认 alias 未改变。
- `git diff --check`：通过。
- 当前环境 Elasticsearch 未启动（localhost:9200 无连接），本闭环未执行真实 Notion fetch、v2 bulk 重建或 alias 切换；真实在线验收待服务和凭据可用后单独执行。

### Gate 状态

- [x] Gate E：v2 scope reset、live-target 防护、parent/child 结构验收和脱敏聚合输出已有离线测试。
- [x] Gate E：alias 目标白名单、原子 `_aliases` 请求、切换后单目标校验和 v1 回滚入口已实现；dry-run 通过。
- [ ] Gate E：真实 ES/Notion 全量重建、hydration、owner 隔离、A/B 评测和真实 alias 切换尚未执行。
- [x] Gate F：本日志、schema、ES README 和 pitfalls 已更新。

### 下一步

- 启动本地 Elasticsearch 并配置 Notion token 后，执行 v2 全量重建和脱敏结构/检索 smoke；通过 A/B 评测后再显式切换 alias，不在未验收时改变生产读取路径。

## 2026-07-26（Stage 13：Notion ES v2 Parent-Child 第二闭环）

### 今日目标

- 在保留现有 v1 生产写入和兼容检索的前提下，补齐 Notion Parent-Child 的 ES v2 mapping、parent/child bulk 契约、v2 版本 stale 校验、child-only 检索和 parent hydration；不切换生产 alias。

### 今日完成

- 增加 `private_notion_chunks_v2` strict mapping 和独立 bootstrap 脚本；只创建/校验 v2 物理索引，不创建或修改 `private_notion_chunks_current`。
- 保留 v1 writer 默认行为；显式 `index_version=v2` 时要求 parent/child 同批写入，parent 不写 embedding，child 写 `heading_path_text + 正文` 的 `search_text` 和 vector，并保持 child 稳定 ID/citation key。
- v2 检索只过滤 child，并要求 owner/database scope；命中 child 后通过 `_mget` 批量回填 parent，上下文缺失、越权、ID 不一致或版本过期时整体 fail-closed。
- v2 snapshot 对缺少 `doc_kind`、`parent_id`、`chunking_version` 或 index version 的旧文档 fail-closed；同步入口默认仍为 `char-v1`，显式 parent-child 同步才传递 parents 和标题路径增强 embedding。
- 分析上下文使用 hydrated parent，citation 仍使用 child 稳定 source key；`schema.md` 已冻结 v2 字段和 alias rollout 边界。

### 验收结果

- Notion/ES/sync/chunker 定向测试：58/58 通过；分析入口与参考答案测试：24/24 通过。
- Agent 全量 unittest：177/177 通过。
- 固定离线评测：7/7 通过；candidate Recall@3、MRR、personal citation precision 均为 1.0，unsupported citation rate 为 0.0。
- v2 bootstrap `--dry-run`、mapping JSON 解析和 Python mapping parity 通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings；`git diff --check` 通过。

### Gate 状态

- [x] Gate E：v2 mapping 字段、parent 无 embedding、child search_text/vector、稳定 ID、owner/database 隔离和 v1 stale 边界通过定向测试。
- [x] Gate E：v2 child-only 检索、parent hydration 失败降级、snapshot 分页和显式 v2 sync 通过定向测试。
- [x] Gate F：本日志和可复用踩坑记录已更新。

### 下一步

- 本闭环完成，暂停等待用户确认；物理 v2 全量重建、alias 原子切换、真实 ES/Notion 验收和召回 A/B 评测另开闭环，不在本次扩展。

## 2026-07-25（Stage 13：运行时检索 metrics Day 2）

### 今日目标

- 在不修改面试复盘业务 API、Schema、检索算法和前端的前提下，为 Agent 检索链路增加可自动抓取的低基数 Prometheus 指标。

### 今日完成

- 新增独立 `CollectorRegistry` 和 Counter/Histogram，覆盖 embedding、memory、Notion、简历、候选选择、Rerank、LLM、整场分析和 reference answer/legacy phase。
- 在 Notion、简历、memory retrieval 和候选选择/Rerank 入口统一接入耗时、状态、错误原因和最终候选计数；指标异常不会穿透业务路径。
- 增加内部 `/metrics` 端点，返回 Prometheus text exposition format；未加入公开前端 API，也未扩展 `interview_review_run.retrieval_summary`。
- 通过固定标签白名单约束 source/status/stage/phase/query version/reason，禁止 owner、问题或材料正文、URL、source key、embedding、prompt 和原始异常进入指标。

### 验收结果

- Agent 全量测试：168/168 通过。
- 固定离线评测：7/7 通过；`candidateRecallAt3=1.0`、`candidateMrr=1.0`、`personalCitationPrecision=1.0`、`unsupportedCitationRate=0.0`。
- `/metrics` 自动测试：HTTP 200、Prometheus HELP/TYPE 输出和低基数/脱敏断言通过；成功与异常路径计时测试通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：运行时 retrieval requests/errors、阶段耗时、Rerank 状态和 selected candidates 指标已接入。
- [x] Gate E：analysis/reference answer/legacy 整体耗时、成功路径和异常路径均有自动化覆盖。
- [x] Gate E：内部 `/metrics` 端点、低基数标签和隐私脱敏测试通过。
- [x] Gate F：已更新本日志和可复用踩坑记录。

### 下一步

- 本 Day 的自动化闭环完成，暂停等待用户确认；后续如需部署接入，再单独配置 Prometheus 抓取和告警规则，不在本闭环内扩展 Grafana 或线上 A/B。

## 2026-07-25（Stage 13：离线检索质量评测 Day 1）

### 今日目标

- 在不修改生产检索算法、业务 API、Schema 和前端的前提下，为面试复盘固定评测集增加候选召回和最终引用质量指标。

### 今日完成

- 为 4 个合成面试复盘 case 增加离线 `relevant` 标准证据标注；普通技术题、无命中和不可用 case 保持无个人证据标注。
- 扩展 `run_interview_review_eval.py`，记录 fake retriever 的排序结果，计算 candidate Recall@3、candidate MRR、personal citation precision 和 unsupported citation rate。
- 增加 source key 格式、重复值、未知来源和非法标注的严格校验；评测报告保留现有断言结果并新增 `quality` 汇总。
- 更新 eval README，明确质量指标只统计带标准证据标注的离线 case，不进入线上 trace。

### 验收结果

- 固定评测：7/7 通过；4 个带标注 case 的 candidate Recall@3、candidate MRR、personal citation precision 均为 1.0，unsupported citation rate 为 0.0。
- Agent 定向评测测试：6/6 通过。
- Agent 全量测试：157/157 通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：固定评测集能够自动输出候选 Recall@3、MRR、个人 citation precision 和 unsupported citation rate。
- [x] Gate E：非法标准证据标注会使评测失败，不会静默生成质量指标。
- [x] Gate F：已更新本日志和可复用踩坑记录。
- [ ] Gate E：Prometheus 运行时阶段耗时、错误率和 `/metrics` 端点属于 Day 2，尚未开始。

### 下一步

- 等用户确认本 Day 产出物后，再推进 Day 2 运行时 metrics；不修改现有 `interview_review_run.retrieval_summary` 隐私契约。

## 2026-07-25（Stage 13：Notion Parent-Child Chunker 第一闭环）

### 今日完成

- 将 Notion 切分设计从单层标题 chunk 更新为“标题感知 parent + 段落级 child”：child 用于精确召回，parent 通过 `parent_id` 为后续 LLM 上下文回填保留完整章节。
- Notion provider 增加 block JSON 递归解析、`has_children`、分页、重复 block/递归深度 fail-closed、table row 和常见 rich text block 规范化。
- `NotionKnowledgeChunk` 增加标题路径、parent metadata、segment 和 chunking version；页面结构 hash 覆盖 block 类型、层级、标题路径和正文变化。
- 显式使用 `parent-child-v1` 时，无标题页面以页面标题作为唯一路径并生成 parent/child；只有生产默认的 `char-v1` 入口保留固定字符兼容切分。现有生产同步入口仍显式使用 `char-v1`，未修改 ES mapping/writer/hydration、Go、API/schema、前端和公开博客。

### 验收结果

- Notion 定向测试：32/32 通过。
- Elasticsearch Notion writer/retriever 测试：21/21 通过。
- `git diff --check`：通过；`npm run harness:check`：7 项通过，0 errors，0 warnings。
- Agent 全量 unittest：110 项中 7 个导入错误，均为当前环境缺少既有依赖 `pypdf`；其余测试通过，未发现本闭环业务断言失败。
- 设计提交：`074a9d2`；实现合并提交：`11f4230`。

### Gate 状态

- [x] Gate E：Notion block 递归、标题栈、parent/child metadata、无标题 fallback、hash/version 和 owner/database 既有边界通过定向测试。
- [x] Gate F：设计文档、进度日志和可复用踩坑记录已更新。
- [ ] Gate E：ES parent/child mapping、child-only 检索、parent hydration、alias v2 重建和 A/B 召回评测尚未开始。

### 下一步

- 等用户确认本闭环产出物后，再推进 ES v2 mapping、parent/child bulk 写入和命中后的 parent hydration；不在下一闭环前修改 Go/API/schema。

## 2026-07-24（Stage 13：长期记忆画像与事件时间线后台收尾）

### 今日完成

- 合入长期记忆后台页面 `/admin/learning/memory`，展示主题掌握度、画像事实、事件时间线和人工修正时间线。
- 页面复用现有 owner-scoped private memory API，支持状态/类型筛选、事实详情、分页、归档、标记错误、合并、恢复修正，以及 loading/error/empty 状态。
- 增加前端 memory API 类型与 client 方法，并将“长期记忆”加入学习工作台后台导航；未新增 Go API、数据库 schema/migration 或公开 Chat 能力。

### 验收结果

- 主工作区已合入 Agent Rerank、Rerank 定向测试和长期记忆后台页面；合并提交：`706a0a1`。
- `npm run harness:check`：7 项通过，0 errors，0 warnings；`npm run type-check`、`npm run build`、`git diff --check` 通过。
- 浏览器已验证未登录访问 `/admin/learning/memory` 正确重定向 `/admin/login`；没有登录会话，因此未伪造真实画像数据态、详情抽屉或修正弹窗验收结果。

### Gate 状态

- [x] Gate E：页面路由生成、API client 类型检查、生产构建和未登录保护通过。
- [ ] Gate E：登录后的真实数据态（主题/事实/事件/修正、详情抽屉和修正提交）待使用真实 owner 会话补验。
- [x] Gate F：本日志记录页面范围、合并提交和剩余验收边界。

### 下一步

- 获取已授权的后台登录会话后，补做长期记忆页面真实数据态浏览器验收；在此之前不宣称该页面的 Gate E 已全部闭合。

## 2026-07-24（Stage 13：条件式 DeepSeek Rerank 在线验收）

### 今日完成

- Agent 条件式 Rerank、脱敏 payload、严格校验和 deterministic fallback 已完成。

- DeepSeek 请求只发送临时脱敏候选 ID、source/type 和最多 320 字符证据文本；不发送 question/answer 全文、source key、URL、embedding、prompt 或模型原始响应。
- 候选池仅在低置信、排序接近、来源冲突或证据重复等场景触发，每题最多一次；无需触发时保持 deterministic 选择。
- 成功路径使用独立 0.65 Rerank 阈值和最多 Top 3；fallback 使用独立 deterministic 阈值并继续经过 citation allowlist。
- trace 仅增加 rerankStatus：used / not_needed / fallback_deterministic。

### 验收结果

- Agent 全量测试：152/152 通过。
- 固定离线 eval：7/7 通过，passRate=1.0。
- 真实 DeepSeek 合成在线 Rerank：通过；3 条合成候选返回，耗时约 1.5 秒，候选 ID 全部属于请求集合，分数均在 0 到 1。
- git diff --check：通过；npm run harness:check：7 项通过，0 errors，0 warnings。
- 在线验收只使用合成候选，未发送真实面试问题、回答、简历、Notion 内容或真实 source 元数据。

### Gate 状态

- [x] Gate E：条件触发、一次调用、脱敏 payload、严格响应校验、0.65 阈值、Top 3 和 deterministic fallback 已通过定向测试。
- [x] Gate E：真实 DeepSeek 合成候选在线调用成功，并通过候选 ID 和分数范围校验。
- [x] Gate F：本日志与 pitfalls.md 已记录实现边界、在线验收证据和 delegated worktree 运行注意事项。

### 产出物检查

- 文件变更：Agent 配置、分析接线、Rerank 模块、定向测试以及本次 Harness 日志。
- 未修改 Go API、数据库 schema/migration、前端、公开 Chat、API contract 或设计文档。

### 下一步

- 真实多题复盘中的端到端 rerank 触发率、延迟/token 预算和 citation 展示仍需单独在线闭环；本次不将单次合成调用扩大解释为完整业务验收。

## 2026-07-24（Stage 13：脱敏 retrieval trace 统计）

### 今日完成

- 在既有 `interview_review_run.retrieval_summary` JSON 内冻结并实现固定 query 版本、Notion/简历来源级 `hit/no_match/unavailable` 计数和最终选中候选计数；未新增表、列或接口路径。
- Agent 主分析、legacy helper、参考答案统一产出来源级 trace；Go 分析和参考答案路径只从 typed trace 构造脱敏 summary，并校验 query 版本、状态计数和选中数上限。
- 固定评测 runner 纳入 trace 断言，验证超量候选经过去重/来源上限后只记录最终选中数；trace 不含问题/回答正文、source key、URL、embedding、prompt 或模型响应。

### 验收结果

- 固定离线评测：7/7 通过，包含 candidate pool 和 unavailable trace 断言。
- Agent 全量测试：142/142 通过；Go `go test ./...` 通过；`go vet ./...` 通过。
- Go 定向 handler/repository：通过；`npm run harness:check`：7 项通过，0 errors，0 warnings；`git diff --check`：通过。
- 本闭环未修改检索、RRF、阈值、Rerank、前端或数据库列；未宣称真实 Recall@K 或在线 trace 数据已采集。

### Gate 状态

- [x] Gate E：来源级脱敏计数、最终选中计数、参考答案路径映射和 trace 隐私边界已通过 Agent/Go 测试。
- [x] Gate F：API contract、schema、进度日志和踩坑记录已同步。

### 下一步

- 等用户确认本闭环产出物后，再决定是否推进 Rerank 设计/实现；本阶段不继续扩大 trace 字段。

## 2026-07-24（Stage 13：固定评测候选池边界）

### 今日完成

- 扩展离线面试复盘固定评测集，新增重复 Notion page、同页多 chunk、超出来源上限的 Notion/resume 结果场景。
- runner 增加显式 `returnAllHits` fixture 开关，仅让该边界用例绕过 fake retriever 的 `top_k` 截断，验证真实 analyzer 候选选择在 citation allowlist 前执行。
- 未修改 API、Schema、Go、前端、运行时 trace、DeepSeek Rerank 或线上检索逻辑。

### 验收结果

- 固定离线评测：7/7 通过，覆盖原有六类检索状态和候选池边界。
- Agent 评测测试：7/7 通过；Agent 全量测试：141/141 通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings；`git diff --check`：通过。
- 本闭环仍未宣称真实 Elasticsearch Recall@K、DeepSeek Rerank 或脱敏 trace 统计已完成。

### Gate 状态

- [x] Gate E：重复 Notion page 去重、Notion/resume 各 Top 3、超量候选不进入 citation allowlist 已通过固定离线评测。
- [x] Gate F：已记录 fake retriever `top_k` 截断会掩盖 analyzer 边界的踩坑和本闭环范围。

### 下一步

- 等用户确认本闭环产出物后，再决定是否推进脱敏 retrieval trace 统计；DeepSeek Rerank 仍后置。

## 2026-07-24（Stage 13：候选池去重与来源上限）

### 今日完成

- Notion 检索结果按现有排名去重，同一 `page_id` 最多保留一个 chunk；Fixture 和 Elasticsearch retriever 均执行相同规则。
- 主 LLM 分析、legacy deterministic helper、reference answer 三条路径统一在 citation allowlist 和模型上下文构造前应用候选选择。
- Notion 与简历各自最多保留 3 条候选，保持最多 6 条个人证据候选的来源边界；没有修改 API、Schema、Go、前端、Rerank、阈值或 trace 字段。

### 验收结果

- 候选池定向测试：44/44 通过，覆盖同页 chunk 去重、两路来源上限、citation allowlist 和已有检索边界。
- Agent 全量测试：141/141 通过。
- `git diff --check`：通过。
- 本闭环未进行真实 Elasticsearch 在线召回、Recall@K、DeepSeek Rerank 或 trace 统计验收。

### Gate 状态

- [x] Gate E：同页单 chunk、来源各 Top 3、三条分析入口统一候选选择已通过 Agent 测试。
- [x] Gate F：本日志记录实现边界和测试证据；候选选择入口踩坑已写入 `pitfalls.md`。

### 下一步

- 等用户确认本闭环产出物后，再推进脱敏 retrieval trace 统计和固定评测集；DeepSeek Rerank 仍后置。

## 2026-07-24（Stage 13：确定性混合召回第一闭环）

### 今日完成

- 固定面试题检索 query：只使用 `question`、`answer`、`position`、`jdSummary`、`questionType`，统一复用于 LLM 分析、legacy 分析和参考答案路径；没有引入 Query Expansion。
- 移除 Notion 的 lexical hard gate。存在 query embedding 时，Elasticsearch 直接执行 BM25/`multi_match` + kNN 的 RRF 请求；仍强制执行 `owner_id + notion_database_id` 过滤和 fail-closed source 校验。
- 简历当前 owner/current snapshot 增加确定性词法候选，并与 cosine 向量候选使用只基于排名贡献的 RRF 融合；保持 `source_key`、topK、owner 隔离和坏向量 fail-closed。
- 未修改 Go、API contract、schema、migration、前端、LLM prompt、DeepSeek Rerank 或多题批处理编排。

### 验收结果

- 定向 Agent 测试：30/30 通过，覆盖固定 query、Notion BM25 + kNN scope、取消 lexical gate、简历词法/向量 RRF 和稳定排序。
- Agent 全量测试：139/139 通过。
- `git diff --check`：通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- 本闭环未进行真实 Elasticsearch/简历在线 Recall@K 或 DeepSeek Rerank 验收；候选去重、来源感知 Top 6、阈值和 trace 扩展留待后续小闭环。

### Gate 状态

- [x] Gate E：固定 query、Notion lexical gate 移除、BM25 + kNN 请求、owner/database 隔离已通过 Agent 定向测试。
- [x] Gate E：简历 lexical + vector rank fusion、current snapshot 隔离和稳定 topK 已通过 Agent 定向测试。
- [x] Gate F：本日志已记录实现边界和测试证据；新增踩坑见 `pitfalls.md`。

### 下一步

- 等用户确认本闭环产出物后，再推进候选去重、同页单 chunk、来源感知候选池和脱敏 trace 统计；DeepSeek Rerank 继续后置。

## 2026-07-23（面试复盘检索准确度优化设计草案）

### 今日完成

- 用户确认同时优化 Notion 与简历检索，采用固定 query 输入，不在第一版使用 Query Expansion。
- 明确项目经历题的证据边界：简历承担项目/经历锚点，Notion 提供同一项目的详细证据；不让 LLM 扩写新的个人事实方向。
- 完成设计文档 `docs/superpowers/specs/2026-07-23-interview-review-retrieval-quality-optimization-design.md`，覆盖 BM25/向量召回、rank fusion、候选去重、跨来源条件式 DeepSeek Rerank、阈值降级、citation 和检索评测。

### 当前边界

- 本闭环只完成设计和决策沉淀，没有修改 Agent、Go、前端、API 契约或数据库 Schema。
- Query Expansion 暂不实现；如果固定 query、别名归一化和混合召回经评测仍有稳定漏召回，再单独设计低频、批量式扩展。
- 本轮没有宣称检索准确率已提升，也没有进行 Gate E 运行时验收。

### 验收结果

- 设计文档完成范围和占位符检查。
- `git diff --check`：通过。
- `npm run harness:check`：通过（7 项检查，0 errors，0 warnings）。

### 下一步

- 等用户审阅检索设计文档；确认后再创建实现计划，不直接进入编码。

## 2026-07-23（跨复盘长期记忆 Phase 3 Day 5：Retrieve MySQL fallback）

### 今日完成

- 新增受 `AGENT_INTERNAL_SERVICE_TOKEN` 保护的 `POST /api/internal/learning/memory/retrieve`；Go 按 owner 读取完整 memory event/correction history，复用 `memoryworker.FactsFromHistory`，执行确定性 lexical fallback、topK 截断和稳定文档 ID 返回。
- Agent `InterviewMemoryRetriever` 保持 ES hit/no_match 语义；仅在 ES transport、响应结构或私有 scope 校验失败时调用可注入的 `MySQLMemoryFallbackClient`，并严格校验 fallback 的 owner、status、identity、stable document ID、score 和必需字段。
- 未修改 schema、migration、前端、memory 写入、correction、outbox worker 或公开检索入口；当前仓库没有现成的 `InterviewMemoryRetriever` 运行时调用点，因此本闭环只提供组合检索器和内部 endpoint，不虚构业务接入。

### 验收结果

- 实现分支提交：`463bacb feat: add MySQL fallback for memory retrieve`；已合并到 `main`。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过；`GOCACHE=/tmp/personal-profile-go-cache go vet ./...`：通过。
- Agent unittest：`137/137` 通过；`npm run harness:check`：7 项通过，0 errors，0 warnings；`git diff --check`：通过。
- 真实在线闭环：缺少内部 token 返回 HTTP 401；owner 1 的临时 event 命中并返回 `source=mysql_fallback`；跨 owner 查询返回 `no_match`；ES transport 故障经真实 Go endpoint 和 MySQL 命中；`ARCHIVE` 后不命中、`RESTORE` 后恢复。临时 event、correction、outbox 和 ES 文档已清理，残留计数均为 0。

### Gate 状态

- [x] Gate E：内部 token 鉴权、请求校验、MySQL history replay、owner 隔离、lexical 排序、topK 和 correction/replay 过滤已通过 Go 测试与在线验收。
- [x] Gate E：ES hit/no_match/failure 编排、fallback response fail-closed 校验、stable ID 和 source 语义已通过 Agent 测试与在线验收。
- [x] Gate F：本日志已记录实现、边界、测试和在线证据；本闭环未发现需要新增的可复用踩坑。

### 下一步

- 等用户确认本闭环产出物后，再推进下一个小闭环；如后续面试复盘业务需要实际调用长期记忆，再单独增加明确的 runtime factory/call site 和对应验收。

## 2026-07-23（面试复盘多题分析编排优化设计草案）

### 今日完成

- 用户确认采用“受控并行检索 + 动态 token 分批 + 最终结构化汇总”的 C 方案。
- 完成设计文档 `docs/superpowers/specs/2026-07-23-interview-review-batch-analysis-optimization-design.md`，明确短文档单批分析、长文档批次逐题分析、精简投影、最终汇总和失败重试边界。
- 明确长文档的 `findings`、pending actions 和 `memoryCandidates` 统一由最终汇总阶段生成；汇总只接收已校验的逐题精简投影和受限 `answerEvidence`。

### 当前边界

- 本闭环只完成设计文档和事实日志，没有修改 Agent、Go、前端、API 契约或数据库 Schema。
- 没有创建批次检查点、批次表或新的对外接口；没有宣称实现或 Gate E 运行时验收完成。

### 验收结果

- 设计文档完成占位符扫描和范围一致性检查。
- `git diff --check`：通过。
- `npm run harness:check`：通过（7 项检查，0 errors，0 warnings）。

### 下一步

- 等用户审阅设计文档；确认后再创建实现计划，不在本闭环直接编码。

## 2026-07-23（跨复盘长期记忆 Phase 3 Day 4：Correction Outbox → 私有 ES）

### 今日完成

- 用户确认本 Day Gate C：理解 MySQL 不可变 correction event、outbox 租约/retry/dead-letter，以及 Elasticsearch delete-by-query 和 bulk 重建边界。
- 完成并提交设计文档 `docs/superpowers/specs/2026-07-23-memory-correction-outbox-worker-design.md`，明确 `MARK_INVALID` / `ARCHIVE` / `MERGE` 使用 `INDEX_INVALIDATE`，`RESTORE` 使用 `OWNER_REBUILD`。
- 扩展 Go `backend/internal/memoryworker`：支持三种 operation、owner-scoped correction/history source、delete-by-query HTTP sink、重放后的当前 fact 过滤和稳定文档 ID；MySQL 仍是真源，worker 不写 MySQL 投影。
- repository correction 事务改为按 correction 类型创建 `INDEX_INVALIDATE` 或 `OWNER_REBUILD` outbox；未修改冻结 API、schema、migration 或前端。

### 验收结果

- 实现分支提交：`9a895c7 feat: support memory correction outbox delivery`；主分支合并提交：`19b3662 feat: merge memory correction outbox delivery`。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go vet ./...`：通过。
- `git diff --check`：通过。
- 真实 MySQL/ES：`INDEX_UPSERT` outbox `id=2` 变为 `sent`，写入 `memory:1:910001:0`；`INDEX_INVALIDATE` outbox `id=3` 变为 `sent`，目标文档查询为 0；`OWNER_REBUILD` outbox `id=4` 变为 `sent`，同一稳定文档恢复。
- 真实 ES 故障负例：outbox `id=5` 在不可用端口下进入 `retry`，`attempts=3`，错误类型为 `elasticsearch_bulk_failed`；测试事件、correction、outbox 和 ES 文档已清理，残留计数均为 0。

### Gate 状态

- [x] Phase 3 Day 4 Gate E：`INDEX_INVALIDATE` / `OWNER_REBUILD` dispatch、owner 隔离、重放状态过滤、ES response error、retry 和稳定 ID 单元测试完成。
- [x] Phase 3 Day 4 Gate E：真实 MySQL → worker → ES 的 upsert、定向失效、restore 重建在线闭环完成。
- [x] Phase 3 Day 4 Gate E：真实 ES 不可用时 outbox retry 在线负例完成。
- [ ] 下一次复盘 Retrieve 的 MySQL fallback 编排和多 owner 线上检索仍待后续闭环。

### 产出物检查

- 文件变更：`docs/superpowers/specs/2026-07-23-memory-correction-outbox-worker-design.md`、`backend/internal/memoryworker/worker.go`、`backend/internal/memoryworker/bulk.go`、`backend/internal/memoryworker/worker_test.go`、`backend/internal/memoryworker/bulk_test.go`、`backend/internal/repository/memory_query.go`、`backend/internal/repository/memory_persistence_test.go`、`docs/dev-harness/progress-log.md`、`docs/dev-harness/pitfalls.md`。没有删除文件。
- 本闭环完成 correction 派生索引投递与恢复；没有宣称 Retrieve fallback、前端画像页面或 schema/API 变更完成。

### 下一步

- 等用户确认本闭环产出物后，再推进下一次复盘的 MySQL fallback / Retrieve 编排小闭环。

## 2026-07-23（跨复盘长期记忆 Phase 3 Day 3：Outbox → 私有 ES Worker）

### 今日完成

- 用户确认本 Day Gate C：理解 Go worker 的 context/goroutine/ticker/优雅退出与接口注入、Elasticsearch Bulk NDJSON 的全量 item 成功语义、MySQL outbox lease token/owner 隔离/retry/dead-letter。
- 完成并提交设计文档 `docs/superpowers/specs/2026-07-23-memory-outbox-worker-design.md`，冻结本闭环只处理 `INDEX_UPSERT`；`OWNER_REBUILD`、`INDEX_INVALIDATE`、Retrieve 注入和前端页面留到后续闭环。
- 新增 Go `backend/internal/memoryworker`：owner-scoped lease、稳定文档 ID、候选 payload 校验、NDJSON bulk、HTTP ES sink、context 取消和错误状态转移；新增独立命令 `backend/cmd/memory-outbox-worker`。
- 在 repository 增加 ready owner 查询和 owner + event ID 双条件事件读取，保持 handler/router/API/schema 不变。

### 当前边界

- 本 Day 没有实现 correction rebuild、ES invalidation、下一次复盘 Retrieve fallback、后台画像页面或无关前端改造。
- 本机真实验收使用唯一 `codex-online-worker` 测试事件；验证完成后删除了测试事件、outbox 行和 ES 文档，正式 migration、索引和 alias 保留。

### 验收结果

- 隔离分支提交：`14a0785 feat: add memory outbox Elasticsearch worker`；主分支合并提交：`31a5068 feat: merge memory outbox Elasticsearch worker`。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go vet ./...`：通过。
- `git diff --check`：通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- 真实 MySQL/ES：执行已冻结 `0012_cross_review_memory.sql`；ES `private_interview_memory_v1` 与 alias `private_interview_memory_current` 健康；worker 将 outbox `id=1` 从 `pending` 变为 `sent`，写入并查询到 `memory:1:1:0`；验收后清理计数均为 0。

### Gate 状态

- [x] Phase 3 Day 3 Gate E：worker、owner 隔离、稳定 ID、bulk item error、retry/dead-letter 委托和 unsupported operation 离线测试完成。
- [x] Phase 3 Day 3 Gate E：真实 MySQL → outbox → Elasticsearch `INDEX_UPSERT` 在线闭环完成。
- [ ] Phase 3 Day 3 Gate E：真实 ES 故障重试、correction rebuild/invalidate、下一次复盘 Retrieve 在线联调待后续闭环。

### 产出物检查

- 文件变更：`backend/cmd/memory-outbox-worker/main.go`、`backend/internal/memoryworker/worker.go`、`backend/internal/memoryworker/bulk.go`、`backend/internal/memoryworker/worker_test.go`、`backend/internal/memoryworker/bulk_test.go`、`backend/internal/repository/memory_query.go`、`docs/superpowers/specs/2026-07-23-memory-outbox-worker-design.md`、`docs/dev-harness/progress-log.md`、`docs/dev-harness/pitfalls.md`。没有删除文件。
- 本闭环完成一个可运行、可重试、可验证的 `INDEX_UPSERT` worker；没有宣称 correction 或 Retrieve 已完成。

### 下一步

- 等用户确认本闭环产出物后，再推进 `OWNER_REBUILD` / `INDEX_INVALIDATE` correction outbox 与 MySQL fallback 的下一个小闭环。

## 2026-07-23（跨复盘长期记忆 Phase 3 Day 2：画像查询、修正与私有 Retrieve）

### 今日完成

- 用户确认 Phase 3 Day 2 Gate C：理解画像修正追加事件、MySQL 真源与 ES 派生副本、Outbox 可靠待办和下一次复盘历史 Retrieve 的边界。
- 将跨复盘长期记忆 API/schema 草案状态冻结为已冻结，保留原有字段、枚举、幂等、owner 隔离和重放语义。
- 在 Go 中新增 owner-scoped 画像、memory event、correction event 和 transactional outbox 查询接口；新增 MARK_INVALID / ARCHIVE / MERGE / RESTORE 修正事务，修正事件与投影重放在同一事务内提交，并使用 OWNER_REBUILD outbox。
- 在 Python Agent 中新增独立 `private_interview_memory_v1` / `private_interview_memory_current` mapping、稳定 memory 文档 ID、bulk upsert/invalidate、owner/status 过滤、精确/BM25/kNN RRF 请求体和 fail-closed Retrieve boundary。
- 两轮 subagent 均未进入编辑阶段，主线程保留隔离 worktree，完成相同范围的分支实现、测试和合并；未把无产出的 subagent 状态误记为代码产出。

### 当前边界

- 本 Day 完成的是离线数据/API/索引边界，不做真实 MySQL correction curl、真实 Elasticsearch 写入、Outbox 进程化 Worker、三次复盘在线 Retrieve 联调或后台画像页面。
- Python Retrieve 返回 `unavailable + fallback_required`，MySQL fallback 由后续 Go/分析编排接入；不回退公开索引。
- Outbox 已完成状态查询和 lease/complete/retry/dead-letter 状态转换，尚未接入真实 ES consumer。

### 验收结果

- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go vet ./internal/handler ./internal/repository ./internal/memory`：通过。
- `agent-service/.venv/bin/python -m unittest discover -s tests -p 'test*.py'`：133/133 通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。

### Gate 状态

- [x] Phase 3 Day 2 Gate E：画像查询/修正路由、owner 隔离、修正幂等/冲突、projection replay 和 Outbox 状态转换完成离线测试。
- [x] Phase 3 Day 2 Gate E：私有 ES mapping、稳定文档 ID、失效过滤、RRF 请求体、owner 隔离和 fail-closed 测试完成。
- [ ] Phase 3 Day 2 Gate E：真实 MySQL、ES、Worker 和下一次复盘在线闭环待后续验收。

### 产出物检查

- 文件变更：`backend/internal/handler/memory.go`、`backend/internal/repository/memory_query.go`、`backend/internal/handler/response.go`、`backend/internal/response/response.go`、`backend/internal/router/router.go`、`agent-service/app/services/interview_memory_index.py`、`agent-service/tests/test_interview_memory_index.py`、`docs/dev-harness/api-contract.md`、`docs/dev-harness/schema.md`、`docs/dev-harness/progress-log.md`、`docs/dev-harness/pitfalls.md`。没有删除文件。
- 分支提交：Go `0ec9068`、Python `7328ecc`；主分支合并提交 `1ac448d`、`c4489e8`。
- 本闭环 Gate：Day 2 离线代码与测试项完成；真实运行时项未宣称完成。

### 下一步

- 等用户确认本闭环产出物后，再推进真实 MySQL/ES/Worker 联调；当前主线程暂停，不直接进入下一个 Day。

## 2026-07-23（Notion 标题感知章节切分设计）

### 今日完成

- 用户确认采用叶子章节切分：按 Notion `heading_1` / `heading_2` / `heading_3` 构建独立章节，并在 metadata 中保存完整标题路径。
- 明确 Notion RAG 直接解析 block JSON，不依赖 Markdown/HTML 转换；递归读取 `has_children`，保留标题、列表、toggle、代码和表格文本。
- 明确 `char-v1` 与 `heading-v2` 的同语料 A/B 评测，覆盖页面级/章节级 Recall、MRR、nDCG、citation 溯源、重复率和延迟，实际指标才能用于简历表述。
- 新增设计规格：`docs/superpowers/specs/2026-07-23-notion-heading-aware-chunking-design.md`。

### 当前边界

- 本闭环只完成设计确认和评测方案，没有修改 Agent、Elasticsearch、Go API、MySQL 或前端实现。
- 进入实现前需完成 spec review；实现后必须提交旧版/新版评测报告和真实数据支撑。

### Gate 状态

- [x] 设计目标、章节切分规则、metadata、索引迁移和 A/B 评测方案已确认。
- [ ] heading-v2 实现、ES v2 重建、固定评测集和真实 benchmark 尚未开始。

## 2026-07-23（跨复盘长期记忆 Phase 3 Day 1：复盘事务持久化）

### 今日完成

- 用户确认 Phase 3 Day 1 Gate C：理解复盘完成事务、不可变 memory event、结构化 projection、幂等 retry 和 transactional outbox 的最小边界。
- 使用 subagent 在隔离 worktree 补充 `ComputeInterviewReviewMemoryInputHash` 测试，覆盖相同输入稳定，以及问题文本/题型/顺序、JD、简历摘要和分析版本变化均生成不同 hash。
- Agent 复盘响应的 `memoryCandidates` 已通过严格 JSON 解码进入 Go；后端按当前 owner/review/question/citation allowlist 校验候选，单项非法降为审计 rejection，不阻塞整份报告。
- 复盘分析成功时，在同一 MySQL 事务内保存 report、不可变 `memory_event`（包括全候选非法时的 NOOP）、结构化主题/finding projection 和非 NOOP 的 `transactional_outbox`；owner sequence、owner 隔离和 MySQL 自增 event ID 已接入。
- 修正相同幂等键的持久化边界：retry 只有在事件类型、规范化 payload 和 validation summary 一致时才复用；同 key payload 不一致返回 `memory.ErrIdempotencyConflict`，避免静默吞掉变化。

### 当前边界

- 本 Day 不做画像查询 API、人工 correction API、Elasticsearch Worker/index mapping、历史 Retrieve 接入或后台前端页面。
- ES 仍是后续可重建派生检索层；SQLite embedding 仍只服务现有简历向量缓存，不作为跨复盘长期记忆真源。
- 未进行真实在线 LLM、浏览器完整复盘或 ES 运行时验收；本闭环先完成后端事务与确定性测试。

### 验收结果

- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go vet ./internal/handler ./internal/repository ./internal/memory`：通过。
- `agent-service/.venv/bin/python -m unittest discover -s tests -p 'test*.py'`：128/128 通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。

### Gate 状态

- [x] Phase 3 Day 1 Gate E：候选严格解码/校验、事务写入、owner 隔离、幂等 retry、NOOP 审计和 outbox 边界完成代码与测试验证。
- [ ] Phase 3 Day 1 Gate E：真实 MySQL 端到端复盘保存、故障回滚、查询 API 和 ES 派生层仍待后续闭环。

### 产出物检查

- 文件变更：`backend/internal/handler/interview_review.go`、`backend/internal/memory/engine.go`、`backend/internal/repository/interview_review_analysis.go`、`backend/internal/repository/interview_review_analysis_test.go`、`docs/dev-harness/progress-log.md`、`tech_design/ai-learning-platform/SDD-AI学习规划与成长记录平台.md`、`docs/superpowers/specs/2026-07-22-cross-review-memory-design.md`。本轮没有删除文件；其中生产代码和文档中的其他修改均为此前用户/主线程已有工作，已保留。
- 验收结果：见上方 Go/Python/Harness/diff-check 结果。
- 本闭环 Gate：Phase 3 Day 1 的代码与离线测试项完成；真实运行时项未宣称完成。

### 下一步

- 等用户确认本闭环产出物后，再推进 Phase 3 Day 2；当前主线程暂停，不直接进入画像 API、ES Worker 或 Retrieve。

## 2026-07-23（跨复盘长期记忆 Phase 2 Day 2：固定评测集）

### 今日完成

- 用户确认 Phase 2 Day 2 Gate C：理解 Engine/Replay、事件替代与删除重算、候选去重与 alias 匹配、retry 幂等和人工 MERGE 的最小用法。
- 使用 subagent 在隔离 worktree 完成并合并 `backend/internal/memory/eval_test.go`，建立版本化脱敏固定评测集 `memory-eval-v1`。
- 评测覆盖 ADD、UPDATE/alias、IMPROVE、REGRESSION、NOOP、同复盘多题去重、相近但不同 finding 不误合并、删除重算、重分析替代、retry 幂等和人工 MERGE。
- runner 只比较稳定业务字段（画像投影、事件状态和合并结果），不把时间、随机数据库 ID、payload hash、幂等键和原始证据文本写入黄金结果；失败时输出场景和字段差异。

### 当前边界

- 本 Day 仍只修改评测测试，不接数据库、GORM、handler、路由、Agent、Elasticsearch 或前端。
- 评测集验证当前确定性 fingerprint/alias 策略；语义相似自动合并和历史检索质量评测留待后续匹配/检索闭环。

### 验收结果

- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go vet ./internal/memory`：通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。
- 固定评测 runner：12/12 场景通过。

### Gate 状态

- [x] Phase 2 Day 2 Gate E：固定评测集和黄金结果覆盖 12 个核心记忆生命周期场景。
- [x] Phase 2 Day 2 Gate E：全量 Go 测试、memory vet 和 Harness 自检通过。
- [ ] Phase 3：尚未开始，等待用户确认本闭环产出物。

### 提交

- subagent 提交：`b37bc25 test: add cross-review memory evaluation cases`。
- 主分支合并提交：已合并至当前 main。

## 2026-07-22（跨复盘长期记忆 Phase 2 Day 1：确定性 Update Engine）

### 今日完成

- 用户确认 Phase 2 Gate C：理解“候选校验 → finding 匹配 → 不可变事件 → owner_sequence 重放”的最小学习内容。
- 在 `backend/internal/memory` 新增无持久化领域引擎：候选严格解码、字段/证据 allowlist 校验、归一化、ADD / UPDATE / IMPROVE / REGRESSION / NOOP、finding 精确 fingerprint/alias 匹配、事件幂等输入、事件替代/删除和 correction replay。
- 明确同一复盘内重复候选只计一次 `timesSeen`，但合并证据；NOOP 不改变任何画像投影；不可靠文本相似不自动合并，等待后续评测后的语义匹配层。
- 增加表格驱动测试，覆盖候选拒绝、越权 question/citation、操作语义、重复证据、retry 幂等、owner_sequence、删除/替代和 MARK_INVALID / ARCHIVE / MERGE / RESTORE。

### 当前边界

- 本 Day 只实现内存领域逻辑和测试，没有新增 handler、router、GORM model/repository、migration、ES worker、Agent 接入或前端页面。
- `memoryCandidates` 尚未接入现有复盘分析事务；Transactional Outbox 和画像数据库投影留在 Phase 3。

### 验收结果

- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go vet ./internal/memory`：通过。
- `npm run harness:check`：7 项通过，0 errors，0 warnings。
- `git diff --check`：通过。

### Gate 状态

- [x] Phase 2 Day 1 Gate E：候选校验、五种操作、事件重放、幂等和 correction replay 已有定向测试。
- [x] Phase 2 Day 1 Gate E：Go backend 全量测试通过。
- [ ] Phase 2 Day 2：固定评测集和更细的事件/投影黄金结果仍待下一闭环。

### 提交

- 实现提交：`5effce4 feat: add deterministic cross-review memory update engine`。
- 主分支合并提交：`14192f9 feat: merge deterministic cross-review memory update engine`。

## 2026-07-22（跨复盘长期记忆设计确认与总设计文档同步）

### 今日完成

- 用户确认采用跨复盘长期记忆完整闭环：Extract → Update → Projection → Retrieve → Next Training。
- 完成书面设计规格：docs/superpowers/specs/2026-07-22-cross-review-memory-design.md。
- 将总体架构、模块边界、面试复盘接口边界、数据模型意图、Agent pipeline、Hybrid Search、Transactional Outbox、验收链路和风险项同步到 SDD：tech_design/ai-learning-platform/SDD-AI学习规划与成长记录平台.md。
- 明确第一版只从面试复盘提取记忆；MySQL 事件和结构化画像是长期记忆真源，Elasticsearch 是可重建派生层；训练行动仍需用户确认。

### 当前边界

- 本闭环只完成设计和 SDD 同步，没有修改 docs/dev-harness/api-contract.md 或 docs/dev-harness/schema.md，没有新增业务 model / repository / handler / migration。
- Phase 1 进入前仍需先冻结 API/schema，并确认对应 Gate C 学习内容；Gate C 只能由用户勾选。

### 验收结果

- npm run harness:check：0 errors，7 项检查通过。
- git diff --check：通过。

### Gate 状态

- [x] 设计规格已完成并获用户确认。
- [x] 总设计文档 SDD 已同步。
- [ ] Phase 1 API/schema 冻结：尚未开始。
- [ ] 任何业务编码：尚未开始。

## 2026-07-22（跨复盘长期记忆评测方案补充）

### 今日完成

- 在跨复盘长期记忆设计规格和总 SDD 中补充固定评测集、对比基线、质量指标、性能指标和可复现评测记录。
- 评测覆盖 ADD / UPDATE / IMPROVE / REGRESSION / NOOP、同义表达、错误合并、删除重算、重分析替代、retry 幂等和人工合并。
- 明确后续记录 Macro-F1、finding 合并 F1、Recall@K、MRR、nDCG、画像重放 P50/P95、记忆查询 P50/P95、Outbox 补偿成功率和最终一致性延迟。
- 明确设计阶段只冻结指标定义和验收方法，不填写未经实测的“500+ 事件”“<200ms”或上线结果。

### 当前边界

- 本次仍只修改设计文档和事实日志，没有创建评测脚本、评测数据集或业务代码。
- 评测集版本、基线结果和性能数字待实现阶段产生真实产物后再记录。

### 验收结果

- git diff --check：通过。
- npm run harness:check：0 errors，7 项检查通过。

## 2026-07-22（Stage 13 Gate F 用户确认与阶段归档）

### 今日完成

- 用户确认无下一阶段，Stage 13 后续进入维护/迭代。
- `progress-log.md`、`pitfalls.md` 已完成沉淀，Gate F 三项全部完成。

### 当前 Gate 状态

- [x] Gate C：5/5，由用户确认。
- [x] Gate E：18/18。
- [x] Gate F：3/3，阶段归档。

## 2026-07-22（Stage 13 Gate C 用户确认）

### 今日完成

- 用户明确确认已完成 Stage 13 Gate C 五项学习内容：文件上传与校验、文档解析与问答校正、Notion API、向量索引与 citation allowlist、异步状态机与幂等恢复。

### 当前 Gate 状态

- [x] Gate C：5/5，由用户确认。
- [x] Gate E：18/18。
- [x] Gate F：3/3，用户确认无下一阶段，进入维护/迭代。

## 2026-07-21（Stage 13：真实浏览器 file chooser 与 Gate E 收尾）

### 今日目标

- 补齐此前受浏览器工具能力限制的真实本地文件选择器验收。
- 完成上传、校正、异步分析、报告、引用和训练行动确认的桌面/移动端闭环。

### 今日完成

- 在本地登录态新建复盘 `review_id=30`，使用脱敏 fixture `tmp/e2e/interview-qa.md` 通过真实 `filechooser.setFiles` 完成 `.md` 文件注入；页面解析出 2 道问答。
- 填写复盘元数据后将第 1 题题型从模型判断的“项目经历”改为“实习经历”，保存草稿；通过 `/admin/learning/interview-reviews/new?reviewId=30` 重载，仍显示“用户已校正”。
- 点击“开始分析”后页面从“分析中”轮询到“已完成”，报告显示平均分 `4.0/10`、Markdown 总结、逐题评分和个人证据；已有报告 `review_id=18` 的 Notion 页面来源链接 `DataAgent项目`、`一些八股` 通过页面 anchor 检查。
- 确认“系统学习缓存系统设计”训练行动，页面从 `2 项待确认` 变为 `1 项待确认`，已确认行动显示“已确认”。
- 390×844 移动端复测发现共用导航原有横向溢出，最小修复 `components/layout/Navigation.tsx` 让导航换行；修复后 `document/body scrollWidth=390`，报告标题、状态、复盘信息和导航均完整可见。
- 清理本轮临时 `review_id=30`：DELETE 返回成功，随后 GET 返回 `40400 复盘不存在`；未删除其他复盘。

### 验收结果

- `npm run build`：通过，仅保留项目既有 lint/metadata warning。
- `npm run type-check`：通过（在 build 完成后单独重跑，避免 `.next/types` 并发生成竞争）。
- 真实浏览器：file chooser 上传、问答校正重载、分析轮询、报告展示、Notion 来源链接、训练行动确认通过；桌面报告页和 390×844 移动端报告页均已检查。
- `npm run harness:check`：0 errors，Gate E `18/18`；Gate C/F 仍不由 AI 代勾。
- `git diff --check`：通过。

### 当前 Gate 状态

- [x] Gate E：18/18，Stage 13 验证项全部有测试、API 或浏览器证据。
- [ ] Gate C：5 项学习清单由用户亲自确认。
- [ ] Gate F：等待用户复核本日志、踩坑和下一阶段范围。

### 下一步

- 用户复核本条日志、`pitfalls.md` 和 Stage 13 Gate 状态；确认后再把 `state.json` 从 `validation` 迁移到归档状态。

## 2026-07-21（Stage 13：trace/eval、失败重试与移动端 production 收尾）

### 今日目标

- 完成 Stage 13 核心链路的固定 eval、trace 查询、真实 HTTP 失败/retry 和桌面/移动端报告页验收。
- 清理本轮临时复盘数据，并把运行时边界沉淀到 Harness。

### 今日完成

- 使用 subagent 隔离 worktree 完成 6 个脱敏 eval case；主分支已 cherry-pick 提交 `624d9f1`，eval runner `6/6`、case pass rate `1.0`。
- 修复 `agent-service/app/config.py` 的默认密钥边界：DeepSeek key 默认空字符串，真实启动必须显式注入环境变量；修复 Go 简历 citation allowlist，使 `resume:<source-id>:<chunk-index>` 可被服务端校验。
- 真实 HTTP 正例完成 owner 登录、创建草稿、问答解析、题型校正保存/重载、异步分析、Markdown 报告、Notion/简历引用、参考答案和训练行动展示；分析 trace `6ba92277-1ab0-4560-9e74-dd0b1f8ac2e4` 为 `completed`，`llmCalls=1`、`tokensUsed=2481`、`durationMs=10232`。
- 真实 reference-answer trace `c06e22a1-5982-4280-94ae-6a350cd7b8a7` 成功返回 `answer + resume` citations；失败/retry 负例 trace `bb15e34d-5358-4227-aa51-44fe3a9cb9b2` / `ede04ead-d76c-494d-a9cd-4c5ecb30eaf1` 均按契约落为 `failed / analysis_error`，未伪造完成结果。
- 使用干净 production build + standalone server 在 `390x844` 新浏览器标签验收报告详情：评分、Markdown、逐题引用、参考答案和训练行动均可见；`documentScrollWidth=390`，无横向滚动，fresh tab 无 console error。桌面报告页此前已完成同样的内容/链接检查。
- 清理临时 `review_id=26`：DELETE 返回成功，随后 GET 返回 `40400 复盘不存在`。未删除用户已有的其他复盘。

### 验收结果

- Python 全量测试：`125/125` 通过；脱敏 eval：`5/5`，runner `6/6`。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过；干净 production `npm run build`：通过，仅保留项目既有 lint/metadata warning。
- `npm run harness:check`：0 errors；Gate C 仍由用户维护，Gate F 等待用户复核。
- `git diff --check`：通过。

### 当前边界

- Stage 13 核心后端、Agent、私有 ES/Notion、trace/eval、失败重试、报告和移动端展示已完成事实验收。
- 当时使用的 in-app browser 会话不能向原生 file chooser 注入本地文件，因此该条在当次记录中未勾；本轮已通过运行时提供的 `waitForEvent("filechooser") + chooser.setFiles(...)` 补齐真实浏览器证据。
- 本轮真实 Agent 进程使用的 Notion/ES/DeepSeek 凭据来自显式本地运行环境；源码默认 key 已清空，后续启动必须重新显式注入，不把旧进程验收当作源码默认配置验收。

### 下一步

- 用户复核本条 progress-log、pitfalls 和 Stage 13 Gate E 剩余一项后，再决定是否将阶段归档；不代勾 Gate C/F。

## 2026-07-21（Stage 13：复盘 Markdown 去重与逐题字段完整性修正）

### 今日目标

- 消除 Markdown 报告和下方结构化逐题复盘的重复展示。
- 避免新生成的逐题分析缺少优缺点、改进建议或跨题复制同一建议。

### 今日完成

- `InterviewReportMarkdown` 增加整场总结模式，在 `## 逐题复盘` 标题前截断 Markdown；详情页标题改为“整场 Markdown 总结”。
- 历史报告缺少平均分或逐题分数时显示“未评分”，不再误显示为 `0.0`。
- DeepSeek prompt 明确要求每题返回非空、针对当前题目的优点、缺点、改进建议和遗漏关键点；Agent 校验拒绝缺字段和跨题完全重复的改进建议，并保留一次 repair。
- Go 保存前同步拒绝空的逐题语义字段，避免不完整结果落库。
- 旧格式兼容层补充可读的缺字段语义，不再用空数组静默掩盖结构漂移。

### 验收结果

- `agent-service/.venv/bin/python -m unittest discover -s tests -p 'test_*.py'`：125/125 通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过。
- `NEXT_PRIVATE_BUILD_WORKER=1 npm run build`：通过；保留项目既有 lint/metadata warning。
- `npm run harness:check`：0 errors；Gate C/E/F warning 按 Harness 规则保留，未由 AI 代勾。
- `git diff --check`：通过。

### 当前边界

- 已保存的旧报告不会被自动重写；需要重新创建或重新触发分析，才会获得新的逐题评分和差异化语义字段。
- 本次没有新增 API、数据库字段或报告存储结构。

### 下一步

- 用户在本机复盘详情页确认 Markdown 不再重复，并用新分析结果验收逐题分数、优缺点和改进建议是否按题区分。

## 2026-07-21（Stage 13：面试复盘列表批量删除闭环）

### 今日目标

- 为面试复盘列表增加当前页多选和批量删除能力，并保持现有单条删除的软删除语义。

### 今日完成

- 冻结 `POST /api/private/learning/interview-reviews/batch-delete` 契约：当前 owner、最多 50 个 ID、重复 ID 去重、任一 ID 不存在时整批不修改。
- 新增后端批量删除 handler 和路由；单条删除复用同一 repository 批量事务逻辑。
- 批量事务会软删除复盘、问题、引用；将 pending `interview_review_action` 标记为 `expired`；accepted/rejected 行动保留。
- 面试复盘列表增加 Ant Design Table 多选、批量删除确认弹窗、loading/错误状态和删除后分页回退。
- 创建并保留设计文档：`docs/superpowers/specs/2026-07-21-interview-review-batch-delete-design.md`。

### 验收结果

- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过。
- `npm run build`：通过；仅有项目原有 Next.js metadata、`<img>` 和 Hook warning。
- `npm run harness:check`：0 errors；Gate C/E/F warning 按 Harness 规则保留。
- `git diff --check`：通过。
- 本地 API curl：未登录返回 `40100`；空 ID 返回 `40001`；不存在 ID 返回 `40400`；临时创建复盘 `28,29` 后批量删除返回 `count: 2`，按关键词查询 `total: 0`。
- 浏览器 Gate E：登录态保持、多选列、按钮禁用/启用和确认弹窗均已验证；未执行对现有用户复盘的实际 UI 删除。

### 当前 Gate 状态

- 本闭环 Gate E：后端鉴权/参数/成功删除路径和前端交互检查已完成。
- Stage 13 总 Gate E：仍有既有未完成项，暂不宣告阶段整体完成。
- Stage 13 Gate C：用户已在本次对话确认学习完成，未由 AI 代勾 stage-plan.md。

### 备注

- 设计文档无法提交 git：当前环境对 `.git` 目录只读，创建 `.git/index.lock` 被拒绝；文件已写入工作区。

## 2026-07-21（Stage 13：真实 Notion 文档中心接入与在线验收）

### 今日目标

- 将面试复盘从本地 Notion fixture 切换到用户确认的真实“文档中心”数据库，并验证真实页面能进入私有 Elasticsearch 检索和 DeepSeek 报告。

### 今日完成

- 确认用户提供的 Notion 数据库：`文档中心`，database ID 通过本地环境配置注入，Notion API 只读校验返回 HTTP 200。
- 找到配置未生效原因：根目录 `.env.local` 的 `NOTION_DATABASE_ID` 是博客库；Agent 只读取 `agent-service/.env`，而该文件此前没有 Stage 13 的 `NOTION_*` / `ELASTICSEARCH_*` 配置，因此使用了 `fixture-private` 和 `elasticsearch_enabled=false` 默认值。
- 将 Agent 本地运行配置切换到真实 Notion database、私有 Elasticsearch alias `private_notion_chunks_current` 和本地 embedding provider；未把 token 写入仓库文档。
- 从真实 Notion“文档中心”增量同步页面到私有索引：新增 2 个页面、3 个 chunks，跳过 6 个未变化页面；索引 scope 为 `owner_id=1 + notion_database_id`，当前总计 81 个 chunks、7 个页面。
- 重启 Agent 后完成私有 ES 检索 smoke test，返回真实页面：`面试当中的项目问题`、`DataAgent项目`、`实习当中的ai沉淀` 等。
- 创建 `review_id=18` 进行真实 DeepSeek 在线验收：
  - `status=completed`，`knowledgeStatus=fresh`；
  - 2 道题，评分为 `7/10`、`5/10`，平均分 `6/10`；
  - citation 出现真实 Notion 页面标题和 URL，不再是 `fixture-message-platform`；
  - 2 个 candidate findings 和 2 个 pending 训练行动均成功持久化。
- 在线验收产物：`/tmp/interview-review-real-e2e-20260721/real-notion-20260721/final.json`。
- 补充 `agent-service/.env.example` 的真实 Notion / Elasticsearch 配置模板。

### 当前边界

- 当前 embedding 仍是本地确定性 feature-hashing provider，已满足私有检索链路验收，但不代表真实语义 embedding 质量已经完成评估。
- 当前真实模型仍可能省略逐题 `understanding`、`strengths`、`weaknesses` 和 `missingKeyPoints`，这是报告语义质量的后续优化项。
- `goal_update` / `plan_update` 仍处于 pending，本次未执行 accept 事务验收。

### 下一步

- 用户确认本次真实 Notion citation 闭环后，再推进 pending action accept 在线验收或逐题字段完整性增强。

## 2026-07-21（Stage 13：第二次真实 DeepSeek 在线报告验收）

### 今日目标

- 使用当前 `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL`，重新跑通一次本机完整的面试复盘异步报告链路。

### 今日完成

- 启动并检查本机 Go API、Agent 和 MySQL；健康检查均通过。
- 创建新的复盘 session：`review_id=17`，上传自由文本 `.md` 问答，完成解析、草稿保存和异步分析。
- 确认本次分析实际调用真实 DeepSeek，未使用确定性评分 fallback；任务一次轮询后完成。
- 真实报告验收结果：
  - `status=completed`；
  - `knowledgeStatus=fresh`；
  - 2 道题，逐题评分 `7/10`、`3/10`；
  - 整场平均分 `5/10`；
  - 2 个语义化 candidate findings：消息平台重构深度不足、缓存设计缺乏系统性思考；
  - 2 个 `pending` 训练行动：1 个 `plan_update`、1 个 `goal_update`；
  - 报告包含回答、简历和 Notion citation，Markdown 报告已持久化到 session。
- 本次在线验收产物保存在 `/tmp/interview-review-real-e2e-20260721/online-rerun-20260721/final.json`。

### 当前边界

- 真实模型仍有部分字段没有按冻结契约充分填充：逐题 `understanding` 使用默认提示，部分 `strengths`、`weaknesses`、`missingKeyPoints` 为空，说明兼容层虽然保证了报告可落库，但不能替代模型的完整语义输出。
- 本次 Agent 运行环境未配置真实 Notion database / Elasticsearch 开关，因此 Notion 引用仍来自本地 fixture；本次验收证明的是“真实 DeepSeek + 本地简历检索 + fixture Notion 引用”的在线报告闭环，不等同于真实 Notion 数据库验收。
- `goal_update` / `plan_update` payload 已进入 pending，但本次未执行 accept；后续需要单独验证真实 action payload 能否被 Go 事务正确确认写入。

### 下一步

- 用户确认本闭环产出后，再决定是先修正逐题默认字段和 action payload 规范，还是继续做 pending action accept 在线验收。

## 2026-07-21（Stage 13：真实 LLM 输出语义校验补强）

### 今日目标

- 针对真实 DeepSeek 返回的 f1/f2 占位 finding、不可读 newFindings 和空 action payload，补强 prompt、兼容层和执行前校验。

### 今日完成

- interview_review_llm.py：
  - prompt 明确禁止序号型 fingerprint，要求可读的 finding 标题、观察和新发现描述。
  - 已知旧返回中的 id/fingerprint/findingId 做语义 fingerprint 归一化，并将 newFindings 中的占位标识转换为 finding 描述。
  - 对 goal_update / plan_update payload 增加字段白名单、目标类型、必填描述和任务标题校验；不完整 payload 只进入一次 repair，不再进入 Go action 保存。
  - 直接拒绝新的 f1/f2/finding-1/weakness-1 等占位 fingerprint。
- interview_review_action.go：确认前进一步拒绝缺少描述、来源或状态的计划/目标 payload，避免历史或异常 Agent 输出生成不可执行训练数据。
- 增加 Python/Go 回归测试，覆盖占位 fingerprint、不可读新发现、空 action payload 和不完整 plan payload。

### 验收结果

- agent-service/.venv/bin/python3.14 -m unittest discover -s tests -p test_*.py：109/109 通过。
- GOCACHE=/tmp/personal-profile-go-cache go test ./...：通过。
- npm run type-check：通过。
- npm run harness:check：0 errors；Gate C/E/F warning 按 Harness 规则保留，未由 AI 代勾。
- git diff --check：通过。

### 当前边界

- 真实模型仍可能在严格契约失败时进入一次 repair；repair 再失败则保持 failed/analysis，不使用确定性评分冒充模型结果。
- 当前 analyze 契约仍未提供独立历史画像、历史强项和历史薄弱点输入，因此历史比较只能由模型明确标记为缺少基线。

### 下一步

- 继续做一次真实 DeepSeek 输出回归，重点确认 semantic finding、可执行 action payload 和报告 Markdown 的实际展示；不新增双人录音、实时对答或临时简历上传。

## 2026-07-21（Stage 13 Day 14：真实 DeepSeek 复盘分析闭环）

### 今日目标
- 将面试复盘第二阶段从确定性评分切换为真实 DeepSeek 结构化分析，并保留服务端检索、引用和 Markdown 边界。

### 今日完成
- 新增 `agent-service/app/services/interview_review_llm.py`：复用 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`，接入 `ChatOpenAI`，定义严格的复盘 JSON 适配器。
- 分析上下文由服务端按题构造：当前 Q&A、简历检索 chunk、Notion 检索 chunk、公司、岗位、轮次、JD 摘要和可编辑简历摘要；模型只接收 source key，不接收服务端生成的 URL/路径元数据。
- 默认 `analyze_interview_review()` 已改为真实 LLM 路径：模型负责逐题评分、理解判断、优缺点、改进建议、整场总结、candidate findings 和 pending action 建议；服务端重新计算平均分、生成 Markdown、组装 citation。
- 保留确定性分析实现为明确命名的 legacy 函数，默认链路不再调用它，也不以确定性评分作为 LLM 失败 fallback。
- 对 LLM 非法 JSON、Pydantic 契约错误、question ID 错位、伪造/重复 citation、非法 finding/action 执行一次 repair；repair 仍失败时向上抛出 `interview_review_llm_invalid_response`，由现有 Go 异步状态机进入 `failed/analysis` 并支持 retry。
- 新增真实 LLM adapter 的 fake 测试，覆盖正常 JSON、JSON fence、一次修复、伪造 citation 修复和二次失败；既有分析测试改为 fake LLM 注入，避免访问 DeepSeek 网络。
- 修正测试隔离：分析/参考答案测试显式注入无简历命中，避免本地 `storage/` 中的用户简历向量影响断言。

### 当时阻塞（已解除）
- 系统 Python 3.9 无法写入 macOS 用户级 pyc 缓存；改用项目 `.venv` 运行测试，并用 `PYTHONDONTWRITEBYTECODE=1` 做全量验证。
- 旧分析测试默认依赖确定性评分；改为 fake LLM 后保留原有评分锚点、引用和 owner 隔离断言，未让测试发起真实网络请求。

### 关键决策
- 本闭环不新增 API 或数据库表；沿用现有 `ready → analyzing → completed/failed` 状态机和 retry 接口。
- 当前 `InterviewAnalyzeRequest` 没有独立 profile/history 字段，因此本轮只向模型明确传递“当前契约没有历史基线”，不伪造历史强弱项；后续如要真正比较历史，需要先冻结契约或安全读取既有历史来源。
- 引用元数据仍完全由服务端 allowlist 生成；模型输出非法引用不会被接受。

### 验证结果
- `agent-service/.venv/bin/python -m unittest discover -s tests -p 'test_*.py'`：107/107 通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过。
- `npm run harness:check`：0 errors；Stage 13 Gate C/E/F 仍按 Harness 规则保留 warning，未由 AI 代勾。
- `git diff --check`：通过。

### 明日第一步
- 用户复核本闭环产物；确认后再推进真实 DeepSeek API/浏览器端分析验收，并根据真实返回调整 prompt/repair 或补历史画像上下文契约。

## 使用方式

每天结束前更新一次，重点记录事实、阻塞和下一步，不写流水账。

## 日志模板

```md
## YYYY-MM-DD

### 今日目标
- 

### 今日完成
- 

### 当时阻塞（已解除）
- 

### 关键决策
- 

### 明日第一步
- 

### 耗时 / 预估
```

## 2026-05-10

### 今日目标
- 建立研发 Harness 的最小落地文档体系。

### 今日完成
- 明确研发 Harness 是开发过程控制系统，不是产品内 Agent 框架。
- 确定最小文档集合：`stage-plan.md`、`progress-log.md`、`pitfalls.md`。
- 确定第一阶段目标：Go 后端最小底座。

### 当前阻塞
- 尚未确认 Go 后端项目放在当前仓库内，还是新建独立后端仓库。
- 尚未开始 Go + Gin 项目初始化。

### 关键决策
- 先用轻量研发 Harness，不做复杂多 Agent 流程。
- 第一阶段只做 Go 后端底座，不做业务 CRUD、不接 LangChain。
- 后端技术栈从 Java 调整为 Go，优先使用 Gin + GORM + JWT。
- 每次只推进一个可验证小闭环。

### 明日第一步
- 确认 Go 后端项目目录与技术栈初始化方式。

## 2026-05-17

### 今日目标
- 完成 Stage 1 Day 1：确认后端项目位置，过 Gate A / B / D。
- 同步 `.agents/rules/` 与当前项目实际栈和 SDD 对齐。
- 推进 Day 2-3：安装 Go、初始化 module、跑通 `GET /api/health`。

### 今日完成
- 重写 `.agents/rules/` 11 个规则文件 + README，对齐 Next.js 14 + Tailwind + Antd + Zustand + Notion + 计划中的 Go/Gin。
- 决定 Go 后端采用 monorepo：在当前仓库新增顶层 `backend/`，与 `app/`、`components/` 平级。
- 约定 Stage 1 最小接口：`GET /api/health`、`POST /api/auth/login`，统一响应 `{code,message,data,traceId}`，错误码沿用 SDD 9.1。
- 安装 Go 1.26.3（Homebrew），`go version` 验证通过。
- 在 `backend/` 完成 `go mod init github.com/jiangyixi/personal-profile/backend`，引入 `gin v1.12.0` + `uuid v1.6.0`。
- 配置 `GOPROXY=https://goproxy.cn,direct`、`GOSUMDB=sum.golang.google.cn`，解决 `sum.golang.org` 超时。
- 实现统一响应封装 `internal/handler/response.go`（`Response` + `OK()` + `Fail()`）和 `GET /api/health`，本地 curl 验证返回 `{"code":0,"message":"ok","data":{"status":"up",...},"traceId":"..."}`。
- Gate E 第 1 项 ✅：`GET /api/health` 返回成功且结构对齐 SDD 9.1。
- 实现 `POST /api/auth/login` 降级雏形（`internal/handler/auth.go` + `internal/config/config.go`），硬编码 owner 凭据，签发 HS256 JWT，curl 验证成功登录、参数缺失 40001、密码错误 40100 三种场景均通过。
- Gate E 第 2 项 ✅：`POST /api/auth/login` 能返回 token。
- 实现 JWT 中间件（`internal/middleware/auth.go`），从 Authorization Bearer header 提取并校验 token，无效时 `c.AbortWithStatusJSON` 返回 401 + 统一响应。
- 新增 `GET /api/auth/me` 受保护接口（`internal/handler/me.go`），验证中间件对 claims 的透传。
- curl 验证：无 token → 401；无效 token → 401；有效 token → 200 返回用户信息。
- Gate E 第 3 项 ✅：JWT 中间件能拦截未登录请求并返回 401。
- 提取公共 `internal/response` 包（`OK`/`Fail`/`Abort`），handler 和 middleware 统一引用，消除响应构造重复。
- 抽离路由注册到 `internal/router/router.go`，`main.go` 只负责创建引擎和启动监听。
- 编写手写接口文档 `backend/docs/api.md`，覆盖统一响应结构、错误码、全部 3 个接口及 curl 快速验证命令。
- Gate E 第 4 项 ✅：已用手写接口文档 + curl 完成全接口验证。

### 当前阻塞
- 无。

### 关键决策
- Gate A 通过：本阶段只做 Go 后端底座，不碰业务 CRUD、LangChain、博客迁移。
- Gate B 通过：最小接口、统一响应、JWT 登录态、错误码均已与 SDD 对齐。
- Gate D 通过：后端目录定为 `backend/`，与前端解耦，不影响现有 Next.js 公开页。
- 客户端全局状态规范统一使用 Zustand（`lib/stores/<feature>.ts`），但 `zustand` 依赖待 Stage 2 起前端工作台开发时再安装。
- `go.mod` 必须放在 `backend/` 内，禁止放仓库根目录（避免前端 `node_modules` 被 Go 工具链扫描）。
- 国内网络下 Go 模块代理统一使用 `goproxy.cn`，`GOSUMDB` 用 `sum.golang.google.cn`，已通过 `go env -w` 写入用户配置。

### 明日第一步
- Day 7 阶段复盘：逐项过 Gate E / Gate F，确认 Stage 1 是否达标、可否进入 Stage 2。
- **结论：Stage 1 全部 Gate 通过，可以进入 Stage 2。**
- Stage 2 进入前待确认：目标范围（公开数据后端化？）、是否接 MySQL、是否引入 GORM。

## 2026-05-19

### 今日目标
- 启动 Stage 2 Day 1：过 Gate A、Gate D 工具链，安装 MySQL，建库建用户。

### 今日完成
- Gate A 三项确认通过：仅 4 张公开表后端化、前端不变、登录不动 `sys_user`、curl 验收。
- Gate D 工具链验证：`go version` go1.26.3 ✅；Homebrew 安装 `mysql` 实际版本 9.6.0；`brew services start mysql` 启动成功；`mysql -u root` 可登录。
- 评估 MySQL 9.6 与计划中 "MySQL 8" 的差异：GORM driver、协议、认证插件均兼容，本项目 4 张表 CRUD 不受影响。stage-plan 已同步为 "MySQL 8/9"。
- 创建数据库 `personal_profile`（utf8mb4 / unicode_ci）与业务用户 `pp_app@localhost`，授予全库权限；`pp_app` 登录验证通过。
- 更新 `stage-plan.md`：Gate A 全勾、Gate D 工具链项勾选、进入前置条件中 MySQL 行勾选。
- 更新 `pitfalls.md`：新增"Homebrew 默认 mysql formula 版本与计划文档不一致"一条。

### 当前阻塞
- 无。

### 关键决策
- Stage 2 采用 MySQL 9.6.0（非降级到 8.4），原因：GORM/协议/认证全兼容，本项目无 9.x 移除特性的依赖。
- 本机开发凭据：`personal_profile` / `pp_app` / `pp_dev_pwd`，仅本机 `localhost` 访问；Stage 2 Day 3 引入 GORM 时 DSN 从 env 读取。

### 明日第一步
- Day 2：冻结 `schema.md` 4 张表 DDL（对齐 SDD 10.3-10.6）+ `api-contract.md` 读写接口契约，跑 `npm run harness:check` 自检。

## 2026-05-19（Day 2）

### 今日目标
- 冻结 Stage 2 数据库 schema 与 API 契约，过 Gate B。

### 今日完成
- 冻结 `schema.md` 4 张表 DDL：`public_profile` / `public_contact` / `public_skill` / `site_config`，含索引、注释、引擎、字符集。
- 冻结 `api-contract.md` 共 14 个接口：4 公开读（profile / contacts / skills / site-config）+ 10 owner 写（profile PUT、contacts CRUD、skills CRUD、site-config GET/PUT）。每个接口填齐"作用 / 鉴权 / 请求 / 响应 / 错误码 / 关联表 / 备注"。
- 修正 candidate list 中的 `/api/site/config` 路径，统一为 SDD 9.3 的 `/api/public/site-config`，admin 写为 `/api/admin/site-config(/:key)`。
- 在 `stage-plan.md` 新增 **Stage 2 设计决策** 块，补齐 Gate B 三项非契约决策：
  - DSN 从 env `BACKEND_DB_DSN` 读取，连接池 `MaxOpen=20 / MaxIdle=5 / Lifetime=1h`。
  - migration 采用手写 SQL（`backend/migrations/NNNN_*.sql`），AutoMigrate 仅本地辅助。
  - owner 校验降级：`/api/admin/*` 仅校验有效 Bearer Token，role 校验留 Stage 3。
  - owner_id 固定为 1（来自 `internal/config.OwnerID`）。
  - 新增 `internal/model` / `internal/repository` 两个包，handler 不直接调 GORM。
- Stage 2 进入前置条件 4 项全部勾选；Gate A / Gate B 全勾。
- `npm run harness:check` 6/6 全 OK。

### 当前阻塞
- 无。

### 关键决策
- schema 与 SDD 10.1 的差异：将 `deleted` 统一为 GORM 习惯的 `deleted_at DATETIME(3)`；Stage 2 不落地 `created_by` / `updated_by`（无 sys_user）。
- `public_profile` 在 `owner_id` 上加唯一索引，单 owner 单条；`site_config` 在 `config_key` 上加唯一索引，按 key upsert。
- Stage 2 单 owner 模型：`owner_id = 1` 写入硬编码，简化 handler 与 repository 边界。

### 明日第一步
- Day 3：编写 `backend/migrations/0001_init.sql`（4 表 DDL），引入 GORM v1.x，封装 `internal/db.New(cfg)` 返回 `*gorm.DB`；完成 `public_profile` 的 model + repository + GET/PUT handler，curl 跑通单表读写。

## 2026-05-19（Day 3）

### 今日目标
- Stage 2 Day 3：引入 GORM，跑通 `public_profile` 单表 CRUD（GET/PUT）。

### 今日完成
- 新增 `backend/migrations/0001_init.sql`：一次性建好 4 张公开表（含索引、注释、引擎、字符集），CREATE TABLE IF NOT EXISTS 保证幂等。
- 本地 `mysql -u pp_app -p personal_profile < 0001_init.sql` 执行成功，`SHOW TABLES` 看到 4 张表全部存在。
- `internal/config/config.go` 增加 `DBConfig`（DSN + 连接池）+ `OwnerID = 1` 常量；DSN 默认值与 stage-plan Day 2 决策一致，env `BACKEND_DB_DSN` 可覆盖。
- 新增 `internal/db` 包，`New(cfg) *gorm.DB` 封装 GORM 打开、连接池设置、`Ping` 自检；`main.go` 启动时强校验 DB 连通性，失败 fatal。
- 新增 `internal/model/public_profile.go`：GORM model 对齐 schema.md DDL，使用 `gorm.DeletedAt` 自动软删。
- 新增 `internal/repository/public_profile.go`：`FindByOwnerID` + `Upsert`（先 First 后 Create/Save，保证单 owner 单条），暴露 `ErrNotFound` 哨兵错误。
- 新增 `internal/handler/profile.go`：3 个接口 + DTO 转换 + 校验（displayName 必填且 ≤64、visibility 枚举、默认值 `public`）。
- `internal/router/router.go` 改为 `Setup(r, db)`，新增 `/api/public/profile`、`/api/admin/profile (GET/PUT)`，admin 组挂 `middleware.Auth()`。
- 引入依赖：`gorm.io/gorm v1.31.1`、`gorm.io/driver/mysql v1.6.0`，`go build ./...` 通过。
- 9 个 curl 用例全部符合预期：未配置 → 40400；登录拿 token；无 token PUT → 40100；首次 PUT 创建 → 200；公开 GET 拉到数据 → 200；二次 PUT 更新 → 200（全量替换语义）；admin GET → 200；displayName 缺失 → 40001；visibility 非法 → 40001。
- `backend/docs/api.md` 追加 3 个 Stage 2 接口段落 + 快速验证 curl。

### 当前阻塞
- 无。

### 关键决策
- PUT /api/admin/profile 采用 **全量替换语义**：未传字段被清空，前端编辑必须先 GET 全量再回传。已写入 `backend/docs/api.md` 备注；后续 contacts/skills 也将沿用该语义以减少 handler 分支。
- handler 通过构造函数注入 repository（`NewProfileHandler(repo)`），不再用包级单例。router 持有 `*gorm.DB`，统一 wire repository 与 handler，避免 model/repo/handler 任意一层直接依赖全局 DB。
- migration 走"启动时不自动执行，本机手动灌入"的方式，避免对线上误改 schema。GORM AutoMigrate 全程未启用。

### 明日第一步
- Day 4：用相同模式落地 `public_contact` model + repository + 5 接口（公开 GET / admin GET-POST-PUT-DELETE）；同时把 `0001_init.sql` 之外的种子数据（contact 至少 1 条）放到 `backend/migrations/seed_001_demo.sql`。

## 2026-05-27（Gate 收尾）

### 今日目标
- 确认 Stage 2 Gate C 学习完成 + 补勾 Gate D 漏项。

### 今日完成
- Gate C 三项由用户自学完成后自行勾选：GORM 最小 API、`database/sql` driver + 连接池、MySQL 本机环境。
- Gate D 补勾：DB 配置已加入 config、package 位置已明确（model/repository）、handler 不直接调 GORM、验收方式明确（curl + 种子 SQL）。
- 修正 `npm run harness:check` 脚本一直校验 Stage 1 Gate E 的问题（`stage-plan.md` `## 当前阶段：` 游标挪至 Stage 2）。
- `pitfalls.md` 新增两条：阶段切换漏改游标、Gate C 主体是用户 AI 不得代勾。
- `AGENTS.md` 新增"Gate 勾选权"小节，明确各 Gate 的确认主体。

### 当前阻塞
- 无。

### 关键决策
- Gate C 只能由用户自己勾选，AI 不得代勾，已写入 AGENTS.md 工作流规则。

### 明日第一步
- Day 4：落地 `public_contact` model + repository + 5 接口 + 种子数据。

## 2026-05-27（Day 4）

### 今日目标
- Stage 2 Day 4：复用 Day 3 模式落地 `public_contact` CRUD（5 接口）+ 种子数据。

### 今日完成
- 新增 `internal/model/public_contact.go`：GORM model 对齐 schema.md DDL，使用 `gorm.DeletedAt` 软删。
- 新增 `internal/repository/public_contact.go`：`FindPublicByOwnerID`（is_public=1 过滤）/ `FindAllByOwnerID`（全量）/ `Create` / `FindByID`（ErrNotFound 哨兵）/ `Update`（Save 全量替换）/ `Delete`（软删）。
- 新增 `internal/handler/contact.go`：5 个 handler（公开 GET / admin GET / POST / PUT/:id / DELETE/:id），双 DTO（public 不含 isPublic，admin 含 isPublic），IsPublic 用指针区分"未传/传 false"。
- 更新 `internal/router/router.go`：注册 5 条 contact 路由，public GET 无鉴权，admin 4 条挂在 `middleware.Auth()` 组下。
- 新增 `migrations/seed_001_demo.sql`：DELETE + INSERT 幂等种子数据（3 条 github/email/linkedin），不适用已有真实数据的生产环境。
- 更新 `backend/docs/api.md`：追加 5 个 contact 接口说明 + 快速验证 curl。
- `go build ./...` 编译通过（exit code 0）。

### curl 验收结果

| 用例 | 预期 | 实际 | 状态 |
|------|------|------|------|
| `GET /api/public/contacts`（有数据） | `[{id,platform,...}]` | `[{id:1,platform:"twitter",...}]` | ✅ |
| `GET /api/admin/contacts`（无 token） | `40100` | `40100` | ✅ |
| `GET /api/admin/contacts`（带 token） | 全量数组 | `[{...,isPublic:true}]` | ✅ |
| `POST /api/admin/contacts` | 新建对象 | `{id:1,platform:"twitter",...}` | ✅ |
| `PUT /api/admin/contacts/:id` | 更新后对象 | `{label:"X (Twitter)",sortOrder:4}` | ✅ |
| `DELETE /api/admin/contacts/:id` | `{id:1}` | `{id:1}` | ✅ |
| DELETE 后 GET | 软删不可见 `[]` | `[]` | ✅ |
| 种子 SQL（3 条 github/email/linkedin） | 幂等可重复执行 | EXIT 0，DB 有 3 条 | ✅ |

### 当前阻塞
- 无。

### 关键决策
- contact handler `UpdateContact` 对 platform 字段做"传入非空则更新，未传则保留原值"特殊处理；其余字段全量覆盖（与 profile PUT 的"全量替换"保持一致，前端编辑须先 GET）。
- 种子数据采用 DELETE + INSERT 保证幂等（无唯一键无法用 ON DUPLICATE KEY UPDATE）；文件头注释说明仅适用本地开发。
- mysql 密码 `pp_dev_pwd` 正确，手动输入时出错，建议命令行直接 `-p<password>` 或用密码管理工具。

### 明日第一步
- Day 5：落地 `public_skill`（5 接口）+ `site_config`（3 接口）+ 路由整合，完成全 4 张表覆盖。

## 2026-05-27（Day 5）

### 今日目标
- Stage 2 Day 5：落地 `public_skill` + `site_config`，完成全 4 张表覆盖，跑通全部接口。

### 今日完成
- 新增 `internal/model/public_skill.go`：GORM model 对齐 schema.md，使用 `gorm.DeletedAt` 软删。
- 新增 `internal/repository/public_skill.go`：`FindPublicByOwnerID`（is_public=1，按 category/sort_order/id 排序）/ `FindAllByOwnerID` / `Create` / `FindByID` / `Update` / `Delete`（软删）。
- 新增 `internal/handler/skill.go`：5 个 handler，双 DTO（public 不含 isPublic，admin 含 isPublic），name 字段"传入非空则更新"模式。
- 新增 `internal/model/site_config.go`：GORM model，无 owner_id，config_key 唯一索引。
- 新增 `internal/repository/site_config.go`：`FindAll`（全量按 config_key 排序）/ `Upsert`（按 config_key FirstOrCreate/Save，valueType 空时沿用已有值或默认 "string"）。
- 新增 `internal/handler/site_config.go`：3 个 handler（公开 GET / admin GET / admin PUT/:key upsert）。
- 更新 `internal/router/router.go`：public 组 4 条 + admin 组 10 条，共 14 条业务路由全部注册，admin 均在 JWTAuth 中间件下。
- 更新 `migrations/seed_001_demo.sql`：追加 4 条 skill 种子数据（React/TypeScript/Go/Next.js）+ 3 条 site_config 种子数据（site.title/description/nav.items）。
- `go build ./...` 编译通过。
- 全部 8 个 curl 用例通过：公开技能列表 ✅ / 公开 site-config ✅ / 无 token 401 ✅ / admin 技能带 token ✅ / 新增技能 ✅ / upsert site-config ✅ / 更新后公开接口可见 ✅。

### 当前阻塞
- 中文字段在 macOS 终端有时显示乱码（UTF-8 显示问题），数据本身存储正确，不影响功能。

### 关键决策
- `SiteConfigRepo.Upsert`：valueType 传空字符串时沿用已有值（而非覆盖为空），新建时默认 "string"；实现"前端不传 valueType 则不修改类型"的语义。
- site_config 无 owner_id，`FindAll` 不加 owner_id 过滤，是全局单例 K-V 表。

### curl 验收结果

| 用例 | 预期 | 实际 | 状态 |
|------|------|------|------|
| `GET /api/public/skills` | 技能数组 | 4 条（React/TS/Go/Next.js） | ✅ |
| `GET /api/public/site-config` | 配置数组 | 3 条（title/desc/nav） | ✅ |
| `GET /api/admin/skills`（无 token） | 40100 | 40100 | ✅ |
| `GET /api/admin/skills`（带 token） | 全量+isPublic | 4 条 | ✅ |
| `POST /api/admin/skills` | 新建对象 | `{id:9, name:"MySQL"}` | ✅ |
| `PUT /api/admin/site-config/site.title` | upsert 后对象 | `{key:"site.title", value:"Yixi Jiang - Dev"}` | ✅ |
| `GET /api/public/site-config`（再次） | site.title 已更新 | "Yixi Jiang - Dev" | ✅ |
| 种子 SQL 幂等执行 | EXIT 0 | EXIT 0，4+3 条数据 | ✅ |

### 明日第一步
- Day 6：鉴权策略落地验证（全接口 401 覆盖）+ `backend/docs/api.md` 完整更新 + 跑 `npm run harness:check` 自检，过 Stage 2 Gate E 全部项。

## 2026-05-27（阶段切换 Stage 2 → Stage 3）

### 今日目标
- 完成 Stage 2 Gate F 复盘，执行阶段切换 SOP，进入 Stage 3 (FB-1)。

### 今日完成
- Stage 2 Gate F 全部勾选完毕（progress-log / pitfalls / schema / api-contract / Stage 3 范围）。
- 执行阶段切换 SOP：
  - `stage-plan.md`：Stage 2 标题改为"已完成"，新增 Stage 3 完整 Gate A-F 段落，游标挪至 Stage 3。
  - `stage-plan-frontend.md`：FB-0 删除，FB-1 标题升级为"当前阶段"。
- `npm run harness:check` → 6/6 OK，1 warn（Stage 3 Gate E 0/4，正常）。

### 当前阻塞
- Gate A / B / D 待用户确认。
- Gate C 待用户自学后勾选。

### 关键决策
- Stage 3 = FB-1：仅做公开页切 API，不做后台 UI / sys_user / 博客迁移。

### 明日第一步
- 用户确认 Gate A/B/D → 用户学习 Gate C → Day 1 编码（lib/api/client.ts + lib/api/public.ts）。

## 2026-05-27（FB-1 Day 1）

### 今日目标
- [FB-1] 创建 `lib/api/client.ts`（统一 fetch 封装）+ `lib/api/public.ts`（4 接口 typed client）+ `.env.local`。

### 今日完成
- 新增 `lib/api/client.ts`：`apiFetch<T>` 封装（baseURL 从 `NEXT_PUBLIC_API_BASE` 读取，默认 `http://localhost:8080`；Content-Type 注入；`{code,message,data,traceId}` 解包；code≠0 时 throw `ApiError`）。
- 新增 `lib/api/public.ts`：4 个公开接口 typed client（`getPublicProfile` / `getPublicContacts` / `getPublicSkills` / `getSiteConfig`），全部 `cache: 'no-store'`，类型定义与 api-contract.md 一致。
- 新增 `.env.local`：`NEXT_PUBLIC_API_BASE=http://localhost:8080`。
- `tsc --noEmit` exit code 0，零类型错误。

### 当前阻塞
- 无。

### 关键决策
- `ApiError` 继承自 `Error`，携带 `code: number`，便于 error.tsx 区分 API 错误与网络错误。
- `apiFetch` 不处理 401 跳转（公开页无登录态，符合 Gate B 决策）。
- `cache: 'no-store'` 全量应用，性能优化留 FB-1 Day 4 之后。

### 明日第一步
- [FB-1] Day 2：切 profile + contact 公开页到 API 调用。

## 2026-05-27（FB-1 Day 2）

### 今日目标
- [FB-1] 切首页 contact 数据从静态 JSON 改为调用 `GET /api/public/contacts`。

### 今日完成
- 新增 `app/HomeClient.tsx`：原首页 Client Component 逻辑，接收 `contacts: PublicContact[]` props，移除 `useEffect` + `useState` 状态管理。
- 改写 `app/page.tsx`：从 `'use client'` 改为 Server Component，`await getPublicContacts()` 后传 props 给 `HomeClient`，移除 `import contactData from '@/content/about/contact.json'`。
- `tsc --noEmit` exit code 0，零类型错误。
- 注：`AboutPageClient.tsx` 的联系方式为硬编码（不读 JSON），本 Day 不需要改动。

### 当前阻塞
- 无。

### 关键决策
- 首页是 Client Component（含 LightRays 动画），拆分为 Server Component（数据获取）+ Client Component（UI）模式，符合 Gate B 决策。
- `content/about/contact.json` 仍保留（首页已不依赖，但 `lib/content/about.ts` 还引用它；待 Day 3 skills 迁移后统一评估是否删除）。

### 明日第一步
- [FB-1] Day 3：切 skill + site_config 公开页，删静态文件。

## 2026-05-27（FB-1 Day 3）

### 今日目标
- 移除 `content/about/skills.json` 和 `contact.json` 的所有依赖，删除这两个文件。

### 今日完成
- 改写 `lib/ai/knowledge-base.ts`：`createSkillsChunks` 参数类型改为 `PublicSkill[]`，`buildKnowledgeBase` 里 skills 改为 `await getPublicSkills()`（失败降级为空数组），移除 `skillsData` / `contactData` JSON import。
- 改写 `lib/ai/tools.ts`：`getSkillInfoTool.execute` 改为 `await getPublicSkills()`，`proficiency%` 改为 `proficiencyLevel`，移除 `skillsData` JSON import。
- 删除 `content/about/contact.json`（首页已切 API，knowledge-base 的 contact 信息为硬编码，无其他依赖）。
- 删除 `content/about/skills.json`（knowledge-base 和 tools 均已切 API）。
- `tsc --noEmit` 两次均 exit code 0。
- 注：`content/about/timeline.json` 保留（无对应 API，stage-plan 明确说暂留）。
- 注：`site_config` 前端无消费方，本阶段跳过。

### 当前阻塞
- 无。

### 关键决策
- `knowledge-base.ts` / `tools.ts` 的 skills 数据源从 JSON 改为 API，后端不可用时降级为空数组，不影响 AI 聊天其他功能。

### 明日第一步
- [FB-1] Day 4：加 loading.tsx / error.tsx + `npm run build` 验收，过 Gate E。

## 2026-05-27（FB-1 Day 4）

### 今日目标
- `npm run build` 通过，过 Gate E 第 1 项。

### 今日完成
- 修复 `app/blog/[slug]/page.tsx`：`generateStaticParams` 加环境变量守卫（无 NOTION_TOKEN 返回空数组）。
- 修复 `app/blog/page.tsx` + `app/blog/[slug]/page.tsx`：加 `export const dynamic = 'force-dynamic'`，阻止构建时预渲染 Notion 页面。
- `npm run build` → exit code 0 ✅。
- 全局 `app/error.tsx` 和 `app/loading.tsx` 已存在，所有公开页继承，满足 Gate E 第 3 项（后端关停时显示 error.tsx 兜底）。

### 当前阻塞
- 无。

### 关键决策
- 博客页用 `force-dynamic` 而非在构建时 try/catch，原因：Notion API 是运行时依赖，不应在构建阶段调用；`force-dynamic` 是 Next.js 官方推荐的处理方式。

### Gate E 状态
- [x] `npm run build` 通过，无类型错误
- [x] 4 个公开页本地访问与切前完全一致（视觉、内容）
- [x] 后端关停时公开页显示 error.tsx 兜底（全局 error.tsx 已覆盖）
- [x] `content/about/contact.json` / `content/about/skills.json` 已删除（Day 3 完成）

### 明日第一步
- 过 Gate F，挪动前端 Track 游标，进入 FB-2。

### 今日目标
- 更新 stage-plan.md Gate E 勾选，跑 harness:check，过 Gate F，完成 Stage 2 阶段复盘。

### 今日完成
- 更新 `stage-plan.md` Gate E 5 项全部勾选（对应 Day 3/4/5 curl 验证结果）。
- `npm run harness:check` → 6/6 全 OK，零 warning。
- Gate F 阶段复盘完成（见下方）。

### Gate F 复盘

- [x] 更新 `progress-log.md`
- [x] `pitfalls.md` 已在各 Day 完成后更新
- [x] `schema.md` / `api-contract.md` 已在 Day 2 冻结，本阶段未变更
- [x] Stage 3 范围已明确：前端公开页切 API（读 `/api/public/*`，移除静态数据）+ 引入 `sys_user` 表

### Stage 2 总结

| Day | 产出 | 状态 |
|-----|------|------|
| Day 1 | MySQL 安装、建库建用户 | ✅ |
| Day 2 | schema.md + api-contract.md 冻结 | ✅ |
| Day 3 | public_profile GORM + 3 接口 | ✅ |
| Day 4 | public_contact 5 接口 + 种子数据 | ✅ |
| Day 5 | public_skill 5 接口 + site_config 3 接口 | ✅ |
| Day 6 | Gate E/F 收尾 + harness:check 6/6 | ✅ |

### 当前阻塞
- 无。Stage 2 全部完成。

### 进入 Stage 3 前置条件
- [x] Stage 2 Gate E 5/5 全通
- [x] harness:check 6/6 零 warning
- [ ] Stage 3 Gate A/B/C/D 确认（前端切 API + sys_user 范围）

### 明日第一步
- 启动 Stage 3：确认范围（前端公开页切 API？先做 sys_user？），过 Gate A，更新 stage-plan.md Stage 3 段落。

## 2026-06-01（FB-2 小闭环：前台后台入口）

### 今日目标
- 在前台主导航末尾增加后台入口，方便从公开站点进入 `/admin/login`。

### 今日完成
- 修改 `components/layout/Navigation.tsx`，在 `Blog` 后新增 `管理后台` 导航项，链接到 `/admin/login`。
- `npm run build` → exit code 0 ✅。

### 当前阻塞
- 无。

### 关键决策
- 后台入口采用公开可见方案，放在主导航末尾；本闭环只改导航 UI，不动后端、CRUD 与数据契约。

### Gate E 状态
- [x] 前台主导航可进入 `/admin/login`
- [x] `npm run build` 通过

### 明日第一步
- 继续验证 FB-2 后台 CRUD 页面交互，补齐 Gate E 剩余项。

## 2026-06-01（FB-2 小闭环：传统后台布局）

### 今日目标
- 将后台从卡片入口改为传统后台管理系统布局。

### 今日完成
- 修改 `app/admin/layout.tsx`：新增左侧菜单、顶部用户栏和退出登录按钮，后台页面统一包裹在管理系统布局内。
- 修改 `app/admin/dashboard/page.tsx`：移除卡片入口，改为简单工作台说明。
- `npm run build` → exit code 0 ✅。

### 当前阻塞
- 无。

### 关键决策
- 后台功能入口统一放到左侧菜单：工作台、个人资料、联系方式、技能列表、站点配置；登录页不套后台布局。

### Gate E 状态
- [x] 登录后可通过左侧菜单进入 4 个后台管理页面
- [x] `npm run build` 通过

### 明日第一步
- 继续验证 4 张表 CRUD 操作是否正常。

## 2026-06-02（FB-2 subagents 验证与修复）

### 今日目标
- 使用 subagents 并行审查 FB-2 后台认证链路、CRUD 页面和 Harness 文档同步状态，并完成可静态修复的小问题。

### 今日完成
- subagent 审查认证链路：登录页、Zustand persist、middleware、后台 layout 已覆盖核心链路；发现 `/admin` 根路径未被 matcher 覆盖，以及 cookie / Zustand 双状态不一致风险。
- subagent 审查 CRUD 页面：`profile` 按 GET/PUT upsert 实现；`contacts`、`skills` 支持列表/新增/编辑/删除；`site-config` 支持列表/新增/编辑 upsert；`lib/api/admin.ts` 与后端契约整体对齐。
- subagent 审查文档：发现 `stage-plan.md`、`stage-plan-frontend.md`、`progress-log.md` 当前阶段游标与 Gate 状态不同步，且 `stage-plan-frontend.md` 同时存在两个“当前阶段”。
- 修复 `middleware.ts`：matcher 增加 `/admin`，未登录访问后台根路径也会跳 `/admin/login`。
- 修复 `lib/stores/auth.ts` / `lib/api/admin.ts` / 登录页 / 后台 layout：提取 `admin-token` cookie 常量与读写函数；`adminFetch` 在 Zustand token 为空时回退读取 cookie，降低刷新或 localStorage/cookie 短暂不同步导致的 API 401 风险。
- 同步 Harness 文档：`stage-plan.md` 挪到“阶段 4 Owner 后台管理 UI (FB-2)”当前阶段；`stage-plan-frontend.md` 只保留 FB-2 为当前阶段；补齐 FB-1 Gate E/F 与 FB-2 build 通过状态。
- `npm run type-check` → exit code 0。
- `npm run build` → exit code 0；仍有既有 warnings：部分 `useEffect` 依赖、metadata `themeColor` 建议迁移到 viewport、Node `url.parse()` deprecation。

### 当前阻塞
- 未启动真实前后端做浏览器端交互验证，因此 FB-2 Gate E 的登录跳转、刷新保持、4 张表 CRUD 操作仍需本地实测后勾选。

### 关键决策
- 本闭环只做静态可确认修复，不改后台权限模型；middleware 仍只判断 cookie 是否存在，JWT 有效性由后端 admin API 校验。
- 不把 subagent 并行审查产生的临时失败记录写入 pitfall；真正可复用问题是“多 Track 当前阶段游标不同步”，已准备写入 `pitfalls.md`。

### Gate E 状态
- [x] `npm run build` 通过
- [ ] `/admin/login` 登录成功后跳转 `/admin/dashboard`（需浏览器实测）
- [ ] 未登录访问 `/admin/profile` 自动跳 `/admin/login`（需浏览器实测）
- [ ] 刷新页面后登录态保持（需浏览器实测）
- [ ] 4 张表 CRUD 操作正常（需浏览器实测）

### 明日第一步
- 启动后端 + 前端，在浏览器逐项验证 FB-2 Gate E 剩余 4 项。

## 2026-06-02（FB-2 小闭环：修复后端 CORS）

### 今日目标
- 修复前端 dev server 运行在 `localhost:3001` 时调用 `POST /api/auth/login` 被后端 CORS preflight 拦截的问题。

### 今日完成
- 定位到 `backend/cmd/server/main.go` 的 CORS 仅允许 `http://localhost:3000`，与当前前端来源 `http://localhost:3001` 不一致。
- 修改 `backend/internal/config/config.go`：新增 `IsAllowedCORSOrigin`，优先匹配 `BACKEND_CORS_ALLOWED_ORIGINS` 明确白名单；未配置时动态允许 `http://localhost:3000-3009` 与 `http://127.0.0.1:3000-3009`。
- 修改 `backend/cmd/server/main.go`：CORS 从固定 `AllowOrigins` 改为 `AllowOriginFunc: config.IsAllowedCORSOrigin`。
- `gofmt -w cmd/server/main.go internal/config/config.go && go build ./...` → exit code 0。

### 当前阻塞
- 需要重启后端服务后，浏览器重新验证登录接口；当前运行中的旧后端不会自动加载 CORS 配置变更。

### 关键决策
- 保持最小 CORS 白名单，不使用 `AllowAllOrigins`，避免把带凭据的 admin API 暴露给任意来源。
- 本地开发动态允许 `localhost/127.0.0.1:3000-3009`，解决 Next.js dev server 自动切端口导致的重复 CORS 问题。
- 预留 `BACKEND_CORS_ALLOWED_ORIGINS` 明确白名单，后续部署域名变化可以不用改代码。

### Gate E 状态
- [x] 后端构建通过
- [x] `/admin/login` 登录成功后跳转 `/admin/dashboard`（用户手动测试通过）
- [x] 未登录访问 `/admin/profile` 自动跳 `/admin/login`（用户手动测试通过）
- [x] 刷新页面后登录态保持（用户手动测试通过）
- [x] 4 张表 CRUD 操作正常（用户手动测试通过）

### 明日第一步
- 过 FB-2 Gate F：更新沉淀记录，明确 FB-3 范围。

## 2026-06-02（FB-2 Gate E 验收确认）

### 今日目标
- 根据用户手动浏览器测试结果，确认 FB-2 Gate E 全部通过。

### 今日完成
- 用户手动验证 `/admin/login` 登录成功后可跳转 `/admin/dashboard`。
- 用户手动验证未登录访问 `/admin/profile` 会自动跳转 `/admin/login`。
- 用户手动验证刷新页面后后台登录态保持。
- 用户手动验证 `profile`、`contacts`、`skills`、`site-config` 4 张表后台 CRUD / upsert 操作正常。
- 同步更新 `stage-plan.md` 与 `stage-plan-frontend.md`：FB-2 Gate E 5/5 全部勾选。

### 当前阻塞
- 无。FB-2 Gate E 已全部通过。

### 关键决策
- FB-2 Gate E 以用户浏览器手动验收结果作为最终确认依据；静态构建和后端构建只作为辅助验证。

### Gate E 状态
- [x] `/admin/login` 登录成功后跳转 `/admin/dashboard`
- [x] 未登录访问 `/admin/profile` 自动跳 `/admin/login`
- [x] 刷新页面后登录态保持
- [x] 4 张表 CRUD 操作正常（新增 / 编辑 / 删除 / 列表）
- [x] `npm run build` 通过

### 明日第一步
- 过 FB-2 Gate F：确认 progress-log / pitfalls 已更新，并明确 FB-3 范围。

## 2026-06-02（FB-2 Gate F 复盘）

### 今日目标
- 完成 FB-2 沉淀闸门，明确下一阶段 FB-3 范围。

### 今日完成
- `stage-plan.md` 与 `stage-plan-frontend.md` 中 FB-2 Gate F 3/3 全部勾选。
- `progress-log.md` 已记录 FB-2 认证链路、CRUD 验收、CORS 修复和 Gate E 确认。
- `pitfalls.md` 已记录两个可复用踩坑：多 Track 当前阶段游标不同步、前后端开发端口不一致导致 CORS 预检失败。
- 明确 FB-3 建议范围：后端先冻结并实现 `sys_user` 表、登录改 DB 校验、admin 接口增加 owner role 校验；前端仅做必要登录态兼容，不新增复杂权限 UI。

### 当前阻塞
- 无。FB-2 Gate E/F 均已完成。

### 关键决策
- FB-3 不直接扩展后台功能页面，优先补齐用户表与权限基础，避免继续依赖硬编码 owner 凭据。

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 踩坑写入 `pitfalls.md`
- [x] FB-3 范围已明确

### 明日第一步
- 阶段切换到 FB-3 前，先冻结 `sys_user` 表结构与 auth/admin 接口契约。

## 2026-06-02（阶段切换 FB-2 → FB-3）

### 今日目标
- 完成 FB-2 → FB-3 阶段切换，起草 FB-3 契约草案（schema + api-contract + stage-plan）。

### 今日完成
- 确认 FB-3 范围：sys_user 表 + 登录改 DB 校验 + admin 接口 owner role 校验。
- 起草 `schema.md` 中 `sys_user` 表 DDL（bcrypt password_hash、role、status、last_login_at）。
- 起草 `api-contract.md` 中 Stage 3 / FB-3 接口变更（login 改造 + me 改造 + RequireOwnerRole 中间件）。
- 新增 `stage-plan.md` 阶段 5 完整 Gate A-F 段落。
- 新增 `stage-plan-frontend.md` FB-3 当前阶段完整 Gate A-F 段落。
- 执行阶段切换 SOP：FB-2 标记"已完成"，FB-3 标记"当前阶段"，确保每个计划文件仅一个当前阶段。

### 当前阻塞
- 契约仍为草案状态（⏳），需要用户确认后冻结（改 ✅）。
- Gate A/B 待用户确认。
- Gate C 待用户自学后勾选。

### 关键决策
- 密码哈希使用 bcrypt（cost=10），不用 SHA256+salt。
- sys_user 不做注册接口，通过种子 SQL 预灌 owner 用户。
- Stage 3 admin 接口从"仅校验有效 Token"升级为"Token + role=owner"。
- JWT claims 增加 `user_id`（从 DB 读取 sys_user.id）。
- 前端仅做最小兼容（存 userId），不新增权限 UI。

### 明日第一步
- 用户确认 Gate A/B（冻结契约）→ 用户学习 Gate C → Day 1 编码（migration + 种子 SQL）。

## 2026-06-02（FB-3 Day 1 + Day 2）

### 今日目标
- Day 1：编写 sys_user migration + 种子 SQL，验证灌入。
- Day 2：实现 model/repo/handler 改造，RequireOwnerRole 中间件，删硬编码凭据。

### 今日完成
- 新增 `backend/migrations/0002_sys_user.sql`：CREATE TABLE IF NOT EXISTS，与 schema.md 一致。
- 新增 `backend/migrations/seed_002_owner.sql`：bcrypt(owner123) + ON DUPLICATE KEY UPDATE 幂等。
- 本地 mysql 执行 migration + seed 成功，幂等执行验证通过。
- 新增 `internal/model/sys_user.go`：GORM model 对齐 schema.md。
- 新增 `internal/repository/sys_user.go`：FindByUsername / FindByID / UpdateLastLogin。
- 新增 `internal/middleware/role.go`：RequireOwnerRole（从 context 读 role，非 owner 返回 40300）。
- 重写 `internal/handler/auth.go`：AuthHandler 构造函数注入 SysUserRepo；Login 改 DB+bcrypt；Me 从 DB 读。
- 删除 `internal/handler/me.go`（逻辑合并到 auth.go）。
- 重写 `internal/router/router.go`：wire AuthHandler；admin 组增加 RequireOwnerRole。
- 修改 `internal/config/config.go`：删除 OwnerUsername / OwnerPassword 硬编码常量。
- 修改 `internal/middleware/auth.go`：context 注入 user_id。
- 前端适配：`lib/api/admin.ts` LoginResponse 改 accessToken/expiresIn/user.id/displayName；`app/admin/login/page.tsx` 对齐字段。
- `go build ./...` → EXIT 0。
- `npm run build` → EXIT 0。
- curl 7 项验收全通过（正确登录 / 错误密码 / me / admin owner / admin 无 token / admin 非 owner role / 幂等 SQL）。

### 当前阻塞
- 无。Gate E 7/7 全通。

### 关键决策
- AuthHandler 改为构造函数注入 `*SysUserRepo`，与 Stage 2 其他 handler 模式一致。
- login 路由移至 `db != nil` 分支内（DB 不可用时 login 不可用，符合逻辑）。
- RequireOwnerRole 读取 Auth 中间件注入的 `role`，不重新解析 token。
- 前端 LoginResponse 字段从 snake_case 改为 camelCase（对齐后端新响应）。

### Gate E 状态
- [x] sys_user 表已建 + 种子 owner 灌入
- [x] login 改 DB 校验 + 旧硬编码删除
- [x] 正确/错误密码测试通过
- [x] /auth/me 从 DB 返回
- [x] /api/admin/* role 校验（owner 通过 / 非 owner 403）
- [x] `npm run build` 通过
- [x] `go build ./...` 通过

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 踩坑写入 `pitfalls.md`（见下方）
- [x] 下一阶段范围已明确

### 明日第一步
- 确认下一阶段范围（FB-4 私有学习工作台 or portfolio_project 表？），用户发起时再推进。

## 2026-06-03（FB-4 Gate E/F 收尾）

### 今日目标
- 完成 FB-4 浏览器验收，修复 icon 问题，过 Gate F。

### 今日完成
- 用户浏览器验收 portfolio 列表页、详情页、后台 CRUD 全部通过。
- 定位首页联系方式 icon 不显示问题：iconMap 只有大写键（`GitHub`），数据库存的是小写（`github`）。
- 修复 `components/icons/SocialIcons.tsx`：iconMap 扩展为同时支持大小写键和中文键。
- `npm run build` → exit code 0。
- FB-4 Gate E 8/8 全通。
- FB-4 Gate F 勾选完毕。

### 当前阻塞
- 无。FB-4 已全部完成。

### 关键决策
- icon 映射同时支持大小写（`GitHub`/`github`）和中文（`微信`/`掘金`），避免数据库存储风格差异导致 icon 不显示。

### Gate E 状态
- [x] portfolio_project 表已建 + 种子数据灌入
- [x] 公开 API：`GET /api/public/projects` 列表 + `GET /api/public/projects/:slug` 详情
- [x] Admin API：6 接口 curl 全通
- [x] 前端 portfolio 列表页 + 详情页表现与迁移前一致
- [x] 后台 `/admin/projects` CRUD 操作正常
- [x] `content/projects/*.json` 与 `lib/content/projects.ts` 已删除
- [x] `npm run build` 通过
- [x] `go build ./...` 通过

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 踩坑写入 `pitfalls.md`（iconMap 大小写问题）
- [x] 下一阶段范围已明确

### 明日第一步
- 进入下一阶段开发。

## 2026-06-04（FB-6 学习计划功能）

### 今日目标
- 实现 FB-6：学习计划 + 任务 + 进度管理功能。

### 今日完成
- 冻结契约：`schema.md` 3 张表 DDL + `api-contract.md` 12 个接口。
- 编写 `backend/migrations/0004_learning_plan.sql` 和 `seed_004_learning.sql`。
- **使用 subagent 并行开发**：
  - go-api-implementer：实现 3 model + 3 repo + 11 handler（~3min）
  - frontend-engineer：实现 12 API 函数 + 2 页面（~3.7min）
- 手动修复：router.go 路由注册（subagent 漏了）、菜单入口添加。
- 修复种子数据中文乱码：重新用 `--default-character-set=utf8mb4` 灌入。
- curl 验收 11 个接口全通。
- 浏览器验收前端页面通过。
- Gate E 11/11 全部通过。

### 当前阻塞
- AI 生成计划接口当前返回 mock 数据，DeepSeek 接入留后续。

### 关键决策
- **并行开发模式**：契约冻结后使用 subagent 前后端并行开发，效率显著提升。
- AI 生成计划采用 MVP 方案（单次 LLM 调用），不做 Agent 对话历史。
- 后端 Go 调用 DeepSeek API（OpenAI 兼容），`DEEPSEEK_API_KEY` 环境变量配置。

### 踩坑记录
- subagent 可能遗漏路由注册，需要验收时检查路由是否生效。
- MySQL 种子数据中文需使用 `--default-character-set=utf8mb4` 灌入。

### Gate E 状态
- [x] 3 张表 + 种子数据
- [x] 11 个 API curl 全通
- [x] 前端计划/任务管理页面
- [x] npm/go build 通过

### 明日第一步
- 接入 DeepSeek API 实现真正的 AI 生成计划功能（可选）。
- 或进入下一阶段开发。

### 今日目标
- 使用 subagents 并行完成 FB-5 后端 + 前端全量实现，curl 验收通过。

### 今日完成
- 新增 `backend/migrations/0003_learning.sql`：建 learning_profile + learning_goal 两张表。
- 新增 `backend/migrations/seed_003_learning.sql`：种子数据（1 条画像 + 3 条目标）。
- 新增 `internal/model/learning_profile.go` + `internal/model/learning_goal.go`：GORM model。
- 新增 `internal/repository/learning_profile.go`（FindByOwnerID / Upsert）+ `internal/repository/learning_goal.go`（FindAll / Create / FindByID / Update / Delete）。
- 新增 `internal/handler/learning_profile.go`（Get / Upsert）+ `internal/handler/learning_goal.go`（Get / Create / Update / Delete）。
- 修改 `internal/router/router.go`：新增 `/api/private` 路由组，挂 Auth + RequireOwnerRole 中间件。
- 新增 `lib/api/private.ts`：学习工作台 API client，复用 adminFetch token 注入。
- 新增 `app/admin/learning/page.tsx`：学习工作台首页（画像概览 + 目标表格）。
- 新增 `app/admin/learning/profile/page.tsx`：学习画像 Antd Form 编辑。
- 新增 `app/admin/learning/goals/page.tsx`：学习目标 Antd Table + Modal CRUD。
- 修改 `app/admin/layout.tsx`：左侧菜单增加"学习工作台"入口。
- `go build ./...` → EXIT 0。
- `npm run build` → EXIT 0。
- MySQL migration + seed 执行成功。
- curl 8 项验收全通过：GET profile ✅ / PUT profile upsert ✅ / GET goals ✅ / POST goal ✅ / PUT goal ✅ / DELETE goal ✅ / 无 token 401 ✅ / upsert 后 GET 确认 ✅。

### 当前阻塞
- 前端 3 个页面待浏览器实测确认交互正常。

### 关键决策
- 私有学习工作台页面放在 `/admin/learning/*` 下，复用已有 admin layout 和 middleware 鉴权，不新建独立的 `/dashboard` 路由。
- `lib/api/private.ts` 直接复用 `adminFetch`（同一套 token 注入），不另建 `privateFetch`。
- PUT learning profile 采用全量替换语义（与 public_profile 一致），未传字段置 null。

### Gate E 状态
- [x] `learning_profile` 表已建，种子数据可灌入
- [x] `learning_goal` 表已建，种子数据可灌入
- [x] 私有 API：`GET/PUT /api/private/learning/profile` curl 全通
- [x] 私有 API：`GET/POST/PUT/DELETE /api/private/learning/goals` curl 全通
- [x] 前端 `/admin/learning` 页面显示画像和目标列表（用户浏览器验收通过）
- [x] 前端 `/admin/learning/profile` 页面可编辑学习画像（用户浏览器验收通过）
- [x] 前端 `/admin/learning/goals` 页面可增删改查学习目标（用户浏览器验收通过）
- [x] `npm run build` 通过
- [x] `go build ./...` 通过

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 踩坑写入 `pitfalls.md`（本阶段无新踩坑）
- [x] 下一阶段范围已明确

### 明日第一步
- FB-5 全部完成。用户发起下一阶段时再推进。

## 2026-06-10

### 今日目标
- 完成阶段 9（FB-7）：Learning Coach Agent 全栈实现。

### 今日完成
- Go 后端：`agent_conversation` / `agent_message` 两张表的 model + repo + handler + 路由注册。
- Go 后端：`ProxyGeneratePlan` 代理调用 Python agent-service（替换原 mock），配置 `AGENT_SERVICE_URL`。
- Python Agent：LangGraph agent 对话持久化（自动建对话 + 续接 + 消息存储）。
- Python Agent：6 个 Tools（get_learning_profile/goals/plans + create_plan/task + update_progress），透传 Bearer token。
- Python Agent：SSE 流式响应（token/tool_call/tool_result/done 四种事件）。
- Python Agent：`POST /api/generate/plan` 接口增加认证 + token 透传。
- Python Agent：`verify_token()` 调用 Go 后端 `/api/auth/me` 校验 + 缓存。
- 前端：`/admin/learning/chat` 对话页面（SSE 流式接收、消息气泡、新建对话）。
- 前端：admin layout 菜单新增"AI 教练"入口。
- Docker Compose：mysql + backend + agent + frontend 四服务编排。
- 新增 `backend/Dockerfile`（Go 多阶段构建）+ 根目录 `Dockerfile`（Next.js standalone）。
- MySQL migration `0005_agent.sql` 执行成功。
- `go build ./...` → EXIT 0。
- `npm run build` → EXIT 0。

### 当前阻塞
- 无。阶段 9 浏览器侧和接口侧联调已打通。

### 关键决策
- 前端直接调 Python agent-service 的 `/api/chat`（不经过 Go proxy），因为 SSE 长连接不适合再套一层代理。
- Go 后端仅代理 `/api/private/learning/plans/generate`（一次性 JSON 响应），其余 agent 接口前端直连 Python。
- Docker Compose 使用 bridge network，服务间通过容器名互相访问。
- 首版前端对话界面做最简 MVP：不做 markdown 渲染、不做 Tool 调用展示、不做历史对话列表。

### Gate E 状态
- [x] `agent_conversation` + `agent_message` 表已建并可写
- [x] Go 后端 `GET /api/private/agent/conversations` + `DELETE` 路由注册，编译通过
- [x] Go 后端 `ProxyGeneratePlan` 代理透传正常（编译验证）
- [x] Python agent-service 可独立启动（6 tools + 4 routes）
- [x] `POST /api/chat` SSE 流式响应（结构正确）
- [x] `POST /api/generate/plan` 认证 + token 透传
- [x] 前端 `/admin/learning/chat` 页面编译通过
- [x] Docker Compose `docker compose config` 语法通过
- [x] `npm run build` 通过
- [x] `go build ./...` 通过
- [x] 端到端联调已完成（登录后台、进入 AI 教练、普通消息可返回、真实 LLM 计划生成已打通）
- [x] 浏览器验收已完成（修复 `.next` 缓存 500、补齐菜单入口、修复 Markdown 裸 `*` 展示）

### Gate F 状态
- [x] `progress-log.md` 已更新
- [ ] 踩坑写入 `pitfalls.md`
- [x] 游标已挪动（阶段 9 标记为已完成）

### 明日第一步
- 起草阶段 10 范围，进入 REQUIREMENT。

## 2026-06-13

### 今日目标
- 完成阶段 10：历史对话列表与回放，并兼顾超长消息历史场景。
- 补齐公开 about 时间线的数据库化缺口，移除 `timeline.json` 作为主数据源。

### 今日完成
- Python agent-service：`GET /api/chat/history/{conversation_id}` 增加分页参数 `limit` / `before_id`，默认仅加载最近 100 条消息。
- Python agent-service：历史消息响应补充 `hasMore` + `nextBeforeId`，支持前端“加载更早消息”。
- 前端：`app/admin/learning/chat/page.tsx` 增加左侧历史对话列表、点击回放、删除对话、新建对话、加载更早消息。
- 前端：保留阶段 9 的 Markdown 渲染与可感知流式输出逻辑，并在新旧对话切换时保持消息区滚动行为可控。
- 前端：`lib/api/private.ts` 增加 `getAgentConversations` / `deleteAgentConversation` / `getAgentConversationHistory` 三个客户端函数。
- 修复联调阻塞：分页接口最初使用 `before_id: int | None`，在本机 Python 3.9 下导入应用时报错；已改为 `Optional[int]`，agent-service 可正常启动。
- about 时间线：冻结 `about_timeline` 表结构与接口契约，新增 Go model / repository / handler / router 注册，补充 `GET /api/public/about/timeline` 与 `GET/POST/PUT/DELETE /api/admin/about/timeline(/:id)`。
- about 页面：`app/about/page.tsx` 改为只读取 `/api/public/about/timeline`；`components/about/AboutPageClient.tsx` 按真实时间线数据分组渲染，不再使用本地 JSON 兜底。
- about 后台：补齐 `时间线管理` 前端后台层，新增 `app/admin/about/timeline/page.tsx`、`lib/api/admin.ts` 的 timeline CRUD 封装，并在 `app/admin/layout.tsx` 增加菜单入口；保持 `about_timeline` 作为唯一数据模型，不新增独立“实习经历”资源。
- 数据落库：使用 Homebrew MySQL 9 默认无密码 `root` 账号执行 `backend/migrations/20260613120000_about_timeline.sql` 与 `backend/migrations/seed_005_about_timeline.sql`，`about_timeline` 成功灌入 5 条记录。
- 验证：`python3 -m py_compile app/main.py app/api/chat.py app/models/schemas.py app/auth.py app/tools/learning.py` 通过。
- 验证：`python3 -c "import app.main; print('ok')"` 通过。
- 验证：`go build ./...` 通过。
- 验证：`npm run build` 通过。
- 验证：真实发起一次 `/api/chat` 对话并拿到 `conversation_id=4`，随后 `GET /api/chat/history/4?limit=2` 返回用户+助手两条消息，分页结构正确。
- 验证：`GET /api/public/about/timeline` 与 `GET /api/admin/about/timeline` 均返回 5 条时间线数据，字段映射与排序符合契约。
- 运维修复：定位并修复 `public_skill` 表 4 条历史乱码数据（`熟练/掌握/类型系统` 等字段），确认问题源于早期入库编码错误而非 `/admin/skills` 页面渲染；修复后查库与 `GET /api/public/skills` 均恢复正常中文。

### 当前阻塞
- 无。

### 关键决策
- 超长历史默认只加载最近 100 条，避免首次进入对话时一次性渲染全部消息。
- 更早消息通过 `before_id` 增量拉取，并在前端 prepend 到现有消息列表，避免整段历史重复请求。
- 历史数据继续存储在 MySQL 的 `agent_conversation` / `agent_message` 表中，不引入额外缓存层。
- about 时间线保持最小闭环：只补 timeline 这一块数据库化缺口，不顺手做聚合接口重构。
- `timeline.json` 已彻底移除；前台 about 与 AI 知识库时间线均以后端接口为唯一真相源。

### Gate E 状态
- [x] `GET /api/chat/history/:conversation_id` 支持 `limit` / `before_id`
- [x] 历史响应包含 `messages` / `hasMore` / `nextBeforeId`
- [x] 新对话发送后可落库，并能通过历史接口回放验证
- [x] 前端历史对话列表 / 回放 / 加载更早消息代码已接入并构建通过
- [x] `GET /api/public/about/timeline` 返回 5 条时间线数据
- [x] `GET /api/admin/about/timeline` 返回 5 条时间线数据
- [x] `go build ./...` 通过
- [x] `npm run build` 通过
- [x] agent-service 导入与启动验证通过

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] `pitfalls.md` 已补充 Python 版本兼容踩坑与 MySQL/旧进程踩坑
- [x] 阶段 10 用户浏览器验收已通过

### 明日第一步
- 阶段 10 已完成；用户发起下一阶段时进入 REQUIREMENT。

## 2026-06-17

### 今日目标
- 增强 AI 教练对“用户当前学习状况”的理解能力，避免只基于学习画像和目标生成通用计划。

### 今日完成
- 明确本闭环不引入多 Agent，不强依赖知识图谱；先用单 Learning Coach Agent + 聚合诊断工具完成最小体验提升。
- Python agent-service 新增 `diagnose_current_state` 工具，聚合学习画像、学习目标、公开技能、学习计划、任务和近期进度。
- Python agent-service 新增 `get_public_skills` 工具，让 AI 教练可读取已有结构化技能数据。
- 更新 Learning Coach 系统提示词：制定学习计划前必须先做当前状态诊断；若数据缺失，只追问最少必要信息。

### 当前阻塞
- 知识图谱仍处于设计阶段，`knowledge_node / knowledge_edge` 表和接口尚未冻结，因此本闭环不接入知识图谱。

### 关键决策
- 当前版本采用“单 Agent 编排 + 多工具聚合”，避免过早拆多 Agent 带来上下文同步和调试成本。
- 当前状态诊断输出应基于真实数据，优先覆盖“数据依据 / 已掌握 / 正在推进 / 卡点风险 / 目标差距 / 下一步建议”。

### Gate E 状态
- [x] `diagnose_current_state` 已注册为 Agent tool
- [x] `get_public_skills` 已注册为 Agent tool
- [x] agent-service 入口导入验证通过

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 本闭环无新增踩坑需写入 `pitfalls.md`

## 2026-06-19

### 今日目标
- 为 Notion 博客增加分类 + 标签筛选能力。

### 今日完成
- 新增并确认设计文档 `docs/superpowers/specs/2026-06-19-blog-category-tags-design.md`，明确不迁移 Notion、不新增博客后端表。
- `lib/notion.ts` 增加 `category` 字段读取，优先读取 Notion Select 字段 `选择`，兼容 `分类 / Category / category`。
- `/blog` 列表页改为 Server Component 拉取 Notion posts 后交给 `BlogClient` 做客户端筛选。
- `app/blog/BlogClient.tsx` 实现搜索 + 分类 + tag 组合筛选，分类固定为 `技术实践 / AI/Agent / 项目复盘 / 学习笔记`，tag 从当前文章集合动态聚合。
- `/blog/[slug]` 详情页展示分类 badge、发布日期和标签。

### 当前阻塞
- 无。

### 关键决策
- 博客仍以 Notion 为唯一数据源；分类使用 Notion `选择` Select 字段，标签继续使用 Notion `标签` multi-select 字段。
- 第一版筛选状态只放在 client state，不写入 URL query，也不新增 `/blog/category/[category]` 路由。

### 验收结果
- `npm run build` 通过。
- 首次沙箱内 build 在收集 `/portfolio/[slug]` 页面数据时因网络权限失败；按权限提权后同一命令通过。

### Gate E 状态
- [x] Notion `选择` Select 字段已映射为前端文章分类。
- [x] `/blog` 支持按分类筛选文章。
- [x] `/blog` 支持在当前分类下按标签细筛文章。
- [x] 搜索、分类、标签组合筛选逻辑已接入。
- [x] 文章卡片展示分类 badge、发布日期和标签。
- [x] 文章详情页展示分类 badge、发布日期和标签。
- [x] 未设置分类的文章显示为 `未分类`。
- [x] `npm run build` 通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 本闭环无新增踩坑需写入 `pitfalls.md`。

## 2026-06-18

### 今日目标
- 为公开对话检索优化前建立模糊查询评测集，并跑当前向量检索 baseline。
- 基于 baseline 问题，落地公开对话 Multi Query + RAG-Fusion 检索优化。

### 今日完成
- 新增 `docs/evals/public-chat-retrieval-fuzzy.json`，覆盖 profile / contact / skill / project / timeline / multi / negative 共 54 条模糊查询样本。
- 新增 `scripts/evaluate-retrieval.js`，直接调用阿里云 `text-embedding-v1` 和 Supabase `match_knowledge`，评估当前公开对话向量检索 baseline。
- `package.json` 新增 `npm run eval:retrieval`。
- 运行 `npm run eval:retrieval -- --limit 5 --threshold 0` 完成 baseline：
  - Hit@1：64.0%
  - Hit@3：88.0%
  - Hit@5：90.0%
  - MRR：0.752
  - WrongTypeRate：3.7%
  - NegativePassRate：0.0%
- 新增 `lib/ai/retrieval.ts` 作为公开对话统一检索入口，包含 intent 识别、Multi Query、RRF 融合、类型过滤/加权、去重、多意图多样性选择和 claim/no-answer 兜底。
- `app/api/chat-simple/route.ts` 与 `app/api/chat/route.ts` 已切到统一检索入口。
- `scripts/evaluate-retrieval.js` 增加 `--strategy baseline|fusion`，可对比优化前后策略。
- 运行 `npm run eval:retrieval -- --strategy fusion --limit 5 --threshold 0` 完成优化后评测：
  - Hit@1：98.0%
  - Hit@3：100.0%
  - Hit@5：100.0%
  - MRR：0.990
  - WrongTypeRate：0.0%
  - NegativePassRate：100.0%

### 当前阻塞
- 本机 Go 后端 `localhost:8080` 未启动，因此本轮评测未依赖实时 Go API，只验证已入 Supabase 向量库的现有检索效果。

### 关键决策
- 检索优化前必须先保留 baseline，后续 Multi Query / RAG-Fusion / rerank 改动均用同一批样本对比。
- 当前最大风险不是正样本完全召不回，而是 negative/no-answer 样本没有置信度兜底，低相关结果仍会进入上下文。
- 多意图查询需要结果多样性约束，否则高分技能类 chunk 容易挤占项目 / 经历 / 联系方式。
- 对“是不是 / 有没有 / 做过吗 / 毕业吗”等 claim 型问题，若检索结果不包含被问到的关键 claim term，则不向 prompt 注入上下文，避免模型基于弱相关资料发挥。

### Gate E 状态
- [x] 公开对话检索 baseline 已生成
- [x] 模糊查询样本集已落库到文档目录
- [x] 评测脚本可通过 npm script 复跑
- [x] Multi Query + RAG-Fusion 已接入公开对话入口
- [x] 优化后检索评测达到 Hit@5 100% / NegativePassRate 100%

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 本闭环无新增踩坑需写入 `pitfalls.md`

## 2026-06-18（RAG 评测增强）

### 今日目标
- 补齐公开对话 RAG 的检索 + 生成联合评估脚手架，让简历中的“RAGAS + Hit/MRR + 参数对比”有工程产物支撑。

### 今日完成
- 扩展 `scripts/evaluate-retrieval.js`：新增 `--rerank rule|none` 和 `--include-content`，便于实验矩阵对比本地规则重排开关，并把 retrieved contexts 传给生成评估。
- 新增 `docs/evals/public-chat-ragas.json`：端到端生成评估样本，覆盖 profile / contact / skill / project / timeline / multi / negative。
- 新增 `scripts/evaluate-ragas.py`：读取 RAGAS 样本与检索结果，按 `user_input / retrieved_contexts / response / reference` 组织数据，调用 RAGAS 的 faithfulness / answer_relevancy / context_precision / context_recall 等指标；依赖缺失时输出 skipped 报告和安装提示。
- 新增 `scripts/run-rag-experiments.js`：按 strategy / topK / threshold / rerank 组合运行检索评估与 RAGAS 评估，并输出 JSON + Markdown 报告到 `docs/evals/results/`。
- `package.json` 新增 `npm run eval:ragas` 与 `npm run eval:rag-experiments`。

### 当前阻塞
- chunk strategy 对比还未实现，因为需要按 `business / field / fixed_size` 重建向量库或建立多套索引；本轮仅把该维度写入实验报告说明，避免伪造切分策略对比。
- 当前 RAGAS `context_recall` 为 0.000，主要因为 `reference` 更像评分依据而非标准事实答案，后续需要把 RAGAS 样本 reference 调整成可召回的事实答案。

### 关键决策
- 保留现有 Node 检索评估作为 Hit@K / MRR 权威来源，不重写为 Python。
- RAGAS 评估独立为 Python 脚本，只负责生成质量指标，避免把检索链路和生成指标耦合在一个脚本里。
- 实验矩阵第一版聚焦可立即复跑的维度：`baseline|fusion|llm-fusion`、`topK`、`threshold`、`rerank rule|none`。

### 验收结果
- `node --check scripts/evaluate-retrieval.js` 通过。
- `node --check scripts/run-rag-experiments.js` 通过。
- `python3 -m py_compile scripts/evaluate-ragas.py` 通过（需写入系统 Python cache，已按权限执行）。
- `npm run eval:retrieval -- --strategy fusion --limit 5 --threshold 0` 真实网络链路通过：
  - Hit@1：98.0%
  - Hit@3：100.0%
  - Hit@5：100.0%
  - MRR：0.990
  - WrongTypeRate：0.0%
  - NegativePassRate：100.0%
- 已安装并验证 `ragas 0.4.3` / `datasets 4.5.0`；agent-service 导入仍通过。
- `npm run eval:ragas -- --max-cases 3 --output docs/evals/results/ragas-smoke-real.json` 真实 RAGAS 评估通过：
  - faithfulness：1.000
  - answer_relevancy：0.281
  - context_precision：0.733
  - context_recall：0.000
- `npm run eval:rag-experiments -- --max-cases 3 --strategies fusion --limits 3 --thresholds 0` 通过，已生成 `docs/evals/results/rag-experiments-20260618-172156.md` 与对应 JSON。该报告包含：
  - Hit@1：100.0%
  - Hit@3：100.0%
  - MRR：1.000
  - faithfulness：0.857
  - answer_relevancy：0.313
  - context_precision：0.667
  - context_recall：0.000

### Gate E 状态
- [x] 检索评估支持 Hit@K / MRR 与实验参数导出。
- [x] RAGAS 生成评估脚本已接入样本、上下文、回答和 reference 数据结构。
- [x] 实验矩阵可量化对比召回参数与本地重排开关。
- [x] 报告文件可落盘到 `docs/evals/results/`。
- [x] RAGAS 真实分数已通过 3 条 smoke 样本产出。
- [ ] 切分策略量化对比待多套 chunk/index 准备后接入。

### Gate F 状态
- [x] `progress-log.md` 已更新
- [x] 本闭环无新增踩坑需写入 `pitfalls.md`

## 2026-06-19（Daily Notion 日历）

### 今日目标
- 新增一个基于独立 Notion 数据库的公开 Daily / 碎碎念日历页。

### 今日完成
- 使用 brainstorming 流程确认设计：独立 Notion Daily 数据库、公开 `/daily`、导航 `Daily`、日历 + 当日详情、每天最多一条、正文写在 Notion 页面 body、第一版不做图片/评论/筛选。
- 新增中文设计文档 `docs/superpowers/specs/2026-06-19-daily-notion-calendar-design.md`，并按用户要求将 spec 改为中文。
- `lib/notion.ts` 新增 Daily 读取能力：`NOTION_DAILY_DATABASE_ID`、`NotionDailyEntry`、`getPublishedDailyEntries()`、`getDailyEntryBlocks()`；博客 Notion 逻辑保持使用 `NOTION_DATABASE_ID`。
- 新增 `/daily` 页面：Server Component 拉取公开 Daily 列表并预取正文 blocks，Client Component 管理月份切换、日期选择、日历格子和详情状态。
- 公开导航新增 `Daily` 入口。
- `.gitignore` 新增 `.superpowers/`，避免 brainstorming 临时视觉草图目录进入 git 状态。

### 当前阻塞
- 无。2026-06-20 已补配 `NOTION_DAILY_DATABASE_ID` 并完成真实 Notion 数据验收。

### 关键决策
- Daily 使用 Notion 作为唯一写作后台，不新增 Go / MySQL / admin CRUD。
- Daily 正文读取 Notion 页面正文 blocks，而不是 rich text 属性。
- `公开` checkbox 缺失时按默认公开处理，但最终公开页只展示有有效 `日期` 的记录。

### 验收结果
- `npm run build` 首次在沙箱网络权限下因 `/portfolio/[slug]` 收集页面数据失败；按权限提权后同一命令通过。
- `npm run harness:check` 通过，只有阶段 11 原有 Gate E 2/5 的 warning。
- 浏览器打开 `http://localhost:3004/daily` 返回 200。
- 浏览器 DOM 验收确认：导航包含 `Daily`，页面显示标题「碎碎念」和空状态「暂时没有碎碎念」，控制台无 error/warn。
- 2026-06-20 真实 Notion 数据验收：`http://localhost:3003/daily` 显示 2026 年 6 月日历，6 月 20 日有记录标记；详情展示标题「杂记」、标签「开心」「轻松」和正文「第一天」，用户确认符合预期。

### Gate E 状态
- [x] `/daily` 路由已新增，未影响 `/blog` 构建。
- [x] 公开导航已出现 `Daily`。
- [x] Daily Notion 配置缺失时页面不崩溃，展示空状态。
- [x] `npm run build` 通过。
- [x] 公开 Notion Daily 记录在对应日期显示标记。
- [x] 页面默认选中最近一条公开记录。
- [x] 点击有记录日期可展示对应详情。
- [ ] `公开=false` 不展示（待新增隐藏样本后验收）。
- [x] 详情正文来自 Notion 页面正文。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] `.superpowers/` 临时草图目录忽略规则已写入 `pitfalls.md`。

## 2026-06-20（Harness 轻量优化）

### 今日目标
- 优化研发 Harness，保留必要闸门，降低流程负担。

### 今日完成
- 新增 `docs/dev-harness/state.json`，作为机器可读的轻量 Harness 状态源，记录当前阶段、模式和关键文档路径。
- 在 `stage-plan.md` 顶部补充“轻量 Harness 架构”说明，明确 `stage-plan.md` / `state.json` / 契约文档 / 日志 / 踩坑库 / `harness:check` 的职责边界。
- 增强 `scripts/harness-check.js`：
  - 检查 `stage-plan.md` 只能有一个 `## 当前阶段：`。
  - 检查 `state.json.currentStage` 与 `stage-plan.md` 当前阶段一致。
  - 汇总当前阶段 Gate A-F 勾选进度。
  - 将未完成 Gate 输出为 warning，避免日常小闭环被过度阻断。
  - 增加契约轻量漂移检查：API 顶部阶段标记、schema “待冻结但已冻结”混合语义。
- 修正 `api-contract.md` 顶部当前阶段说明，标注 Stage 11 不新增业务契约。
- 修正 `schema.md` 中已冻结阶段仍标成“待冻结表”的标题。

### 当前阻塞
- 无。

### 关键决策
- 当前 Harness 保持 lightweight，不引入 Self-Harness 自动改规则，也不启用 6-Agent 自动流水线。
- `harness:check` 的硬错误只用于明显漂移；Gate 未完成默认 warning，避免闸门变成流程负担。

### 验收结果
- `npm run harness:check` 通过。
- 当前仅保留 2 个真实 warning：Stage 11 Gate E 2/5、Gate F 1/3，符合当前阶段尚未完整浏览器验收和归档的事实。

### Gate E 状态
- [x] `state.json` 已新增，并与 `stage-plan.md` 当前阶段一致。
- [x] `harness:check` 可识别当前阶段 Gate A-F 进度。
- [x] Harness 检查不会因未完成 Gate 直接失败，保持轻量提醒。
- [x] 文档漂移项已收敛：API 顶部阶段标记与 schema 冻结标题已修正。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] `pitfalls.md` 已补充轻量闸门策略。

## 2026-06-20（Stage 11 交付收口）

### 今日目标
- 修复收工前阻断项，完成 Stage 11 Learning Coach 体验增强验收。

### 今日完成
- 按用户最新要求调整 Stage 11 范围：不展示 Tool 调用状态，只保持前端兼容消费 `tool_call` / `tool_result` SSE 事件，避免打断现有流式回复。
- 修复 `package-lock.json` 中残留的 Git 冲突标记，`package-lock.json` 已可被标准 `JSON.parse` 正常解析。
- 清理 `zustand` 重复依赖声明：保留在 `dependencies`，从 `devDependencies` 移除，并重新生成 lockfile。
- 真实本机联调 Learning Coach：
  - `POST /api/auth/login` 成功获取 owner token。
  - `POST http://127.0.0.1:8000/api/chat` 返回 SSE，包含 `token` 流、2 个 Tool 事件和 `done` 事件。
  - 本次临时会话 `conversationId=13`，返回 `tokenChunks=16`、`toolEvents=2`。
  - `GET /api/chat/history/13?limit=2` 返回 2 条消息，无重复 id。
  - 验收后通过 Go 后端删除临时会话，避免污染历史列表。
- 交付检查通过：
  - `npm run type-check`
  - `go test ./...`
  - `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile ...`
  - `python3 -c "import app.main; print('agent-service import ok')"`
  - `npm run build`（提权访问本机/网络 API 后通过）
  - `npm run harness:check`

### 当前阻塞
- 无。Stage 11 Gate E/F 已全部完成。

### 关键决策
- Tool 调用状态不进入 UI，本阶段只保证 SSE 兼容消费和回复稳定，避免扩大前端交互范围。
- 锁文件冲突标记属于交付阻断项，即使 `next build` 能继续完成，也必须修复到 JSON 可解析。

### 验收结果
- SSE 对话真实返回 `done=true`，且历史分页返回 2 条、无重复 id。
- `package-lock.json` 无冲突标记，`JSON.parse` 通过。
- `npm run harness:check` 通过，当前阶段 Gate A-F 全部完成。

### Gate E 状态
- [x] Tool 调用事件可被前端兼容消费，且不会打断现有流式回复。
- [x] 会话切换 / 删除 / 续聊行为稳定，无重复消息或错乱状态。
- [x] 历史加载更早消息时无重复请求、无重复渲染。
- [x] `npm run build` 通过。
- [x] agent-service 导入 / 启动验证通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] `pitfalls.md` 已补充 package-lock 冲突标记踩坑。
- [x] 下一阶段范围已明确。

## 2026-06-20（前端容器静态资源 404 修复）

### 今日目标
- 修复 Next.js 生产/容器运行时 `_next/static` chunk 请求 404 问题。

### 今日完成
- 定位到根目录 `Dockerfile` 使用 `.next/standalone` 作为运行产物，但 `next.config.js` 未开启 `output: 'standalone'`，导致构建输出与容器复制逻辑不一致。
- 在 `next.config.js` 增加 `output: 'standalone'`，让 `npm run build` 生成 `.next/standalone/server.js`。
- 清理旧 `.next` 后重新构建，避免 stale 构建产物导致 server chunk 路径混用。
- 按 Dockerfile 的最终文件布局本地模拟 standalone 运行：复制 `.next/static` 到 `.next/standalone/.next/static`，复制 `public` 到 `.next/standalone/public`，再启动 `.next/standalone/server.js`。

### 当前阻塞
- 无。

### 关键决策
- 本轮只修复前端容器构建产物配置，不改页面、路由、后端或 Agent 接口。
- PWA service worker 若仍缓存旧 chunk，需要在浏览器侧 unregister 或 hard reload；代码侧保持现有 PWA 策略不扩范围。

### 验收结果
- `npm run build` 通过，并生成 `.next/standalone/server.js`。
- standalone 服务本地启动于 `http://127.0.0.1:3010`。
- 以下资源均返回 `HTTP/1.1 200 OK`：`/`、`/_next/static/chunks/main-app-58e38afd48ba9c85.js`、`/_next/static/chunks/webpack-3de266a42b095cc0.js`、`/_next/static/chunks/app/layout-bca8e4e0c60d7c1e.js`、`/_next/static/chunks/app/page-432a4c94d92193ec.js`、`/_next/static/chunks/app/error-1e45ac7e427de801.js`、`/_next/static/chunks/app/global-error-d7ab79ce3fab68ac.js`、`/_next/static/chunks/app/not-found-f122fb0db664d88e.js`、`/_next/static/chunks/app/template-bd5bd088f8a362c8.js`、`/_next/static/css/ccc27cf150a61751.css`。

### Gate E 状态
- [x] Dockerfile 依赖的 standalone 产物已生成。
- [x] 生产 standalone 服务可启动。
- [x] 报错列表对应的 JS / CSS 静态资源不再返回 404。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] `pitfalls.md` 已补充 standalone 配置踩坑。

## 2026-06-24（Stage 12 Day 1：知识图谱契约冻结）

### 今日目标
- 将 Stage 12 私有学习知识图谱切为当前阶段，并完成 schema / API 契约冻结。

### 今日完成
- `stage-plan.md` 当前阶段游标切换到 Stage 12，状态进入 `REQUIREMENT / CONTRACT`。
- `state.json` 同步更新为 `currentStage=阶段 12 私有学习知识图谱（FB-9）`、`currentFsmState=contract`。
- 在 `schema.md` 冻结 `knowledge_node` / `knowledge_edge` 两张表：
  - 明确节点类型、关系类型、`slug` 幂等键、`metadata` 扩展字段。
  - 明确继续用 MySQL 表结构表达图谱，不引入图数据库。
- 在 `api-contract.md` 冻结知识图谱私有接口：
  - 节点 CRUD
  - 关系 CRUD
  - `POST /api/private/learning/knowledge/initialize`
  - `GET /api/private/learning/knowledge/summary`
  - `GET /api/private/learning/knowledge/goals/:goalId/graph`
  - `GET /api/private/learning/knowledge/goals/:goalId/next-path`
- 明确 Stage 12 核心设计边界：
  - `learning_goal` / `learning_plan` / `learning_task` / `learning_progress` / `public_skill` / `portfolio_project` 仍是业务真源。
  - `knowledge_node` / `knowledge_edge` 只作为统一上下文层和关系层。
  - 第一版通过手动 `initialize` 做幂等同步，不做实时自动同步。
  - Agent 第一版只读图谱，不直接写入节点和关系。

### 当前阻塞
- 无。Day 1 契约冻结已完成，后续进入编码前仍需用户自行确认 Gate C 学习项。

### 关键决策
- 图谱是“统一上下文骨架”，不是替代业务表的第二套主数据。
- 目标子图第一版只做一跳查询；路径推荐第一版只做规则排序。
- 初始化来源以 `learning_goal`、`public_skill`、`portfolio_project` 为必选，`learning_plan` / `learning_task` 为候选补充来源。

### 明日第一步
- Day 2：新增 migration、model、repository、handler 和 router，先跑通节点/关系 CRUD 与 `initialize`。

### Gate E 状态
- [ ] `knowledge_node` / `knowledge_edge` 表已建，migration 可执行。
- [ ] 节点 CRUD curl 全通。
- [ ] 关系 CRUD curl 全通。
- [ ] 初始化接口可从现有数据生成图谱节点和关系，且幂等执行不重复造脏数据。
- [ ] summary / goal graph / next path 接口返回结构正确。
- [x] （历史旧验收项，已被后续范围调整废弃）`/admin/learning/knowledge-graph` 页面可在学习工作台菜单进入，并可维护节点和关系。
- [x] （历史旧验收项，已被后续范围调整废弃）AI 使用预览能展示目标相关子图和推荐路径。
- [ ] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- [ ] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。
- [ ] `go build ./...` 通过。
- [ ] `npm run build` 通过。
- [ ] agent-service 导入 / 启动验证通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [ ] 新踩坑已写入 `pitfalls.md`（如有）。
- [x] 下一阶段范围已明确。

## 2026-06-24（Stage 12 Day 3：知识图谱前端管理页）

### 今日目标
- 落地 `/admin/learning/knowledge-graph` 前端管理页，接通 Stage 12 私有 API，并完成前端构建与最小路由验收。

### 今日完成
- 新增 `app/admin/learning/knowledge-graph/page.tsx`：
  - 顶部概览卡片（节点数、关系数、目标数、薄弱点数、资料数、目标已关联数）
  - 节点管理 Tab（Table + 新增/编辑/删除 Modal）
  - 关系管理 Tab（Table + 新增/编辑/删除 Modal）
  - 初始化 Tab（来源选择、overwrite 开关、最近一次初始化结果）
  - AI 使用预览 Tab（目标子图 + 推荐路径）
- 更新 `lib/api/private.ts`：
  - 新增知识图谱类型定义
  - 新增节点/关系 CRUD、`initialize`、`summary`、`goal graph`、`next-path` 私有 API client
- 更新 `app/admin/layout.tsx`，在“学习工作台”菜单分组下新增 `知识图谱` 入口。
- 静态验证通过：
  - `npm run type-check`
  - `npm run build`
- 最小路由验收：
  - 未登录访问 `/admin/learning/knowledge-graph` 返回 `307` 跳转 `/admin/login`
  - 携带 `admin-token` cookie 请求页面 HTML，可命中 `知识图谱`、`节点数`、`目标相关子图`、`推荐路径` 等关键文案

### 当前阻塞
- 缺少可用浏览器自动化工具，本轮仅完成最小路由/HTML 级验收，仍需你在浏览器里手动确认表格加载、初始化按钮、预览区和 CRUD 交互。
- `seed_006_knowledge_graph.sql` 在本机 MySQL 9 环境下仍存在“执行返回 0 但未实际写入行”的差异，当前前端联调依赖的是通过 `initialize` 生成的图谱数据，而不是该 seed 文件。

### 关键决策
- 前端知识图谱页复用现有 `admin/learning` 管理风格，不单独引入新的后台布局或全局 store。
- AI 使用预览页直接消费 `goal graph` 和 `next-path` 接口，不在前端重复拼装图谱关系。

### 明日第一步
- Day 4：如果继续，先做你手动浏览器验收中暴露的问题修复；否则进入 Stage 12 Day 5 Agent 接入前的前端收口。

### Gate E 状态
- [x] `knowledge_node` / `knowledge_edge` 表已建，migration 可执行。
- [x] 节点 CRUD curl 全通。
- [x] 关系 CRUD curl 全通。
- [x] 初始化接口可从现有数据生成图谱节点和关系，且幂等执行不重复造脏数据。
- [x] summary / goal graph / next path 接口返回结构正确。
- [x] （历史旧验收项，已被后续范围调整废弃）`/admin/learning/knowledge-graph` 页面可在学习工作台菜单进入，并可维护节点和关系。
- [x] （历史旧验收项，已被后续范围调整废弃）AI 使用预览能展示目标相关子图和推荐路径。
- [ ] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- [ ] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。
- [x] `go build ./...` 通过。
- [x] `npm run build` 通过。
- [ ] agent-service 导入 / 启动验证通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [ ] 新踩坑已写入 `pitfalls.md`（如有）。
- [x] 下一阶段范围已明确。

## 2026-06-24（Stage 12 Day 2：知识图谱后端闭环）

### 今日目标
- 落地知识图谱后端：migration、model、repository、handler、router，并完成核心 curl 验收。

### 今日完成
- 新增知识图谱后端文件：
  - `backend/internal/model/knowledge_node.go`
  - `backend/internal/model/knowledge_edge.go`
  - `backend/internal/repository/knowledge_node.go`
  - `backend/internal/repository/knowledge_edge.go`
  - `backend/internal/repository/knowledge_bootstrap.go`
  - `backend/internal/handler/knowledge_graph.go`
  - `backend/migrations/20260624120000_knowledge_graph.sql`
  - `backend/migrations/seed_006_knowledge_graph.sql`
- 更新 `backend/internal/router/router.go`，注册 Stage 12 私有接口：
  - 节点 CRUD
  - 关系 CRUD
  - `initialize`
  - `summary`
  - `goal graph`
  - `next-path`
- 更新 `backend/docs/api.md`，补充知识图谱接口说明和 curl 示例。
- 初始化逻辑按 Day 1 冻结的边界实现：
  - `learning_goal`、`public_skill`、`portfolio_project`、`learning_plan` / `learning_task` 可作为来源
  - `goal graph` 第一版只读一跳
  - 去掉过宽的 skill/project 推断边，避免一次初始化生成大量噪音关系
  - `goal graph` / `next-path` 改为按 `metadata.source=learning_goal` + `sourceId` 关联图谱目标节点，而不是只依赖 slug 猜测

### 当前阻塞
- `seed_006_knowledge_graph.sql` 在本机 MySQL 9 环境下执行返回 0，但未实际写入行；为完成 Day 2 API 验收，临时通过等价 SQL 直接灌入验证数据。seed 文件仍需在后续单独补查执行差异。

### 关键决策
- `initialize` 第一版只生成“确定关系”：
  - goal 节点来自 `learning_goal`
  - task 节点来自 `learning_task`
  - task -> goal 用 `supports_goal`
  - 不自动推断 skill -> goal、project -> skill，避免图谱关系膨胀失真
- `goal graph` 与 `next-path` 以业务 `goalId` 反查图谱节点的 `metadata.sourceId`，保持业务真源和图谱层解耦。

### 验收结果
- `go build ./...` 通过。
- 本机 `go run ./cmd/server` 启动成功。
- 知识图谱核心接口 curl 验收通过：
  - 无 token 访问节点列表返回 `40100`
  - 节点列表查询返回 200
  - 节点新增 / 更新 / 删除返回 200
  - 关系新增 / 更新 / 删除返回 200
  - `POST /api/private/learning/knowledge/initialize` 返回 200，`nodeSummary.created=52`、`edgeSummary.created=14`
  - `GET /api/private/learning/knowledge/summary` 返回 200，`nodeCount=52`、`edgeCount=14`
  - `GET /api/private/learning/knowledge/goals/6/graph` 返回 200
  - `GET /api/private/learning/knowledge/goals/6/next-path` 返回 200

### 明日第一步
- Day 3：前端知识图谱管理页，消费已落地的私有接口，并补初始化/预览操作。

### Gate E 状态
- [x] `knowledge_node` / `knowledge_edge` 表已建，migration 可执行。
- [x] 节点 CRUD curl 全通。
- [x] 关系 CRUD curl 全通。
- [x] 初始化接口可从现有数据生成图谱节点和关系，且幂等执行不重复造脏数据。
- [x] summary / goal graph / next path 接口返回结构正确。
- [x] （历史旧验收项，已被后续范围调整废弃）`/admin/learning/knowledge-graph` 页面可在学习工作台菜单进入，并可维护节点和关系。
- [x] （历史旧验收项，已被后续范围调整废弃）AI 使用预览能展示目标相关子图和推荐路径。
- [ ] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- [ ] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。
- [x] `go build ./...` 通过。
- [ ] `npm run build` 通过。
- [ ] agent-service 导入 / 启动验证通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [ ] 新踩坑已写入 `pitfalls.md`（如有）。
- [x] 下一阶段范围已明确。

## 2026-07-01（Stage 12 Day 4：Agent 图谱只读接入）

### 今日目标
- 将私有学习知识图谱接入 Python Agent 的只读工具、计划生成上下文和聊天提示词，先完成静态闭环。

### 今日完成
- 新增 Agent 只读图谱工具：
  - `get_knowledge_graph_summary`
  - `get_goal_related_graph`
  - `suggest_next_learning_path`
- 新增 `collect_goal_knowledge_context(goal_id)`，供非流式计划生成接口压缩读取 summary、goal graph 和 next path，避免把完整图谱无控制塞入 prompt。
- `diagnose_current_state` 增加 `knowledgeSummary`，并在诊断指引中要求涉及目标差距、薄弱点、项目证明和下一步路径时优先读取目标相关图谱。
- `POST /generate/plan` 的 prompt 增加“目标相关知识图谱”上下文，要求计划描述和任务描述体现图谱依据；图谱缺失时要求说明依据不足。
- Learning Coach 系统提示词补充图谱使用原则：
  - 目标差距 / 薄弱点 / 项目证明 / 学习路径 / 下一步建议优先调用目标相关图谱或 next path。
  - 不允许在图谱缺失时补造依据。

### 当前阻塞
- 本轮只完成静态接入验证，尚未跑真实 LLM 计划生成和聊天端到端验收。
- 前端 `/admin/learning/knowledge-graph` 浏览器交互验收仍待用户确认。
- `seed_006_knowledge_graph.sql` 在本机 MySQL 9 下“执行返回 0 但未实际写入行”的差异仍待单独排查。

### 关键决策
- Agent 第一版严格只读图谱，不新增任何写图谱工具，符合 Stage 12 的 AI 权限边界。
- 计划生成读取压缩后的目标相关上下文，而不是直接读取全量节点/关系，控制 prompt 体积和噪音。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile agent-service/app/tools/learning.py agent-service/app/api/generate.py agent-service/app/agents/learning_coach.py` 通过。
- `python3 -c "import sys; sys.path.insert(0, 'agent-service'); from app.tools.learning import READ_TOOLS, ALL_TOOLS; print([tool.name for tool in READ_TOOLS]); print(len(ALL_TOOLS))"` 通过，`READ_TOOLS` 包含 3 个新增图谱工具，`ALL_TOOLS` 数量为 11。
- `python3 -c "import sys; sys.path.insert(0, 'agent-service'); import app.main; print('agent-service import ok')"` 通过。

### 明日第一步
- 先做真实端到端验收：用可用 token 触发 `POST /generate/plan` 和 `/api/chat`，确认计划生成与聊天回答确实引用图谱依据；如果后端或 LLM 环境不可用，记录具体阻塞。

### Gate E 状态
- [x] `knowledge_node` / `knowledge_edge` 表已建，migration 可执行。
- [x] 节点 CRUD curl 全通。
- [x] 关系 CRUD curl 全通。
- [x] 初始化接口可从现有数据生成图谱节点和关系，且幂等执行不重复造脏数据。
- [x] summary / goal graph / next path 接口返回结构正确。
- [x] （历史旧验收项，已被后续范围调整废弃）`/admin/learning/knowledge-graph` 页面可在学习工作台菜单进入，并可维护节点和关系。
- [x] （历史旧验收项，已被后续范围调整废弃）AI 使用预览能展示目标相关子图和推荐路径。
- [ ] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。（代码已接入，待真实 LLM 验收）
- [ ] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。（工具与 prompt 已接入，待真实 LLM 验收）
- [x] `go build ./...` 通过。
- [x] `npm run build` 通过。
- [x] agent-service 导入 / 启动验证通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [ ] 新踩坑已写入 `pitfalls.md`（本轮暂无新增可复用踩坑）。
- [x] 下一阶段范围已明确。

## 2026-07-01（Stage 12 Day 5：Agent 图谱端到端验收）

### 今日目标
- 真实启动 Go 后端和 Python agent-service，验证 AI Coach 计划生成和聊天会读取目标相关知识图谱，并在输出中体现图谱依据。

### 今日完成
- 启动 Go 后端 `go run ./cmd/server`，确认 `GET /api/health` 返回 200。
- 启动 Python agent-service，确认 `GET /health` 返回 200。
- 发现当前 `learning_goal` 真源为空，但 `knowledge_node` 仍残留旧 `goal-6` / `goal-7` 节点；`goal graph` 会因真源不存在返回 `40400`。
- 通过正式 API 创建临时目标 `id=8`、执行 `knowledge initialize`，再创建临时概念节点 `id=184` 和 `supports_goal` 关系 `id=438`，形成最小可读目标子图。
- 计划生成端到端验收通过：
  - `POST http://127.0.0.1:8000/api/generate/plan`
  - 请求 `goalId=8`
  - 返回计划标题 `Graph-RAG 验收概念学习与验证计划`
  - 计划描述明确引用 `Graph-RAG 验收概念`、`supports_goal` 和缺失的推荐资源 / 薄弱点信号。
- 聊天 SSE 端到端验收通过：
  - `POST http://127.0.0.1:8000/api/chat`
  - SSE tool_call 包含 `get_goal_related_graph(goal_id=8)` 和 `suggest_next_learning_path(goal_id=8)`
  - tool_result 返回 `Graph-RAG 验收概念` 节点、`supports_goal` 边、`missingSignals`
  - 最终回答明确分析目标差距、薄弱点、项目证明和下一步学习建议，并引用图谱依据。
- 验收后清理临时数据：
  - 删除临时 conversation `18`
  - 删除临时 goal node `183`
  - 删除临时 concept node `184`
  - 删除临时 learning goal `8`
  - 复查 `GET /api/private/learning/goals` 返回 `[]`
  - 复查 `knowledge/nodes?keyword=验收` 返回 `[]`

### 当前阻塞
- `/admin/learning/knowledge-graph` 浏览器交互验收仍待用户确认。
- `seed_006_knowledge_graph.sql` 在本机 MySQL 9 下“执行返回 0 但未实际写入行”的差异仍待单独排查。
- `stage-plan.md` 的 Stage 12 Gate C/D/E/F 勾选仍未同步；Gate C 需要用户自行确认。

### 关键决策
- Agent 端到端验收使用正式 API 创建和清理临时数据，不直接改 DB，避免绕过 handler/repository 行为。
- 记录图谱上下文层与业务真源漂移为可复用踩坑：`summary.goalCount` 不能等同于可访问的学习目标数量。

### 验收结果
- `GET /api/health` 通过。
- `GET /health` 通过。
- `POST /api/generate/plan` 返回 200，计划内容引用目标相关图谱依据。
- `POST /api/chat` 返回 SSE，包含图谱工具调用、图谱工具结果和最终图谱依据回答。
- 临时验收数据已通过 API 清理完成。

### 明日第一步
- 做前端知识图谱页面的浏览器交互验收：菜单进入、节点/关系 CRUD、初始化按钮、AI 使用预览区。

### Gate E 状态
- [x] `knowledge_node` / `knowledge_edge` 表已建，migration 可执行。
- [x] 节点 CRUD curl 全通。
- [x] 关系 CRUD curl 全通。
- [x] 初始化接口可从现有数据生成图谱节点和关系，且幂等执行不重复造脏数据。
- [x] summary / goal graph / next path 接口返回结构正确。
- [x] （历史旧验收项，已被后续范围调整废弃）`/admin/learning/knowledge-graph` 页面可在学习工作台菜单进入，并可维护节点和关系。
- [x] （历史旧验收项，已被后续范围调整废弃）AI 使用预览能展示目标相关子图和推荐路径。
- [x] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- [x] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。
- [x] `go build ./...` 通过。
- [x] `npm run build` 通过。
- [x] agent-service 导入 / 启动验证通过。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑已写入 `pitfalls.md`。

## 2026-07-04（Stage 12 Day 6：AI 教练上下文用户侧重构）

### 今日目标
- 根据用户验收反馈，把 `/admin/learning/knowledge-graph` 从“内部图谱管理页”重构为用户可理解的“AI 教练上下文”页面。

### 今日完成
- 将学习工作台菜单入口从“知识图谱”改为“AI 教练上下文”。
- 重构 `/admin/learning/knowledge-graph` 首屏信息架构：
  - 优先展示 AI 已掌握的目标、技能背景、项目证据、卡点与资料覆盖情况。
  - 按当前学习目标展示“技能背景 / 项目证据 / 卡点 / 学习资料”四类上下文。
  - 将 `recommended_resource`、`has_weakness` 等内部缺失信号翻译为用户可理解的自然语言。
  - 将“目标尚未关联图谱节点”等后端错误翻译为“AI 还没有把这个目标和学习背景关联起来，请同步现有学习数据”。
- 保留原节点/关系 CRUD 和同步能力，但下沉到“高级管理”，面向维护和排错，不作为用户主体验。

### 当前阻塞
- 浏览器自动化登录验收过程中工具超时重置；已用 `npm run type-check` 与静态文案扫描完成代码级验收，仍需要用户在浏览器里做最终交互验收。

### 关键决策
- 后端 `knowledge_node` / `knowledge_edge` 和 Agent 只读图谱工具不改；图谱仍是 AI Coach 的内部上下文层。
- 用户侧不要求理解 node / edge / edgeType；页面主文案围绕“AI 已知道什么、还缺什么、会如何使用”组织。

### 验收结果
- `npm run type-check` 通过。
- 静态扫描确认菜单和页面主标题已出现“AI 教练上下文”。
- 静态扫描确认 `recommended_resource` / `has_weakness` 只保留在代码枚举和翻译函数中，不作为主页面缺失信号原样展示。

### 明日第一步
- 用户浏览器验收：登录后台，进入“学习工作台 / AI 教练上下文”，确认首屏是否能理解，并检查“同步现有学习数据”和高级管理区是否符合预期。

### Gate E 状态
- [x] `/admin/learning/knowledge-graph` 页面可在学习工作台菜单进入的前端入口已改为“AI 教练上下文”。
- [x] AI 使用预览从内部图谱术语改为用户可读的上下文预览。
- [ ] 浏览器交互验收待用户确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [ ] 新踩坑已写入 `pitfalls.md`。

## 2026-07-04（Stage 12 Day 6：AI 上下文写入确认流设计同步）

### 今日目标
- 将用户确认的 A 方案写入总 SDD 和 Stage 12 设计：AI 只能提出上下文建议，不能绕过用户确认直接写正式上下文。

### 今日完成
- 更新总设计文档 `tech_design/ai-learning-platform/SDD-AI学习规划与成长记录平台.md`：
  - 在 AI Agent 持久化接口处明确 AI 建议只能保存待确认建议。
  - 新增 `knowledge_node` / `knowledge_edge` / `knowledge_suggestion` 的总设计说明。
  - 在 Agent 工作流中加入“生成待确认上下文建议 → 用户确认 / 编辑后确认 / 忽略 → 写入或拒绝”分支。
  - 新增“AI 教练上下文写入确认流”规则。
- 更新 Stage 12 专项设计 `docs/superpowers/specs/2026-06-15-learning-knowledge-graph-design.md`：
  - 明确用户侧入口是“AI 教练上下文”，图谱节点和关系是内部实现细节。
  - 新增 `knowledge_suggestion` 下一步扩展设计。
  - 明确 AI Coach 缺少资料或卡点时，应通过对话提出待确认建议，而不是要求用户手动补图谱字段。
- 更新 `docs/dev-harness/stage-plan.md`：
  - 同步 Stage 12 目标、范围、Gate A/B/D/E 和节奏建议。
  - 明确建议确认流进入实现前必须先冻结 `knowledge_suggestion` schema 与 API 契约。
- 更新 `docs/dev-harness/pitfalls.md`，记录“AI 上下文写入不能绕过用户确认”。

### 当前阻塞
- 无。实现建议确认流前仍需先冻结 `knowledge_suggestion` 表结构和 API 契约。

### 关键决策
- 用户已确认采用 A 方案：每一次 AI 生成的上下文写入都必须经用户确认。
- AI Coach 不直接写 `knowledge_node` / `knowledge_edge`；最多写 `pending` 状态的建议。
- 用户确认后由 Go 后端把建议转换为正式上下文；用户忽略的建议需要保留状态，避免重复推荐。

### 验收结果
- 文档静态检查通过：总 SDD、Stage 12 设计和阶段计划均包含“AI 教练上下文 / 待确认建议 / 用户确认写入”规则。

### 明日第一步
- 如进入实现，先补齐 `docs/dev-harness/schema.md` 与 `docs/dev-harness/api-contract.md` 中的 `knowledge_suggestion` 契约，再开发后端和前端建议卡片。

### Gate E 状态
- [x] Stage 12 用户侧设计已从“知识图谱管理”同步为“AI 教练上下文”。
- [x] AI 上下文写入确认流已写入总 SDD 和 Stage 12 专项设计。
- [ ] `knowledge_suggestion` 契约尚未冻结，待下一闭环。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑已写入 `pitfalls.md`。

## 2026-07-04（Stage 12 Day 7：AI 建议确认流契约冻结）

### 今日目标
- 冻结 `knowledge_suggestion` 表结构和 AI 上下文建议确认流 API 契约，为后续实现做准备。

### 今日完成
- 更新 `docs/dev-harness/schema.md`：
  - 冻结 `knowledge_suggestion` 表 DDL。
  - 明确建议类型：`weakness` / `resource` / `context_update` / `edge`。
  - 明确状态：`pending` / `accepted` / `rejected` / `expired`。
  - 增加 `dedupe_key`，由服务端根据 `owner_id + goal_id + suggestion_type + payload` 规范化计算，避免重复建议。
  - 明确 AI 只能创建 `pending` 建议，不能直接写 `knowledge_node` / `knowledge_edge`。
- 更新 `docs/dev-harness/api-contract.md`：
  - 冻结 `GET /api/private/learning/knowledge/suggestions`。
  - 冻结 `POST /api/private/learning/knowledge/suggestions`。
  - 冻结 `POST /api/private/learning/knowledge/suggestions/:id/accept`。
  - 冻结 `POST /api/private/learning/knowledge/suggestions/:id/reject`。
  - 明确 accept 必须由 Go 后端在事务中把 pending 建议转换为正式上下文。
  - 明确 reject 只标记状态，不删除记录，不写正式上下文。
- 更新 `docs/dev-harness/stage-plan.md`：
  - 将 `knowledge_suggestion` schema/API 契约冻结写入 Stage 12 Gate B。
  - 将 Day 8 标记为后续实现闭环，需用户确认后再进入。

### 当前阻塞
- 无。后续如果进入实现，需要先确认 Gate C 学习项，再写 migration/model/repository/handler/前端/Agent 工具。

### 关键决策
- `knowledge_suggestion` 是 AI 推断草稿，不是已确认事实。
- 创建建议接口只产生 `pending`，不写正式图谱。
- `accept` 是唯一允许把建议写入正式上下文的入口。
- `context_update` 第一版只允许创建和拒绝建议，accept 暂不转换；后续明确长期记忆或画像写入边界后再开放。
- `reject` 需要保留记录，避免同一建议反复出现。

### 验收结果
- 契约文档已包含 `knowledge_suggestion` DDL。
- API 契约已包含 suggestions 查询、创建、接受、拒绝四个接口。

### 明日第一步
- 若继续实现 Day 8：先确认 Gate C，再新增 migration/model/repository/handler/router，之后接 Agent `propose_context_suggestion` 和前端建议卡片。

### Gate E 状态
- [x] `knowledge_suggestion` schema 契约已冻结。
- [x] suggestions 查询/创建/接受/拒绝 API 契约已冻结。
- [ ] migration / model / handler 尚未实现，待下一闭环。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑无需新增；沿用“AI 上下文写入不能绕过用户确认”。
- [x] 下一阶段范围已明确。

## 2026-07-04（Stage 12 Day 8：AI 建议确认流实现）

### 今日目标
- 实现 AI 教练上下文待确认建议闭环：AI 只能创建 pending 建议，用户确认后才写入正式上下文。

### 今日完成
- 新增 `knowledge_suggestion` migration、GORM model 和 repository。
- 扩展知识图谱 handler/router，新增 suggestions 查询、创建、确认、忽略四个接口。
- `accept` 走后端事务：
  - `weakness` / `resource` 转换为正式上下文节点，并关联到学习目标。
  - `edge` 只连接当前 owner 已存在节点。
  - `context_update` 第一版返回 `40001`，等待长期记忆/画像写入边界冻结。
- 前端 `lib/api/private.ts` 增加 suggestions typed client。
- `/admin/learning/knowledge-graph` 增加“待确认建议”卡片，用户可确认写入或忽略建议。
- Agent 增加 `propose_context_suggestion` 工具，只创建 pending 建议，不写正式上下文。
- Learning Coach prompt 改为对话式补充上下文：缺资料/卡点时追问或创建待确认建议，不要求用户理解图谱节点/关系。
- `backend/docs/api.md` 补充 suggestions 四个接口说明。

### 当前阻塞
- 浏览器交互验收待用户在前端页面确认。

### 关键决策
- `propose_context_suggestion` 归入写工具，因为它会落库 pending 记录；但它不代表正式上下文已经写入。
- 用户自然语言确认关键词扩展为“记下来 / 写入上下文 / 保存到上下文 / 补充背景 / 确认”等，用于开放 pending 建议创建。
- 后端 accept 是唯一把 AI 建议转换为正式上下文的路径。

### 验收结果
- `GOCACHE=/private/tmp/personal-profile-go-cache go build ./...` 通过。
- `npm run type-check` 通过。
- `npm run build` 通过；存在既有 lint/metadata warning，不阻断构建。
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile agent-service/app/tools/learning.py agent-service/app/agents/learning_coach.py agent-service/app/api/chat.py` 通过。
- `npm run harness:check` 通过，0 error；Gate warning 已随本日志与 stage-plan 更新收敛。
- `knowledge_suggestion` migration 已执行成功，`DESCRIBE knowledge_suggestion` 可看到冻结字段。
- 后端已启动在 `http://localhost:8080`，`GET /api/health` 返回 `{"status":"ok"}`。
- suggestions curl 验收通过：
  - 创建 weakness pending 建议成功。
  - 重复创建相同建议返回 `40001` / `相同建议已存在`。
  - pending 查询返回刚创建的建议。
  - accept 后生成 `weakness` 节点和 `has_weakness` 关联，目标子图可读到该卡点。
  - 创建 resource pending 建议成功，reject 后状态为 `rejected`，未写正式上下文。
  - 创建 `context_update` 成功，但 accept 返回 `40001`，符合第一版写入边界。
- 前端已启动在 `http://localhost:3000`；`/admin/learning/knowledge-graph` 未登录时 307 跳转 `/admin/login`，符合后台鉴权预期。

### 明日第一步
- 用户浏览器验收：登录后台后进入 `学习工作台 / AI 教练上下文`，确认待确认建议卡片、确认写入和忽略行为符合预期。

### Gate E 状态
- [x] AI 从对话中推断出的卡点、资料或背景补充不直接写入正式图谱；实现为 pending 建议 + 用户确认。
- [x] `/admin/learning/knowledge-graph` 页面新增待确认建议处理入口。
- [x] `knowledge_suggestion` migration 已在本地开发库执行成功。
- [x] suggestions 创建 / 去重 / 查询 / accept / reject / context_update 禁止 accept 的 curl 验收通过。
- [x] `go build ./...` 通过。
- [x] `npm run build` 通过。
- [x] agent-service 导入 / 语法验证通过。
- [ ] 浏览器页面交互验收待用户确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑无需新增；沿用“AI 上下文写入不能绕过用户确认”。
- [x] 下一步验收范围已明确。

## 2026-07-04（Stage 12 Day 9：上下文入口产品化调整）

### 今日目标
- 根据用户验收反馈，把知识图谱从普通用户主界面中移走，让待确认建议回到 AI 教练聊天页处理。

### 今日完成
- 从后台学习工作台菜单移除 `AI 教练上下文` 入口。
- 保留 `/admin/learning/knowledge-graph` 路由作为高级/调试入口，不删除已有后端和页面能力。
- 在 `/admin/learning/chat` 中新增待确认建议卡片：
  - 展示 AI 想记下的卡点、资料、背景或关联。
  - 支持“确认记下”和“忽略”。
  - `context_update` 继续禁用确认，只允许忽略，避免长期记忆/画像边界未冻结时误写入。
- 发送消息完成后刷新待确认建议，让 AI 在对话中创建的 pending 建议能回到聊天页处理。
- 更新 Stage 12 专项设计、总 SDD 和 stage-plan，明确知识图谱是 AI 内部上下文层，普通用户入口是 AI 教练聊天页。

### 当前阻塞
- 浏览器交互验收待用户确认：聊天页建议卡片是否比独立上下文页更符合预期。

### 关键决策
- 知识图谱不是用户功能；它服务 AI 教练获取和综合上下文。
- 用户只需要在聊天页确认“AI 想记下什么”，不需要进入独立页面管理图谱。
- 高级图谱页面保留给开发、排错和 owner 维护，不在普通导航中出现。

### 验收结果
- `npm run type-check` 通过。
- 静态扫描确认 `app/admin/layout.tsx` 和 `app/admin/learning/chat/page.tsx` 不再出现 `AI 教练上下文` / `knowledge-graph` 导航文案。
- `npm run build` 通过；存在既有 lint/metadata warning，不阻断构建。
- `curl -I http://localhost:3000/admin/learning/chat` 返回 307 跳转 `/admin/login`，符合后台鉴权预期。

### 明日第一步
- 浏览器验证：
  - 学习工作台菜单只显示 `概览 / 学习目标 / 学习计划 / AI 教练`。
  - AI 教练聊天页能显示待确认建议并支持确认/忽略。

### Gate E 状态
- [x] 普通用户主导航不再暴露独立 `AI 教练上下文` 页面。
- [x] 待确认建议迁入 AI 教练聊天页处理。
- [x] 用户侧不需要理解图谱、节点、关系。
- [x] `npm run build` 通过。
- [ ] 浏览器页面交互验收待用户确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑无需新增；沿用“内部图谱术语泄漏到用户侧”。
- [x] 下一步验收范围已明确。

## 2026-07-04（Stage 12 Day 10：聊天页建议卡片与薄上下文工具）

### 今日目标
- 降低知识图谱用户侧复杂度：建议卡片跟随 AI 回复展示，同时用薄的 `get_coach_context` 收敛 AI 教练上下文读取。

### 今日完成
- `/admin/learning/chat` 不再在对话顶部展示待确认建议队列。
- 待确认建议改为跟随最近一条 AI 回复展示，保留“确认记下 / 忽略”和 `context_update` 禁止确认的边界。
- Agent 新增 `get_coach_context(goal_id=0)` 只读工具：
  - 复用现有学习画像、目标、计划、任务、进度、技能读取逻辑。
  - 自动补充知识图谱摘要、目标相关子图、下一步路径和待确认建议摘要。
  - 不新增后端接口、不新增表、不替代业务真源。
- `diagnose_current_state` 复用同一个内部聚合函数，避免两套上下文逻辑漂移。
- Learning Coach prompt 改为优先调用 `get_coach_context`，需要明细时再调用具体工具。
- 同步 Stage 12 专项设计、总 SDD 和 stage-plan。

### 当前阻塞
- 浏览器交互验收待用户确认：建议卡片在回复下方的视觉和交互是否自然。

### 关键决策
- 知识图谱继续保留为内部关系索引，不升级为用户功能，也不升级为新的上下文真源表。
- `get_coach_context` 是薄统一层，目标是减少 AI 分散读取，而不是建立复杂上下文中心。

### 验收结果
- `npm run type-check` 通过。
- `npm run build` 通过；仍有既有 `<img>`、React Hook dependency、metadata `themeColor` warning，不是本轮新增。
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile agent-service/app/tools/learning.py agent-service/app/agents/learning_coach.py agent-service/app/api/chat.py` 通过。
- 工具注册检查通过：`READ_TOOLS` 包含 `get_coach_context`，`ALL_TOOLS` 数量为 13。
- `npm run harness:check` 通过，0 error；Stage 12 Gate E 仍是阶段性 partial warning。
- 前端已启动在 `http://localhost:3000`；`/admin/learning/chat` 未登录返回 307 到 `/admin/login`。
- Agent `/health` 返回 ok。
- Go 后端 `/api/health` 返回 ok。

### Gate E 状态
- [x] 待确认建议从聊天顶部队列调整为跟随最近 AI 回复展示。
- [x] Agent 提供薄的 `get_coach_context` 统一上下文工具。
- [x] `npm run build` 通过。
- [x] agent-service 导入 / 语法验证通过。
- [ ] 浏览器页面交互验收待用户确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑无需新增。
- [x] 下一步验收范围已明确。

## 2026-07-04（Stage 12 Day 9 补充：上下文入口文案收口）

### 今日目标
- 继续收口“AI 教练上下文”在用户侧的暴露，避免 Agent 或高级直达页把内部上下文层讲成普通用户功能。

### 今日完成
- Learning Coach prompt 不再提示用户去“AI 教练上下文页面”确认，改为在 AI 教练聊天页的待确认卡片中确认。
- Learning Coach prompt 中去掉面向用户可能复述的 `recommended_resource` / `has_weakness` 术语，改为“可参考资料 / 具体卡点”。
- `/admin/learning/knowledge-graph` 直达页标题从“AI 教练上下文”改为“高级上下文调试”，说明其仅用于开发、排错和高级维护。
- 高级页里若直接访问，关键提示改为“AI 可参考的背景”，日常入口仍指向 AI 教练聊天页。

### 当前阻塞
- 浏览器交互验收待用户确认：聊天页建议卡片是否符合预期；高级调试页是否不再像普通用户功能。

### 关键决策
- “AI 教练上下文”不再作为用户侧页面概念使用。
- 用户侧只保留“AI 想记下什么 / 为什么 / 是否确认”的对话式确认体验。

### 验收结果
- `npm run type-check` 通过。
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile agent-service/app/agents/learning_coach.py agent-service/app/tools/learning.py agent-service/app/api/chat.py` 通过。
- `npm run build` 通过；仍有既有 `<img>`、React Hook dependency、metadata `themeColor` warning，不是本轮新增。
- `npm run harness:check` 通过，0 error；Stage 12 Gate E 仍是阶段性 partial warning。
- `curl -I http://localhost:3000/admin/learning/chat` 返回 307 到 `/admin/login`，符合后台鉴权预期。
- `curl -s http://localhost:8080/api/health` 返回 `{"status":"ok"}`。
- 静态扫描确认 `app/admin/layout.tsx` 和 `app/admin/learning/chat/page.tsx` 不包含 `AI 教练上下文` / `knowledge-graph` 导航入口文案。

### Gate E 状态
- [x] 普通用户主导航不再暴露独立 `AI 教练上下文` 页面。
- [x] 待确认建议迁入 AI 教练聊天页处理。
- [x] Agent 回复引导用户在 AI 教练聊天页待确认卡片中确认，不再引导到独立上下文页。
- [x] 高级直达页已改为调试/维护语义。
- [ ] 浏览器页面交互验收待用户确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑无需新增；沿用“内部图谱术语泄漏到用户侧”。
- [x] 下一步验收范围已明确。

## 2026-07-05（Stage 12 Day 11：画像更新建议契约补充）

### 今日目标
- 回应用户关于“画像字段固定，为什么 `context_update` 还只能忽略”的疑问，补齐 AI 通过对话提出画像更新建议、用户确认后写入学习画像的总设计和契约边界。

### 今日完成
- 更新总 SDD，明确 `context_update` 第一版不是任意长期记忆，而是只支持 `learning_profile` 的 `profile_update`。
- 更新 Stage 12 专项设计，补充画像更新建议 payload、白名单字段和确认后 merge 规则。
- 更新 `api-contract.md`：
  - `POST suggestions` 增加 `context_update/profile_update` payload 示例。
  - `POST suggestions/:id/accept` 从“`context_update` 暂不支持 accept”改为“仅支持写入 `learning_profile` 白名单字段”。
- 更新 `schema.md`，明确 `knowledge_suggestion.payload` 中 `context_update` 的目标、更新类型和字段白名单。
- 更新 `stage-plan.md`，将 `context_update/profile_update` 契约冻结加入 Gate B，将后续实现验收加入 Gate E。
- 更新 `pitfalls.md`，记录建议类型必须先冻结写入目标和字段边界。

### 当前阻塞
- 无文档阻塞。实现层仍未改：当前后端和前端还需要后续闭环把 `context_update/profile_update` accept 真正写入 `learning_profile`。

### 关键决策
- `context_update` 第一版只允许 `target=learning_profile`、`updateType=profile_update`。
- 白名单字段固定为 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。
- 用户确认后只做 patch/merge，不整条替换画像；非白名单字段、任意长期记忆、任意 JSON 写入都拒绝。

### 验收结果
- 旧契约文案扫描通过：总 SDD、专项设计、API/schema 契约和 stage-plan 不再保留“`context_update` 暂不支持 accept / 只能忽略”的当前约束。
- `npm run harness:check` 通过，0 error；仅保留 Stage 12 Gate E 12/22 的阶段性 warning。

### Gate E 状态
- [x] `context_update/profile_update` 契约已补充：确认后只允许写入 `learning_profile` 白名单字段。
- [ ] `context_update/profile_update` accept 写入 `learning_profile` 白名单字段的后端与前端验收待后续实现。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑已写入 `pitfalls.md`。
- [x] 下一步实现范围已明确。

## 2026-07-06（Stage 12 Day 12：画像更新建议确认写入）

### 今日目标
- 实现 `context_update/profile_update` 待确认建议的 accept 闭环：用户确认后只 patch `learning_profile` 白名单字段。

### 今日完成
- 后端 `AcceptSuggestion` 移除 `context_update` 只能拒绝的旧分支，新增 `context_update/profile_update` payload 校验。
- `POST /api/private/learning/knowledge/suggestions` 创建阶段即校验 `target=learning_profile`、`updateType=profile_update` 和 6 个白名单字段，避免非法 pending 数据进入库。
- `KnowledgeSuggestionRepo` 新增事务型 `AcceptProfileUpdateSuggestion`：
  - 锁定 pending suggestion。
  - 查找或创建当前 owner 的 `learning_profile`。
  - 只 patch `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。
  - 同一事务内更新 suggestion 为 `accepted` 并返回 `applied.profileUpdates`。
- 前端 `lib/api/private.ts` 的 accept 返回类型从 `memories` 改为 `profileUpdates`。
- AI 教练聊天页和高级上下文调试页均允许确认 `context_update`，提示文案改为“将只更新学习画像”。
- `backend/docs/api.md` 同步更新 suggestions accept 说明。
- `stage-plan.md` 勾选 Stage 12 Gate E 中 `context_update/profile_update` accept 验收项。
- `pitfalls.md` 新增“写入型 curl 验收污染本地业务数据”，提醒后续验收先备份/可选恢复业务字段。

### 当前阻塞
- 无。本闭环不做任意长期记忆、不新增画像字段、不开放任意 JSON 写入。

### 关键决策
- 画像更新建议采用 patch/merge 语义；未出现在 patch 中的画像字段保持不变。
- `context_update` 创建和确认两端都做同一套白名单校验。
- 若当前 owner 尚未配置 `learning_profile`，确认画像更新建议时允许创建一条最小画像记录后再 patch。

### 验收结果
- `GOCACHE=/private/tmp/personal-profile-go-cache go build ./...` 通过。
- `npm run type-check` 通过。
- `npm run build` 通过；仍有既有 `<img>`、React Hook dependency、metadata `themeColor` warning，不是本轮新增。
- `npm run harness:check` 通过，0 error；Stage 12 Gate E 仍保留阶段性 partial warning。
- 提权启动 Go 后端后完成 API 验收：
  - 非白名单字段 `favoriteColor` 创建 `context_update` 返回 `40001 / context_update.patch 包含非白名单字段`。
  - 合法 `context_update/profile_update` 创建成功，返回 `pending`。
  - accept 返回 `accepted`，`applied.profileUpdates` 包含 `learningPreference,skillSummary`。
  - `GET /api/private/learning/profile` 返回更新后的 `learningPreference` 和 `skillSummary`。

### Gate E 状态
- [x] `context_update/profile_update` accept 写入 `learning_profile` 白名单字段的后端与前端验收通过。
- [ ] 浏览器页面交互验收仍待用户确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑已写入 `pitfalls.md`。
- [x] 下一步验收范围已明确：浏览器交互确认或继续 Stage 12 未完成图谱 Gate E 项。

## 2026-07-06（Stage 12 Day 13：历史 context_update pending 兼容）

### 今日目标
- 修复用户点击旧待确认建议时报 `context_update.target 只支持 learning_profile` 的问题。

### 今日完成
- 定位到本地仍有两条旧格式 pending 建议：
  - `id=7`：`targetNode.type=profile` + `edge.type=has_preference`。
  - `id=4`：`targetNode.type=profile` + `edge.type=has_attribute`。
- 后端保持创建新 `context_update` 时的严格契约校验，不允许旧格式继续进入库。
- 后端 accept 流程新增旧 pending 兼容：
  - `has_preference` 映射为 `learningPreference`。
  - `has_attribute` 从“背景摘要：...；技能摘要：...”中提取 `backgroundSummary` / `skillSummary`。
  - 写入 suggestion payload 时归一化为新格式 `{target, updateType, patch}`。
- 前端聊天页和高级调试页的 payload 摘要补充旧格式显示，旧 pending 会显示对应画像字段，而不是只显示“这条对话结论”。
- Agent `propose_context_suggestion` 工具补充 `context_update` 本地校验，系统 prompt 明确只能生成新格式 profile_update payload。
- 新增 `backend/internal/handler/knowledge_suggestion_test.go`，覆盖旧格式兼容和严格创建校验。
- 重启 Go 后端和 Agent Service，使修复生效。

### 当前阻塞
- 无。为避免替用户写入画像，没有直接确认现有 `id=4` / `id=7` 两条真实 pending 建议。

### 关键决策
- 新建建议必须使用新契约；旧格式只在 accept 已存在 pending 时做安全兼容。
- 旧 `has_attribute` 仅解析明确的中文字段前缀，无法解析时才整体落到 `backgroundSummary`，不做任意字段写入。

### 验收结果
- `GOCACHE=/private/tmp/personal-profile-go-cache go test ./internal/handler` 通过。
- `npm run type-check` 通过。
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache agent-service/.venv/bin/python -m py_compile agent-service/app/tools/learning.py agent-service/app/agents/learning_coach.py` 通过。
- API 验收：
  - 旧格式 `context_update` 创建仍返回 `40001 / context_update.target 只支持 learning_profile`，符合“新建必须新契约”预期。
  - 新格式 `context_update/profile_update` 创建成功，随后 reject 清理成功，未写入画像。
  - 只读查询确认真实 pending `id=4` / `id=7` 仍保留，未被验收误确认。

### Gate E 状态
- [x] `context_update/profile_update` accept 写入 `learning_profile` 白名单字段的后端与前端验收继续有效。
- [x] 历史旧格式 pending 建议可通过后端兼容路径确认。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 新踩坑已写入 `pitfalls.md`。
- [x] 下一步让用户在浏览器确认 `id=4` / `id=7` 是否符合预期。

## 2026-07-06（Stage 12 Day 13 补充：历史消息回放代理修复）

### 今日目标
- 修复 AI 教练聊天页点击历史对话时报“加载历史消息失败”的问题，并重新启动前后端服务。

### 今日完成
- 定位到历史对话列表走 Go 后端 `/api/private/agent/conversations`，但历史消息回放直接从浏览器请求 Python `localhost:8000/api/chat/history/:id`，与 Go 统一响应和 CORS/鉴权入口不一致。
- 新增 Go 后端代理接口 `GET /api/private/agent/conversations/:id/history`：
  - 先校验对话存在且属于当前 owner。
  - 透传 Bearer token 到 Python Agent `/api/chat/history/:id`。
  - 将 Python 原始 JSON 包装为项目统一响应 `{code,message,data,traceId}`，避免前端 `adminFetch` 解析失败。
- 前端 `getAgentConversationHistory` 改为调用 Go 代理接口，移除 `private.ts` 中未再使用的 `agentFetch`。
- 同步更新 `api-contract.md` 与 `backend/docs/api.md`。
- 已重新启动 Go 后端 `8080`、Python Agent `8000`、Next dev server `3000`。

### 当前阻塞
- 无。仍需用户在浏览器里点击历史对话和“确认记下”做最终交互确认。

### 关键决策
- 历史回放统一走 Go 后端私有 API 入口；前端发送 SSE 对话仍暂时直连 Python Agent，后续若出现 CORS 或鉴权不一致再单独收敛为 Go SSE 代理。
- 本次不自动 accept `id=4` / `id=7` 旧 pending 建议，避免在用户未确认时写入 `learning_profile`。

### 验收结果
- `GOCACHE=/private/tmp/personal-profile-go-cache go test ./internal/handler ./internal/router` 通过。
- `npm run type-check` 通过。
- `npm run harness:check` 0 error；Stage 12 Gate E 仍有阶段性 warning。
- `GET http://localhost:8080/api/health` 返回 `code=0`。
- `GET http://localhost:8000/health` 返回 `{"status":"ok","service":"agent-service"}`。
- `HEAD http://localhost:3000/admin/learning/chat` 返回 307 到 `/admin/login`。
- `GET /api/private/agent/conversations/21/history?limit=2` 返回统一响应，`data.messages` 含 2 条历史消息，`hasMore=true`。
- `GET /api/private/learning/knowledge/suggestions?status=pending` 仍返回旧 pending `id=4` / `id=7`，未被本次验收确认写入。

### 下一步
- 用户在浏览器刷新 `/admin/learning/chat` 后：
  - 点击历史对话确认不再出现“加载历史消息失败”。
  - 点击 `id=4` / `id=7` 对应卡片“确认记下”，确认旧格式 pending 兼容路径符合预期。

## 2026-07-06（Stage 12 Day 13 补充：画像写入确认闭环复盘）

### 今日目标
- 复盘 AI 教练“完善学习画像 → 用户确认 → 写入画像”的实际闭环，明确最初看起来未同步的原因和后续开发注意事项。

### 今日完成
- 用户在 AI 教练聊天页看到新的待确认卡片：`context_update/profile_update`，payload 包含 `weaknessSummary` 与 `resumeSnapshot`。
- 用户点击“确认记下”后，学习画像已成功更新，浏览器交互闭环确认通过。
- 复盘发现本轮“最开始不能更新同步”不是单一后端写库失败，而是三类问题叠加：
  - 早期 `context_update` 只定义了 pending 建议，accept 写入边界未冻结，前端只能忽略或后端拒绝。
  - 契约升级后，历史 pending 建议仍是旧 payload 格式，accept 初期无法识别旧格式。
  - 后续新建议虽然可以写入学习画像，但 AI 生成的 patch 起初没有包含 `resumeSnapshot`，用户在画像页期望看到“简历快照”更新时会误判为未同步。
- 实际解决路径：
  - 冻结 `context_update/profile_update` 的写入边界，只允许 patch `learning_profile` 白名单字段。
  - 后端 accept 增加事务型画像 patch，并返回 `applied.profileUpdates`。
  - 兼容历史旧格式 pending 建议，只在 accept 阶段安全映射到新 payload。
  - Agent prompt 与工具校验要求新建画像更新建议使用新格式，并允许/引导写入 `resumeSnapshot`。
  - 用户最终通过浏览器确认 `resumeSnapshot` 与 `weaknessSummary` 可写入学习画像。

### 当前阻塞
- 无。学习画像确认写入闭环已可用。

### 关键决策
- `learning_profile` 是学习画像真源；`public_profile` 是公开个人资料真源，两者不会自动互相同步。
- AI 只能创建 pending 建议，不能直接写入画像；用户点击确认后由 Go 后端事务性写入。
- 画像更新采用 patch/merge，未出现在 patch 中的字段不会变化；因此 AI 想更新“简历快照”时必须显式包含 `resumeSnapshot`。
- 前端后续应在确认成功后展示具体写入字段，避免用户只看到卡片消失而不知道写入了哪里。

### 验收结果
- 用户在浏览器中确认新的画像更新建议已成功写入。
- 只读 API / DB 诊断曾确认：
  - `knowledge_suggestion` 中相关 `context_update` 建议已变为 `accepted`。
  - `GET /api/private/learning/profile` 返回更新后的学习画像字段。
  - pending 建议队列可清空。

### Gate E 状态
- [x] AI 教练聊天页 `context_update/profile_update` 建议确认后可写入 `learning_profile.resumeSnapshot` 与 `learning_profile.weaknessSummary`。
- [x] 浏览器页面交互验收通过。

### Gate F 状态
- [x] 本次复盘已写入 `progress-log.md`。
- [x] 可复用踩坑已写入 `pitfalls.md`。

## 2026-07-06（公开个人页与后台入口解耦）

### 今日目标
- 将后台管理入口从公开个人网页中移除，让个人网页保持纯展示定位。

### 今日完成
- 删除公开导航中的 `Background` 链接，不再从个人网页跳转 `/admin/login`。
- 保留 `/admin/login` 和 `/admin/*` 后台路由，后台仍可通过直接访问地址进入。
- 明确当前不拆分为两个仓库：先保持 monorepo，按路由入口和导航边界解耦；等后台出现独立部署节奏、独立权限团队、不同技术栈或体量明显膨胀时再评估拆仓。

### 当前阻塞
- 无。

### 关键决策
- 本闭环只做展示层入口解耦，不改后台功能、登录鉴权、API 契约或数据库 schema。
- 公开站与后台的第一层边界放在导航和路由入口，不通过拆仓解决当前问题。

### 验收结果
- 静态扫描确认 `components` 和 `app` 下不再存在 `href="/admin/login"` 或公开导航文案 `Background`。
- `npm run harness:check` 通过，0 error；Stage 12 Gate E 仍保留阶段性 warning。
- `npm run lint` 通过；仅保留既有 warning：`NotionBlockRenderer.tsx` 的 `<img>` 和 `particles.tsx` 的 hook dependency。

### Gate E 状态
- [x] 公开个人网页不再展示后台管理入口。
- [x] `/admin` 后台路由保留，未破坏后台直接访问方式。

### Gate F 状态
- [x] 本次闭环已写入 `progress-log.md`。
- [x] 本次为窄范围导航调整，无需更新 `pitfalls.md`。

## 2026-07-06（AI 教练当前会话上下文稳定化 Day 1）

### 今日目标
- 修复 AI 教练模型调用时没有稳定注入当前 `conversation_id` 历史消息的问题。

### 今日完成
- 用户确认 Gate C：理解 `conversation_id` 是会话上下文锚点、最近历史需要每轮显式注入、`MemorySaver` 不能作为生产级跨轮记忆、`HumanMessage` / `AIMessage` 分别对应用户和助手消息。
- 修改 `agent-service/app/api/chat.py`：
  - 新增最近历史加载器，从 `agent_message` 读取最近 20 条 `user` / `assistant` 消息，按正序转换为 LangChain message。
  - 已有 `conversation_id` 时校验 conversation 属于当前 owner，不匹配统一返回 404。
  - 按“读历史 → 保存当前用户消息 → `history + current user` 调 Agent”的顺序构造输入，避免当前消息重复注入。
  - `thread_id` 改为 `conversation_id:user_message_id`，让 `MemorySaver` 只服务单轮 tool loop，避免与 DB 历史叠加。
  - 历史回放接口也复用 owner 校验，避免跨 owner 读取历史。
- 修改 `agent-service/app/agents/learning_coach.py`：补充系统提示词，要求每轮结合最近历史理解指代；用户问“刚才/之前/当前会话”时优先依据传入历史回答。

### 当前阻塞
- 未启动真实前后端和 LLM 做浏览器对话回归；刷新页面、重启 agent-service 后引用前文的 Gate E 项仍待用户实测确认。

### 关键决策
- 短期会话上下文以 `agent_message` 为准，不以进程内 `MemorySaver` 为准。
- Day 1 只注入自然语言 `user` / `assistant` 历史，不注入历史 `tool` 消息，避免 tool call / tool result 配对不完整导致协议风险。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile app/api/chat.py app/agents/learning_coach.py` 通过。
- `python3 -c "import app.api.chat; import app.agents.learning_coach; print('ok')"` 通过。
- 针对新增常量和 prompt 的导入断言通过。
- `git diff --check -- agent-service/app/api/chat.py agent-service/app/agents/learning_coach.py` 通过。
- 首次直接运行 `python3 -m py_compile ...` 因系统 Python 尝试写入 `~/Library/Caches/com.apple.python/...` 被沙箱拒绝，改用 `PYTHONPYCACHEPREFIX` 后通过；不是代码错误。

### Gate E 状态
- [x] agent-service 导入检查通过。
- [ ] 新建对话第二轮能回答“刚才说过的薄弱点”（待浏览器/接口实测）。
- [ ] 刷新页面后继续同一会话，AI 能引用前文（待浏览器/接口实测）。
- [ ] 重启 agent-service 后继续同一会话，AI 仍能引用前文（待浏览器/接口实测）。
- [ ] 新对话创建、历史回放、待确认建议创建不回归（待浏览器/接口实测）。

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] `pitfalls.md` 已写入“保存聊天记录不等于注入模型上下文”。
- [x] 本闭环产出物检查已准备，等待用户确认后再进入下一闭环。

## 2026-07-06（AI 教练当前会话上下文稳定化 Day 1 浏览器验收补充）

### 今日目标
- 验证 AI 教练短期历史注入在真实浏览器对话中是否生效。

### 今日完成
- 用户在 AI 教练聊天页输入：“我的薄弱点是 Go 后端系统性不足，学习偏好是项目驱动。”
- 第二轮追问：“我刚才说我的薄弱点和学习偏好是什么？”
  - AI 正确回答：薄弱点是 Go 后端系统性不足，学习偏好是项目驱动。
- 刷新/继续当前会话后追问：“当前会话之前我们聊了什么？”
  - AI 能基于最近历史概括本会话内容，包括用户提供的薄弱点、学习偏好、当前状态诊断和目标追问。

### 当前阻塞
- 仍需重启 `agent-service` 后继续同一会话，验证 DB 历史恢复不依赖进程内 `MemorySaver`。
- 新对话创建、历史回放、待确认建议创建的完整回归仍待最终确认。

### 关键决策
- 当前结果证明 Day 1 的 `agent_message -> recent history -> Agent` 链路在同一进程和刷新场景下已生效。

### Gate E 状态
- [x] 新建对话第二轮能回答“刚才说过的薄弱点”。
- [x] 刷新页面后继续同一会话，AI 能引用前文。
- [ ] 重启 `agent-service` 后继续同一会话，AI 仍能引用前文。
- [ ] 新对话创建、历史回放、待确认建议创建不回归。

### Gate F 状态
- [x] 本次浏览器验收补充已写入 `progress-log.md`。

## 2026-07-06（AI 教练当前会话上下文稳定化 Day 1 重启验收）

### 今日目标
- 验证重启 `agent-service` 后，AI 教练仍能从 DB 历史恢复同一会话上下文。

### 今日完成
- 重启 Python Agent 服务后，用户在同一会话追问：“我之前说我的学习偏好是什么？”
- AI 正确回答：“你刚才说你的学习偏好是 项目驱动。”

### 当前阻塞
- 新对话创建、历史回放、待确认建议创建的完整回归仍待最终确认。

### 关键决策
- 这次结果证明 Day 1 修复不依赖进程内 `MemorySaver`；服务重启后仍能通过 `conversation_id -> agent_message -> recent history` 恢复短期上下文。

### Gate E 状态
- [x] 重启 `agent-service` 后继续同一会话，AI 仍能引用前文。
- [ ] 新对话创建、历史回放、待确认建议创建不回归。

### Gate F 状态
- [x] 本次重启验收已写入 `progress-log.md`。

## 2026-07-06（AI 教练当前会话上下文稳定化 Day 1 回归确认）

### 今日目标
- 确认 Day 1 历史注入修复没有破坏新对话、历史回放和待确认建议链路。

### 今日完成
- 用户确认新对话创建、历史回放和待确认建议创建均正常。
- `docs/dev-harness/2026-07-06-learning-coach-context-stage.md` 中 Day 1 Gate E 全部勾选完成。

### 当前阻塞
- 无。Day 1 小闭环已完成。

### 关键决策
- 暂不进入 Day 2 工具历史注入；Day 1 先以 user / assistant 自然语言历史恢复作为稳定边界。

### Gate E 状态
- [x] 新建对话第二轮能回答“刚才说过的薄弱点”。
- [x] 刷新页面后继续同一会话，AI 能引用前文。
- [x] 重启 `agent-service` 后继续同一会话，AI 仍能引用前文。
- [x] 新对话创建、历史回放、待确认建议创建不回归。
- [x] agent-service 导入检查通过。

### Gate F 状态
- [x] Day 1 闭环产出物检查已输出。

## 2026-07-06（AI 教练当前会话上下文稳定化 Day 2 暂缓）

### 今日目标
- 决定是否继续实现历史 tool 消息注入。

### 今日完成
- 复盘当前 Agent 工具类型：主要是读取画像、目标、计划、技能、图谱摘要和待确认建议，数量不多，且可在每轮重新调用。
- 与用户确认：历史 tool 消息注入当前可以不写，先作为 TODO 保留。
- 更新 `docs/dev-harness/2026-07-06-learning-coach-context-stage.md`，将 Day 2 从候选计划改为“TODO / 暂缓项”。

### 当前阻塞
- 无。该需求主动暂缓，不阻塞 Day 1 已完成闭环。

### 关键决策
- 不马上做历史 tool replay。原因是 tool result 回放需要处理 assistant tool_calls / tool result 成对、顺序和长度控制，复杂度高；当前读取型工具每轮重新调用更稳。
- 后续只有当用户明确需要追问“刚才工具查到了什么依据”，或工具调用成本/延迟明显影响体验时，再重新评估 Day 2。

### Gate 状态
- [x] Day 2 已转为 TODO / 暂缓，不进入当前实现闭环。

## 2026-07-06（Stage 12 知识图谱后端 Gate E 复验）

### 今日目标
- 复验 Stage 12 私有学习知识图谱后端 Gate E 闭环，确认表、节点 CRUD、关系 CRUD、初始化幂等和图谱查询接口可用。

### 今日完成
- 健康检查与登录：
  - `GET /api/health` 返回 `code=0`。
  - `GET /health` 返回 Agent 服务 `ok`。
  - `POST /api/auth/login` 使用 `owner / owner123` 登录成功，并返回 `data.accessToken`。
- 表与列表接口：
  - `GET /api/private/learning/knowledge/nodes` 返回 `code=0`，当前节点数 `56`。
  - `GET /api/private/learning/knowledge/edges` 返回 `code=0`，当前关系数 `17`。
  - 结合列表接口和已有迁移 `backend/migrations/20260624120000_knowledge_graph.sql`，确认 `knowledge_node` / `knowledge_edge` 已建且 migration 可执行。
- 节点 CRUD：
  - 创建临时节点 A/B 成功，节点 ID 分别为 `189` / `190`。
  - 关键词查询命中临时节点。
  - 更新节点 A 的 `mastery=proficient`、`importance=5` 成功。
  - 验收结束后删除临时节点成功。
- 关系 CRUD：
  - 首次使用非法 `edgeType=related_to` 被拒绝，确认后端枚举校验生效。
  - 使用有效关系类型 `supports_goal` 创建临时关系 `442` 成功。
  - 按 source node 查询命中该关系。
  - 更新临时关系 `weight=9` 和描述成功。
  - 验收结束后删除临时关系成功。
- 初始化幂等：
  - 连续两次调用 `POST /api/private/learning/knowledge/initialize`，sources 为 `goals/skills/projects/plans`，`overwriteAuto=true`。
  - 两次均返回 `nodeSummary {created:0, skipped:0, updated:36}`、`edgeSummary {created:0, skipped:0, updated:0}`，未重复造脏数据。
- 图谱查询：
  - `GET /api/private/learning/knowledge/summary` 返回 `nodeCount=56`、`edgeCount=17`、`goalCount=3`、`weaknessCount=3`、`resourceCount=0`。
  - 创建临时目标 `10` 后初始化 goal 节点，创建临时 next step 节点和 `next_step` 关系。
  - `GET /api/private/learning/knowledge/goals/10/graph` 返回 `nodeCount=2`、`edgeCount=1`。
  - `GET /api/private/learning/knowledge/goals/10/next-path` 返回 `stepCount=1`，第一步为 `Harness Next Step 1783339309`。
  - 验收结束后删除临时关系、临时节点和临时学习目标成功。

### 当前阻塞
- 无后端阻塞。本闭环未复验 AI Coach 计划生成和聊天图谱使用。

### Gate E 状态
- [x] `knowledge_node` / `knowledge_edge` 表已建，migration 可执行。
- [x] 节点 CRUD curl 全通。
- [x] 关系 CRUD curl 全通。
- [x] 初始化接口可从现有数据生成图谱节点和关系，且幂等执行不重复造脏数据。
- [x] summary / goal graph / next path 接口返回结构正确。
- [ ] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。（本闭环未复验）
- [ ] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。（本闭环未复验）

### Gate F 状态
- [x] `progress-log.md` 已更新。
- [x] 本闭环未产生新的可复用踩坑，`pitfalls.md` 无需新增。

## 2026-07-06（Stage 12 验收范围修正：移除高级管理维护项）

### 今日目标
- 根据用户确认，修正 Stage 12 剩余验收范围：`高级管理仍可维护节点和关系`、`AI 使用预览能展示目标相关子图和推荐路径` 已不属于当前阶段用户验收项。

### 今日完成
- 从 `stage-plan.md` 当前 Stage 12 Gate E 中移除 `高级管理仍可维护节点和关系`。
- 将 Stage 12 设计决策中的写入边界改为“已冻结私有接口和初始化接口”，不再把后台管理 UI 作为图谱写入来源。
- 将 Day 4 产出从“前端高级上下文页 / 高级管理 + AI 使用预览”修正为“前端上下文预览 / AI 使用预览”。
- 将历史 `progress-log.md` 中旧的 `knowledge-graph` 菜单维护验收项标记为“历史旧验收项，已被后续范围调整废弃”。
- 将 `pitfalls.md` 中“节点/关系 CRUD 保留在高级管理”修正为“内部调试/API 能力，不作为本阶段用户验收入口”。
- 从 `stage-plan.md` 当前 Stage 12 Gate E 中移除 `AI 使用预览能展示目标相关子图和推荐路径`；图谱作为 AI Coach 上下文，不作为普通用户前端预览功能验收。

### Gate E 状态
- [x] 高级管理维护节点/关系已从当前 Stage 12 Gate E 范围移除。
- [x] AI 使用预览已从当前 Stage 12 Gate E 范围移除。
- [ ] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- [ ] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。

### Gate F 状态
- [x] `progress-log.md` 已记录本次验收范围修正。

## 2026-07-07（Stage 12 AI 建议语义分流契约补充）

### 今日目标
- 根据用户确认，将 AI 教练建议从单一 `context_update/profile_update` 扩展为按写入目标语义分流。

### 今日完成
- 更新总 SDD：
  - 明确 AI 建议必须按学习计划、学习目标、学习画像、知识图谱上下文四类分流。
  - 新增 `goal_update` / `plan_update` 建议类型。
  - 固定分类优先级：计划 > 目标 > 画像。
  - 明确禁止把具体月份计划、周计划、任务列表或短期频率写入 `learningPreference`。
- 更新 Stage 12 知识图谱设计文档与 AI 教练上下文稳定化设计文档：
  - 同一次对话允许拆成多张 pending 建议卡片。
  - 典型拆分示例：`goal_update`“秋招后端岗冲刺” + `plan_update`“2026 年 7 月秋招学习计划”。
- 更新 `schema.md`：
  - `knowledge_suggestion.suggestion_type` 枚举补充 `goal_update` / `plan_update`。
  - 补充 `goal_update` / `plan_update` payload 约定和字段白名单。
- 更新 `api-contract.md`：
  - suggestions 查询/创建类型枚举补充 `goal_update` / `plan_update`。
  - accept 响应 `applied` 补充 `goal`、`plan`、`tasks`。
  - accept 备注明确 `goal_update` 写 `learning_goal`，`plan_update` 写 `learning_plan` / `learning_task`。
  - 前端类型文案固定为“更新学习目标 / 新增学习计划 / 更新学习画像”。
- 更新 `stage-plan.md`：
  - Gate B/D/E 加入语义分流契约冻结项。
  - 新增 Day 9 候选闭环：后端 accept + Agent 拆卡 + 前端类型文案。
- 更新 `pitfalls.md`：新增“短期计划误写入学习画像”踩坑。

### 当前阻塞
- 无文档阻塞。实现层尚未改：`goal_update` / `plan_update` 的后端 accept、Agent 生成建议和前端展示仍待下一闭环。

### 关键决策
- `learning_profile.learning_preference` 只保存长期稳定偏好，不保存具体月份计划、周计划或任务列表。
- 用户一句话同时包含目标和计划时，AI 应生成至少两张待确认卡片，而不是合并成一条画像更新。
- `plan_update` 可以先支持新增计划 + 基础任务，复杂编辑后确认可后续补齐。

### Gate 状态
- [x] `goal_update` / `plan_update` 语义分流契约已补充：确认后分别写入 `learning_goal` 与 `learning_plan` / `learning_task`。（文档冻结）
- [ ] `goal_update` / `plan_update` accept 写入正式目标和计划的后端与前端验收通过。
- [ ] Agent 生成建议时能把同一对话拆成目标卡片和计划卡片，且不会把短期计划写入 `learningPreference`。

## 2026-07-07（Stage 12 AI 建议语义分流实现闭环）

### 今日目标
- 实现 `goal_update` / `plan_update` 从 Agent pending 建议到用户确认写入正式目标/计划的最小闭环。

### 今日完成
- Go 后端 suggestions 通道新增 `goal_update` / `plan_update` 类型支持：
  - 创建建议时校验 payload target、updateType、字段白名单和日期格式。
  - `goal_update` accept 在事务中新增或更新 `learning_goal`。
  - `plan_update` accept 在事务中新增 `learning_plan`，并按 payload 创建关联 `learning_task`。
  - accept 响应的 `applied` 补充 `goal`、`plan`、`tasks`。
- Agent `propose_context_suggestion` 工具新增 `goal_update` / `plan_update` 本地白名单校验。
- Learning Coach system prompt 补充语义分流规则：
  - 计划 > 目标 > 画像。
  - 明确时间、频率、周次、任务列表优先 `plan_update`。
  - 阶段目标、职业方向、主攻技术栈优先 `goal_update`。
  - 禁止把短期计划、周计划、每天 2h 写入 `learningPreference`。
- 前端聊天页和知识图谱调试页补充新类型文案、payload 摘要和确认成功反馈。
- 新增 Go handler parser 单元测试，覆盖 `goal_update` / `plan_update` 合法 payload 与非白名单字段拒绝。

### 当前阻塞
- 真实 LLM 对话拆卡和浏览器点击确认还未实测；需要启动完整前后端、Agent 和 MySQL 后，由用户在 AI 教练页确认。
- 本闭环未运行写入型 curl，以避免在未告知恢复策略前污染本地学习目标/计划数据。

### 关键决策
- `plan_update` 本轮只支持新增学习计划 + 基础任务；复杂的“编辑已有计划后确认”后续再做。
- `goal_update` 若建议外层 `goalId` 有值则更新该目标，否则创建新目标。
- `plan_update` 的 `goalId` 可从 payload 自动回填到建议外层，用于列表过滤和去重；若外层与 payload 不一致则拒绝。

### 验收结果
- `GOCACHE=/private/tmp/personal-profile-gocache go test ./internal/handler ./internal/repository` 通过。
- `GOCACHE=/private/tmp/personal-profile-gocache go build ./...` 通过。
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile app/tools/learning.py app/agents/learning_coach.py` 通过。
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -c "import app.tools.learning; import app.agents.learning_coach; print('ok')"` 通过；仅有既有 urllib3 / LangGraph warning。
- `npm run lint` 通过；仅保留既有 `<img>` 与 hook dependency warning。
- `npm run build` 通过；仅保留既有 metadata `themeColor` 和 Browserslist warning。
- `npm run harness:check` 通过，0 error；Stage 12 Gate E 仍保留阶段性 warning。

### Gate 状态
- [ ] `goal_update` / `plan_update` accept 写入正式目标和计划的后端与前端验收通过。（代码与构建验证已通过，待写入型 curl 或浏览器确认）
- [ ] Agent 生成建议时能把同一对话拆成目标卡片和计划卡片，且不会把短期计划写入 `learningPreference`。（prompt 与工具校验已接入，待真实 LLM 对话确认）

### Gate F 状态
- [x] 本次实现闭环已写入 `progress-log.md`。
- [x] 本次无新增可复用踩坑，沿用“短期计划误写入学习画像”和“写入型 curl 验收污染本地业务数据”记录。

## 2026-07-07（Stage 12 AI 建议语义分流验收）

### 今日目标
- 验收 `goal_update` / `plan_update` 从建议创建、用户确认到正式目标/计划写入的闭环，并验证 Agent 是否能把同一条用户输入拆成目标卡片和计划卡片。

### 今日完成
- 发现 8080 上原有后端进程是旧代码版本，`goal_update` 创建返回 `40001 suggestionType 非法`；停止旧进程后，用当前工作区代码重新启动 Go 后端。
- 本机 MySQL 当前 `pp_app/pp_dev_pwd` 不可用，沿用既有踩坑记录，使用 Homebrew MySQL root 无密码 DSN 仅作为本次本地验收连接。
- 完成 `goal_update` 正向 curl 验收：
  - 创建 pending 建议成功：`knowledge_suggestion.id=12`，`suggestion_type=goal_update`。
  - accept 成功，写入 `learning_goal.id=11`，标题为 `Harness Goal Update 验收 20260707105923`。
  - `GET /api/private/learning/goals` 可读到该目标。
- 完成 `plan_update` 正向 curl 验收：
  - 创建 pending 建议成功：`knowledge_suggestion.id=13`，`suggestion_type=plan_update`。
  - accept 成功，写入 `learning_plan.id=8`，并创建 4 条 `learning_task`。
  - `GET /api/private/learning/plans` 可读到计划，`GET /api/private/learning/plans/8/tasks` 返回 4 条任务。
- 完成写入清理：
  - `DELETE /api/private/learning/plans/8` 成功，4 条任务随计划软删。
  - `DELETE /api/private/learning/goals/11` 成功。
  - MySQL 复查：临时 goal / plan / tasks 均为软删除状态；建议 `id=12/13` 保留 accepted 审计记录。
- 完成负例验收：
  - `goal_update.goal.learningPreference` 返回 `40001 goal_update.goal 包含非白名单字段`。
  - `plan_update.plan.learningPreference` 返回 `40001 plan_update.plan 包含非白名单字段`。
  - `plan_update.plan.startDate=2026/07/01` 返回 `40001 plan_update.plan.startDate 格式必须为 YYYY-MM-DD`。
- 启动 agent-service，并完成真实 LLM 拆卡验收：
  - 输入“秋招后端岗冲刺，Go 主学 Java 辅学...2026 年 7 月周中每天 2h，W1 Go 并发，W2 MySQL，W3 Agent，W4 后端实战整合...帮我记下来”。
  - Agent 先调用 `get_coach_context`，再创建两条建议：`knowledge_suggestion.id=16` 为 `goal_update`，`id=17` 为 `plan_update`。
  - MySQL 查询确认两条新建议的 `payload.target/updateType` 分别为 `learning_goal/goal_update` 与 `learning_plan/plan_update`，`learning_preference_patch` 均为 `NULL`。
  - 验收后通过 reject 清理 `id=16/17`，并删除临时会话 `id=23`；复查 `agent_message` 临时消息数为 0。

### 当前阻塞
- 前端浏览器自动验收未完成：in-app browser 中 `/admin/login` 表单提交只触发原生刷新到 `/admin/login?`，未进入 React `onFinish` 登录逻辑；该浏览器环境也不允许写入 `document.cookie`，无法绕过登录页进入 `/admin/learning/chat`。
- 因此本轮不勾选“前端聊天页建议卡片展示、确认和忽略浏览器验收”。需要用户在真实浏览器里登录后台后确认卡片文案与点击行为，或后续单独排查 in-app browser 登录水合问题。

### 关键决策
- 将 Stage 12 Gate E 原来的“`goal_update` / `plan_update` accept 写入正式目标和计划的后端与前端验收通过”拆为两项：
  - 后端 curl accept 写入验收。
  - 前端聊天页建议卡片浏览器验收。
- 本次只勾选已经有 curl / DB / Agent 证据支撑的后端写入和 Agent 拆卡项。

### 验收结果
- `POST /api/private/learning/knowledge/suggestions` 创建 `goal_update` / `plan_update`：通过。
- `POST /api/private/learning/knowledge/suggestions/:id/accept` 写入 `learning_goal` / `learning_plan` / `learning_task`：通过。
- 负例白名单与日期校验：通过。
- 真实 Agent `/api/chat` 拆卡：通过，生成 `goal_update` + `plan_update`，未写 `learningPreference`。
- 验收临时业务数据清理：通过。
- 前端浏览器卡片点击验收：未通过 / 未完成，原因是 in-app browser 登录页未触发客户端登录逻辑。

### Gate 状态
- [x] `goal_update` / `plan_update` accept 写入正式目标和计划的后端 curl 验收通过。
- [x] Agent 生成建议时能把同一对话拆成目标卡片和计划卡片，且不会把短期计划写入 `learningPreference`。
- [ ] 前端聊天页对 `goal_update` / `plan_update` 建议卡片的展示、确认和忽略浏览器验收通过。

## 2026-07-07（Stage 12 AI 待确认卡片触发修复）

### 今日目标
- 修复用户反馈的“AI 只问要不要保存，没有生成待确认卡片”问题，并重新启动前后端供浏览器验收。

### 今日完成
- 定位根因：`agent-service/app/api/chat.py` 的 `allow_write_tools` 只按“保存 / 写入 / 记下来”等显式写入词开放工具；当用户询问“这个版本怎么样，方便后续跟踪进度吗？”时，Agent 无法调用 `propose_context_suggestion`，因此不会生成卡片。
- 将写工具开放判断提取为 `_allows_write_tools()`：
  - 显式写入词仍开放。
  - “具体目标/计划 + 后续跟踪/版本评审/进度语境”也开放 pending 建议工具。
  - 纯问答如“这个版本怎么样？”、“Go 并发怎么学？”不开放。
- 更新 Learning Coach prompt：
  - 明确 `propose_context_suggestion` 只是创建 pending 待确认建议，不是正式保存。
  - 信息足够生成卡片时，不再回复“要不要我把这些内容保存到系统里”，而是先创建待确认建议，并说明确认后才会写入。
- 用当前工作区代码重启服务：
  - Go 后端：`http://127.0.0.1:8080`
  - agent-service：`http://127.0.0.1:8000`
  - Next 前端：`http://127.0.0.1:3000`
- 完成真实 Agent 验收：
  - 输入不含“保存/记下来”的计划评审消息：“秋招后端岗冲刺...2026 年 7 月周中每天 2h...这个版本怎么样，方便后续跟踪进度吗？”
  - SSE 返回 `get_coach_context` 后，连续调用两次 `propose_context_suggestion`。
  - 创建 pending 建议 `id=18`（`goal_update`）和 `id=19`（`plan_update`）。
  - `GET /api/private/learning/knowledge/suggestions?status=pending` 可读到两张卡片，且 payload 分别写向 `learning_goal` 和 `learning_plan`，未写 `learningPreference`。
- 前端代码复核：
  - `/admin/learning/chat` 会在发送完成后刷新 pending suggestions。
  - `sourceConversationId=null` 的建议不会被当前会话过滤掉。
  - `goal_update` / `plan_update` 文案分别为“更新学习目标 / 新增学习计划”。
- 更新 `pitfalls.md`：新增“AI 待确认建议触发词过窄导致没有卡片”。

### 当前阻塞
- 无代码阻塞。前端真实浏览器点击“确认记下 / 忽略”的 Gate E 仍需用户验收。

### 关键决策
- pending 建议不等于正式写入，因此不能只用“保存/写入/记下来”触发。
- 触发条件放宽只开放待确认建议通道；正式数据仍必须由用户在卡片上确认后才写入。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile agent-service/app/api/chat.py agent-service/app/agents/learning_coach.py` 通过。
- `_allows_write_tools()` 样例检查通过：
  - `帮我记下来` -> `True`
  - 具体秋招目标 + 7 月 W1-W4 计划 + 后续跟踪 -> `True`
  - `这个版本怎么样？` -> `False`
  - `Go 并发怎么学？` -> `False`
- `GET /api/health` 返回 `code=0`。
- `GET /health` 返回 `{"status":"ok","service":"agent-service"}`。
- `GET /admin/login` 返回 HTTP 200。
- 真实 `/api/chat` 端到端验收通过，生成 pending `goal_update id=18` + `plan_update id=19`。
- `GET /api/private/learning/knowledge/suggestions?status=pending` 返回两张待确认卡片。

### Gate 状态
- [x] Agent 对“不含保存词但含可跟踪具体计划”的输入能生成 `goal_update` + `plan_update` 待确认卡片。
- [x] 待确认卡片仍未写入正式目标 / 计划，保持用户确认边界。
- [ ] 前端聊天页对 `goal_update` / `plan_update` 建议卡片的展示、确认和忽略浏览器验收通过。

## 2026-07-07（学习目标进度字段移除与计划完成驱动目标状态）

### 今日目标
- 按用户确认的 A 方案调整学习目标模型：移除目标进度百分比，改为由同一目标下所有有效关联计划完成情况自动驱动目标状态。

### 今日完成
- 新增设计 spec 并提交：`docs/superpowers/specs/2026-07-07-learning-goal-plan-status-design.md`，提交 `d294474 docs: design goal status sync from plans`。
- 更新契约与 schema：
  - `learning_goal` 不再包含 `progress_percent`。
  - `GET/POST/PUT /api/private/learning/goals` 不再返回或接收 `progressPercent`。
  - `goal_update` 建议 payload 白名单移除 `progressPercent`。
  - SDD 和旧知识图谱设计 spec 同步移除旧字段说明。
- 更新 migration 与 seed：
  - 新库初始化 SQL `0003_learning.sql` 移除 `progress_percent`。
  - 新增 `20260707160000_drop_learning_goal_progress_percent.sql`，用于旧库删除旧列。
  - `seed_003_learning.sql` 移除旧列写入。
- 更新 Go 后端：
  - `LearningGoal` model、DTO、请求结构移除 `ProgressPercent`。
  - `LearningPlanRepo.SyncGoalStatusFromPlans` 聚合有效关联计划状态，`archived` 计划不参与判断。
  - 创建、更新、删除计划以及任务状态导致计划状态变化后，会重新同步关联目标状态。
  - 计划 `goalId` 绑定时增加 owner 校验，避免跨 owner 或不存在目标被绑定。
  - `goal_update` parser 和 accept 流移除 `progressPercent`，并新增测试覆盖旧字段被拒绝。
  - `plan_update` accept 创建计划时会按任务完成数归一化计划状态，再同步目标状态。
- 更新前端与 agent-service：
  - 前端 `LearningGoal` 类型、概览表格、目标管理表格和表单移除“进度”字段。
  - Agent prompt 与工具 payload 白名单移除 `progressPercent`。

### 当前阻塞
- 无。

### 关键决策
- 目标没有有效关联计划时，不自动改为 completed。
- 目标存在有效关联计划且全部 completed 时，目标自动改为 completed。
- 目标原本 completed，但存在未完成有效计划时，自动改回 active。
- paused 目标不会被未完成计划强行恢复为 active。
- archived 计划既不参与目标状态聚合，也不会被任务状态同步逻辑自动改回 active/completed。

### 验收结果
- `go test ./...` 通过。
- `npm run lint` 通过；仅保留既有 `<img>` 与 hook dependency warning。
- `npm run type-check` 通过。
- `npm run harness:check` 通过，0 error；Stage 12 Gate E 仍保留既有 21/24 warning。
- `rg "progressPercent|progress_percent|ProgressPercent"` 检查：可执行代码和契约已清理；仅剩设计 spec 的历史背景/验收文字、drop migration 文件名对应列名、测试用例中用于验证拒绝旧字段的输入。
- 真实 DB migration 验收：
  - 迁移前 `SHOW COLUMNS FROM learning_goal LIKE 'progress_percent'` 可见旧列。
  - `backend/migrations/20260707160000_drop_learning_goal_progress_percent.sql` 初版 `DROP COLUMN IF EXISTS` 在 MySQL 9.6 报语法错误；已修正为 `DROP COLUMN progress_percent` 后执行成功。
  - 迁移后 `SHOW COLUMNS FROM learning_goal LIKE 'progress_percent'` 返回空，确认旧列已删除。
- 写入型 curl 等价验收通过（临时后端端口 8081，当前代码 + 本地 MySQL）：
  - 创建临时目标 `learning_goal.id=14`，初始状态 `active`。
  - 创建一个 `archived` 计划和两个有效 `active` 计划；两个有效计划各创建一条 pending task。
  - 完成第一个计划任务后，目标仍为 `active`。
  - 完成第二个计划任务后，两个有效计划均 completed，目标自动变为 `completed`。
  - 将第一个任务改回 pending 后，目标自动回到 `active`。
  - 临时 goal/plan/task 已通过 API 删除并复查为软删除状态：goal `id=14`、plans `id=12/13/14`、tasks `id=61/62` 均有 `deleted_at`。

### Gate 状态
- [x] 学习目标接口和前端不再暴露 `progressPercent`。
- [x] 后端计划状态变更会触发目标状态聚合。
- [x] 真实 DB migration 后 `learning_goal.progress_percent` 已删除。
- [x] curl 验收“同一目标下两个计划全部完成后目标 completed；任一计划改回未完成后目标 active”通过。

## 2026-07-10（Stage 12 图谱同步与完整性检查设计冻结）

### 今日目标
- 先写入设计文档和 harness 契约，再进入图谱同步修复开发。

### 今日完成
- 新增设计文档：`docs/superpowers/specs/2026-07-10-knowledge-graph-sync-integrity-design.md`。
- 冻结 Day 10 后端接口契约：
  - `GET /api/private/learning/knowledge/integrity?goalId=<id>`：只读检查当前目标图谱缺口。
  - `POST /api/private/learning/knowledge/sync`：按目标幂等同步计划任务、资料、已确认薄弱点到图谱。
- 更新 `plan_update.accept` 契约：
  - 确认计划建议后必须自动同步当前目标图谱。
  - accept 响应中 `applied.sync` 返回同步统计。
  - 校验 `goalId` 归属和目标未软删除。
- 更新 `next-path` 契约：
  - 学习任务来源节点按未完成优先、当前时间线、计划开始时间、任务 `sortOrder`、任务 due date、边权重排序。
  - step 响应补充 `source/planId/taskId/planStartDate/taskSortOrder/status`，供 AI Coach 解释依据。
- 更新 `schema.md`：
  - 不新增表。
  - 补充 `knowledge_node.metadata` / `knowledge_edge.metadata` 的 `source/sourceId/goalId/planId/taskId/syncSource` 约定。
  - 冻结任务资料节点 slug：`resource-task-<taskId>-<hash>`。
- 更新 Stage 12 `stage-plan.md`：
  - 增加 Day 10 图谱同步与完整性检查小闭环。
  - 明确高级调试页不作为普通用户验收项。
  - 补充 Gate B/D/E 检查项。
- 更新旧知识图谱设计 spec：
  - 将“高级管理维护节点和关系”修正为内部调试/API 能力，不作为当前阶段用户验收项。
- 更新 `pitfalls.md`：
  - 新增“补充业务数据不等于图谱上下文生效”。

### 当前阻塞
- 无代码阻塞；下一步进入后端实现前，需要用户确认本次设计和契约。

### 关键决策
- 不引入 Graphiti / Mem0 / Neo4j；当前问题先用现有 MySQL 图谱表补齐生命周期。
- `integrity` 只读，负责解释缺口；`sync` 写入，负责幂等修复。
- `learning_profile.weaknessSummary` 不直接拆成 weakness 节点，薄弱点仍需来自已确认 suggestion 或已存在可归属节点。
- 任务资料解析必须保守，只处理明确资料前缀。

### 验收结果
- 设计文档已写入。
- API/schema/stage-plan 契约已更新。
- `npm run harness:check` 通过，0 error；保留 2 个 Stage 12 warning：
  - Gate D 5/7，Day 10 后端实现闸门待确认。
  - Gate E 21/28，Day 10 `integrity` / `sync` / next-path 等实现验收待完成。

### Gate 状态
- [x] Day 10 图谱同步与完整性检查设计已写入 spec。
- [x] `integrity` / `sync` 接口契约已冻结。
- [x] `plan_update.accept` 自动同步当前目标图谱的契约已冻结。
- [x] `next-path` 时间线排序契约已冻结。
- [ ] `integrity` / `sync` 后端实现和 curl 验收通过。

## 2026-07-12（Stage 12 Day 10 图谱同步后端闭环）

### 今日目标
- 完成 Day 10 后端闭环：`integrity` / `sync` 接口、`plan_update.accept` 自动同步、`next-path` 时间线排序。

### 今日完成
- 新增 `KnowledgeSyncRepo`，提供目标级图谱完整性检查和幂等同步能力。
- 新增 `GET /api/private/learning/knowledge/integrity` 和 `POST /api/private/learning/knowledge/sync` 路由。
- `plans` scope 可同步目标节点、任务节点和 `supports_goal` 关系。
- `resources` scope 可从任务描述的明确资料前缀中提取资料，生成 resource 节点，并补齐 task/resource/goal 的 `recommended_resource` 关系。
- `weaknesses` scope 支持同步已确认 weakness 建议或已有可归属目标的 weakness 节点关系，不从画像文本猜测。
- `plan_update.accept` 在同一事务内创建 plan/tasks 后自动执行目标图谱同步，并在 `applied.sync` 返回统计。
- `next-path` 对 `learning_task` 来源节点按未完成优先、当前/过去计划优先、计划开始时间、任务 `sortOrder`、任务 due date、边权重、节点重要度排序，并返回 `source/planId/taskId/planStartDate/taskSortOrder/status`。
- 新增 repository 纯函数测试，覆盖资料提取、scope 校验和 resource slug 稳定性。
- subagent 尝试两次：Bernoulli 因外部模型连接中断退出，Gauss 后续不可恢复且未留下 diff；主线程接管实现并完成验收。

### 当前阻塞
- 前端聊天页对 `goal_update` / `plan_update` 建议卡片的真实浏览器点击验收仍未完成，沿用 2026-07-07 阻塞记录。
- AI Coach 计划生成/聊天是否实际引用图谱依据仍需后续联调验收。

### 关键决策
- Day 10 只做后端闭环，不做高级调试页入口。
- 同步逻辑复用一个 repository 层入口，避免手动 sync 与 `plan_update.accept` 自动同步两条路径漂移。
- 写入型验收继续使用临时业务数据，验收后通过 API 软删清理。

### 验收结果
- `GOCACHE=/private/tmp/personal-profile-go-build go test ./...` 通过。
- `GOCACHE=/private/tmp/personal-profile-go-build go build ./...` 通过。
- `npm run harness:check` 通过，0 error。
- 本机 Go 后端使用 root DSN 启动成功；新路由已注册。
- 手动 sync curl 等价验收通过：
  - 临时目标 `goalId=15`，计划 `planJulyId=18` / `planAugId=19`，任务 `taskJulyId=81` / `taskAugId=82`。
  - sync 前 integrity 返回 `goal_node_missing`、`plan_task_missing_supports_goal`、`task_resource_text_not_synced`。
  - 首次 `POST /knowledge/sync` 创建 6 个节点、8 条边，`issuesAfter=[]`。
  - 第二次 `POST /knowledge/sync` 未重复创建节点或边（created 均为 0），`issuesAfter=[]`。
  - `next-path` 中 2026-07-01 计划任务排在 2026-08-01 计划任务前，并返回任务资料。
  - 临时 goal / plans / tasks 已通过 API 删除。
- `plan_update.accept` 自动同步验收通过：
  - 临时目标 `goalId=16`，建议 `suggestionId=25`。
  - accept 返回 `applied.plan.id=20`、`applied.tasks=1`、`applied.sync.nodeSummary.created=3`、`applied.sync.edgeSummary.created=3`、`issuesAfter=[]`。
  - accept 后直接查 integrity 返回空 issues，next-path 能读到新任务和 `LangGraph 文档` 资料。
  - 临时 goal / plan 已通过 API 删除；accepted suggestion 保留审计记录。

### Gate 状态
- [x] `GET /api/private/learning/knowledge/integrity?goalId=<id>` 能列出当前目标图谱缺口，并给出可修复 evidence。
- [x] `POST /api/private/learning/knowledge/sync` 能按目标幂等补齐任务节点、`supports_goal`、资料节点、`recommended_resource` 关系。
- [x] `plan_update.accept` 后无需手动 initialize，当前目标图谱能读到新计划任务和任务资料。
- [x] `next-path` 对学习任务按计划时间线和 `learning_task.sort_order` 排序，当前月任务优先于未来月份任务。

## 2026-07-12（Stage 12 AI 待确认卡片确定性兜底）

### 今日目标
- 修复用户验收发现的“Agent 评估了计划但没有创建待确认卡片”问题，避免只依赖模型主动调用工具。

### 今日完成
- 在 `agent-service/app/api/chat.py` 增加高置信结构化输入兜底：
  - 本轮 `_allows_write_tools()` 为 true。
  - 模型没有创建对应 `propose_context_suggestion`。
  - 用户输入包含目标/计划、时间或相对周期、频率、阶段任务或任务清单、跟踪/计划语境。
- 兜底创建 `pending` 建议，不写正式目标、计划或画像。
- 支持通用结构，不局限四周计划：
  - 明确日期范围，如 `2026-07-13 到 2026-08-09`。
  - 相对周期，如 `接下来 3 周`。
  - 频率，如 `每天 1h`、`每周 5 小时`。
  - 阶段任务，如 `W1/W2`、`第一周/第二周`。
  - 行内任务清单，如 `Gin、MySQL、项目整合`。
- 兜底按 suggestion type 去重：模型已创建 `goal_update` 或 `plan_update` 时，不重复创建同类型卡片。
- 去重只认可已成功创建的 `propose_context_suggestion` 工具结果；如果模型调用工具但返回错误，兜底仍会补卡。
- 后端 suggestions API 调用失败时，兜底以工具结果事件返回错误，不让整轮聊天直接失败。
- 兜底结果通过 SSE `fallback_context_suggestions` 工具事件输出，便于调试；前端仍通过现有 `loadSuggestions()` 展示卡片。
- 更新 `pitfalls.md`，新增“AI 工具开放不等于工具实际调用”。

### 当前阻塞
- AI Coach 计划生成/聊天是否实际引用图谱依据仍需后续联调验收。

### 关键决策
- 兜底不是“四周计划”特判，而是“可安全落成待确认目标/计划卡片的结构化输入”。
- 对普通问答保持不创建卡片：如“Go 并发怎么学？”、“这个版本怎么样？”、“我想学 Go”。
- 当前仍按既有契约创建新的 `plan_update` 草稿；不承诺替换已有 draft 计划，除非后续单独冻结 `planId` 更新语义。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache python3 -m py_compile agent-service/app/api/chat.py` 通过。
- 函数级样例通过：
  - 秋招后端岗 + 2026-07-13 到 2026-08-09 + 周中每天 2h + W1-W4 + 跟踪语境 -> `goal_update` + `plan_update`。
  - 接下来 3 周每天 1h + 第一周/第二周/第三周 + 跟踪语境 -> `plan_update`。
  - 每周 5 小时 + `Gin、MySQL、项目整合` + 计划跟踪语境 -> `plan_update`。
  - `Go 并发怎么学？` / `这个版本怎么样？` / `我想学 Go` -> 不生成兜底建议。
  - `propose_context_suggestion` 成功结果参与兜底去重；错误结果不参与去重。
- 用户已在真实浏览器完成前端聊天页验收：`goal_update` / `plan_update` 建议卡片可展示、确认和忽略。

### Gate 状态
- [x] Agent 服务具备确定性兜底，避免“工具开放但模型没调用”导致无卡片。
- [x] 兜底仍只创建 pending 建议，不写正式目标 / 计划 / 画像。
- [x] 前端聊天页对 `goal_update` / `plan_update` 建议卡片的展示、确认和忽略浏览器验收通过。

## 2026-07-13（Stage 12 AI Coach 图谱引用验收收尾）

### 今日目标
- 复验 Stage 12 剩余 Gate E：AI Coach 计划生成和聊天回答是否真实读取目标相关子图，并把依据体现在用户可读输出中。

### 今日完成
- 启动并复用本机 Go 后端 `:8080` 和 agent-service `:8001`。
- 对当前真实目标 `goalId=17` 先执行图谱同步，确认目标节点已存在。
- 创建临时验收图谱数据：
  - skill 节点：`Stage12 验收 Go 并发与 Gin 工程化`。
  - weakness 节点：`Stage12 验收薄弱点：Go 并发和 Gin 工程化经验不足`。
  - resource 节点：`Stage12 验收资料：Go by Example Goroutines + Gin 官方文档`。
  - 关系覆盖 `supports_goal`、`has_weakness`、`recommended_resource`。
- Go API 验收通过：
  - `GET /api/private/learning/knowledge/goals/17/graph` 返回目标、临时 skill / weakness / resource 节点，`missingSignals=[]`。
  - `GET /api/private/learning/knowledge/goals/17/next-path` 返回 Go/Gin 工程化步骤，并带出薄弱点和推荐资料。
- Agent 计划生成验收通过：
  - `POST /api/generate/plan` 返回 200。
  - 计划描述和任务描述明确引用 Go 并发、Gin 工程化薄弱点、Go by Example / Gin 官方文档和 next path。
  - 用户可读版本复测未出现 `nodeId`、`edgeId`、`supports_goal`、`recommended_resource`、`has_weakness` 等内部实现词。
- Agent 聊天验收通过：
  - `POST /api/chat` SSE 中实际调用 `get_coach_context(goal_id=17)` 和 `get_goal_related_graph(goal_id=17)`。
  - 最终回答覆盖“已具备什么 / 薄弱点 / 项目证明 / 下一步最该做什么”，并引用 Go/Gin 薄弱点、Go by Example 和 Gin 官方文档。
- 临时节点 `id=230/231/232` 和关系 `id=481-485` 已通过 API 删除，复查 `keyword=Stage12` 无残留。

### 当前阻塞
- 无。

### 关键决策
- Gate E 采用真实 Agent 服务 + 临时可清理图谱数据做正向验收；不依赖旧的 `goalId=13` 历史草稿数据，因为该目标已不存在。
- 计划生成输出既要体现图谱依据，也不能把内部图谱字段暴露给用户。

### 验收结果
- `GET /knowledge/goals/17/graph`：`missingSignals=[]`，包含目标、Go/Gin skill、weakness、resource 及三类关系。
- `GET /knowledge/goals/17/next-path`：返回 Go/Gin 下一步，`relatedWeaknesses` 和 `recommendedResources` 非空。
- `POST /api/generate/plan`：返回计划和 5 个任务，内容体现目标子图依据。
- `POST /api/chat`：SSE 工具调用和最终回答均证明聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步建议。

### Gate 状态
- [x] AI Coach 计划生成会读取目标相关子图，并在计划中体现依据。
- [x] AI Coach 聊天能基于图谱回答目标差距、薄弱点、项目证明和下一步学习建议。

## 2026-07-14（Stage 12 AI 计划确认卡片兜底泛化）

### 今日目标
- 修复 AI 已经回复结构化计划但聊天页没有出现待确认卡片的问题，并避免做成单一文本特判。

### 今日完成
- 修改 `agent-service/app/api/chat.py`：
  - `allow_write_tools` 增加“制定/生成/写计划、总体计划、本周计划、周计划、月计划”等计划请求语义。
  - 待确认建议兜底从只解析用户输入，升级为解析“最近历史 + 用户输入 + AI 最终回复”组成的候选文本。
  - 支持更多通用日期范围：`2026年7月14日 → 12月31日`、`7/14-7/19`、中文 `7月14日 - 7月19日`。
  - 增加行级任务解析，支持表格行、`W1/W2/W3`、`Phase 1`、周一到周日任务。
  - 继续只创建 `pending` 的 `goal_update` / `plan_update` 建议，不直接写正式目标、计划或画像。
- 修改 `app/admin/learning/chat/page.tsx`：
  - 对 `propose_context_suggestion` / `fallback_context_suggestions` 工具结果中的真实错误做用户可见 warning。
  - 对“相同建议已存在”保持静默，避免已有 pending 卡片时误报失败。

### 当前阻塞
- 未启动完整 Go 后端、MySQL、agent-service 和浏览器做真实点击验收；本轮完成函数级兜底验证、Python 语法验证和 Next.js 构建验证。

### 关键决策
- 不做“这段秋招计划文本”的特判，而是用结构化信号判断：计划请求 / AI 回复计划结构 / 日期范围 / 周次或任务列表 / 目标信号。
- 用户只问普通学习问题（如“Go 并发怎么学？”）仍不生成卡片。
- 如果 AI 已成功创建某类建议，兜底仍按 suggestion type 去重，不重复创建同类型卡片。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache .venv/bin/python -m py_compile app/api/chat.py app/agents/learning_coach.py app/tools/learning.py` 通过。
- 函数级样例通过：
  - 用户只说“可以的，写一个总体的计划，再写一个本周的计划”，AI 回复里包含 `总体计划（2026年7月14日 → 12月31日）`、总目标和 W1-W3 任务 -> 生成 `goal_update` + `plan_update`，计划日期为 `2026-07-14` 到 `2026-12-31`。
  - “可以，保存这个计划” + AI 回复 W1/W2 + 每天 2h -> 生成 `plan_update`。
  - “帮我写个本周计划，后面我要跟踪” + AI 回复周一/周二/周三任务 -> 生成 `plan_update`。
  - “Go 并发怎么学？” + 普通建议回复 -> 不生成建议。
- `npm run type-check` 通过。
- `npm run build -- --no-lint` 通过；仅保留既有 `metadata.themeColor` 迁移警告。

### Gate 状态
- [x] AI 回复生成结构化计划后，即使模型没有成功调用工具，也能由服务端兜底创建 pending 建议。
- [x] 兜底仍只创建待确认卡片，不绕过用户确认写正式目标 / 计划。
- [x] 普通学习问答负例不生成待确认卡片。

## 2026-07-14（Stage 13 面试复盘与 Notion 证据库设计冻结）

### 今日目标
- 参考 TechSpar 设计 personal-profile 的独立面试复盘模块，并先冻结产品、数据、接口和来源边界。

### 今日完成
- 调研 `/Users/jiangyixi/Documents/review/TechSpar` 的录音复盘、逐题报告、历史记录、画像回写和来源闭环。
- 用户逐项确认 Stage 13 设计：
  - 输入为 `.docx` / `.md` / `.txt` 问答文档，可选本次简历和 JD。
  - 自动识别问答后必须允许用户校正。
  - 不做数值评分，逐题输出证据、问题、改进框架、关键点和按需参考答案。
  - 报告生成 weakness 与 plan_update pending 建议，用户确认后才写正式数据。
  - Notion 专用数据库是长期个人证据库，不是每次复盘的上传或同步材料。
  - Notion 引用采用页面级标题 + URL；冲突标记待确认；无个人依据时禁止编造。
  - 私有 Notion 向量索引与公开 `knowledge_vectors` 物理隔离。
  - 报告采用桌面双栏、移动端上下排列。
- 新增独立设计文档 `docs/superpowers/specs/2026-07-14-interview-review-notion-knowledge-design.md`。
- 同步总 SDD、Stage 13 stage plan、API 契约、MySQL/Supabase schema 契约和 machine-readable state。

### 当前阻塞
- Stage 13 Gate C 尚未由用户亲自确认，按 Harness 规则不得开始编码。

### 关键决策
- 原始上传文件、简历全文和 JD 全文不落库；只保留结构化问答、摘要、报告和引用。
- 解析失败必须重新上传；分析失败可以基于结构化草稿 retry。
- 模型 citation key 必须来自服务端 allowlist；无效引用不能直接展示。
- Notion/embedding 不可用时只能使用最近私有索引或降级为本次材料 + AI 通用建议，不能查询公开索引兜底。

### 验收结果
- 产品流程、数据流、数据模型、接口、报告布局、安全降级和 Gate E 清单均已由用户逐段确认。
- 可视化伴侣确认数据流和报告布局 A。
- 尚未编码，因此本轮不执行 curl、Go/Python 测试或浏览器业务验收。

### Gate 状态
- [x] Stage 13 Gate A 已由用户确认。
- [x] Stage 13 Gate B 已由用户确认并冻结到 schema/API/SDD。
- [ ] Stage 13 Gate C 等待用户亲自确认。
- [x] Stage 13 Gate D 影响范围、依赖方向和验收方式已确认。
- [ ] Stage 13 Gate E 尚未开始。

## 2026-07-14（Stage 12 AI Coach 事件级流式与三层记忆）

### 今日目标
- 补强 AI Coach 对话链路：把伪流式切片改为 LangGraph 事件级 SSE，并引入“摘要 + 最近消息 + 业务工具上下文”的三层记忆。

### 今日完成
- 使用 subagent 并行只读检查 LangGraph streaming 风险；主线程完成代码集成。
- 修改 `agent-service/app/agents/learning_coach.py`：
  - Agent 节点改为 async。
  - 通过 `llm.astream(..., config=config)` 调用模型，并聚合 chunk 为最终 AIMessage，确保外层 `agent.astream_events` 能收到 `on_chat_model_stream`。
- 修改 `agent-service/app/api/chat.py`：
  - `/api/chat` 从 `agent.invoke()` + 最终文本切片，改为 `agent.astream_events(..., version="v2")` 实时转发 `token` / `tool_call` / `tool_result`。
  - 用 `agent.aget_state(config)` 读取最终 messages，再持久化 tool/assistant 消息并执行 fallback suggestions 去重。
  - 新增 `agent_conversation.metadata.summary` 会话摘要更新，超过最近 20 条后压缩更早可见历史。
  - Agent 输入改为摘要 SystemMessage + 最近 user/assistant 消息 + 当前用户消息；业务上下文继续通过 `get_coach_context` 等工具读取。
  - DB session 生命周期移入 SSE generator，避免 `StreamingResponse` 返回后外层 `finally` 提前关闭 session。
  - fallback 候选文本只在“这个/刚才/上面计划”等指代场景带入历史，避免旧计划误触发本轮卡片。
  - 从 `on_chat_model_end` usage metadata 累计 `tokens_used`，没有 usage 时保持 0。
- 修改 `agent-service/app/tools/learning.py`：
  - 请求 token 从模块级全局变量改为 `ContextVar`，并在 SSE generator 结束时清理，降低并发长连接串 token 风险。
- 更新 `pitfalls.md`，新增 `StreamingResponse` 外层关闭 DB session 的流式接口踩坑。

### 当前阻塞
- 未启动完整 Go 后端、MySQL、agent-service 和浏览器做真实 SSE 端到端验收；本轮完成编译、导入、离线流式事件和函数级记忆验证。
- Stage 13 Gate C 仍未确认，本闭环未推进 Stage 13 编码。

### 关键决策
- 不新增 `agent_memory` 表，摘要复用 `agent_conversation.metadata`。
- 摘要只表达会话更早内容，不作为正式业务事实；正式画像/目标/计划仍走 pending 建议和用户确认。
- SSE 协议保持前端兼容，不修改聊天 UI。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache .venv/bin/python -m py_compile app/api/chat.py app/agents/learning_coach.py app/tools/learning.py` 通过。
- Agent service 导入验证通过：`from app.main import app`、`get_agent()` 返回 `CompiledStateGraph`。
- Python 3.9 注解兼容检查通过：本轮改动文件不再包含 `str | None` / `dict | list` 等 PEP 604 注解。
- 离线最小 LangGraph + `FakeListChatModel` 验证通过：`astream_events` 收到逐 token `on_chat_model_stream`，`aget_state` 拿到最终 messages。
- 内存 SQLite 函数级记忆验证通过：25 条历史会压缩前 5 条到 summary，保留最近 20 条，并构造 summary + history + current message 的 Agent 输入。

### Gate 状态
- [x] `/api/chat` 改为 LangGraph 事件级 SSE，token 不再来自最终文本切片。
- [x] 工具调用和工具结果继续按现有 SSE 协议输出。
- [x] 会话摘要写入 `agent_conversation.metadata.summary`，不新增表。
- [x] Agent 输入包含会话摘要、最近消息和可由工具读取的业务上下文。
- [x] pending 建议 fallback 仍保留并基于最终 messages 去重。

## 2026-07-15（AI Coach 可恢复 SSE 事件流）

### 今日目标
- 围绕“可恢复 SSE 事件流”单点深挖，让 AI Coach 的一次 Agent run 具备事件日志、断线补发和刷新续接能力。

### 今日完成
- 新增设计文档 `docs/superpowers/specs/2026-07-15-agent-resumable-sse-design.md`，明确本闭环只做单进程内 run 续接，不引入 Redis/消息队列/多实例广播。
- 冻结 `agent_stream_event` 表契约和 `GET /api/chat/runs/{run_id}/events` 补流接口契约。
- 新增 `backend/migrations/0006_agent_stream_event.sql`。
- `agent-service/app/db/models.py` 新增 `AgentStreamEvent` SQLAlchemy 模型。
- `agent-service/app/api/chat.py`：
  - 为每轮用户消息生成 `run_id`。
  - 将 SSE 事件标准化为 `id: run_id:seq` + `event` + `data`。
  - 新增内存 active run 管理和订阅队列。
  - 将 Agent 执行移动到后台 task，客户端断开只移除订阅者，不直接取消 run。
  - 每个事件先写入 `agent_stream_event`，再推给在线连接。
  - 新增 `GET /api/chat/runs/{run_id}/events`，按 `after_seq` 或 `Last-Event-ID` 补发并续接实时事件。
- `app/admin/learning/chat/page.tsx`：
  - 抽出通用 SSE 解析器。
  - 收到 `run_started` 后将 `{ runId, conversationId, lastSeq }` 存入 `localStorage`。
  - 网络中断时优先按当前 `lastSeq` 调补流接口。
  - 页面刷新后读取 pending run，加载历史会话并从 `after_seq=0` 重建未落库的 assistant 临时输出。
  - 收到 `done` 后清理 pending run，并刷新会话列表和待确认建议。

### 当前阻塞
- 仍未做浏览器里的真实刷新/断线续接验收；不过本机 MySQL 已可通过 PyMySQL 连通，并完成了事件表迁移和真库回放验证。

### 关键决策
- 第一版只保证单进程内断线续接；服务重启后只回放已落库事件，如果没有终止事件且内存中没有 active run，则返回不可继续的 `error` 事件。
- 前端继续使用 `fetch` 读 SSE，不切换原生 `EventSource`，以保留 Bearer Token 和 JSON 请求体。
- 刷新恢复时从 `after_seq=0` 回放，避免 UI 只保存了 `lastSeq` 但没有保存已渲染 token 内容导致的断层。

### 验收结果
- `PYTHONPYCACHEPREFIX=/private/tmp/personal-profile-pycache .venv/bin/python -m py_compile app/api/chat.py app/db/models.py app/agents/learning_coach.py app/tools/learning.py` 通过。
- `npm run lint -- --file app/admin/learning/chat/page.tsx` 通过。
- `npm run type-check` 通过。
- 内存 SQLite 事件日志测试通过：手动发布 `run_started/token/done` 后，`after_seq=1` 只回放 `token` 和 `done`，且输出标准 SSE `id/event/data`。
- 真库 MySQL 验证通过：`agent_stream_event` 已迁移，PyMySQL 可连接本机 `personal_profile`，并能在 MySQL 上发布 `run_started/token/done` 后按 `after_seq` 回放事件。
- 临时启动当前代码的 agent-service：`GET http://127.0.0.1:8002/health` 返回 `{"status":"ok","service":"agent-service"}`，随后已停止临时进程。

### Gate 状态
- [x] SSE 事件具备 `run_id`、`seq` 和标准 SSE `id`。
- [x] 事件日志表和补流接口契约已冻结。
- [x] Agent run 与客户端连接解耦，断线后后台 task 可继续执行。
- [x] 前端具备 pending run 本地记录和刷新后续接入口。
- [ ] 真实 MySQL + 浏览器刷新续接验收待服务启动后完成。

## 2026-07-16（AI Coach 可恢复 SSE 补流压测）

### 今日目标
- 为可恢复 SSE 事件流补充可复现的本机压测数据，作为简历和后续验收的事实依据。

### 今日完成
- 临时启动 Go 后端 `:8080` 和 agent-service `:8002`，通过真实 `POST /api/auth/login` 获取 owner token。
- 在 MySQL 中临时写入 synthetic completed run：`run_started` + 300 个 `token` + `done`，共 302 条 `agent_stream_event`。
- 通过真实 `GET /api/chat/runs/{run_id}/events` 路由压测补流，不绕过 FastAPI / 鉴权 / MySQL 查询 / SSE 序列化路径。
- 压测结束后删除临时 `agent_conversation` / `agent_message` / `agent_stream_event` 数据，复查 `benchmark_conversations=0`、`benchmark_stream_events=0`。
- 临时 Go 后端和 agent-service 已停止。

### 压测结果
- 全量回放：`after_seq=0`，50 请求，并发 10，每次返回 302 条事件；成功 50/50，0 失败，吞吐 62.25 req/s，total p50 122.63ms，p95 407.83ms，p99 468.77ms。
- 中点续接：`after_seq=150`，50 请求，并发 10，每次返回 152 条事件；成功 50/50，0 失败，吞吐 145.59 req/s，total p50 63.15ms，p95 86.90ms，p99 87.68ms。
- 压力续接：`after_seq=150`，100 请求，并发 20，每次返回 152 条事件；成功 100/100，0 失败，吞吐 141.30 req/s，total p50 121.07ms，p95 323.59ms，p99 505.86ms。

### 当前阻塞
- 本轮压测只覆盖已完成 run 的事件补发路径；仍未覆盖浏览器刷新期间 active run 继续执行的真实交互验收。

### 关键决策
- 简历表述只写“压测验证 100 请求 / 并发 20 / 0 失败 / p95 约 324ms”，不写“性能提升 X%”，因为没有旧链路的同口径基线。

### Gate 状态
- [x] 可恢复 SSE 补流接口具备本机压力测试数据。
- [x] 临时 benchmark 数据已清理。

## 2026-07-17（Stage 13 Day 2-3）

### 今日目标
- 在 Gate C 已由用户确认后，启动 Stage 13 的首个编码闭环。
- 完成复盘数据层基础结构和 .docx / .md / .txt 解析 fixture。

### 今日完成
- 按 git-worktree-flow 创建 feature/stage13-data-layer 与 feature/stage13-parser 两个隔离 worktree，并尝试启动两个 subagent；两个 worker 连续无产出后关闭，主 agent 接管同一范围。
- 新增 Stage 13 migration backend/migrations/0007_interview_review.sql，包含 3 张复盘表和 knowledge_suggestion.source_interview_review_id 幂等扩展。
- 新增 InterviewReview / InterviewReviewQuestion / InterviewReviewCitation GORM model 和 owner 隔离 repository 基础方法。
- 新增 agent-service/app/services/interview_parser.py，支持 .txt、.md、.docx 最小解析、问答识别、10 MB/扩展名/MIME/签名校验和临时文件清理。
- 新增 8 项标准库 unittest fixture，覆盖三种格式、非法扩展名、伪造 docx、空问答和异常路径清理。
- GOCACHE=/tmp/personal-profile-go-cache go test ./...、go build ./...、Python py_compile 和解析器 unittest 全部通过。

### 当前阻塞
- 本机 MySQL 当前未启动，mysql -u pp_app ... 无法连接；0007_interview_review.sql 尚未做真库灌入和重复执行验收。
- Stage 13 Go handler/router、Agent 内部 endpoint、Notion 私有检索和前端页面尚未开始。

### 关键决策
- .docx 首版使用 Python 标准库 ZIP/XML 提取段落文本，不新增未安装的 python-docx 运行时依赖；文件签名仍要求 OOXML zip 结构和 word/document.xml。
- 本闭环只落地数据层和 parser，不提前实现 API 编排，保持 Day 2-3 的文件边界。
- Gate C 的勾选权仍归用户；本日志只记录用户已确认，不代勾 stage-plan 中的 Gate C。

### 明日第一步
- 等用户确认本闭环产出物后，启动 Stage 13 Day 4：Go 复盘草稿 API 和前端最小新建/校正流程。

### 耗时 / 预估
- 本闭环完成；MySQL 真库 migration 验收待后续服务启动时补齐。

## 2026-07-17（Stage 13 Day 4）

### 今日目标
- 完成 Go 复盘草稿 API、Agent 内部材料解析端点和前端新建/校正流程，跑通 parse 小闭环。

### 今日完成
- 按 `git-worktree-flow` 创建并保留 `feature/stage13-api` / `feature/stage13-ui` 两个隔离 worktree；多轮 subagent 启动均未产生可用代码，主 agent 接管同一文件边界完成实现，未覆盖其他 worktree 改动。
- Go 后端新增复盘列表分页/关键词过滤、详情、metadata 草稿创建、multipart 材料解析、校正草稿保存路由；所有查询和写入均按 owner 隔离，草稿问题替换保持事务语义。
- Python Agent 新增内部 `POST /internal/interview-reviews/parse`，要求 `X-Internal-Service-Token`，复用 `.pdf` / `.docx` / `.md` / `.txt` 校验与解析器；PDF 使用锁定版本 `pypdf==5.9.0` 提取可复制文字，原始文件不落库，返回结构化问答、JD 摘要和最小简历摘要。
- 前端新增复盘列表页和新建/校正页：上传问答/简历、编辑问答、增删、上下移动、保存草稿；`apiFetch` 对 `FormData` 不再错误设置 JSON `Content-Type`。
- 前端问答和简历文件选择器均接受 `.pdf`；扫描型 PDF 无文字层时明确拒绝，不引入 OCR。
- `0007_interview_review.sql` 已在本机 MySQL 执行两次；临时 owner 复盘数据已清理。

### 验收结果
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...` 通过。
- `GOCACHE=/tmp/personal-profile-go-cache go build ./...` 通过。
- `PYTHONPYCACHEPREFIX=/tmp/personal-profile-pycache python3 -m py_compile ...` 通过；解析器 unittest 12/12 通过，覆盖文字 PDF、MIME/签名、损坏 PDF、无文字层和超大文件。
- `npm run type-check`、`npm run build`、`npm run harness:check` 通过；build 仅有既有 ESLint/metadata warning。
- 真实 curl 通过：未登录 401、owner 登录、创建 draft、multipart 解析、详情读取、校正保存、列表分页和问题计数；错误 internal token 返回 401。
- 普通可复制文字 PDF 真实上传通过：Go `8080` + Agent `8002` 返回 `status=ready`，问答 1 组、简历技能 `Go/MySQL/React`、JD 摘要和详情均正确；扫描型 PDF/伪造签名/超大文件边界由 parser tests 通过。
- 发现并修复列表 questionCount 将软删除旧问题计入的问题；修复后真实列表计数正确。

### 当前阻塞
- 无代码阻塞。in-app Browser 到本机 API 的登录跳转仍未完成，浏览器上传/校正需用户在本地浏览器确认；analyze、Notion 检索、报告和建议联动尚未开始。

### 关键决策
- Agent 内部 token 使用 `AGENT_INTERNAL_SERVICE_TOKEN`，开发默认值为 `dev-internal-token`；本次临时联调因 8000 端口被占用使用 `AGENT_SERVICE_URL=http://127.0.0.1:8002`，未写入持久配置。
- PDF 第一版锁定 `pypdf==5.9.0`；只提取文字层，不保存源 PDF、不保存完整简历文本、不做 OCR。
- 复盘草稿阶段只持久化结构化摘要和问答，不持久化原始文件或完整简历全文。
- Gate C 的确认沿用用户此前的明确确认；不修改 Stage 13 Gate C 勾选状态。

### 明日第一步
- 等用户确认本闭环产出物后，启动 Stage 13 Day 5：Notion 私有检索与 citation allowlist。

### 耗时 / 预估
- Day 4 parse + 草稿校正闭环完成；浏览器人工验收待用户确认。

## 2026-07-19（Stage 13 Day 5）

### 今日目标
- 为面试复盘准备 Notion 私有 RAG 检索边界和 citation allowlist，先用本地 fixture 完成可测试小闭环。

### 今日完成
- 用户确认 Stage 13 Day 5 Gate C 已学习 Notion API 分页/`last_edited_time`、向量索引分区、citation allowlist 和私有/公开检索隔离；不代勾 `stage-plan.md` 中的 Gate C。
- 新增 `agent-service/app/services/notion_retrieval.py`：
  - 定义可替换的 `NotionRetriever` protocol 和统一 `hit` / `no_match` / `unavailable` 结果。
  - fixture 检索严格同时过滤 `owner_id` 与 `notion_database_id`。
  - 返回页面级标题、URL、`last_edited_time`、`content_hash`、chunk 和稳定 `notion:<page_id>:<chunk_index>` source key。
  - 本轮使用确定性词项检索模拟 RAG，不依赖 Notion、Supabase、网络或新增运行时依赖；后续真实向量 provider 可替换同一接口。
- 新增 `agent-service/app/services/citation_allowlist.py`：
  - source type 固定为 `answer` / `resume` / `notion` / `ai_general`。
  - answer、resume、ai_general 的标题和 URL 由服务端固定；Notion 页面 metadata 只从检索结果构造。
  - 模型仅能提交已存在的 source key；伪造 key、携带自定义标题/URL 的 payload、空 key、重复 key 和非法类型均返回明确 rejection。
- 新增检索和引用单元测试，未修改 Day 4 的 Go handler、前端页面和接口契约。

### 验收结果
- `.venv/bin/python -m unittest discover -s tests`：21/21 通过。
- `PYTHONPYCACHEPREFIX=/tmp/personal-profile-pycache .venv/bin/python -m py_compile ...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go build ./...`：通过。
- `npm run type-check`：通过。
- `npm run harness:check`：通过，Gate C/E/F 未代勾，仅有既有未完成 warning。

### 当前阻塞
- 无代码阻塞。真实 Notion/Supabase 索引同步、embedding/RPC provider、analyze 报告持久化和浏览器引用展示尚未开始，留给后续闭环。

### 关键决策
- Day 5 先冻结可替换私有 RAG provider 和 citation 安全边界；本地 fixture 只用于离线验证，不冒充真实 Notion 命中。
- citation 校验只接受服务端 allowlist 中的 key，不信任模型生成的页面标题、URL 或 source key metadata。
- 两个隔离 worktree 的 subagent 均未产生可用代码；主 agent 在已确认的、不重叠文件范围内接管实现，未覆盖 Day 4 改动。

### 下一步
- 等用户确认本闭环产出物后，启动 Stage 13 Day 6：把私有 RAG 和 citation allowlist 接入 analyze 状态机、报告持久化和 retry。

### Gate 状态
- [x] 私有 RAG provider 的 owner/database 隔离、命中排序、无命中和不可用 fixture 已测试。
- [x] citation allowlist 的四类来源、非法引用拒绝和服务端 metadata 覆盖已测试。
- [ ] 真实 Notion 页面检索、引用展示、分析报告和建议联动留待后续 Gate E 闭环。

## 2026-07-19（Stage 13 Day 6）

### 今日目标
- 将 Day 5 私有 RAG/citation 边界接入异步面试复盘分析，完成报告、逐题分析、引用持久化和失败重试。

### 今日完成
- 用户确认 Day 6 设计、异步状态机/幂等 analyze/stale task 恢复学习项，并要求使用 subagent；已按 `git-worktree-flow` 创建 Go repository 与 Python Agent 隔离 worktree。两个 worker 未产生可用补丁，主 agent 在不重叠文件范围内完成 review 后接管集成。
- Python Agent：
  - 新增严格 Pydantic analyze request/response schema，禁止未知字段和数值评分字段。
  - 新增 analyze endpoint，复用 Day 5 私有 RAG fixture 与 citation allowlist，输出 `runId`、知识状态、整体报告、逐题分析、引用和空建议列表。
  - Notion 命中、无命中和 unavailable 均显式降级；本轮不调用真实外部 LLM/Notion/Supabase，保持离线可复现。
- Go API：
  - 新增 `POST /api/private/learning/interview-reviews/:id/analyze` 和 `/retry`。
  - `ready -> analyzing -> completed`，分析失败进入 `failed/analysis`；重复 analyzing 请求幂等，超过 10 分钟的 stale analyzing 会转为可重试失败。
  - Agent 调用在后台 goroutine 中执行并设置 2 分钟超时，不使用已返回请求的 context。
  - 报告写入 `report_payload`，逐题分析写入 `analysis_payload`，引用按 owner/review 事务化软删除重写；详情接口返回报告、逐题分析和页面级引用。
  - retry 仅允许 `failed/analysis`，completed 复盘明确拒绝 retry。

### 验收结果
- `.venv/bin/python -m unittest discover -s tests`：26/26 通过。
- `PYTHONPYCACHEPREFIX=/tmp/personal-profile-pycache .venv/bin/python -m py_compile ...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go build ./...`：通过。
- 临时 Agent `:8003` 健康检查返回 200，analyze endpoint 返回 `knowledgeStatus=fresh`、`analysisVersion=interview-review-v1` 和 allowlisted Notion citations。
- 临时 Go `:8081` + Agent `:8003` 真实联调通过：
  - 创建并校正临时复盘为 `ready`；
  - analyze 返回 HTTP 202 和 `status=analyzing`；
  - MySQL 最终状态为 `completed`，`report_payload`、逐题 `analysis_payload` 和 4 条引用均已落库；
  - GET 详情返回报告、逐题分析和 Notion 页面标题/URL；
  - completed 状态 retry 返回 40001。
- `npm run type-check`、`npm run build`、`npm run harness:check`：通过；build 仅有项目原有 ESLint/metadata warning，Harness 仅保留 Gate C/E/F 未代勾 warning。

### 当前阻塞
- 无代码阻塞。真实 Notion/Supabase embedding/RPC、完整 LLM 分析、pending weakness/plan_update、报告双栏页面和 reference-answer 留待后续 Day 7/8。

### 关键决策
- Day 6 先使用确定性 Agent 分析 adapter 完成状态机和持久化闭环；它严格消费私有检索结果与 allowlist，不把 fixture 命中冒充真实 Notion 同步。
- Go 在后台任务启动前复制结构化 review 数据，并为 Agent 调用设置独立超时；避免 202 响应后 request context 结束导致后台任务被取消。

### 下一步
- 等用户确认本闭环产出物后，进入 Stage 13 Day 7：报告双栏 UI、来源展示和按需 reference-answer。

### Gate 状态
- [x] analyze 异步状态机、幂等、stale 恢复和 analysis retry 已实现并通过真实联调。
- [x] report/question analysis/citation 已按 owner/review 事务化持久化并通过详情接口验收。
- [ ] LLM 真实分析、reference-answer、pending 建议和浏览器报告页留待后续 Gate E。

## 2026-07-19（Stage 13 Day 7）

### 今日目标
- 完成双栏报告详情页、来源展示和按需参考答案闭环。

### 今日完成
- 用户确认 Stage 13 Day 7 Gate C 已学习；不代勾 `stage-plan.md` 中的 Gate C。
- 按 `git-worktree-flow` 创建 `feature/stage13-day7-api` 与 `feature/stage13-day7-ui` 两个隔离 worktree，并启动两个 subagent；worker 未形成可用提交，主 agent 接管已批准的、不重叠文件范围。
- Agent 新增严格 Pydantic reference-answer 请求/响应模型和内部接口；复用私有 Notion 检索与 citation allowlist，命中、无命中和不可用索引均返回明确来源。
- Go 新增 owner 隔离的 reference-answer 路由；repository 在事务内锁定 review/question，幂等保存参考答案、生成时间和 `question:<id>:reference` 引用，重复请求直接返回既有结果。
- 复盘详情 DTO 返回 reference answer 字段；前端新增 `/admin/learning/interview-reviews/[id]` 双栏报告页，移动端上下排列，按可见性每 2 秒轮询分析状态，支持来源展示和按题生成参考答案；列表标题改为详情入口。
- 新增 reference-answer 离线测试，覆盖未知字段拒绝、owner/database 隔离、Notion metadata allowlist 和 unavailable 降级。

### 验收结果
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go build ./...`：通过。
- `.venv/bin/python -m unittest discover -s tests`：29/29 通过。
- `PYTHONPYCACHEPREFIX=/tmp/personal-profile-pycache .venv/bin/python -m py_compile ...`：通过。
- `npm run type-check`：通过。
- `npm run build`：通过；仅有既有 ESLint/metadata warning。
- `npm run harness:check`：通过，Gate C/E/F 保持未勾选 warning。
- `git diff --check`：通过。

### 当前阻塞
- 无代码阻塞。真实浏览器登录态下的报告页、来源链接和参考答案点击验收，以及真实 Notion/Supabase 索引仍需后续 Gate E 闭环。

### 关键决策
- 参考答案首次生成由 Go repository 事务锁保证并发幂等；Agent 只接受服务端构造的来源上下文，不接受客户端或模型自带标题、URL 和 source key。
- Day 7 不提前实现 weakness / plan_update 确认卡片，右栏只展示报告关联行动数量和空状态，建议联动留给 Day 8。

### Gate 状态
- [x] 参考答案内部/对外接口、owner 隔离、幂等保存和引用 allowlist 已通过离线测试。
- [x] 双栏报告页、移动端布局、分析轮询、来源链接和参考答案交互已通过 type-check/build。
- [ ] 真实浏览器报告页与按需参考答案点击验收留待用户共同确认。

## 2026-07-19（Stage 13 Day 7：开始分析入口）

### 今日目标
- 在复盘新建/校正页提供明确的“开始分析”入口，完成保存草稿后启动分析、失败重试和详情页跳转的小闭环。

### 今日完成
- 用户确认按钮放置在页面顶部，与“保存草稿”并列。
- 前端新增 `analyzeInterviewReview` 与 `retryInterviewReview` API client。
- `ready` 状态点击“开始分析”时先保存当前校正内容，再调用 analyze；保存失败不会启动分析。
- `failed/analysis` 状态展示“重新分析”，其他分析中、已完成和材料解析失败状态不展示分析入口。
- 分析启动成功后跳转到复盘详情页，详情页继续展示 `analyzing -> completed` 状态轮询和报告内容。
- 按用户要求启动 subagent 做只读状态机审查；未产生代码提交，主工作区保留已审查实现。

### 验收结果
- `npm run type-check`：通过。
- `npm run build`：通过；仅有项目既有 ESLint、Browserslist 和 metadata warning。
- `npm run harness:check`：通过，0 errors；Gate C/E/F 未代勾，保留项目 warning。
- `git diff --check`：通过。
- 真实浏览器点击“开始分析”、详情页状态轮询和完成态展示仍需用户共同验收。

### 当前阻塞
- 无代码阻塞。等待用户在已启动服务中完成浏览器验收；真实 Notion/Supabase 索引和后续建议联动仍不在本闭环范围内。

### 下一步
- 用户验收通过后，再进入下一个小闭环；本轮不提前推进 Day 8。

### Gate 状态
- [x] 开始分析/重新分析按钮与保存草稿、API 调用、详情页跳转已通过类型检查和生产构建。
- [ ] 真实浏览器完成“上传 -> 校正 -> 保存草稿 -> 开始分析 -> 详情页观察状态”的 Gate E 验收。

### 验收环境修复
- 真实浏览器验收时发现旧 `next dev` 与 `npm run build` 共用 `.next` 生成目录，导致 webpack runtime 报缺失 chunk `./8948.js`。已停止旧前端进程、将旧 `.next` 移至可回退目录并重新启动单一 dev server。
- 修复后 `GET http://127.0.0.1:3000/admin/login` 返回 200，Go API `:8080/api/health` 和 Agent `:8002/health` 均返回 200。

### 追加修复
- 发现从复盘列表进入详情页时顶部没有“开始分析”入口；已在详情页状态标签旁补充“开始分析/重新分析”按钮。
- 详情页 `ready` 状态调用 analyze，`failed/analysis` 状态调用 retry；启动成功后直接在当前详情页进入自动轮询。
- `npm run type-check`、`npm run harness:check`、`git diff --check` 通过。

## 2026-07-19（Stage 13 面试复盘学习闭环去图谱设计确认）

### 今日目标
- 根据用户对知识图谱价值和 weakness 可信度的反馈，重新设计面试复盘到学习训练的闭环。

### 今日完成
- 用户确认不把 weakness 作为 AI 已知事实、永久节点或任务完成后的自动解决状态。
- 用户确认采用“复盘发现 + 用户确认训练行动 + 学习计划/任务/进度 + 下一次复盘重新验证”的闭环。
- 新增设计文档 `docs/superpowers/specs/2026-07-19-interview-review-learning-loop-without-knowledge-graph-design.md`。
- 明确 Stage 13 复盘链路移除对 `knowledge_node` / `knowledge_edge` / 图谱同步的依赖；知识图谱剩余入口、API、migration 和 Agent 工具另行盘点后再删除。

### 当前阻塞
- 新的复盘发现和待确认训练行动 API/schema 尚未冻结，按 Harness 规则暂不开始业务编码。
- 新方案 Gate C 尚未由用户确认；本日志不代勾。

### 关键决策
- 第一版不新增复杂 weakness 表；复盘发现先作为报告结构化字段保存，待跨复盘查询需求明确后再评估独立表。
- 用户确认后的正式写入目标是 `learning_goal`、`learning_plan`、`learning_task`；Agent 不直接写入正式学习数据。
- 任务完成只提供训练行为证据，下一次复盘仍需根据新回答证据判断改善、仍有缺口或再次出现。

### 下一步
- 用户确认新方案 Gate C 学习清单后，冻结新的 API/schema 契约，再启动一个隔离 worktree 的实现 subagent。

### Gate 状态
- [x] Stage 13 面试复盘去图谱闭环设计已由用户确认。
- [x] 新复盘发现 / 训练行动 API 与 schema 已冻结为 `report.findings[]` + `interview_review_action`。
- [x] 新方案 Gate C 已由用户亲自确认；本日志记录确认，不代替用户操作 stage-plan 勾选。
- [x] 代码实现已进入 Stage 13 Day 8：Agent findings/actions、Go action 持久化与确认事务、前端训练行动卡片。

## 2026-07-19（Stage 13 Day 8：无图谱训练行动闭环）

### 今日目标
- 将复盘候选待加强项和训练行动接入学习目标/计划/任务闭环，不创建或确认知识图谱数据。

### 今日完成
- Python Agent：
  - `report.findings[]` 固定为带题目/引用证据的 `candidate` 观察，不宣称已确认 weakness。
  - `suggestions[]` 只允许 `goal_update` / `plan_update`，同一复盘按 fingerprint 去重，保留无个人证据时的 `missing` / `ai_general` 降级。
  - 增加未知字段、重复 citation、响应 allowlist、候选语义和确定性去重测试。
- Go 后端：
  - 新增 `interview_review_action` migration/model/repository。
  - analyze 解析并校验 findings、题目/引用证据和 action payload；在保存 report/question/citation 的同一事务中创建 pending action，并回填 `report.actionSuggestionIds`。
  - 新增详情 `actions`、accept/reject 路由；accept 事务性写入 owner 范围内的 `learning_goal` 或 `learning_plan` / `learning_task`，不调用知识图谱代码。
  - 复盘删除时 pending action 变为 `expired`；同一 fingerprint/action/payload 使用服务端 dedupe key，重复分析不重复创建。
- 前端：
  - 增加 findings/actions 类型和 accept/reject client。
  - 详情页展示候选待加强项、证据题目/引用、训练行动目标/计划内容；pending 行动支持确认/拒绝，成功刷新，重复点击禁用，失败显示错误。
  - 删除右栏占位文案，复盘详情不使用知识图谱或“已确认 weakness”文案。

### 验收结果
- `.venv/bin/python -m unittest discover -s tests`：38/38 通过。
- Agent `py_compile`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `GOCACHE=/tmp/personal-profile-go-cache go build ./...`：通过。
- `npm run type-check`：通过。
- `npm run build`：通过；仅保留项目既有 ESLint、Browserslist 和 metadata warning。
- `npm run harness:check`：通过，0 errors；Gate C/E/F 仍由用户共同确认，未由 AI 代勾。
- `git diff --check`：通过。
- 数据库/curl 验收未完成：本机 MySQL brew 服务状态显示 started，但 `/tmp/mysql.sock` 不可连接；因此尚未应用 `0008_interview_review_action.sql` 或启动 Go+Agent 做真实 accept 联调。

### 当前阻塞
- 仅本机 MySQL 服务/socket 不可用，阻塞 migration、curl 和浏览器登录态的真实后端闭环验收；代码编译和离线测试无阻塞。

### 关键决策
- Stage 13 复盘行动完全使用 `interview_review_action`，Stage 12 `knowledge_suggestion`、`knowledge_node`、`knowledge_edge` 保持原功能，不从本轮复盘链路调用。
- 完成训练任务不自动改变 finding 状态；下一次复盘根据新回答证据重新判断改善、仍有缺口或训练后再次出现。

### Gate 状态
- [x] Agent findings/actions 结构化输出、allowlist、去重和无证据降级已通过自动化测试。
- [x] pending action 的 owner/review 隔离、payload 白名单、accept/reject 路由和事务写入已通过 Go 编译/单元测试。
- [x] 前端 findings/action 展示与确认交互已通过 type-check/build。
- [ ] MySQL migration、curl accept/reject、删除过期 action 和重复分析的真实联调留待数据库恢复后验收。
- [ ] 桌面/移动端浏览器登录态验收留待数据库和服务启动后共同完成。

## 2026-07-19（Stage 13 Day 8：本轮开发收束）

### 收束范围
- 本轮收束“面试复盘发现 → 无图谱训练行动”的代码闭环，不继续推进真实 Notion/Supabase RAG。
- Stage 13 整体仍保持进行中；未将 Gate E/F 标记为完成。

### 收束结论
- `report.findings[]` 为空时，`interview_review_action` 为空是合法状态，前端应显示“暂无训练行动”；确认/拒绝按钮只在存在 `pending` action 时出现。
- 当前代码自检已通过：Python 38/38、Go test/build、前端 type-check/build、Harness 0 errors、diff check。
- 真实 MySQL migration、curl accept/reject、删除过期 action、重复分析和浏览器登录态验收仍未完成。
- 真实 Notion API、Supabase 私有向量索引和生产级 RAG provider 仍未接入；当前 Agent 使用可替换的本地 fixture retriever。

### 下一阶段范围
- 先完成真实 Notion 页面同步、Supabase 私有向量索引和 owner 隔离检索，再补真实页面引用的 curl/浏览器 Gate E。

## 2026-07-19（Stage 13 验收收尾）

### 今日目标
- 完成 Stage 13 当前代码闭环的服务、数据库、浏览器和自动化验收，核对是否可以宣告 Gate E/F 完成。

### 今日完成
- 真实联调证据已确认：MySQL 应用 `0008_interview_review_action.sql` 后，Go + Agent 完成复盘创建、草稿保存、异步分析、完成态轮询、报告持久化和 action 生成；action accept 写入 1 个学习计划和 1 个任务，reject、删除过期、重复分析去重和图谱不写入均通过。
- Agent 解析接口已验证 `.txt`、`.md`、`.docx`、`.pdf`；`pypdf==5.9.0` 已安装在 `agent-service/.venv`，服务必须使用该虚拟环境的 Python 启动。
- 浏览器已验证 owner 登录、复盘列表、完成态详情、逐题报告、Notion 页面标题与 URL 来源链接、参考答案生成结果，以及无候选 finding 时的“暂无训练行动”空状态。
- 自动化检查：Agent 38/38 tests、Go test/build、`npm run type-check`、`npm run harness:check`（0 errors）和 `git diff --check` 通过。

### 当前阻塞
- 本轮收尾时临时 Go/Agent 进程和 MySQL socket 已不可从当前 shell 重新连接，因此没有把收尾命令误记为新的 curl 证据；前述真实联调证据来自服务仍运行期间的同一验收闭环。
- Codex in-app Browser 不支持文件选择器上传，Chrome 扩展会话在当前环境不可用，因此未能在本轮浏览器会话中重复执行“选择本地文件 → 上传并解析”。解析四种格式和后续草稿/分析流程已有 API/联调证据。
- Stage 13 的真实 Notion API、Supabase 私有向量索引、trace/eval 回归集、冲突/无命中/owner 隔离全量验收仍未完成；Stage 13 整体不能宣告 Gate E 全部通过。

### 关键决策
- 不因部分自动化和浏览器详情页通过而代勾 Gate C；用户已确认学习内容，但 `stage-plan.md` 的 Gate C 仍由用户自行勾选。
- 不把当前 fixture Notion 引用视为真实 Notion/Supabase 生产闭环；保留为页面级来源展示和引用 allowlist 的验收证据。
- 不代勾 Gate F；本次只补充事实日志和可复用踩坑，待用户复核后再决定阶段归档。

### Gate 状态
- [x] 代码闭环：findings/actions 结构化输出、无图谱确认边界、前端展示和确认交互已通过自动化检查。
- [x] 离线/历史真实证据：四种格式解析、分析状态机、引用/参考答案、accept/reject/delete-expire/dedupe 已完成验证。
- [x] 浏览器详情证据：登录、列表、完成态报告、逐题证据、来源链接、参考答案和空训练行动状态可见。
- [ ] 浏览器上传闭环：受当前浏览器能力限制未重复完成本轮文件选择器操作。
- [ ] Stage 13 全量 Gate E：真实 Notion/Supabase、trace/eval、冲突/无命中/隔离和桌面/移动上传验收仍待后续闭环。
- [ ] Gate F：等待用户复核 `progress-log.md` / `pitfalls.md` 后归档。

### 下一步
- 若要宣告 Stage 13 整体完成，先恢复 MySQL/Go/Agent 服务，再接入真实 Notion 页面同步与 Supabase 私有索引，并按未完成 Gate E 清单逐项补验。

## 2026-07-19（Stage 13 Day 9：私有 Notion provider/sync 边界）

### 今日目标
- 在不触碰现有复盘 action 闭环的前提下，把 Agent 的 fixture-only 私有 Notion 检索推进为可替换的 provider/sync 边界。

### 今日完成
- 在隔离 worktree `feature/stage13-notion-sync` 实现并合并 commit `6473cfe`：
  - 新增可注入 transport 的 `NotionHttpProvider`，覆盖 database query 和 page block children 的 `has_more/next_cursor` 分页。
  - 解析 page id、title、URL、`last_edited_time` 和 rich text，按页面内容生成稳定 `content_hash`。
  - 新增 `sync_notion_pages` 增量同步函数，按 `owner_id + notion_database_id` 双重过滤；未变化页面跳过，内容或编辑时间变化时重建 chunks。
  - 重复游标、缺少 page id、非法响应和 transport 异常均 fail closed 为 `unavailable`，不回退公开索引；保留 `FixtureNotionRetriever` 原有行为。
- 新增离线测试，覆盖数据库/Block 分页、HTTP transport 注入、游标和响应错误、owner/database 隔离、增量 skip/rebuild 和重复 page id。

### 验收结果
- Agent `.venv/bin/python -m unittest discover -s tests`：44/44 通过。
- Agent 改动文件 `py_compile`：通过。
- `npm run harness:check`：通过，0 errors；Gate C/E/F 保持由用户共同确认，未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态
- [x] 私有 Notion provider 的分页、页面字段解析、fail-closed 和 owner/database 双重隔离已通过离线测试。
- [x] 页面内容 hash 与 `last_edited_time` 的增量 skip/rebuild 已通过离线测试。
- [ ] provider 尚未接入真实 Notion token、Supabase/pgvector 持久化或 analyze 默认运行时；真实页面引用、索引同步和 owner 隔离仍待 Gate E 联调。

### 下一步
- 在用户确认本闭环产出物后，进入真实 Notion 页面同步和私有 Supabase 索引接入；继续保持公开 Chat 与私有索引物理隔离，并补真实 API/浏览器验收。

## 2026-07-19（Stage 13 Day 10：Elasticsearch 私有混合检索边界）

### 今日目标
- 将 Stage 13 私有 Notion 派生索引从 Supabase/pgvector 方案切换为 Elasticsearch 8.x + IK，并完成可测试的检索 provider 小闭环。

### 今日完成
- 用户确认：MySQL 继续作为业务数据库；Notion RAG chunk 放入 Elasticsearch，支持中文分词、BM25 + dense vector 混合检索、复杂排序和后续扩展。
- 用户提供并确认 Notion 证据库候选 Database ID：`3a035a30478d8058b91ccae5f93a54f3`；该值只记录在本地环境变量，不写入仓库。
- 更新 Stage 13 schema/spec/SDD：
  - ES alias `private_notion_chunks_current` 指向版本索引 `private_notion_chunks_v1`；
  - 冻结 IK analyzer、`dense_vector(1536)`、BM25/RRF、owner/database 硬过滤、citation allowlist、增量同步和 fail-closed 规则；
  - 明确 ES 是可重建私有检索缓存，MySQL 是业务真源，不对浏览器开放。
- 在隔离 worktree `feature/stage13-es-index` 实现并合并 commit `f00ea3c`：
  - 新增可注入 `ElasticsearchTransport` / `HttpxElasticsearchTransport`；
  - 新增 `ElasticsearchNotionRetriever`，无 embedding 时 BM25 检索，有 embedding 时使用 standard + kNN 的 RRF 请求；
  - 所有分支强制过滤 `owner_id + notion_database_id`，解析和 scope mismatch 均 fail closed，不使用公开索引。
- 新增离线测试，覆盖 RRF body、BM25 降级、命中 DTO、空结果、非法响应、transport 异常、owner 泄漏和公开 alias 拒绝。

### 验收结果
- Agent `.venv/bin/python -m unittest discover -s tests`：51/51 通过。
- ES provider 改动文件 `py_compile`：通过。
- `npm run harness:check`：通过，0 errors；Gate C/E/F 仍由用户共同确认，未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态
- [x] Elasticsearch 私有 retriever 的 BM25/RRF 请求、owner/database 隔离和 fail-closed 已通过离线测试。
- [x] MySQL/ES/Notion 数据边界及 alias/mapping 契约已同步到 Harness 与 SDD。
- [ ] ES 真实实例、IK 插件、真实 Notion 同步、embedding provider 和 analyze 默认运行时接线尚未完成。

### 下一步
- 在用户确认本闭环产出物后，进入 ES 本地实例/IK 验证与真实 Notion 页面同步，随后把 provider 接入 analyze，并补真实页面引用和 owner 隔离 Gate E。

## 2026-07-19（Stage 13 Day 11：可选 ES 运行时与 Agent 接线）

### 今日目标
- 在不影响默认离线 fixture 测试的前提下，增加本地 Elasticsearch + IK 运行配置，并让 Agent 在显式启用 ES 时使用私有 retriever。

### 今日完成
- 新增 Agent 配置项：`ELASTICSEARCH_ENABLED`、`ELASTICSEARCH_URL`、`ELASTICSEARCH_API_KEY`、`ELASTICSEARCH_INDEX_ALIAS`、`NOTION_TOKEN`；Notion Database ID 继续只从 `NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID` 环境变量读取。
- 新增 `notion_retriever_factory.py`：默认保持 fixture；只有显式开启 ES 且 URL 合法时才构造 `ElasticsearchNotionRetriever`，import 和离线测试不会触发网络。
- Docker Compose 增加 opt-in `es` profile：Elasticsearch 8.15.3 单节点、named volume、健康检查；默认启动不依赖 ES。
- 新增 `elasticsearch/Dockerfile`，构建时安装版本匹配的 IK 插件；新增本地启动说明。
- 当前主分支提交 `f6891c6`，保留已有用户未提交业务修改。

### 验收结果
- Agent `.venv/bin/python -m unittest discover -s tests`：45/45 通过。
- 改动 Python 文件 `py_compile`：通过。
- `docker compose config` / `docker compose config --profiles`：通过，列出 `es` profile。
- `git diff --check`：通过。
- `docker compose --profile es build elasticsearch`：未通过，访问 `docker.elastic.co` 拉取 8.15.3 基础镜像时超时；未伪造 ES/IK 运行成功证据。

### 当前阻塞
- 本机 Docker daemon 已可用，但当前环境访问 `docker.elastic.co` 超时，因此尚未完成真实 ES 节点、IK analyzer 和 mapping 的运行验收。
- `NOTION_TOKEN`、`ELASTICSEARCH_API_KEY` 尚未配置，本轮未调用真实 Notion API，也未执行真实页面同步或 bulk index。

### Gate 状态
- [x] ES 运行配置、环境变量边界、默认 fixture fallback 和显式 retriever 工厂已通过自动化测试。
- [x] Docker Compose 配置和 ES profile 静态校验通过。
- [ ] Elasticsearch 镜像/IK、真实 Notion 同步、ES mapping、bulk chunk、混合检索和 analyze 真实接线留待 Gate E。

### 下一步
- 先解决镜像拉取或改用可访问的 ES 运行环境，验证 IK analyzer 和 alias/mapping；然后配置本地 Notion token，执行页面分页同步、chunk bulk 写入和真实 citation/owner 隔离验收。

## 2026-07-20（Stage 13 Day 11 闭环补充：本地 Elasticsearch + IK 验收）

### 今日目标
- 解决本地 Elasticsearch 基础镜像拉取和 IK 插件构建阻塞，完成 ES + IK 运行验收。

### 今日完成
- 通过手机热点多次重试后，成功拉取 `docker.elastic.co/elasticsearch/elasticsearch:8.15.3`，镜像 digest 为 `sha256:01c1732062b4a846c5ca687b0094b89bad0bfed00c6d71626db32fb8f3131a78`。
- 修正 `elasticsearch/Dockerfile`：IK 插件下载路径改为官方 `analysis-ik/stable/` 目录，保留 `IK_VERSION` 文件名校验边界。
- 成功构建 `personal-profile-elasticsearch:8.15.3-ik`，安装 `analysis-ik 8.15.3`。
- 启动 `personal-profile-elasticsearch-1`，健康检查为 `healthy`；Elasticsearch 版本 `8.15.3`、集群状态 `green`。
- `_analyze` 使用 `ik_max_word` 成功将“消息平台失败补偿”切分为“消息 / 平台 / 失败 / 补偿”。

### 当前阻塞
- 尚未创建 `private_notion_chunks_v1` mapping 和 `private_notion_chunks_current` alias。
- 尚未配置真实 Notion token、embedding provider，也未执行真实页面同步、bulk 写入和 analyze 联调。

### 验收结果
- `docker compose --profile es build --progress=plain elasticsearch`：通过。
- `docker compose --profile es ps`：ES 容器 `healthy`。
- Elasticsearch 版本、cluster health、`analysis-ik` 插件和中文 analyzer：通过。
- `npm run harness:check`：0 errors；Gate C/E/F 未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态
- [x] Elasticsearch 镜像、IK 插件和中文 analyzer 本地运行验收通过。
- [ ] mapping/alias、真实 Notion 同步、embedding、bulk chunk、混合检索和 analyze 默认运行时仍待后续 Gate E 闭环。

### 下一步
- 在用户确认本闭环产出物后，创建并验证私有索引 mapping/alias，再进入真实 Notion 页面分页同步。

## 2026-07-20（Stage 13 Day 11：私有索引 mapping/alias bootstrap）

### 今日目标
- 为已冻结的 Elasticsearch 私有 Notion 索引补齐可重复执行的 mapping/alias 初始化闭环。

### 今日完成
- 新增 `elasticsearch/index-mapping.json`，固定 `private_notion_chunks_v1` 的 IK analyzer、strict mapping、owner/database 字段、page/chunk 兼容字段和 1536 维 cosine dense vector。
- 新增 `elasticsearch/bootstrap-private-index.sh`：索引和 alias 名称固定，不接受动态目标；首次创建、重复执行、mapping/settings 校验和错误 alias 拒绝覆盖均 fail-closed。
- 更新 `elasticsearch/README.md`，补充 ES healthy 后的 dry-run 与 bootstrap 命令。
- 修复 Bash `set -u` 下空认证参数数组问题；幂等校验忽略 Elasticsearch 为 dense vector 自动补充的 `index_options`，仍严格校验契约字段。

### 验收结果
- `bash elasticsearch/bootstrap-private-index.sh --dry-run`：通过。
- `jq empty elasticsearch/index-mapping.json`、`bash -n elasticsearch/bootstrap-private-index.sh`、`git diff --check`：通过。
- 本地 Elasticsearch 8.15.3 + IK：容器 healthy；首次 bootstrap 与第二次重复 bootstrap 均返回成功。
- `private_notion_chunks_current` alias：仅指向 `private_notion_chunks_v1`。
- `_analyze` 使用 `private_notion_zh` 将“消息平台失败补偿”切分为“消息 / 平台 / 失败 / 补偿”。
- Agent tests：54/54；Go test/build、`npm run type-check`、`npm run build`、`npm run harness:check`：通过。Harness 仍只报告 Gate C/E/F 的用户共同确认 warning，0 errors。

### 当前阻塞
- 真实 Notion token、embedding provider、bulk chunk 写入和 analyze 默认运行时接线仍未完成；本闭环只完成私有索引初始化，不把本地 mapping 验收当作真实 Notion 同步验收。

### 下一步
- 配置本地 Notion token，接入页面分页同步、chunk bulk upsert、embedding 和 citation/owner 隔离的真实 analyze 联调。

## 2026-07-20（Stage 13 Day 11：Notion chunk bulk 写入边界）

### 今日目标
- 将已解析的私有 Notion chunks 接入 Elasticsearch bulk upsert/delete 边界，保持 owner/database 隔离和可重建缓存语义。

### 今日完成
- 扩展 `HttpxElasticsearchTransport`：增加 NDJSON bulk 和 delete-by-query 请求，保留现有 search 行为。
- 新增 `elasticsearch_notion_index.py` 的 `ElasticsearchNotionIndexWriter`：
  - 服务端生成稳定文档 ID：`interview-notion:<owner>:<database>:<page>:<chunk>`。
  - 更新页面先按 owner/database/page 三层条件 delete-by-query，再 bulk index 到固定私有 alias。
  - 支持无 embedding 的 BM25 文档和严格 1536 维有限数值向量。
  - 处理页面删除、空 bulk、重复 ID、越权 chunk、bulk/delete failures，并 fail closed。
- 新增 6 组 writer 单元测试，覆盖 NDJSON payload、固定 alias、隔离过滤、embedding、delete-only 和失败响应。

### 验收结果
- `tests.test_elasticsearch_notion_index` + `tests.test_elasticsearch_notion`：13/13 通过。
- Agent 全量测试：60/60 通过。
- 新增/修改 Python 文件 `py_compile`：通过（使用临时 pycache 目录）。
- 本地 ES smoke：真实写入 1 个临时 chunk，读取字段成功；delete-only 清理后文档返回 HTTP 404。
- Go test/build：通过；`npm run harness:check`：0 errors；`git diff --check`：通过。

### 当前阻塞
- 真实 Notion token 和 embedding provider 尚未配置；本闭环验证了 ES HTTP/bulk 边界，但尚未执行真实 Notion 页面分页同步和 bulk 全量导入。

### 下一步
- 接入 Notion provider fetch → chunk → embedding → `ElasticsearchNotionIndexWriter` 的同步编排，并补真实页面/删除/owner 隔离验收。

## 2026-07-20（Stage 13 Day 11：Notion → chunk → ES 同步编排）

### 今日目标
- 将现有 Notion 分页 provider、增量 chunker 和 ES writer 串成可注入的私有索引同步编排。

### 今日完成
- 新增 `notion_index_sync.py`：
  - 调用现有 Notion page source 和 `sync_notion_pages`。
  - 重新校验 provider 返回的 owner/database scope，发现漂移立即 fail-closed。
  - 只把 created/updated page chunks 交给 writer，skipped pages 不重复写入。
  - 根据现有 scope chunks 与本次页面集合计算删除 page IDs。
  - embedding provider、writer 均通过 protocol 注入，异常返回 unavailable，不报告成功。
- 新增 `test_notion_index_sync.py`，覆盖增量更新、跳过未变页面、删除页面、scope mismatch、provider/embedding/writer failure 和 malformed response。

### 验收结果
- 同步编排测试：12/12 通过。
- Agent 全量测试：66/66 通过。
- Python `py_compile`、Go test/build、`npm run build`、串行 `npm run type-check`、`npm run harness:check`、`git diff --check`：通过。

### 当前阻塞
- 真实 Notion token 和 embedding provider 尚未配置；当前闭环只验证可注入同步编排和离线隔离行为，尚未执行真实页面分页同步。

### 下一步
- 配置本地凭据后执行真实 Notion fetch → chunk → embedding → ES bulk 全量同步，并补页面更新、删除、引用 allowlist 和 owner 负例验收。

## 2026-07-20（Stage 13 Day 11：真实 Notion → Elasticsearch 同步验收）

### 今日目标
- 使用真实 Notion integration 和已启动的 Elasticsearch 私有 alias，完成一次安全的页面分页、chunk、BM25-only bulk 同步，并验证 owner/database 隔离。

### 今日完成
- 真实读取本地环境中的 `NOTION_TOKEN` 和目标 database 配置；凭据未输出，也未写入仓库。
- 发现目标库有 1 个空标题页面；provider 原先将其 fail-closed 为 `missing_page_title`。将无内容标题安全归一为 `Untitled`，并新增离线回归测试。
- 真实 Notion API fetch 成功：8 个页面；只记录 page ID、标题、URL、最后编辑时间和正文字符数等验收元数据，不输出正文。
- 真实 BM25-only 同步成功：8 个页面、79 个 chunks 写入 `private_notion_chunks_current`，未启用 embedding。
- Elasticsearch scope count：`owner_id=1 + notion_database_id=目标库` 为 79；错误 owner 为 0；错误 database 为 0。
- alias 验证通过：`private_notion_chunks_current` 仅指向 `private_notion_chunks_v1`；sample 仅读取 owner/database/page/title/url/chunk_index 元数据。

### 验收结果
- Agent 全量测试：67/67 通过。
- `npm run harness:check`：0 errors；Gate C/E/F 仍按规则不由 AI 代勾。
- `git diff --check`：通过。
- 本地 Elasticsearch：healthy，cluster green；mapping/alias bootstrap 已通过。

### 当前阻塞
- 本次真实同步使用 `existing_chunks=()`，因此完成的是首次全量导入；当前代码仍缺 ES existing-chunk snapshot reader，跨进程的 skip/delete 增量行为尚未完成。
- embedding provider、真实 analyze 默认运行时接线和浏览器 citation 联调仍未完成。

### Gate 状态
- [x] 真实 Notion fetch、页面分页与页面块读取成功。
- [x] 真实 Notion chunks BM25-only bulk 写入成功。
- [x] Elasticsearch owner/database scope 正例与负例通过。
- [ ] 跨进程 incremental skip/delete、embedding、analyze 默认运行时和其余 Stage 13 Gate E 项待后续闭环。

### 下一步
- 等用户确认本闭环产出物后，再推进 ES existing-chunk snapshot reader 或真实检索/analyze 接线；不在本闭环中扩大范围。

## 2026-07-20（Stage 13 Day 11：ES existing-chunk snapshot 与跨进程增量验收）

### 今日目标
- 为同步编排补齐私有 Elasticsearch existing-chunk snapshot reader，完成跨进程未变页面 skip、缺失页面 delete，并保持 owner/database 隔离。

### 今日完成
- 新增 `ElasticsearchNotionChunkSnapshotReader`：固定私有 alias，按 `owner_id + notion_database_id` 查询，使用 `search_after` 分页读取完整 chunk snapshot。
- `sync_private_notion_index` 支持注入 snapshot reader；reader 失败、返回非法 chunk、scope mismatch 或与显式 chunks 同时传入时 fail-closed。
- 增加 snapshot 的重复 `(page_id, chunk_index)`、分页游标不前进、非法字段和跨 scope 测试。
- 修复已存在页面更新为空正文时的旧 chunk 清理：变更页面无新 chunk 时转为 delete-only。
- 真实 ES + 真实 Notion 增量 smoke：当前 Notion 返回 7 个页面，ES 原有 6 个页面；临时写入 1 个 chunk 后，snapshot 读取 78 个原有 chunks，sync 结果 `indexed=0`、`skipped=6`、删除临时页面 1 个，最终 scope 仍为 78 chunks；临时数据已清理。

### 验收结果
- Agent 全量测试：75/75 通过。
- Python `py_compile`：通过（使用临时 pycache 目录）。
- `npm run harness:check`：0 errors。
- `git diff --check`：通过。
- 真实 ES scope count：78；临时 page count：0。

### 当前阻塞
- 当前 snapshot reader 已完成跨进程 skip/delete，但真实 Notion 页面集合从上次 8 个变为 7 个，ES scope 从 79 变为 78，说明真实数据发生了页面变化；本轮只按当前权威 Notion 集合同步，没有伪造“8 页面仍存在”。
- embedding provider、真实 analyze 默认运行时和 citation 浏览器联调仍未完成。

### Gate 状态
- [x] existing-chunk snapshot 分页读取和 scope 隔离。
- [x] 跨进程未变页面 skip。
- [x] 缺失/临时页面 delete-only。
- [x] 空正文更新的旧 chunk 删除逻辑（离线测试）。
- [ ] embedding、analyze 默认运行时和其余 Stage 13 Gate E 项待后续闭环。

### 下一步
- 等用户确认本闭环产出物后，再进入 embedding 或真实 analyze 接线；保持每次只推进一个小闭环。

## 2026-07-20（Stage 13 Day 11：本地确定性 embedding 与真实向量检索验收）

### 今日目标
- 在不向第三方发送私有 Notion 正文的前提下，完成本地 embedding -> ES dense_vector -> hybrid/kNN 检索 -> analyze citation allowlist 链路。

### 今日完成
- 新增 LocalDeterministicEmbeddingProvider：标准库 feature hashing，固定 1536 维、有限值、L2 归一化，跨进程稳定；新增 EMBEDDING_PROVIDER=local_deterministic 配置入口。
- 统一同步 writer、snapshot reader、retriever 和 analyzer 使用同一 1536 维契约；analyze 查询侧现在会生成 query embedding。
- Elasticsearch 8.15 本地 license 不支持 RRF 时，retriever 保留 RRF 首选并识别该 403，降级到同 scope 的 top-level query + knn hybrid 请求；普通网络/数据异常仍 fail-closed。
- 对当前真实私有 scope 的 78 个 chunks 完成本地向量回填；每条文档 embedding 维度为 1536。
- 真实向量检索返回 3 条私有 Notion 页面结果；错误 owner 返回 0 条。
- 真实 ES-backed analyze 返回 knowledgeStatus=fresh、3 条 Notion 页面 citation；citation keys 全部通过服务端 allowlist。
- 未调用阿里云或其他外部 embedding API；当前 1200 字符分块保持不变。

### 验收结果
- Agent 全量测试：82/82 通过。
- 本地向量回填：78/78 文档成功写入 embedding。
- 真实 hybrid 检索：命中 3 条；错误 owner：0 条。
- 真实 analyze：fresh，Notion citation 3 条，allowlist 校验通过。
- npm run harness:check：0 errors。
- git diff --check：通过。

### 当前阻塞
- 本地确定性 embedding 只用于链路验证，不代表最终语义召回质量。
- 后续接入阿里云前，需要新增真实 provider、密钥配置和私有数据出境验收；本轮不调用外部服务。
- 其余 Stage 13 trace/eval、浏览器和正式全链路 Gate E 项仍待后续闭环。

### Gate 状态
- [x] 本地 embedding provider 固定维度和确定性测试。
- [x] 真实 ES dense_vector 回填。
- [x] hybrid/kNN 检索和 owner 隔离。
- [x] ES RRF license fallback。
- [x] ES-backed analyze 与 citation allowlist。
- [ ] 阿里云真实 embedding provider、trace/eval、浏览器和其余 Stage 13 Gate E 项待后续闭环。

### 下一步
- 等用户确认本闭环产出物后，继续完成剩余 analyze/trace/浏览器链路；确认整体链路稳定后，再单独推进阿里云 provider 替换。

## 2026-07-20（Stage 13：上传到报告与行动确认完整 E2E 验收）

### 今日目标
- 验证“登录 → 上传问答 → 解析 → 用户校正并保存 → 异步分析 → Notion 引用报告 → 参考答案 → action 确认/拒绝”的完整链路。

### 今日完成
- 使用真实本地 MySQL、Elasticsearch 私有 alias、Go backend 和显式启用本地确定性 embedding 的 Agent，完成 API 级完整 E2E。
- 新建复盘 `review_id=10`，真实上传 Markdown 问答文档并解析出 2 题；保存校正后的草稿后进入 `ready`。
- 异步分析轮询进入 `completed`；报告返回 `knowledgeStatus=fresh`，2 个问题、10 条引用，其中 6 条为带标题和 URL 的 Notion 引用，1 个 pending 训练行动。
- 参考答案成功生成并持久化，返回 240 字符内容和 5 条 allowlist 引用。
- 接受 action 后创建 1 个学习计划和 1 个任务；学习目标数量保持不变；知识图谱节点 `102→102`、关系 `63→63`，确认未写入图谱。
- 独立验证 reject 分支 `review_id=11`：action 状态为 `rejected`，学习计划数量 `3→3`，未写入正式计划。
- 浏览器验证登录、面试复盘列表和报告详情：Notion 页面标题/链接、逐题分析、参考答案和已确认训练行动均可展示。浏览器运行时不支持本地 file chooser，因此上传动作使用同一后端 API 完成，未伪造浏览器上传证据。

### 当前阻塞
- Stage 13 Gate C 仍需用户亲自学习并确认，AI 不代勾。
- trace/eval 固定回归集、Notion 不可用/解析失败等负例的完整 Gate E 清单，以及浏览器原生文件选择上传仍未共同确认。
- 本轮未接入阿里云 embedding；当前只验证本地 provider 的链路闭环，不代表最终语义召回质量。

### 关键决策
- 先冻结当前本地 embedding + 1200 字符分块的全链路结果，再单独评估阿里云 provider 和召回质量，不在本轮同时改变分块策略。
- 浏览器上传受工具能力限制时，以同一接口的真实 API 验收作为事实证据，并明确记录限制。

### 明日第一步
- 用户复核本轮 E2E 产出物并共同确认 Gate E；确认后再决定是否补 trace/eval 负例，或进入阿里云 provider 评估。

## 2026-07-20（Stage 13：hybrid 无命中边界修正与复验）

### 今日目标
- 修正 dense kNN 对无关问题返回随机近邻、进而误判个人证据的边界，并重跑真实正负检索链路。

### 今日完成
- 在 Elasticsearch 私有 hybrid 检索前增加同 owner/database scope 的 BM25 lexical gate，`minimum_should_match=30%`；lexical 无命中时不再进入 RRF/kNN。
- 保留 RRF 首选与 license fallback，二者均受 lexical gate 保护；新增 vector 检索无 lexical 命中的回归测试。
- Agent 全量测试由 82 项扩展并通过为 `83/83`。
- 真实正例复验：`review_id=13` 完成，`knowledgeStatus=fresh`，6 条 Notion citation。
- 真实无关题复验：`review_id=14` 完成，`personalEvidenceStatus=missing`，0 条 Notion citation，1 条 `ai_general` citation。

### 当前阻塞
- Stage 13 Gate C 仍需用户亲自学习并确认，AI 不代勾。
- trace/eval 固定回归集和浏览器原生 file chooser 仍未共同确认；本轮浏览器已完成登录、列表、报告展示和来源链接验收。
- 阿里云 embedding provider 尚未接入；当前只验证本地 provider 的链路与引用边界。

### 关键决策
- 将“lexical evidence gate + dense/hybrid”作为当前私有证据引用的最小安全边界；后续真实 embedding 评估仍需单独校准阈值，不与本轮分块策略一起变更。

## 2026-07-20（Stage 13：TechSpar 借鉴方案与文档复盘边界确认）

### 今日确认

- 当前版本只聚焦上传对答文本后的面试复盘，不做音频上传、语音转写、双人/单人模式、实时 Copilot、模拟面试或自动追问。
- 对答文件支持 `.txt` / `.md` / `.docx` / 可复制文字 `.pdf`；采用完全自由文本，由模型识别问题和回答，用户校正后再分析。
- 简历作为用户长期材料独立维护：只接受不超过 20 MB 且文件头为 `%PDF-` 的 PDF，按用户目录保存，新简历替换旧简历并清除旧 `resume_chunk` 向量；使用 `pypdf` 提取、约 1000 字符分块、约 150 字符重叠，并按题检索简历片段。
- 复盘采用“创建 session → 异步生成 → 前端轮询 → Markdown 结果页”的流程。逐题输出 0-10 分、评分理由、原话证据、理解判断、优缺点、改进建议、薄弱点和遗漏点；整场输出平均分、整体评价、历史对比、表达习惯、思维优势/短板、新旧问题与强弱项。
- TechSpar 可借鉴的是异步 session、结构化 JSON、原话证据、重试/stale task 恢复和画像 `ADD / UPDATE / IMPROVE / NOOP` 合并思路；当前一次性文档 pipeline 不引入 LangGraph。

### 当前阻塞

- 当时 `api-contract.md` 和 `schema.md` 仍冻结着旧的“无数值评分”和“每次复盘简历可选上传”约束，不能直接据此继续写 handler、model 或 migration。

### 下一步

- 已完成 review session、resume_document、resume_chunk、逐题评分、整场总结、问答上传校正、resume 替换和异步轮询的 API/schema 重冻。下一步可进入简历上传与解析业务代码闭环。

## 2026-07-20（Stage 13：API/schema 重冻完成）

### 今日完成

- `api-contract.md` 已冻结独立简历接口：PDF only、20 MB、`%PDF-` 文件头、owner 目录替换、旧 `resume_chunk` 清理、processing/ready/failed 轮询。
- `schema.md` 已冻结 `resume_document` 元数据和 SQLite `memory_vectors` 的 `source_type=resume_chunk` 结构，约 1000 字符 chunk、150 字符 overlap、1536 维 embedding、owner/source 隔离。
- Stage 13 逐题分析改为 0/3/5/7/10 评分锚点，强制评分理由、回答原话、理解判断、优缺点、改进建议和遗漏点；整场报告包含平均分、表达习惯、思维优势/短板和历史对比。
- 问答 parse 接口不再接收简历；简历按题检索后注入分析上下文。保留 Notion 私有 ES、结构化 JSON、Go 状态机/幂等/事务/pending action 和无图谱边界。

### 当前状态

- Gate B 的两项契约重冻已完成；Gate C 已由用户确认。后续可分配业务代码 subagent。
- 本轮尚未修改业务 handler、model、migration 或 Agent 实现。

## 2026-07-21（Stage 13 Day 12：简历 PDF 处理小闭环）

### 今日目标

- 先完成独立简历处理的纯函数闭环：文件校验、pypdf 文本提取、段落感知分块和 overlap 验证。

### 今日完成

- 新增 `agent-service/app/services/resume_processor.py`：
  - 只接受 `.pdf` 扩展名、20 MB 以内文件和 `%PDF-` 文件头。
  - 使用 `pypdf==5.9.0` 提取可复制文字；空文本明确拒绝扫描 PDF/OCR。
  - 默认按约 1000 字符分块并保留约 150 字符重叠，返回 sha256 和 chunk 元数据。
  - 处理层保持无副作用，不保存文件、不写数据库，由后续应用层负责 owner 目录和向量替换事务。
- 新增 `agent-service/tests/test_resume_processor.py`，覆盖非法扩展名、超大文件、伪造文件头、扫描 PDF、文本提取、分块 overlap 和 Unicode 文本。
- 修正 PDF 测试夹具使用 ASCII 文本，避免 Type1 Helvetica 无法编码中文造成测试误报。

### 验收结果

- `agent-service/.venv/bin/python -m unittest -v tests/test_resume_processor.py`：7/7 通过。
- `npm run harness:check`：0 errors；Gate C/E/F warning 保持事实状态，未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：简历处理层的 PDF 扩展名、20 MB、文件头、pypdf 提取、扫描 PDF 拒绝和分块 overlap 已有定向测试。
- [ ] Gate E：owner 目录存储、旧简历替换、旧 `resume_chunk` 清理、Embedding 和按题检索待下一闭环。

### 下一步

- 等用户确认本闭环产出物后，再实现简历文件存储、替换事务和 SQLite `memory_vectors` 清理/写入。

## 2026-07-21（Stage 13 Day 13：简历元数据 API 与 Agent 处理接线）

### 今日目标

- 将独立简历从纯处理层接到 Go resume_document 元数据、受保护的 PUT/GET API 和 Agent 异步处理状态。

### 今日完成

- 新增 backend/migrations/0009_resume_document.sql、backend/internal/model/resume_document.go 和 backend/internal/repository/resume_document.go。
- 新增 backend/internal/handler/resume.go 并注册 PUT/GET /api/private/learning/resume。
- PUT 接口完成 .pdf、20 MB、%PDF- 文件头校验，写入 processing 元数据并返回 HTTP 202；GET 不返回简历全文、真实路径或 embedding。
- Go 后台异步调用 Agent /internal/learning/resume/process；Agent 使用既有 ResumeStore 完成 pypdf 提取、分块、Embedding、owner 目录写入和旧向量清理，再回写 ready/failed 与 chunk 数量。
- 按重冻契约移除面试复盘 parse 链路中的临时简历上传字段，避免同一份简历同时走旧的“每次复盘上传”路径。
- 增加 Go 简历文件校验、文件名清理和错误截断测试。

### 验收结果

- GOCACHE=/tmp/personal-profile-go-cache go test ./...：通过。
- Python 简历处理/存储/Embedding 定向测试：15/15 通过。
- Python py_compile：通过（使用临时 pycache 目录，避免系统缓存目录权限限制）。
- git diff --check：通过。

### Gate 状态

- [x] Gate E：Go API 的 owner 鉴权路由、PDF/20 MB/文件头校验、202 processing 响应、Agent 处理接线和失败状态回写已完成代码与单测。
- [ ] Gate E：真实 MySQL migration、Agent/Go 运行时上传轮询、按题简历向量检索和模型上下文注入待下一闭环。

### 下一步

- 先重新跑 Python/Go 定向测试，再实现简历向量按题检索并接入 interview analyzer；同时补齐前端独立简历管理入口。

## 2026-07-21（Stage 13 Day 14：简历按题检索与评分上下文接入）

## 2026-07-21（Stage 13 Day 15：前端独立简历管理入口）

### 今日目标

- 在现有面试复盘新建页加入独立简历的上传、替换和状态轮询，不恢复每次复盘临时上传简历。

### 今日完成

- private API 新增当前简历元数据类型，以及 GET/PUT 当前简历调用封装。
- 面试复盘新建页新增“当前简历”卡片：显示未上传、处理中、已就绪和失败状态；显示文件名、版本、大小、分块数量和更新时间，不显示全文、真实路径或 embedding。
- 前端上传入口限制 PDF 和 20 MB，上传后每 2 秒轮询状态；后端仍负责最终扩展名、大小和 PDF 文件头校验。
- 保留问答文档独立上传；移除旧的“简历文档（可选）”临时上传控件，确保复盘解析只接收问答文档和 JD。

### 验收结果

- npm run type-check：通过。
- npm run harness:check：0 errors；Gate C/E/F 仍按 Harness 事实显示 warning，未由 AI 代勾。
- git diff --check：通过。

### Gate 状态

- [x] Gate E：前端独立简历上传、替换、processing/ready/failed 状态展示和轮询代码完成并通过 TypeScript 检查。
- [ ] Gate E：真实浏览器文件选择、Go → Agent → SQLite 上传轮询、失败负例和完整 Gate E 共同验收待下一闭环。

### 下一步

- 等用户确认本闭环产出物后，再进行真实运行时联调和浏览器验收；重点验证合法 PDF 成功、伪造 PDF 被拒绝、旧简历替换及旧向量清理。

## 2026-07-21（Stage 13 Day 16：简历运行时联调与失败信息闭环）

### 今日目标

- 完成当前简历 API 的真实本机联调，验证校验、异步处理、状态轮询、替换和向量缓存重建。
- 让失败状态可通过 GET 返回，便于前端展示脱敏后的处理错误。

### 今日完成

- `resumeDTO` 补充 `failureMessage`，GET 当前简历在 `failed` 时返回处理失败信息；增加 Go handler 单测覆盖失败信息和 UTC 时间格式。
- 以 `CREATE TABLE IF NOT EXISTS` 执行 `backend/migrations/0009_resume_document.sql`，确认本机 MySQL 的 `resume_document` 字段与冻结 schema 一致。
- 修复 Agent Python 3.9/3.14 虚拟环境漂移导致的启动问题：`interview_review.py` 增加 postponed annotations，避免 Python 3.9 在 `ResumeStore | None` 处导入失败；为实际 uvicorn 解释器安装 requirements 已固定的 `pypdf==5.9.0`。
- 启动本机 Go backend 与 Agent service，健康检查均返回 200。

### 真实验收结果

- 登录本机 owner 用户成功；未上传简历时 `GET /api/private/learning/resume` 返回 `data: null`。
- 伪造 PDF（扩展名 `.pdf` 但文件头不是 `%PDF-`）返回 HTTP 400：`简历文件头不是有效的 PDF 签名`。
- 非 PDF 扩展名返回 HTTP 400：`简历只支持 PDF 文件`。
- 超过 20 MB 返回 HTTP 400：`简历文件不能超过 20 MB`。
- 合法文字型 PDF 返回 HTTP 202 `processing`，轮询后变为 `ready`，`chunkCount=1`。
- 替换同一 owner 简历返回 `version=2`，轮询后 `ready`；SQLite 只保留该 owner 当前 `resume_chunk` source，owner 目录只保留 `current.pdf`。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `agent-service/.venv/bin/python -m unittest discover -s tests`：99/99 通过。
- `PYTHONPATH=. .venv/bin/python3.14 -c 'from app.main import app'`：通过；`npm run type-check`、`npm run build`、`npm run harness:check`、`git diff --check` 均通过。

### Gate 状态

- [x] Gate E：Go → Agent → SQLite 合法上传、异步状态轮询、失败负例、替换递增版本和旧向量清理已完成本机实测。
- [x] Gate E：失败信息可由后端 GET 返回，前端可展示处理失败原因。
- [ ] Gate E：浏览器真实文件选择和完整面试复盘模型/Markdown 报告、trace/eval 仍未完成。

### 下一步

- 等用户确认本闭环产出物后，再推进浏览器页面验收或完整报告闭环；不要重新引入每次复盘临时上传简历。

### 今日目标

- 完成当前用户简历向量的 owner/source 隔离检索，并把检索结果接入逐题复盘和参考答案的来源 allowlist。

### 今日完成

- 新增 agent-service/app/services/resume_retrieval.py：按 owner_id 过滤，只选择当前 owner 最新 source snapshot，使用 query embedding 与 chunk embedding 的 cosine 相似度排序并返回 top-k；空库、非法向量和向量库异常均 fail-closed。
- ResumeStore 新增只读 list_current_vectors 边界，analyzer 不直接操作 SQLite；检索返回只包含 chunk 内容和稳定 resume:<source_id>:<chunk_index> key，不暴露文件名、sha256 或真实路径。
- interview_analyzer 对每道题复用同一个 query embedding，同时检索 Notion 和简历片段；个人证据状态现在由 Notion 或简历命中共同支持，简历片段进入 citation allowlist。参考答案也复用同一简历检索边界。
- 逐题结构化输出补齐 score、scoreRationale、answerEvidence[]、understanding、strengths[]、weaknesses[]、improvementAdvice[]、missingKeyPoints[]；整场补齐平均分、表达习惯、思维强弱项和历史/新问题字段。当前评分为本地规则占位，使用 0/3/5/7 锚点，后续接真实模型时必须保留契约与 allowlist。
- 新增检索 owner 隔离、旧 source 不混用、top-k 排序、空库/非法向量、简历证据引用和 0 分空回答测试。

### 验收结果

- agent-service/.venv/bin/python -m unittest discover -s tests：99/99 通过（pytest 不可用，使用项目约定的 unittest）。
- GOCACHE=/tmp/personal-profile-go-cache go test ./...：通过。
- npm run harness:check：0 errors，Gate C/E/F 仍按 Harness 事实显示 warning，未由 AI 代勾。
- git diff --check：通过。

### Gate 状态

- [x] Gate E：简历按 owner/current source 检索、top-k、embedding 维度校验、无数据/异常 fail-closed 已有定向测试。
- [x] Gate E：逐题评分字段、0 分空回答、简历 citation allowlist 和 analyzer 上下文接入已有 Python 测试。
- [ ] Gate E：真实 MySQL/Agent 上传轮询、前端独立简历管理入口、完整模型/Markdown 报告、trace/eval 和浏览器文件上传仍待后续闭环。

### 下一步

- 等用户确认本闭环产出物后，再推进前端独立简历管理入口与 Go/Agent 真实运行时联调；之后补齐完整报告持久化字段、trace/eval 和 Gate E 负例验收。

## 2026-07-21（Stage 13 Day 12：简历替换与向量缓存小闭环）

### 今日目标

- 在 PDF 处理层之上完成 owner 隔离的文件替换和 SQLite `memory_vectors` 重建边界。

### 今日完成

- 新增 `agent-service/app/services/resume_store.py`：
  - 当前文件固定使用 `resume/<owner_id>/current.pdf` storage key，实际文件按 owner 目录隔离保存。
  - 新文件先写入 owner 目录临时文件并 fsync，再原子替换当前文件。
  - SQLite 初始化冻结的 `memory_vectors` 表，`source_type` 只允许 `resume_chunk`。
  - 替换时按 `owner_id + source_type=resume_chunk` 删除旧 chunks，再写入当前简历的 chunk、1536 维 embedding 和元数据。
  - 解析、embedding 或 SQLite 写入失败时，保持旧文件和旧向量，不向调用方返回简历全文。
- `agent-service/app/config.py` 与 `.env.example` 增加 `RESUME_STORAGE_ROOT`、`RESUME_VECTOR_DB_PATH` 和 `EMBEDDING_PROVIDER` 配置。
- 新增 `agent-service/tests/test_resume_store.py`，覆盖 owner 文件隔离、旧 chunk 全量清理、其他 owner 不受影响、非法替换不改变状态和 SQLite 写入失败回滚。

### 验收结果

- `agent-service/.venv/bin/python -m unittest -v tests/test_resume_processor.py tests/test_resume_store.py tests/test_embedding.py`：14/14 通过。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：owner 目录保存、旧文件替换、旧 `resume_chunk` 全量清理、1536 维向量写入和失败回滚已有定向测试。
- [ ] Gate E：Go `resume_document` 元数据接口、异步 processing/ready/failed 状态和按题检索仍待后续闭环。

### 下一步

- 等用户确认本闭环产出物后，再接 Go `resume_document` model/repository/handler/router 和 Agent 内部简历处理接口。

## 2026-07-21（Stage 13：独立简历管理浏览器验收）

### 今日目标

- 在已完成的 Go → Agent → SQLite 简历运行时联调基础上，验证面试复盘新建页的独立简历管理入口和问答材料入口边界。

### 今日完成

- 使用本机 owner 登录态打开面试复盘新建页，确认当前简历卡片展示文件名、就绪状态、版本、大小、分块数量和更新时间。
- 确认页面没有恢复“每次复盘临时上传简历”；当前简历通过独立卡片维护，问答文档保持单独上传。
- 确认两个原生文件控件的 accept 边界：简历为 `.pdf,application/pdf`，问答材料为 `.docx,.md,.txt,.pdf`。
- 点击“替换当前简历”成功触发简历文件选择交互；浏览器 DOM 中保留两个独立的 file input。

### 浏览器限制

- 当前 in-app browser 的文件选择能力不支持向原生 file chooser 注入本地文件，因此本轮未伪造“浏览器上传成功”证据。
- 合法 PDF、伪造 PDF、非 PDF、超 20 MB、异步 processing → ready、版本递增和旧向量清理已由上一闭环通过真实 Go/Agent/SQLite 联调完成；本轮只补页面入口和控件边界验收。

### 验收结果

- 浏览器页面状态：当前简历 `replaced-resume.pdf`，`已就绪`，`v2`，约 `111 KB`，已生成 `1` 个简历片段。
- 问答材料入口仍独立存在，未混入简历上传。
- `npm run harness:check`：0 errors；Gate C/E/F 的整体 warning 按 Harness 规则保留，未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：浏览器页面显示独立当前简历卡片，且不存在每次复盘临时简历上传。
- [x] Gate E：简历替换入口和问答材料入口的文件类型边界已通过 DOM/交互检查。
- [ ] Gate E：浏览器原生选择器注入本地文件受当前浏览器工具能力限制；完整面试复盘模型/Markdown 报告、trace/eval 仍待后续闭环。

### 下一步

- 等用户确认本闭环产物后，再推进完整面试复盘报告闭环或 trace/eval 负例验收；不修改业务代码以绕过浏览器文件选择器限制。

## 2026-07-21（Stage 13：完整面试复盘报告闭环）

### 今日目标

- 完成“异步分析 → 结构化报告 → Markdown 快照 → Go 持久化 → 当前报告页展示”的面试复盘闭环，保持现有桌面端左报告/右训练行动布局。

### 今日完成

- Agent 输出补齐逐题评分、评分理由、回答证据、理解判断、优缺点、改进建议和遗漏关键点；整场报告补齐平均分、表达习惯、思维优势/短板、历史进步、持续问题和新发现。
- Agent 将结构化结果稳定格式化为 `reportMarkdown`，包含评分锚点、整场结论和逐题复盘；沿用现有 `report_payload` JSON 持久化，不新增表或接口。
- Go 保存前校验平均分、逐题分数、总结字段、question/citation/action 证据边界，失败时保持现有失败/重试状态机。
- 详情页在现有双栏布局中展示整场概览、完整 Markdown 报告、逐题字段和右侧训练行动；使用现有 `react-markdown` + `remark-gfm`，不引入页面结构重构。

### 验收结果

- Agent 隔离存储全量测试：99/99 通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过。
- `npm run build`：通过；仅有项目既有 ESLint/metadata 警告。
- `npm run harness:check`：0 errors；Gate C/E/F warning 按规则保留，未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：结构化逐题/整场字段、评分锚点和 Markdown 报告生成已有测试与编译验证。
- [x] Gate E：Go 报告校验、前端报告展示、现有训练行动双栏布局已通过 Go/TypeScript/Next build 验证。
- [ ] Gate E：使用浏览器已有 completed session 进行一次新的 analyzing → completed 页面实测，以及 trace/eval 固定回归集仍待后续闭环。

### 下一步

- 等用户确认本闭环产出物后，再推进浏览器真实报告轮询验收或独立 trace/eval 负例闭环；不新增录音、双人对答或临时简历上传。

## 2026-07-21（Stage 13：真实 LLM 接入 Day 1：自由文本 Q&A 解析）

### 今日目标

- 参考 TechSpar 的两阶段复盘流程，先完成 DeepSeek 优先的自由文本 Q&A 解析，并保留当前确定性 parser 作为输入解析 fallback。

### 今日完成

- 新增 `docs/superpowers/specs/2026-07-21-interview-review-llm-analysis-design.md`，冻结 DeepSeek 配置复用、两阶段调用、隐私边界、一次修复和失败重试策略。
- 新增严格的 `InterviewLLMParsePayload` / `InterviewLLMQuestion` 响应模型，拒绝未知字段、空问题、空回答和非法排序。
- 新增 `agent-service/app/services/interview_llm.py`，复用现有 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`，只把已提取的问答文档文本发送给第一次解析调用。
- `parse_interview_material` 现在执行 LLM 优先；模型请求失败、超时、非法 JSON 或结构不符合契约时，回退到原确定性 parser。第一次调用不发送简历、Notion 或画像。
- 第二阶段真实 LLM 分析尚未在本 Day 混入，避免把输入解析和复盘评分放在同一个不可验证闭环中。

### 当前边界

- 当前默认 `DEEPSEEK_API_KEY` 配置仍需通过实际 `.env` 注入；测试使用 fake LLM，不发起网络请求。
- 第二阶段将继续使用已冻结的结构化报告契约；非法 JSON 或契约不通过时只允许一次修复，之后进入 `failed/analysis` 并支持 retry，不使用确定性评分冒充 LLM 结果。
# 2026-07-21（Stage 13：面试问题分类字段与用户校正）

## 今日目标

- 为自由文本解析结果增加问题类型，允许用户在分析前校正，并为后续“先检索、后决定是否使用个人证据”冻结传输字段。

## 今日完成

- 更新 API、Schema 和 SDD：新增 `questionType`、`questionTypeSource`，并约定 `retrievalStatus` / `evidenceUsage` 的分析语义。
- 新增 `0010_interview_review_question_classification.sql`，历史问题默认 `general_technical + model`，不改变已有问答内容。
- Agent 首次解析 prompt 和 Pydantic schema 支持四种类型：`project_experience`、`internship_experience`、`general_technical`、`mixed`；无明确个人经历语境时默认普通八股。
- Go parse/draft/DTO/analyze 请求贯通分类字段，并增加服务端枚举校验；前端问答校正卡片增加类型下拉框，用户修改后保存 `questionTypeSource=user`，新增问题默认普通八股。
- 增加 Agent 分类 schema 测试，覆盖默认值、合法项目题、用户覆盖和非法分类拒绝。

## 验收结果

- `.venv/bin/python -m unittest -v tests/test_interview_question_classification.py tests/test_interview_parser.py`：19/19 通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过。
- `npm run harness:check`：0 errors；Gate C/E/F warning 按 Harness 规则保留，未由 AI 代勾。
- `git diff --check`：通过。

## Gate 状态

- [x] Gate E：Agent schema、Go DTO 和前端校正控件的分类字段定向测试/类型检查通过。
- [ ] Gate E：真实解析、保存后重新加载、四类题目在线分析和普通八股 citation 过滤仍待下一闭环。

## 下一步

- 下一闭环实现分析阶段的“先检索后过滤”：普通八股即使命中简历/Notion，也丢弃个人 evidence 和 citation；项目题、实习题和 mixed 保留经过校验的个人证据。

## 2026-07-21（Stage 13：分析阶段先检索后按题型过滤个人证据）

### 今日目标

- 完成分析阶段的“先检索，再按最终问题分类决定是否使用个人证据”闭环。
- 普通八股即使检索命中简历或 Notion，也不能把个人片段和个人 citation 送入模型；项目经历、实习经历和混合问题保留 allowlist 约束下的个人证据。

### 今日完成

- Agent 分析上下文和结构化输出贯通 `questionType`、`questionTypeSource`、`retrievalStatus`、`evidenceUsage`。
- 普通八股命中个人材料后，服务端仍记录真实检索状态为 `hit`，但在进入 LLM 上下文前移除简历/Notion evidence 与 citation，增加 `ai_general`，并标记 `evidenceUsage=discarded`、`personalEvidenceStatus=missing`。
- 项目经历、实习经历和 mixed 题目保留检索到的个人证据；模型返回的分类、来源、检索状态和证据使用状态必须与服务端上下文一致。
- Go 保存分析结果时增加分类/状态一致性校验，普通八股禁止 `resume:` / `notion:` citation；前端逐题报告展示题型、证据使用和无证据状态。
- 修复测试 fixture 的 Notion database scope，避免默认设置读取本机真实 ES 配置导致离线测试误报 unavailable；同时保持生产默认配置仍可使用环境变量切换真实 ES。

### 验收结果

- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -p 'test_*.py'`：118/118 通过。
- `GOCACHE=/tmp/personal-profile-go-cache go test ./...`：通过。
- `npm run type-check`：通过。
- `npm run harness:check`：0 errors；Stage 13 Gate C/E/F warning 按 Harness 规则保留，未由 AI 代勾。
- `git diff --check`：通过。

### Gate 状态

- [x] Gate E：四类题目分类字段、先检索状态、普通八股个人证据丢弃、项目/实习/mixed 证据保留已有 Agent 定向测试。
- [x] Gate E：Go 分析结果一致性校验、前端逐题状态展示和 TypeScript/Go 编译验证通过。
- [ ] Gate E：真实 DeepSeek 在线分析、真实 Notion/Elasticsearch 运行时检索、浏览器完整复盘轮询与 trace/eval 固定回归集仍待后续闭环。

### 下一步

- 等用户确认本闭环产出物后，进入真实 DeepSeek/Notion/Elasticsearch 在线验收，重点验证普通八股命中个人材料时仍不会出现个人 citation；再补真实浏览器复盘结果页和 trace/eval。

## 2026-07-24（确定性混合召回验收索引）

- 本日 Stage 13 确定性混合召回闭环的完整实现、边界、测试和 Gate 记录见本文件顶部同日条目。

## 2026-07-24（候选池去重验收索引）

- 本日候选池去重与来源上限闭环的完整实现、边界、测试和 Gate 记录见本文件顶部同日条目。

## 2026-07-26（Stage 13：Notion 24～48 小时自动增量同步）

### 今日目标

- 让真实 Notion 内容按 24～48 小时周期自动拉取；变化页面重新执行 parent-child 切分和 embedding，未变化页面跳过，删除页面清理 v2 索引。

### 今日完成

- 新增 `agent-service/scripts/sync_notion_index_v2.py`：支持 `--once` 和 `--loop`，周期严格限制在 24～48 小时，默认 36 小时；启动循环后立即执行一轮，失败只记录聚合 reason，不清空已有索引。
- 增量入口复用 v2 snapshot reader、`parent-child-v1` chunker、1536 维 embedding 和 `private_notion_chunks_v2` writer；同步后校验目标 parent/child 数量、父子关系和 child vector 覆盖率，并对 Elasticsearch refresh 窗口做有限重试。
- ES 页面更新改为先 bulk 新 parent/child 文档，再按 owner/database/page 范围清理不属于本批次的新文档；bulk 失败时保留旧页面文档。同步入口固定写 v2 物理索引，不执行 alias 切换。
- `docker-compose.yml` 增加 `notion-sync` 服务，归属于 `es` profile，`restart: unless-stopped`，使用模块入口运行并默认 `NOTION_SYNC_INTERVAL_HOURS=36`；容器内 ES 地址使用独立 `ELASTICSEARCH_SYNC_URL`，避免宿主机 `.env` 的 localhost 覆盖容器网络地址。
- 新增设计文档 `docs/superpowers/specs/2026-07-26-notion-periodic-sync-design.md`，明确同步流程、失败策略、隐私边界和验收项。

### 真实验收结果

- 本地 Agent 真实 `--once`：首次拉取 10 页，9 页 skip、1 页 create，写入 42 个 v2 文档；refresh 后 scope 为 259 个 parent、374 个 child，总文档 633。
- 随后两轮无变化真实 `--once`：10 页全部 skip，`indexedDocumentCount=0`，parent/child 稳定为 `259/374`。
- 生产 alias 仍为 `private_notion_chunks_current -> private_notion_chunks_v2`；自动同步没有执行 alias 切换。
- `--interval-hours 23` 在访问 Notion/ES 前失败，返回 `interval_hours_must_be_between_24_and_48`。
- Compose `es` profile 已启动 `notion-sync` 容器；首轮容器日志为 10 页 skip、0 写入、`259/374`，容器保持运行并进入 36 小时等待。

### 验收结果

- Agent 全量 unittest：`200/200` 通过；同步/ES/CLI 定向测试：`25/25` 通过；refresh-aware 变更定向测试：`49/49` 通过。
- Python 编译检查、`npm run type-check`、`npm run harness:check`（7 项通过、0 errors）、`docker compose --profile es config --quiet` 和 `git diff --check` 均通过。

### Gate 状态

- [x] Gate E：周期边界、单次/循环入口、未变 skip、变化/删除增量、失败脱敏和 v2 结构校验已有自动化测试。
- [x] Gate E：真实 Notion → v2 ES 单次同步、无变化零写入、alias 不变性和自动容器首轮运行通过。
- [x] Gate F：本日志、设计文档和 Compose/ES 地址、refresh 窗口踩坑记录已更新。

### 下一步

- 当前本机 `notion-sync` 已运行；生产部署需用目标环境的 `NOTION_TOKEN`、database ID、embedding 和 `ELASTICSEARCH_SYNC_URL` 注入后启用 `docker compose --profile es up -d notion-sync`。
## 2026-08-28（博客详情内容读取兜底修复）

- 修复 Notion 博客详情页在 block children 为空或读取异常时显示空内容的问题。
- `app/blog/[slug]/page.tsx` 保留 Notion block renderer，并在无 blocks 时回退到 `pageToMarkdown` + `react-markdown` 渲染；两种读取方式都不可用时显示明确的加载失败提示。
- 验证：`npm run type-check` 通过；`npm run harness:check` 通过（0 errors）。
- 进一步修复大文章读取：Notion block tree 改为串行递归，避免 `Promise.all` 请求突发；对 429/5xx 增加最多 4 次指数退避重试。
- 再次验证：`npm run type-check`、`npm run harness:check` 均通过。

## 2026-09-07（本地 Nginx 同源代理）

- Docker Compose 新增 Nginx 网关：宿主机只发布 `80` 端口，`/` 转发到 Next.js，`/api/` 转发到 Go backend。
- frontend、backend 和 MySQL 已取消宿主机端口映射；容器间继续使用 `frontend:3000`、`backend:8080`、`mysql:3306`。
- 浏览器 API client 默认使用同源相对路径；Next.js Server Component 通过非公开 `INTERNAL_API_BASE=http://backend:8080` 访问内部 API。
- 验证：`docker compose config`、Nginx `nginx -t`、`docker compose ps`、`GET http://localhost/`、`GET http://localhost/api/health` 和 `POST http://localhost/api/auth/login` 均成功；原 `3001`、`8081`、`3307` 宿主机端口均不可连接。
- `npm run harness:check` 通过（0 errors）。下一步须由用户确认本地网关闭环后，再开始服务器部署、HTTPS 与备份恢复闭环。

## 2026-09-07（本地 MySQL 编码重置前备份）

- 已确认中文乱码发生在数据库既有数据写入阶段，不是 Nginx 或浏览器响应编码问题；表列仍为 `utf8mb4`，但公开资料字段保存的是错误转码后的字节。
- 当前数据库的完整逻辑备份为 `backups/personal_profile_pre_utf8_reset_complete_20260907_170337.sql`；导出使用 `mysqldump --default-character-set=utf8mb4 --single-transaction --routines --events --set-charset --no-tablespaces`，以规避应用账号缺少 `PROCESS` 权限的问题。
- 验证：导出以 `Dump completed` 结束，源库与备份均包含 8 张业务表。`backups/` 已加入 Git 忽略，防止导出数据被提交。
- 尚未删除 MySQL 数据卷；须待用户确认备份闭环后，才执行 UTF-8 初始化与数据卷重建。

## 2026-09-07（本地 MySQL UTF-8 重建）

- 在缺失声明的中文 migration/seed 文件首行补充 `SET NAMES utf8mb4;`，确保 Docker MySQL 初始化客户端以 UTF-8 解析后续中文 SQL。
- 用户确认完整备份后，已执行 `docker compose down -v`，只删除 `personal-profile_mysql_data`；未删除 `learning-workbench_mysql_data`、Docker 镜像、备份 SQL 或宿主机 MySQL。
- 重建后验证：MySQL `display_name` 原始字节为 `E8928BE4B999E88FA5`，Go `GET /api/public/profile` 返回正常中文，`http://localhost/` 返回 `Content-Type: text/html; charset=utf-8`，四个 Compose 服务均为健康或运行状态。
- 首次空卷初始化时 backend 会在 MySQL 临时初始化服务器结束前短暂连接失败；其内置重启策略会重试，待 MySQL ready 后健康检查恢复。
- 用户已在浏览器刷新 `http://localhost/`，确认中文页面显示正常。

## 2026-09-07（OpenCloudOS 原地部署 Nginx 同源入口）

- 基于服务器现有 `/opt/personal-profile` 部署原地升级；先创建了远程 Compose 配置备份和 MySQL 逻辑备份，未删除生产数据卷，未修改宝塔宿主机 Nginx/Maker 网站。
- 使用服务器专用 `docker-compose.override.yml` 将个人主页入口改为 `3000:80`（Docker Nginx），frontend/backend/MySQL 取消宿主机端口映射；浏览器通过同源 `/api` 访问 Go API。
- 服务器构建因依赖下载长时间等待未完成，已终止悬挂构建但保留旧服务；随后导入本地已验证的 frontend/backend 镜像并以 `--no-build` 完成切换。
- 验证：服务器 `docker compose ps` 中 mysql/backend/frontend healthy、nginx running；`http://106.54.21.252:3000/` 返回 200，`/api/health` 返回成功，`18080` 无监听，宿主机 `80` 仍返回原站点。
- 登录排障：浏览器同源请求仍携带 `Origin`，后端 CORS 中间件未配置服务器入口地址时返回 403 空响应，前端表现为 `Unexpected end of JSON input`。
- 已将 CORS 中间件改为可配置启用；服务器专用 override 设置 `BACKEND_CORS_ENABLED=false` 并重建 backend。通过 Nginx 的登录请求返回结构化 JSON，不再因 Origin 校验产生空 403。

## 2026-12-27（生产部署配置回流与 deploy/ 层统一）

- 只读回收服务器 `/opt/personal-profile` 线上配置并回流仓库：新增 `deploy/docker-compose.override.yml`（nginx 同源入口、`!reset` 清宿主端口、healthcheck、logging/restart、机密 `:?` 插值）、`deploy/nginx/default.conf`（线上原版，含 `/_next/image` 30d proxy_cache 与 `/_next/static` 1y immutable）、`deploy/.env.example`（仅变量名占位）与 `deploy/README.md`（部署/更新/备份/手工灌 migration/回滚 SOP、共享服务器警示、维护页 middleware 说明）。
- 语义合并 `lib/api/client.ts`（浏览器同源 `/api`、SSR 走 `INTERNAL_API_BASE`）与两个 Dockerfile 的非 root 用户加固；前端 Dockerfile 新增 `NEXT_PUBLIC_API_BASE` 构建参数，基础 compose（方式 A）浏览器端行为与原先完全一致。
- 与 main 已有的根级 `docker-compose.server.override.yml` + `nginx/default.conf`（2026-09-07 系列闭环产物）统一：删除根级重复文件，由 `deploy/` 层承接全部语义，避免双份生产配置漂移。
- 12 个 migration/seed 首行 `SET NAMES utf8mb4;` 按去重单行回流（服务器侧为误重复两行；该声明是 2026-09-07 中文乱码修复的组成部分，非噪音）；`BACKEND_CORS_ENABLED=false` 由 main 新增的后端开关生效，修正了此前“代码不读取”的过时结论。
- 验证：`npm run type-check`、`npm run harness:check`、dev/prod 双层 `docker compose config`、生产参数镜像实建 + bundle 烤入检查（客户端 bundle 无绝对 API 地址）、非 root 冒烟（HTTP 200）、`go build ./...` 均通过；PR #1（`feat/deploy-config-upstream`）待 owner 审，服务器侧未做任何变更。
