# 面试复盘真实 LLM 分析设计

> 状态：已获用户确认，进入分阶段实现
> 日期：2026-07-21
> 目标阶段：Stage 13 / FB-10
> 参考实现：`/Users/jiangyixi/Documents/review/TechSpar`

## 1. 目标与范围

将当前面试复盘中的确定性本地评分替换为真实 DeepSeek LLM 分析，同时保留当前已经验证的异步 session、简历/Notion 检索、引用 allowlist、Go 持久化和 Markdown 格式化边界。实现按 TechSpar 的两阶段方式拆分：

1. 第一次 LLM 调用：从自由文本中识别问题、回答、连续追问和主题。
2. 用户在前端校正 Q&A。
3. 第二次 LLM 调用：结合校正后的 Q&A、按题检索的简历片段、Notion 证据、用户画像和历史复盘，生成结构化复盘 JSON。
4. 后端校验结构化 JSON，重新计算平均分并生成 Markdown。

本设计不加入录音、双人对答、实时 Copilot、模拟面试、自动追问或每次复盘临时上传简历。

## 2. LLM 配置与隐私边界

第一版复用 Agent 已有的：

- `DEEPSEEK_API_KEY`
- `DEEPSEEK_BASE_URL`
- `DEEPSEEK_MODEL`

不新增面试复盘专用模型配置，不把密钥写入日志、session、报告或 trace。调用日志只保留 review/run 标识、阶段、prompt 版本、耗时和错误类型。

第一次解析调用只发送已提取的问答文档纯文本，不发送简历、Notion、用户画像或历史记录。第二次分析调用只发送当前问题相关的检索片段，不发送完整简历全文或 Notion 全库。模型不能自行生成引用 URL、文件路径或未在本轮 allowlist 中的 source key。

## 3. 第一阶段：自由文本 Q&A 解析

当前 `.txt`、`.md`、`.docx`、可复制文字 `.pdf` 先由现有 parser 提取纯文本并执行文件类型、大小、签名和可复制文字校验。之后调用 DeepSeek，要求只返回结构化 JSON：

```json
{
  "questions": [
    {
      "sortOrder": 1,
      "question": "问题文本",
      "answer": "回答文本"
    }
  ]
}
```

模型可以识别没有固定 `Q:`/`A:` 标签的自由文本，合并连续追问和被打断后继续的回答，并忽略寒暄、过渡语和无效片段。返回内容必须经过 Pydantic 契约校验，问题和回答均不能为空。

失败策略：

- 请求失败、超时或模型未配置：回退到现有确定性 parser；
- 返回非法 JSON、结构不完整或未识别到有效 Q&A：回退到现有确定性 parser；
- fallback 也无法识别有效 Q&A：返回原有解析错误，不生成复盘 session。

第一阶段的 fallback 是“输入解析降级”，不代表第二阶段可以用确定性评分冒充 LLM 分析。

## 4. 第二阶段：真实 LLM 复盘分析

第二阶段使用校正后的 Q&A，按题检索当前用户最新简历片段和私有 Notion 页面，再把以下上下文发送给 DeepSeek：

- 当前题目和回答；
- 本题相关的简历/Notion 片段；
- 用户画像；
- 历史薄弱点和强项；
- 公司、岗位、轮次和 JD 摘要。

模型返回当前已冻结的逐题和整场 JSON 契约。模型输出非法 JSON 或契约不满足时，最多执行一次修复调用；修复仍失败则将 session 标记为 `failed/analysis`，保留用户已确认的草稿并允许 retry，不使用确定性评分结果作为隐式替代。

Go 和 Agent 继续做确定性校验：问题 ID、评分范围、字段完整性、平均分、引用 allowlist、Notion 页面元数据和训练行动证据。平均分由后端根据逐题分数重新计算，Markdown 由系统从结构化 JSON 格式化。

## 5. 实施顺序

1. 增加可测试的 DeepSeek LLM adapter 和 Q&A 结构化响应模型。
2. 接入解析 endpoint，完成 LLM 优先与确定性 fallback。
3. 为第二阶段增加真实 LLM 分析、一次修复和 failed/retry 边界。
4. 进行 agent、Go、TypeScript、build、harness 和真实 API/浏览器验收。

每一步只推进一个可验证小闭环。
