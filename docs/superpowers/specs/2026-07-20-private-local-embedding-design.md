# Stage 13 私有 Notion 本地 embedding 链路设计

> 日期：2026-07-20
> 状态：已获用户确认，作为真实 embedding provider 接入前的链路占位实现

## 目标

在不向第三方发送私有 Notion 正文的前提下，先跑通：

```text
Notion chunk -> local embedding -> Elasticsearch dense_vector
query -> local embedding -> BM25 + kNN + RRF -> citation allowlist
```

当前 1200 字符固定分块策略保持不变，本轮不做语义分块优化。

## 设计

- 新增标准库实现的 `LocalDeterministicEmbeddingProvider`。
- 每个输入输出固定 1536 维有限浮点向量，并做 L2 归一化。
- 使用稳定的词/字符片段哈希特征，不使用 Python 内置 `hash()`，保证跨进程结果一致。
- embedding provider 通过现有 `TextEmbeddingProvider` 协议注入；后续 Alibaba provider 只替换实现，不改变同步器、writer、retriever 或 citation 边界。
- analyzer 使用同一个 provider 生成查询向量；fixture retriever 忽略该可选参数，保持离线测试兼容。

## 隔离与降级

- 本地 provider 不访问网络，不输出或传输 Notion 正文。
- ES 仍必须过滤 `owner_id + notion_database_id`，禁止回退公开索引。
- embedding 生成失败时允许使用已有私有缓存的 BM25 路径；不能伪造向量或写入错误维度。
- 初次接入对现有 BM25-only snapshot 做一次可重建的向量回填；后续增量同步只处理新增/变更 chunks。

## 验收

- 单元测试验证固定维度、有限值、归一化、跨实例确定性和输入校验。
- 真实 ES scope 文档包含 1536 维 `embedding`。
- 本地 query embedding 可触发 ES standard + kNN + RRF 请求。
- 正确 owner/database 可命中，错误 scope 返回空结果。
- 不调用阿里云或其他外部 embedding API。
