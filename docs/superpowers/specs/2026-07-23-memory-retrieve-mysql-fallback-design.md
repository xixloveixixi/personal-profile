# Retrieve MySQL Fallback Design

## 1. 背景与目标

跨复盘长期记忆的 Elasticsearch 索引是可重建的派生检索层，MySQL 的不可变 memory event、correction event 和重放投影才是真源。当前 Agent 的 `InterviewMemoryRetriever` 在 ES transport、响应结构或私有索引校验失败时返回 `unavailable + fallback_required`，但没有后续 fallback，因此 ES 暂时不可用会让已经提交到 MySQL 的私有历史事实无法被 Retrieve 使用。

本闭环新增一个受内部服务令牌保护的 Go Retrieve endpoint，并在 Python 侧增加 ES -> MySQL 的组合编排。目标是：ES 正常时保持现有检索；ES 明确不可用时，从同一 owner 的 MySQL 事件历史重放可检索 facts，执行确定性的 lexical fallback，并返回与 ES 相同的 hit DTO。

本闭环不提升 ES 相关性，不替换 ES，不迁移博客，不回退公开 `knowledge_vectors`，不增加数据库表，不修改前端页面或记忆写入、修正、outbox 语义。

## 2. 设计原则

1. MySQL 是 fallback 的事实源，Go `memory.Replay` / `memoryworker.FactsFromHistory` 是唯一有效事件重放实现。
2. ES 的 `no_match` 是有效检索结果，不触发 MySQL；只有 `unavailable + fallback_required=true` 才触发 fallback。
3. 所有查询强制带 owner scope。内部 endpoint 可以接收 `ownerId`，但只有通过 `X-Internal-Service-Token` 的 Agent 调用才可访问；公开 memory API 继续只从 JWT claims 获取 owner。
4. correction、review replace/delete 和 projection 重放决定事实是否可检索；fallback 不能仅凭 projection 的旧状态或 event ID 猜测有效性。
5. fallback 不接受 embedding，不写 MySQL，不写 ES，不创建 outbox，不继续尝试公开索引。
6. 错误必须区分请求非法、合法无命中、ES 不可用和 MySQL fallback 不可用，避免把故障伪装成无命中或泄漏公共知识。

## 3. 组件与数据流

### 3.1 Go 内部 endpoint

新增 `POST /api/internal/learning/memory/retrieve`，由内部 service-token middleware 保护。请求包含 `ownerId`、`query`、可选 `topK`。handler 只负责鉴权、请求校验、响应封装和错误映射；repository 负责 owner-scoped history 查询；fallback/domain package 负责重放、过滤、排序和 DTO 生成。

Go fallback 的数据流：

```text
internal request
  -> validate service token / ownerId / query / topK
  -> MemoryPersistenceRepo.ListMemoryHistory(ownerID)
  -> memoryworker.FactsFromHistory(events, corrections)
  -> lexical score + deterministic tie-break
  -> hit/no_match response
```

`FactsFromHistory` 已经负责：

- 按 owner sequence 重放 memory event 与 correction event；
- 排除 REVIEW_REPLACE、REVIEW_DELETE、MARK_INVALID、ARCHIVE、MERGE 后不再有效的 facts；
- 仅保留 `active`、`improved`、`regressed` facts；
- 生成稳定的 `eventId + factIndex` identity 所需字段。

### 3.2 Python 组合编排

保留现有 `InterviewMemoryRetriever` 的 ES transport、私有 alias、owner/status/event 状态校验和 ES license fallback。新增可注入的 MySQL fallback client/协议：

```text
ES retriever
  -> hit: return source=elasticsearch
  -> no_match: return no_match, do not call MySQL
  -> unavailable + fallback_required:
       call Go internal endpoint
       -> hit/no_match: normalize to MemoryRetrieveResult
       -> unavailable/invalid response: fail closed
```

`MemoryRetrieveResult` 增加 `source`，默认 ES；fallback 结果为 `mysql_fallback`。现有仅传入 ES transport 的单元测试保持兼容，未注入 fallback 时仍返回原有 `unavailable + fallback_required`。

Python fallback client 使用 `backend_url`、`X-Internal-Service-Token` 和短超时；不把 MySQL DSN、数据库凭据或 event history 带入 Agent。响应必须再次校验 `ownerId`、status、stable document ID、正 event/fact identity 和有限的 hit 字段，校验失败直接 fail closed。

## 4. 内部 API 契约

契约源为 `docs/dev-harness/api-contract.md` 的“6.1 内部历史 Retrieve 与 MySQL fallback”区块。

请求：

- `ownerId`：正整数，仅用于已认证内部服务调用；
- `query`：trim 后 1-500 字符；
- `topK`：1-50，默认 5；
- 不提供 embedding。

响应 hit 字段：`documentId`、`ownerId`、`eventId`、`factIndex`、`subjectType`、`canonicalFingerprint`、`topicKey`、`title`、`observation`、`status`、`createdAt`、`score`。不返回 evidence quote、原始回答、简历、Notion 正文或 correction payload。

状态语义：

- `hit`：至少一个合法 fallback fact；
- `no_match`：请求合法且 MySQL 可用，但没有 lexical 命中；
- `unavailable`：MySQL、history payload、replay 或 response construction 失败。

