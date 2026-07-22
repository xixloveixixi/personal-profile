# 面试复盘问题分类与个人证据使用设计

> 日期：2026-07-21
> 状态：待用户复核
> 目标阶段：Stage 13 / FB-10

## 1. 目标与范围

为每道自由文本面试题增加可编辑的问题类型，让首次识别结果帮助用户校正，同时保持“先检索、后判断是否采用个人证据”的策略。问题分类是分析输入的一部分，但不是检索开关：分析阶段仍先检索当前用户的简历和私有 Notion 索引，再根据最终分类、候选证据和题目语义决定是否把个人证据交给 DeepSeek 并写入 citation。

本闭环不新增录音、语音转写、双人对答、模拟面试或自动追问；不改变当前异步分析状态机和报告双栏布局。

## 2. 分类模型

每道题增加两个字段：

    questionType: project_experience | internship_experience | general_technical | mixed
    questionTypeSource: model | user

分类含义：

- project_experience：明确询问用户负责的项目、项目决策、项目结果或项目中的技术问题。
- internship_experience：明确询问用户实习期间的工作、职责、经历或实习项目。
- general_technical：普通八股、通用原理、通用系统设计或未明确指向用户经历的问题。
- mixed：同时包含通用技术问题和明确的个人项目/实习上下文。

首次解析默认使用 model 来源。如果没有明确出现“你的项目”“你负责的”“实习期间”“你做过”等个人经历语境，默认分类为 general_technical；无法可靠区分时也使用 general_technical。用户修改后使用 user 来源，用户值优先。

## 3. 数据流

    上传问答文档
      -> 首次 LLM 解析：问题、回答、questionType=model
      -> 用户校正：问题、回答、分类、顺序、增删
      -> 保存草稿：questionType + questionTypeSource
      -> 开始分析：先检索简历和 Notion 候选片段
      -> 结合最终分类和候选片段判断是否采用个人证据
      -> DeepSeek 生成逐题分析和整场报告
      -> 报告记录检索状态、证据使用结果和 citation

分类信息必须贯穿 Agent parse response、Go parse/draft/analyze DTO、MySQL interview_review_question、前端校正表单和 Agent analyze context。

## 4. 先检索、后使用证据

分析阶段对每道题仍尝试检索当前 owner 的简历和真实私有 Notion 索引。检索过程单独记录，不能因为题目初始分类而跳过检索。检索结果随后经过证据使用判断：

| 最终分类 | 检索结果相关 | 个人证据使用 | 个人 citation |
| --- | --- | --- | --- |
| project_experience | 是 | used | 允许 |
| internship_experience | 是 | used | 允许 |
| mixed | 是 | used；模型需区分通用结论和个人事实 | 允许 |
| general_technical | 是或否 | discarded | 禁止 |
| 任意类型 | 无命中 | not_applicable | 禁止 |

相关性不能只由向量命中决定。服务端把最终分类、问题、回答和候选片段交给复盘模型判断是否存在个人经历语境；citation allowlist 由服务端根据该判断重建。模型不能自行创建 URL、页面 ID 或 source key。

普通八股即使检索到了 Notion 或简历片段，也必须从最终发送给分析模型的个人证据和 citation allowlist 中移除，最终只能使用本次回答和 AI 通用建议。

## 5. 持久化字段

在已冻结的 interview_review_question 表上增加：

    question_type        VARCHAR(32) NOT NULL DEFAULT 'general_technical'
    question_type_source VARCHAR(16) NOT NULL DEFAULT 'model'

迁移必须保留已有问题数据，历史问题回填为 general_technical + model。字段只允许四种分类和两种来源；Go 保存草稿时校验，不能信任浏览器传入任意字符串。

现有 analysis_payload 增加：

    questionType
    questionTypeSource
    retrievalStatus: hit | no_match | unavailable
    evidenceUsage: used | discarded | not_applicable
    personalEvidenceStatus: supported | conflict | missing

普通八股不得为 supported；证据判断失败时 fail closed，保留本次回答和 ai_general，不把个人片段当作事实依据。

## 6. 前端校正

问答校正卡片新增“问题类型”下拉框，选项显示为：项目经历、实习经历、普通八股、混合问题。解析后显示模型分类；用户修改后提交 questionTypeSource=user，未修改时保留 model。新增问题默认 general_technical + user。分类修改、问题编辑、排序、增删继续通过现有 draft 接口一次性保存。

报告逐题展示最终分类和个人证据使用状态，但不展示 embedding、索引字段或检索分数。

## 7. Agent 与后端边界

首次解析的 InterviewLLMQuestion 增加 questionType，解析响应使用 questionTypeSource=model。分析请求的每个 question 增加 questionType 和 questionTypeSource。Agent 先完成现有 Notion/简历检索，再进行证据使用判断。

Agent 负责校验分类枚举和来源、对 general_technical 强制过滤 resume/notion evidence keys、校验 personalEvidenceStatus 与 evidenceUsage 一致，并只把最终采用的证据放入 citation allowlist 和响应 citations。Go 继续负责 owner 隔离、草稿字段校验、状态机、citation allowlist 的最终持久化校验和事务。

## 8. 验收

- 首次自由文本解析为每道题返回四种分类之一；没有个人经历语境的题默认 general_technical。
- 用户修改分类后，保存并重新加载草稿仍保留修改值和 user 来源；编辑、排序、增删不丢失分类。
- 项目题或实习题命中相关真实页面时，报告允许使用 Notion citation。
- 普通八股即使检索命中个人页面，也记录 retrievalStatus=hit、evidenceUsage=discarded，且没有 Notion/简历 citation，personalEvidenceStatus 不是 supported。
- mixed 题同时保留通用分析和经过校验的个人证据；无命中、Notion 不可用或证据判断失败时不编造个人经历。
- 增加 parser、Go draft、Agent evidence filtering 和固定 eval cases：项目题、实习题、普通八股、mixed、模糊题、无关向量命中。
- 通过 Python tests、go test ./...、npm run type-check、npm run build、npm run harness:check 和 git diff --check。

## 9. 实施顺序

1. 更新 API/schema 契约和 migration，冻结分类字段与分析结果字段。
2. 修改 Agent 首次解析和分析上下文，增加分类与先检索后过滤测试。
3. 修改 Go DTO、草稿保存、分析请求和响应校验。
4. 修改前端问答校正控件和类型定义。
5. 执行定向测试、全量验证和真实在线验收。

## 10. 明确不变的边界

- questionType 是用户可修正的上下文信号，不是唯一事实判断依据。
- 分类不改变 owner_id + notion_database_id 的私有检索隔离和 citation allowlist。
- 本设计不决定真实 Embedding provider；本地确定性向量或未来真实 provider 都遵守同一证据使用边界。
- 训练行动仍然只写 pending interview_review_action，用户确认后才写正式学习数据。
