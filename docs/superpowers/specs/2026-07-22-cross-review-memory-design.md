# 跨复盘长期记忆设计

> 状态：已获用户确认，待 Phase 1 API/schema 冻结
> 日期：2026-07-22
> 范围：Stage 13 后续维护/迭代 Track：面试复盘跨记忆闭环
> 参考：TechSpar 长期画像思路、现有 Stage 13 面试复盘实现、用户架构评审

## 1. 目标与范围

在现有面试复盘基础上建立真正的跨复盘长期记忆闭环：

~~~text
一次面试复盘
  → Extract：从逐题证据和整体归纳中生成长期记忆候选
  → Update：后端校验候选并写入不可变记忆事件
  → Projection：按事件顺序生成结构化长期画像
  → Retrieve：下一次复盘读取画像并检索相关历史事实
  → Next Training：基于最新复盘生成待确认训练行动/学习计划建议
~~~

第一版只纳入面试复盘，只服务当前 owner。画像在复盘分析成功后自动更新；训练行动和学习计划建议继续使用现有 interview_review_action 的 pending 状态，只有用户确认后才写入正式学习目标、计划和任务。第一版包含后端画像查询/修正能力和后台画像页面，并使用独立的 Elasticsearch 面试记忆索引。

明确不做：不把聊天记录直接当作长期画像；不把 historicalProgress 或现有 fingerprint 宣称为完整长期记忆；不以 report_payload 替代画像；不允许模型直接覆盖完整画像或写入正式学习数据；不引入独立长期记忆微服务；不迁移 Notion 博客或进行无关前端重构。

## 2. 核心概念与职责边界

| 概念 | 职责 | 角色 |
|---|---|---|
| interview_review | 一次复盘的元数据、逐题分析和整体报告 | 单次复盘事实源 |
| 逐题分析 | 当前回答的评分、证据、优点、缺点和题目级 findings | 长期记忆主要证据 |
| 整体报告 | historicalProgress、persistentProblems、newFindings、整体 strengths/risks | 展示与校验上下文 |
| memoryCandidates | 当前模型对长期画像的增量变更建议 | 待后端校验的输入 |
| memory_event | 后端规范化后的不可变记忆变更事件 | 画像重放真源 |
| 结构化画像投影 | 从有效事件重放得到的当前状态 | MySQL 查询读模型 |
| ES 记忆事实 | 从事件派生的追加式检索文档 | 可重建派生索引 |
| interview_review_action | 本次复盘生成的待确认训练行动 | 正式学习数据确认边界 |

historicalProgress 是整体报告中的跨复盘解释，不能直接覆盖画像。memoryCandidates 是唯一允许进入长期记忆 Update 的模型输入；后端必须用逐题证据验证候选。报告和候选发生矛盾时，不通过文本优先级解决，而是检查候选是否具有合法证据。

## 3. 总体架构与数据流

~~~text
逐题分析 + 整体报告
          │ 同一轮复盘模型响应
          ▼
   memoryCandidates（仅 delta）
          │ 后端确定性校验/归一化
          ▼
┌────────────── MySQL 同一事务 ──────────────┐
│ interview_review 完成状态与 report_payload │
│ 不可变 memory_event                        │
│ 结构化画像投影                             │
│ transactional_outbox                       │
│ pending interview_review_action             │
└────────────────┬───────────────────────────┘
                 │ commit
                 ▼
       Outbox Worker（租约/重试/DLQ）
                 │
                 ▼
       private_interview_memory_current
                 │ Hybrid Search
                 ▼
       下一次复盘的画像和历史上下文
~~~

MySQL 事件、画像投影和 outbox 是可靠事务边界。Elasticsearch 是可重建派生层，不得阻塞复盘完成。ES 暂时不可用时，下一次复盘仍可读取 MySQL 当前画像，并明确标记检索降级状态。

## 4. Extract：同轮生成候选记忆

