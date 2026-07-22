# 面试复盘与 Notion 证据库设计

> 状态：已确认
> 日期：2026-07-14
> 目标阶段：Stage 13 / FB-10
> 参考项目：`/Users/jiangyixi/Documents/review/TechSpar`

## 1. 背景

当前学习工作台已经具备学习画像、目标、计划、任务、进度、AI Coach、知识图谱和待确认建议，但“面试复盘”仍停留在 Agent prompt 的能力描述，没有独立数据模型、接口和页面。用户希望上传一份包含问题与回答的文档，由 AI 生成可追溯、可执行的复盘，并把薄弱点和改进计划接回现有学习闭环。

个人项目、实习和经历材料长期维护在 Notion 专用数据库中。Notion 在本模块中是长期个人证据库，不是每次复盘上传或同步的一份材料。复盘系统需要自动检索相关 Notion 页面，并在报告中显示页面级来源。

TechSpar 可借鉴的核心是“单次报告 -> 长期证据 -> 下一轮行动”的闭环：逐题分析、来源引用、评分理由、薄弱点沉淀和改进计划必须连在一起。

## 2. 目标与非目标

### 2.1 目标

- 支持上传 `.pdf`、`.docx`、`.md`、`.txt` 问答文档；PDF 第一版只支持可复制文字，不做扫描件 OCR。简历不作为每次复盘的临时材料，而是单独维护的用户长期 PDF：最大 20 MB，必须通过 `%PDF-` 文件头校验，保存到当前用户目录并替换旧版本。
- 自动拆分问题与回答，并在分析前允许增删、编辑和排序。
- 结合公司、岗位、轮次、日期、可选 JD、简历摘要和 Notion 私有知识库生成复盘。
- 检索链路允许引入 Redis 热缓存提升高频复盘查询速度，但缓存只保存可重建的检索中间结果，不作为事实真源。
- 使用 TechSpar 的 0-10 评分刻度，但每个分数必须同时给出原回答证据、评分理由、理解判断、改进建议、薄弱点和遗漏关键点；分数不是能力认证。
- Notion 命中时显示页面标题和链接；未命中时允许生成明确标注的 AI 通用建议。
- 生成可编辑、可确认或可忽略的薄弱点和改进计划草案。
- 复用现有 `knowledge_suggestion` accept/reject 事务，确认后才写正式知识上下文、学习计划和任务。
- 为每次分析生成 Agent Run trace，记录 prompt 版本、检索结果、工具调用、token、耗时和错误，支持按 `run_id` 回放排查一次回答为什么这样生成。
- 建立固定的 `eval_cases` 回归评估集，覆盖工具选择、RAG 引用、记忆读取、拒答边界和断线续接；每次 prompt / tool / RAG 调整后都要跑回归，并输出 pass rate、失败样例和回归报告。
- 最小化保存敏感材料：问答原始文件解析后删除；简历 PDF 按用户目录和产品保留策略保存，文本使用 `pypdf` 提取后分块并生成 `resume_chunk` 向量，复盘按题检索片段，不把整份简历直接塞给模型。

### 2.2 非目标

- 不支持扫描 PDF/OCR、旧版 `.doc`、宏文档、音频上传或语音转写。
- 不实现模拟面试、实时 Copilot、自动追问或面试录音。
- 不生成整体分数、维度分数或逐题数值评分。
- 不把 Notion 作为用户上传步骤，不提供“同步材料”按钮。
- 不把私有 Notion 内容写入公开聊天知识库。
- 不自动把 AI 推断写入画像、图谱、目标、计划或任务。
- 第一版不做跨多场复盘趋势图和领域长期画像。

## 3. 已确认决策