内部 HTTP 状态：请求参数错误为 400，service token 错误为 401，MySQL/replay 故障为 503。Python 将 503、网络超时和非法响应归一为 `unavailable + fallback_required=true`，不会进行第三种检索回退。

## 5. Fallback lexical ranking

fallback 只承担可用性兜底，不尝试复制 Elasticsearch 的 BM25、kNN 或 RRF。对每个 `MemoryFact` 计算非负确定性分数：

1. query trim/lowercase 后完全匹配 canonical fingerprint 或 alias：最高优先级；
2. query 出现在 title、topic key、observation 或 content：次级加分；
3. 多字段命中累计字段分；
4. 没有任何字段命中则丢弃。

最终排序为 `score DESC`、`createdAt DESC`、`eventId DESC`、`factIndex ASC`，截取 topK。所有字符串匹配使用统一的 Unicode-safe trim/lowercase 归一化，不引入新的分词服务或外部依赖。score 只用于一次 Retrieve 的排序，不写入 MySQL projection，也不作为 mastery score。

## 6. Owner 隔离与安全边界

- 内部 middleware 使用 `AGENT_INTERNAL_SERVICE_TOKEN` 做精确比较；缺少或错误 token 直接 401，不进入 handler。
- Go repository 的 history 查询必须包含 `owner_id = ?`；event/correction 组合和 `FactsFromHistory` 结果再次检查 owner。
- Python fallback response 必须确认每个 hit 的 `ownerId` 等于请求 owner，并确认 `documentId == memory:<owner>:<event>:<factIndex>`。
- 任何 owner mismatch、未知 status、非正 identity、重复 document ID、非法 score 或缺失必需字段都导致整次 fallback unavailable，不返回部分可疑结果。
- fallback 结果只允许进入私有面试复盘 Retrieve；不得复用公开 Chat 的检索入口或公开知识库 alias。

## 7. 错误处理

| 场景 | ES 结果 | fallback 行为 | 最终结果 |
| --- | --- | --- | --- |
| ES 命中 | `hit` | 不调用 | ES hits |
| ES 合法无命中 | `no_match` | 不调用 | `no_match` |
| ES transport/响应/私有 scope 故障 | `unavailable + fallback_required` | 调 Go MySQL endpoint | MySQL hit/no_match |
| MySQL 合法无命中 | 不适用 | 完成查询 | `no_match` |
| MySQL/replay/响应校验故障 | 不适用 | 不再继续 fallback | `unavailable + fallback_required` |
| 请求 query/topK 非法 | 不发起检索 | 不发起 fallback | 明确输入错误 |

日志只保留 traceId、owner 内部诊断标识、event/fallback 计数、错误类型和耗时；不记录敏感正文、token、DSN 或完整响应。

## 8. 测试与验收

### 8.1 Go 离线测试

- lexical exact、substring、多字段累计、topK 和确定性 tie-break；
- owner mismatch、无命中、空/非法 query、非法 topK；
- FactsFromHistory 过滤 replace/delete、MARK_INVALID、ARCHIVE、MERGE、RESTORE；
- endpoint service-token、请求校验、MySQL/replay 错误映射和 hit DTO。

### 8.2 Python 离线测试

- ES hit 不调用 fallback；
- ES no_match 不调用 fallback；
- ES unavailable 才调用 fallback；
- fallback hit/no_match/error 的状态和 source 归一化；
- owner mismatch、stable ID mismatch、非法 status/score/字段导致 fail closed。

### 8.3 真实在线验收

使用唯一测试 owner/event/correction：

1. ES 正常时确认返回 `source=elasticsearch`；
2. ES 指向不可用端口时确认返回 `source=mysql_fallback`，且命中同 owner MySQL fact；
3. 另一 owner 的 event 不出现在结果中；
4. correction 后 fallback 不返回失效/归档事实，RESTORE 后可按重放结果恢复；
5. MySQL fallback 故障返回 `unavailable`，不出现公开 index hit；
6. 清理测试 event、correction、outbox 和 ES 文档，确认无残留。

验证命令至少包括：

```text
GOCACHE=/tmp/personal-profile-go-cache go test ./...
GOCACHE=/tmp/personal-profile-go-cache go vet ./...
agent-service/.venv/bin/python -m unittest discover -s agent-service/tests -p 'test*.py'
npm run harness:check
git diff --check
```

## 9. 文件边界

预计新增或修改：

- `docs/dev-harness/api-contract.md`；
- `docs/superpowers/specs/2026-07-23-memory-retrieve-mysql-fallback-design.md`；
- Go internal service-token middleware、memory retrieve domain/handler/router 及定向测试；
- `agent-service/app/services/interview_memory_index.py`、必要的 fallback client/config 及定向测试；
- 完成闭环后的 `docs/dev-harness/progress-log.md`，只有出现可复用新踩坑时才修改 `pitfalls.md`。

不修改 `docs/dev-harness/schema.md`、migration、前端页面、memory write/correction/outbox worker 业务语义。

## 10. 非目标

- 不把 MySQL fallback 做成第二套向量检索；
- 不在 Agent 中复制 Go memory replay；
- 不在 ES no_match 时扩大查询或回退公开索引；
- 不新增用户侧 Retrieve 页面或管理 UI；
- 不宣称 fallback 的相关性等同于 ES，也不把本闭环当作 embedding 或 RRF 质量优化。