不新增一次重复的 Extract LLM 调用。现有第二阶段复盘模型响应扩展 memoryCandidates，与逐题分析和整体报告一起返回；这样候选使用同一轮分析里的证据，避免分开调用产生不一致。

模型只输出增量建议，不输出完整画像快照：

~~~json
{
  "memoryCandidates": [
    {
      "candidateId": "topic-go-concurrency-12",
      "operation": "REGRESSION",
      "subjectType": "topic_mastery",
      "topicKey": "go-concurrency",
      "topicLabel": "Go 并发",
      "canonicalFingerprint": "",
      "title": "",
      "observation": "能够说明 channel 的基本使用，但未说明 goroutine 退出控制",
      "aliases": [],
      "masteryDelta": -4,
      "confidence": 0.82,
      "severity": "none",
      "evidence": [
        {
          "questionId": 12,
          "citationKey": "answer:question:12",
          "evidenceType": "answer",
          "quote": "未说明 goroutine 退出控制"
        }
      ],
      "sourceReviewId": 42
    },
    {
      "candidateId": "finding-failure-boundary-12",
      "operation": "UPDATE",
      "subjectType": "finding",
      "topicKey": "go-concurrency",
      "topicLabel": "Go 并发",
      "canonicalFingerprint": "failure-boundary-and-recovery",
      "title": "缺少失败边界与恢复方案",
      "observation": "本次仍未说明失败后的回滚和监控",
      "aliases": [],
      "masteryDelta": 0,
      "confidence": 0.82,
      "severity": "medium",
      "evidence": [
        {
          "questionId": 12,
          "citationKey": "answer:question:12",
          "evidenceType": "answer",
          "quote": "未说明失败后的回滚和监控"
        }
      ],
      "sourceReviewId": 42
    }
  ]
}
~~~

上例只表达语义，不替代最终接口契约。实现前必须把字段、枚举、长度、数值范围和错误语义冻结到 docs/dev-harness/api-contract.md。

校验规则：题目 ID 必须属于当前复盘；证据必须非空且能被当前复盘支持；整体报告只用于解释和一致性检查，不直接生成画像变更；非法候选单项拒绝或降级为 NOOP，不阻塞当前报告完成；若所有候选都无效，仍写入可审计的 NOOP 事件。

主题掌握度由模型提取并由后端归一化，不维护封闭主题枚举。长期掌握度使用 0–100，与单题 0–10 分数分离；画像至少保存当前掌握度、confidence、证据次数、最近评估时间、趋势和别名。模型只提供 suggestedDelta，后端限制变化幅度；初版单次正向变化最多 +10，单次 regression 最多 -5，证据不足不更新。

## 5. Update：确定性记忆引擎

候选规范化后只能产生以下操作：

- ADD：没有可靠匹配，创建新的长期事实；
- UPDATE：匹配已有事实，本次再次出现，更新最近出现信息和证据；
- IMPROVE：已有问题出现明确正向证据，记录改善但保留历史；
- REGRESSION：已改善问题再次被证据支持；
- NOOP：证据不足、重复应用或不应改变当前画像。

同一复盘中多道题暴露同一 finding 时，times_seen 增加 1，evidence_count 可以增加多条，避免因一道复盘的题目数量而夸大长期问题。

Finding 匹配顺序为：canonical fingerprint 精确匹配；已登记 alias 匹配；按主题、题型和规范化文本生成候选集合；语义相似度超过冻结阈值才合并；无可靠匹配时创建新 finding。fingerprint 是业务身份，不是数据库 ID；原始 fingerprint、alias、题目证据和来源复盘必须保留。

memory_event 不可修改，结构化画像是当前投影。正常写入可以使用确定性增量投影；删除复盘、重分析替代、合并或恢复修正时，按 owner 的有效事件全量重放。每个 owner 的事件分配单调递增的 owner_sequence，重放按该序号执行。

~~~text
当前画像 = 按 owner_sequence 重放所有有效 memory_event 和 correction event
~~~