| 议题 | 决策 |
| --- | --- |
| 第一版输入 | 问答文档支持 `.pdf` / `.docx` / `.md` / `.txt`；PDF 仅提取可复制文字，完全自由文本由模型识别问题与回答，分析前由用户校正 |
| 简历管理 | 独立维护用户当前简历；只允许 PDF、最大 20 MB、校验 `%PDF-` 文件头；新简历替换旧简历并清除旧 `resume_chunk` 向量 |
| 文档结构 | 自动识别问答，分析前必须预览校正 |
| 背景材料 | 公司、岗位、轮次、日期、可选 JD、可选本次简历 |
| 输出深度 | 整体结论、逐题证据、改进框架、关键点、按需参考答案 |
| 评分 | 0=完全跑偏，3=有印象但理解有误，5=大方向对但浅，7=理解正确且有自己思考，10=深入透彻；中间分数必须说明插值理由 |
| 学习闭环 | 报告 + 待确认薄弱点 + 待确认改进计划 |
| 敏感材料 | 问答原文件解析后删除；简历按用户目录保存并只以检索所需 chunk 进入模型上下文 |
| Notion 组织 | 一个专用资料数据库，页面记录项目、实习和经历 |
| 引用粒度 | 页面级：页面标题 + Notion URL |
| Notion 定位 | 长期个人证据库，不是本次上传材料 |
| 冲突处理 | Notion 是证据而非绝对真相，冲突标记“待确认” |
| 未命中策略 | 通用知识可由 LLM 生成并标记；个人经历不得编造 |
| 私有检索 | 使用与公开聊天隔离的 Elasticsearch 8.x 私有索引，IK 中文分词 + BM25/dense vector 混合检索 |
| 报告布局 | 桌面双栏：左侧报告与逐题证据，右侧待确认行动；移动端上下排列 |

## 4. 用户流程

1. 用户进入 `/admin/learning/interview-reviews`，新建复盘。
2. 用户填写公司、岗位、面试轮次、日期，粘贴可选 JD。
3. 用户上传必填问答文档；如需更新长期简历，单独上传 PDF，系统按用户替换旧简历并清除旧向量。
4. 系统解析文档，返回问答列表、JD 摘要和结构化简历摘要。
5. 用户增删、编辑、排序问答，并确认摘要。
6. 用户开始分析；Go 将任务状态改为 `analyzing`，Python Agent 在后台检索 Notion 私有知识库并生成结构化报告。
7. 报告展示整体结论、亮点、风险、逐题分析、来源标签和待确认行动。
8. 用户可按题生成完整参考答案。参考答案继续遵守同一来源策略。
9. 用户编辑并确认薄弱点或改进计划；Go 复用现有建议事务写入正式数据。
10. 历史列表保留结构化问答、报告、引用和建议状态；原始文件不保留。

## 5. 来源与事实边界

报告中的依据固定分为四类：

| 来源类型 | 展示标签 | 使用规则 |
| --- | --- | --- |
| `answer` | 本次回答 | 引用当前问题的用户回答，只能说明本次表达 |
| `resume` | 本次简历 | 只使用用户确认后的结构化摘要 |
| `notion` | Notion：页面标题 | 必须来自本轮真实检索结果，并提供页面 URL |
| `ai_general` | AI 通用建议，无个人资料来源 | 仅用于通用技术知识、回答结构和方案比较 |

个人项目成果、实习职责、业务数据和个人贡献必须来自本次回答、简历摘要或 Notion 页面。三者都没有依据时，系统只能标记“缺少个人证据”并给出补充材料建议，不能生成新的个人经历。

Notion 与回答不一致时，报告展示双方依据并标记“待确认”，不直接判断哪一方错误。AI 输出只允许引用服务端传入的来源 key；服务端校验 citation allowlist，禁止模型虚构页面标题、URL 或来源 ID。

## 6. 系统架构

### 6.1 服务职责

| 组件 | 职责 |
| --- | --- |
| Next.js | 列表、新建向导、问答校正、报告详情、待确认卡片 |
| Go API | JWT/owner 校验、状态机、MySQL 持久化、异步任务编排、建议确认事务 |
| Python Agent | 文档解析、简历/JD 摘要、Notion 私有检索、结构化复盘、参考答案、run trace 事件 |
| MySQL | 复盘业务真源：主记录、问答、引用、建议来源关联、run trace 摘要 |
| Elasticsearch | 可重建的 Notion 私有检索索引，与公开知识库物理隔离；MySQL 不保存 chunk 正文 |
| Notion | 项目、实习和经历的长期内容真源 |

### 6.2 数据流