复盘软删除会使来源事件失效并触发重算。同一复盘材料发生实质变化后重新分析，生成新事件；旧事件标记 superseded，不再参与当前投影。普通 retry 使用相同分析输入哈希，不产生第二事件。

同一次分析的幂等身份为：

~~~text
owner_id + review_id + normalized_input_hash + memory_schema_version
~~~

normalized_input_hash 覆盖复盘材料、题目分类、当前简历版本/摘要、分析契约版本和必要的检索快照标识。相同哈希的 retry 复用已有结果；材料实质变化才生成新事件。同一 fingerprint 在不同复盘中重复出现，不触发幂等跳过，而是形成新的复盘事件并合并到同一长期 finding。

## 6. 事务一致性与 Transactional Outbox

复盘分析成功后的单一 MySQL 事务包含：

1. 保存 interview_review.report_payload、完成状态和分析版本；
2. 校验、归一化 memoryCandidates；
3. 插入不可变 memory_event，包括 NOOP；
4. 更新或重建结构化画像投影；
5. 插入 transactional_outbox，记录 event_id、操作类型和发送状态；
6. 保存 pending interview_review_action（如有）；
7. 提交事务。

事件、投影和 outbox 必须同事务提交，不能先更新画像再向不受事务保护的队列发送消息。

Outbox Worker 轮询 pending 记录，按 next_retry_at 获取租约并发送 ES。Outbox 至少记录状态、尝试次数、租约到期时间、下次重试时间、最后错误、事件引用和时间字段。成功标记 sent；暂时失败指数退避；超过上限进入 dead_letter；租约过期记录可重新领取。ES 写入必须幂等，文档 ID 使用：

~~~text
memory:<owner_id>:<event_id>:<fact_index>
~~~

ES 不可用时复盘仍可完成；MySQL 画像立即可用，Outbox 后续补齐 ES。

## 7. Elasticsearch 派生层与 Hybrid Search

使用独立版本化索引和 alias：

~~~text
private_interview_memory_v1
private_interview_memory_current
~~~

只保存面试复盘记忆事实，不保存完整简历、Notion 正文、prompt、密钥或完整模型响应。所有文档必须带 owner_id，查询必须强制 owner 过滤。每条事实独立成文档，至少支持 topic_mastery、weakness、strength、behavior_signal。事实追加保存，不覆盖历史；MySQL 保存当前状态，ES 保存历史检索单元。

下一次复盘读取四类结果：

1. canonical fingerprint、alias、topic key 精确召回；
2. BM25 关键词召回；
3. kNN embedding 语义召回；
4. MySQL 当前 active 且未改善薄弱点、主题趋势和近期状态。

BM25 与 kNN 使用 RRF 融合：RRF score = Σ 1 / (k + rank)。融合后再加时间衰减。时间只影响排序，不直接使长期未改善的事实失效；当前 active 结构化薄弱点始终可从 MySQL 进入上下文。未来可用 ES ILM 将旧索引转为 warm/cold。

注入模型前必须过滤 owner、失效/错误/归档/替代状态，按 canonical fingerprint 去重，合并有限长度证据并限制总 token。上下文标注为“历史先验”，当前回答证据优先。ES 超时、不可用或 embedding 不可用时，降级为 MySQL 画像和可用的精确/BM25 结果，并在运行追踪中记录 retrieval_status。

## 8. 下一次复盘与训练行动

下一次复盘上下文包括：当前主题掌握度和趋势、active 且未改善薄弱点、最近问题、已改善问题、相关历史事实，以及人工修正后的有效状态。模型必须知道历史画像是先验：当前证据证明改善时输出 IMPROVE；旧问题再次出现时输出 REGRESSION；证据不足时输出 NOOP，不能为了复用历史而强行关联。

~~~text
长期画像自动更新
  → interview_review_action(pending)
  → 用户 accept
  → 才写入 learning_goal / learning_plan / learning_task
~~~

## 9. 人工修正与后台页面

人工修正不直接更新画像字段，而是追加不可变 correction event：MARK_INVALID（标记误判）、ARCHIVE（保留历史但不进入默认训练重点）、MERGE（合并到 canonical 主 finding）以及 RESTORE 或反向修正。修正立即影响后续读取和重放；ES 通过 outbox 标记失效、更新过滤状态或重建，不能把 ES 当作修正真源。

后台页面展示技术主题掌握度、confidence、证据次数和趋势；active、improved、regressed、archived 薄弱点；强项、表达/沟通/思维模式；首次出现、最近出现、times_seen、evidence_count；来源复盘和题目证据；事件时间线和审计信息；标记错误、归档、合并和撤销操作。页面不直接编辑完整掌握度或任意覆盖模型事实。

## 10. 隐私、权限与失败边界

- 所有 MySQL、ES、事件和 outbox 操作绑定当前 owner，不能信任前端传入 owner ID。
- ES 不保存完整简历全文、Notion 正文、prompt、密钥或完整模型响应。
- 运行追踪只保存计数、状态、版本、耗时和脱敏错误。
- 画像更新失败时，复盘报告可以完成，但必须区分 analysis completed 与 memory update failed，并提供可重试状态。
- 单个候选校验失败不阻塞整份报告；事务失败则整体回滚，不能留下半个事件或半份投影。
- 删除复盘只影响其有效事件和派生事实，其他复盘共同支持的 finding 不得被直接删除。

## 11. 分阶段实现与验收

完整闭环拆为五个独立小闭环，每阶段先冻结所需 API/schema，再编码：

### Phase 1：契约与事件模型

冻结 memory_event、画像投影、correction event、outbox 的 schema；冻结 memoryCandidates、画像查询/修正、记忆状态和重试接口；明确幂等键、owner_sequence、删除/替代语义。验收：契约文档完整，尚未编写业务 handler。

### Phase 2：确定性 Update Engine

实现候选校验、主题归一化、finding 匹配、操作语义和事件重放；测试 ADD、UPDATE、IMPROVE、REGRESSION、NOOP、重复证据、删除、替代、修正和合并。验收：重放结果稳定，重复应用不改变结果。

### Phase 3：接入现有复盘事务

扩展 Agent 复盘 JSON 的 memoryCandidates，将报告完成、事件、画像投影和 transactional outbox 接入同一 MySQL 事务，同时保持原报告、citation、action、failed/retry 边界。验收：一次分析只应用一个事件，retry 不重复累加，失败可恢复。

### Phase 4：ES 派生索引与 Hybrid Search

创建独立索引和 mapping，实现 outbox worker、指数退避、租约、dead-letter、幂等 upsert，以及精确召回、BM25、kNN、RRF、时间衰减和 owner/状态过滤。验收：ES 故障不阻塞复盘，恢复后能补齐；召回评测覆盖同义表达和时间排序。

### Phase 5：下一次复盘与后台画像页面

将画像、趋势和相关历史事实注入下一次复盘；完成画像查看、事件时间线、错误标记、归档、合并和撤销；完成鉴权、错误状态、移动端布局和浏览器验收。验收：至少三次复盘可观察 ADD → UPDATE/IMPROVE → REGRESSION，人工修正立即影响下一次复盘，训练行动仍需确认。

## 12. 测试与评测策略

- Update Engine：表格驱动单元测试、事件重放黄金结果、幂等和 owner 顺序测试。
- Agent schema：合法/非法候选、缺少证据、越权题目 ID、超范围 delta、占位 fingerprint 测试。
- Go：owner 隔离、事务回滚、删除/替代/修正、outbox 状态转换和重试测试。
- ES：文档 ID 幂等、owner 过滤、失效过滤、BM25/kNN/RRF 排名和不可用降级测试。
- 集成：至少三次复盘、重复、改善、regression、retry、删除、重分析和人工合并。
- 前端：画像列表/详情、操作确认、loading/error/empty、移动端和登录态。
- Harness：每个闭环更新 progress-log.md；可复用问题写入 pitfalls.md；契约变化后运行 npm run harness:check。