```mermaid
flowchart LR
  User["Owner"] --> UI["Next.js 复盘工作台"]
  UI --> Go["Go 私有 API"]
  Go --> MySQL["MySQL 复盘真源"]
  Go --> Agent["Python Agent"]
  Notion["Notion 专用资料库"] --> Index["Elasticsearch 私有索引"]
  Index --> Agent
  Agent --> LLM["DeepSeek / LLM"]
  LLM --> Agent
  Agent --> Go
  Go --> Suggestion["knowledge_suggestion pending"]
  Suggestion --> Confirm{"用户确认"}
  Confirm -->|确认| Learning["知识上下文 / 学习计划"]
  Confirm -->|忽略| Rejected["保留 rejected 状态"]
```

Notion 索引维护是后台实现细节，不出现在复盘上传流程。索引按 `notion_page_id + last_edited_time + content_hash` 增量刷新。Notion 暂不可用时使用最近缓存；没有任何缓存时降级为本次材料与 AI 通用建议，并在报告中记录 `knowledgeStatus=unavailable`。
Redis 只缓存可重建的中间结果，例如 topK 检索结果、chunk 文本、citation pack 和页面摘要；缓存键需包含 `owner_id`、`query_hash` 和 `index_version`，Notion 页面或索引版本变化后自动失效。

### 6.3 Agent Run 可观测

每次 parse、analyze、retry 和 reference-answer 都生成独立 `run_id`。系统以 `run_id` 为主键串联异步状态、私有检索、LLM 调用、工具调用、token 用量、耗时、错误和最终输出，便于在报告异常、引用不准或建议生成异常时回放排查。

Trace 至少记录：

- `run_id`、`review_id`、可选 `question_id`、`owner_id`、`run_type`。
- `prompt_version`、模型名称、开始/结束时间、总耗时、状态和错误阶段。
- Notion 检索输入摘要、topK 命中、rerank 后结果、citation allowlist 和缓存命中状态。
- 工具调用名称、入参摘要、结果摘要、耗时、重试次数和失败原因。
- prompt / completion token 数、总 token 数和结构化输出校验结果。

Trace 不记录原始简历全文、完整问答正文、Notion 正文、token 或服务密钥。对需要排查的内容只保存摘要、hash、source key、页面标题、URL 和 citation ID。

## 7. 数据模型

### 7.1 `interview_review`

一次复盘的主记录，包含 owner、标题、公司、岗位、轮次、日期、状态、失败阶段、JD 摘要、简历摘要、整体报告 JSON、知识库状态和知识快照时间。

状态固定为：

```text
draft -> parsing -> ready -> analyzing -> completed
                     |          |
                     +-> failed <-+
```

`failure_stage` 只允许 `parse` / `analysis`。解析失败后原文件已经删除，必须重新上传；分析失败可以基于结构化草稿调用 retry。

### 7.2 `interview_review_question`

保存用户确认后的问题、回答、顺序、逐题分析 JSON 和按需参考答案。逐题分析 JSON 使用固定 schema，包含：

- `summary`
- `findings[]`
- `improvementFramework[]`
- `keyPoints[]`
- `evidenceCitationIds[]`
- `personalEvidenceStatus = supported / conflict / missing`

### 7.3 `interview_review_citation`

保存报告与来源的稳定关联，包含 review、可选 question、来源类型、来源 key、标题、URL、Notion page ID、来源更新时间、内容指纹和检索时间。页面内容可变化，但报告保留当时引用的页面版本标识。

### 7.4 `knowledge_suggestion` 扩展

增加 `source_interview_review_id`，支撑从报告回溯薄弱点和计划建议。删除复盘时：

- pending 建议转为 `expired`；
- accepted/rejected 建议保留，不删除已经写入的正式学习数据；
- 复盘、问题和引用走软删除。

### 7.5 Elasticsearch 私有 Notion 索引

新建物理索引 `private_notion_chunks_v1`，通过 alias `private_notion_chunks_current` 读写，关键字段为：

- `owner_id`
- `notion_database_id`
- `notion_page_id`
- `page_title`
- `page_url`
- `last_edited_time`
- `content_hash`
- `chunk_index`
- `content`
- `embedding`
- `indexed_at`
- `index_version`

索引使用 Elasticsearch 8.x `dense_vector`、IK 中文分词和 BM25 + dense vector 混合检索。每个查询必须硬过滤 `owner_id + notion_database_id`，文档 ID 为 `owner_id + database_id + page_id + chunk_index` 的服务端规范化值。该索引不对浏览器开放，不复用公开 `knowledge_vectors`；返回结果仍需经过 citation allowlist。

## 8. API 设计

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/api/private/learning/interview-reviews` | 分页查询历史复盘 |
| `POST` | `/api/private/learning/interview-reviews` | 创建 metadata 草稿 |
| `POST` | `/api/private/learning/interview-reviews/:id/materials/parse` | multipart 上传并解析材料 |
| `PUT` | `/api/private/learning/interview-reviews/:id/draft` | 保存校正后的问答和摘要 |
| `POST` | `/api/private/learning/interview-reviews/:id/analyze` | 异步开始分析，返回 `analyzing` |
| `GET` | `/api/private/learning/interview-reviews/:id` | 获取草稿、报告、引用和建议 |
| `POST` | `/api/private/learning/interview-reviews/:id/retry` | 仅重试分析失败任务 |
| `POST` | `/api/private/learning/interview-reviews/:id/questions/:questionId/reference-answer` | 按需生成参考答案 |
| `DELETE` | `/api/private/learning/interview-reviews/:id` | 软删除复盘并过期 pending 建议 |

现有 suggestions 查询和创建接口增加 `reviewId` / `sourceInterviewReviewId`，accept/reject payload 不变。

Python Agent 内部提供 parse、analyze、reference-answer 和私有 Notion 检索能力。内部端点不暴露给浏览器，并使用服务间密钥或仅容器网络访问。

## 9. 前端设计

### 9.1 页面

- `/admin/learning/interview-reviews`：分页列表、状态筛选、新建入口。
- `/admin/learning/interview-reviews/new`：metadata、材料上传、解析预览、问答校正。
- `/admin/learning/interview-reviews/[id]`：草稿继续编辑、分析状态、报告详情、待确认行动。
- `/admin/learning/interview-reviews/[id]/runs/[runId]`：内部排查页，展示一次 Agent Run 的状态、检索、工具调用、token、耗时、错误和事件回放。

### 9.2 报告布局

桌面端采用双栏：

- 左侧：整体结论、亮点、风险、逐题复盘、来源标签、按需参考答案。
- 右侧：与当前报告关联的 pending/accepted/rejected 行动卡片。
- 移动端：右栏移动到报告正文之后，不使用横向固定双栏。

页面展示逐题分数、评分理由和整场平均分。来源标签可点击：Notion 来源打开页面 URL；本次回答和简历来源定位到当前报告对应内容；AI 通用建议显示无个人资料来源说明。

## 10. 异常、安全与降级

- 问答文档单文件上限 `10 MB`，验证扩展名、MIME 和文件签名；长期简历单独只允许 PDF、上限 `20 MB`，必须校验 `%PDF-` 文件头并按用户目录隔离。
- 问答文档接受 `.pdf`、`.docx`、`.md`、`.txt`；拒绝扫描 PDF、`.doc`、`.docm` 和伪造扩展名。PDF 无可提取文字时返回明确错误并要求改传可复制文字 PDF。简历只接受 PDF，并额外校验 `%PDF-` 文件头。
- 解析后至少一组有效问答；否则保持/恢复 `draft` 并要求重新上传。
- 临时文件在成功、失败、超时路径统一 `finally` 删除。
- `analyze` 按 review 状态加锁并保持幂等；重复点击不重复生成报告和建议。
- stale `analyzing` 任务转为 `failed/analysis`，允许用户 retry。
- LLM 输出使用固定 JSON Schema，格式错误重试一次。
- 引用必须通过服务端 allowlist 校验；无效引用被移除，相关内容降级为 AI 通用建议或缺少个人证据。
- run trace 只用于 owner 内部排查，不展示给公开页面；trace 日志必须脱敏，不保存原始材料正文。
- 评估集只保存可脱敏的固定问题、期望行为和失败样例摘要，不保存额外敏感材料。
- 私有 Notion 索引只允许 owner 分区检索，公开聊天和公开 API 无权访问。
- 日志不得记录原始简历、完整问答、Notion 正文、token 或服务密钥。

## 11. 测试与 Gate E

1. `.pdf`、`.docx`、`.md`、`.txt` 均可解析，问答可增删、编辑、排序；扫描 PDF 明确拒绝。
2. 问答原始文件在解析后不可恢复；简历 PDF 按用户目录保留，旧简历替换时删除旧文件并清除旧 `resume_chunk` 向量，复盘模型只接收按题检索的简历片段。
3. Notion 命中时逐题报告显示正确页面标题和可访问 URL。
4. Notion 无匹配时显示 AI 通用建议，不生成虚假个人经历或来源。
5. 回答与 Notion 冲突时显示待确认和双方依据。
6. 按需参考答案生成并保存，继续遵守引用规则。
7. 确认复盘训练行动后创建学习目标、计划和任务；不写知识图谱。
8. 未确认、忽略或过期建议不写正式数据。
9. Notion 不可用、AI 超时、非法文件、解析为空、无效引用均有明确错误或降级状态。
10. owner 隔离、私有索引隔离和公开聊天负例通过。
11. 每次 analyze / retry / reference-answer 都生成可按 `run_id` 查询的 trace，能看到检索、工具、token、耗时和错误。
12. 固定 `eval_cases` 回归集覆盖工具选择、RAG 引用、记忆读取、拒答边界和断线续接；每次 prompt / tool / RAG 调整后输出 pass rate、失败样例和回归报告。
13. `go test ./...`、Python tests（含 PDF 文件头、简历分块/embedding、自由文本解析和评分 JSON）、`npm run type-check`、`npm run build`、`npm run harness:check` 通过。
14. 桌面和移动端浏览器完成上传、校正、轮询、报告、来源链接和建议确认验收。

## 12. 实施约束

- 编码前必须先由用户确认 Stage 13 Gate C；AI 不得代勾。
- MySQL DDL、Elasticsearch 私有索引 mapping 和 API payload 必须先冻结在 Harness 契约。
- 第一闭环只做新的 session/resume API/schema、文档 parse 和草稿校正；第二闭环再做简历/Notion 检索、评分、引用和建议联动。当前契约仍需单独重冻。
- 不在同一闭环加入扫描 PDF/OCR、音频、模拟面试或趋势分析；可复制文字 PDF 属于本次输入格式补充。
- 新增 Python 文档解析、Notion 或 embedding 依赖前，必须回看 Gate B/D 并记录版本。

## 13. 2026-07-20 TechSpar 借鉴增量

本次确认将 TechSpar 作为实现参考，但把 Stage 13 收敛为“上传对答文档后的面试复盘”：不做录音、语音转写、双人/单人模式、实时 Copilot、模拟面试或自动追问。

保留以下可迁移设计：

- 复盘先创建持久化 session，再异步分析；前端轮询，失败保留草稿并支持 retry。
- 文档先提取为纯文本，再由模型自由识别问题与回答；用户校正后才允许进入分析。
- 简历作为用户长期材料单独维护，上传 PDF 替换旧版本并重建 `resume_chunk` 向量；复盘按题检索简历片段。
- Notion 只检索面试/项目经历专用数据库，并返回可追溯页面元数据。
- Agent 通过结构化 JSON 协作，不直接把自由 Markdown 作为业务真源。
- 复盘评分使用 0-10 规则，但每个分数必须附带理由、回答原话、理解判断、遗漏点和改进建议。
- 画像更新采用 ADD / UPDATE / IMPROVE / NOOP 去重思路；Agent 只创建候选发现和 pending 行动，Go 后端负责最终写入。
- 当前一次性批处理不引入 LangGraph；仅在未来需要多轮追问或中断恢复时重新评估。

本增量对应的 API/schema 已于 2026-07-20 重冻；后续业务编码必须以独立简历资源、`resume_chunk` 检索和 0-10 评分契约为准，不能回退到旧字段。