### 12.1 固定跨复盘评测集

实现前先建立版本化、脱敏的跨复盘评测集，不使用真实用户材料作为不可复现的唯一证据。每个样本至少包含：复盘序列、题目级证据、期望 canonical fingerprint、期望操作、主题变化、有效/无效来源和期望召回结果。

评测集第一版至少覆盖：新问题首次出现 ADD；同一问题换种说法再次出现 UPDATE，并验证 alias/语义匹配；明确正向证据 IMPROVE；改善后再次出现 REGRESSION；证据不足 NOOP；同一复盘多道题支持同一 finding、两个相近但不同的问题、复盘删除、重分析替代、retry 幂等和人工合并。

评测数据必须记录版本、样本来源类型（fixture/人工构造/脱敏）、标注规则和预期答案；新增样本不得静默覆盖旧结果。

### 12.2 对比基线与质量指标

至少保留以下召回基线：

- Baseline A：不读取历史记忆；
- Baseline B：只读取 MySQL 当前结构化画像；
- Baseline C：只使用 Elasticsearch BM25；
- Candidate D：精确召回 + BM25 + kNN + RRF + 时间衰减。

评测指标分为四组：

| 评测对象 | 指标 | 目的 |
| --- | --- | --- |
| 记忆更新 | ADD/UPDATE/IMPROVE/REGRESSION/NOOP Macro-F1、finding 合并 Precision/Recall/F1、错误合并率 | 衡量候选是否被正确归一化和合并 |
| 画像一致性 | retry 幂等率、事件重放一致率、删除/重分析重算一致率、owner 隔离通过率 | 证明事件溯源和投影不会产生重复或脏状态 |
| 历史召回 | Recall@K、MRR、nDCG、重复事实率、无效事实召回率；对比 A-D | 证明 Hybrid Search 相比无历史、画像-only 和 BM25-only 的收益 |
| 工程可靠性 | 画像重放 P50/P95、记忆查询 P50/P95、Outbox 最终一致性延迟、补偿成功率、dead-letter 数量 | 证明系统可运行、可恢复、可观测 |

性能指标必须明确范围：画像读取与历史记忆检索 P95 不等同于包含 LLM 调用的完整复盘端到端延迟。性能测试应固定事件数量、索引规模、硬件/容器配置和并发度；不得把未经实测的“500+ 事件”或“<200ms”写成结果。

### 12.3 可复现评测记录

每次评测保存：评测集版本、模型和 embedding provider 版本、prompt 版本、memory schema 版本、ES index/alias 版本、代码 commit、运行配置、指标结果和失败样本。结果只追加，不覆盖历史，以便比较模型、Prompt、匹配阈值或检索策略变更前后的效果。

实现完成后，简历中的性能和质量数字只能从评测产物引用，例如“评测集 N 条样本”“finding 合并 F1 X%”“Recall@5 X%”“画像重放 P95 X ms”；设计阶段只记录指标定义和验收方法，不填写结果。

## 13. 已确认的设计决策

1. MySQL 事件日志和结构化投影承担长期记忆真源与查询职责，ES 是可重建派生层。
2. 复盘报告和长期记忆候选同轮生成；候选是 delta，报告是展示/解释，不做第二次重复 Extract 调用。
3. memory_event、画像投影和 transactional outbox 同事务提交；ES 由 Worker 异步可靠投递。
4. 普通 retry 幂等；材料实质变化生成新事件，旧事件被替代但不删除。
5. 删除复盘和人工修正通过事件失效/重放恢复画像，不做不可逆反向扣除。
6. Finding 使用 canonical fingerprint、alias 和语义候选匹配；不可靠时宁可新增，不强行合并。
7. 主题掌握度使用 0–100 的渐进 delta，不接受模型直接覆盖完整数值。
8. ES 使用追加事实、Hybrid Search、RRF 和时间衰减；时间只影响排序，不自动使长期薄弱点失效。
9. 训练行动和学习计划始终保留用户确认闸门。
