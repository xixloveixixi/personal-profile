# Resume Tailor 设计

> 创建日期：2026-06-23
> 状态：设计已确认，待用户复核

## 背景

当前个人网站已经后端化了公开资料、技能、项目、时间线和学习画像，并具备后台管理、Python Agent 服务和私有 Learning Coach。下一步希望增加一个面向求职投递的后台能力：用户提供公司 JD 和自己的原始简历，系统基于原简历、JD 和站内资料生成针对该岗位优化后的简历，并支持 PDF 导出。

第一版重点是生成可投递成果，而不是构建完整 ATS 平台或简历资产库。隐私边界需要清晰：不长期保存原始简历文件，也不保存原始解析全文，只保存 JD、最终简历、修改建议和需要人工确认的内容。

## 目标

第一版覆盖四个核心目标：

1. JD 定制：基于用户提供的 JD 和原始简历生成匹配该岗位的简历版本。
2. 修改可解释：输出“修改建议 + 最终简历”两栏，让用户知道强化点、删减点、关键词覆盖和风险内容。
3. 人工可控：最终简历支持手动编辑和保存，AI 推断或增强表达必须标记为需确认项。
4. PDF 导出：支持将最终简历导出为 PDF，优先保留 DOCX 母版主要排版，PDF 输入无法可靠保留时降级为相似重排。

## 非目标

第一版明确不做：

- 不做公开页入口，只放在登录后的后台。
- 不长期保存原始简历文件。
- 不保存原始简历解析全文。
- 不承诺 PDF 输入的像素级原排版修改。
- 不做批量投递、多公司对比看板或投递状态跟踪。
- 不做在线分享链接。
- 不做 AI 自动发布、自动投递或外部招聘网站集成。
- 不迁移博客，不影响当前 Learning Coach 主流程。

## 方案选择

采用“Go 保存任务 + Python Agent 生成内容 + Next 后台两栏编辑 + 服务端导出 PDF”方案。

原因：

- Go 后端继续承担鉴权、任务状态、历史列表、统一响应和 DB 契约，符合当前项目边界。
- Python agent-service 负责 LLM 调用、结构化生成、文件解析和导出处理，更适合 AI 与文档处理。
- Next.js 后台复用当前 Antd 管理系统，提供上传、JD 输入、两栏编辑和导出入口。
- 原始简历只在 parse/generate 请求生命周期内使用，不写入 DB，隐私边界更清晰。

## 导航与页面位置

新增后台一级页面：

- 路由：`/admin/resume-tailor`
- 菜单文案：`简历定制`
- 所属位置：后台左侧菜单一级入口，放在 `项目管理` 和 `学习工作台` 之间或之后。

页面采用两栏编辑器：

- 左侧控制区：上传 PDF/DOCX、粘贴简历文本、粘贴 JD、填写公司名和岗位名、触发解析/生成。
- 左侧建议区：展示修改建议、关键词覆盖、删减点、需确认项、排版或解析警告。
- 右侧最终简历区：展示 AI 生成后的最终简历内容，支持编辑、保存和导出 PDF。
- 历史任务区：展示已保存 session，方便回看 JD、最终简历和修改建议。

## 数据留存策略

保存到 DB：

- JD 文本。
- 公司名、岗位名、任务标题。
- 最终简历内容。
- AI 修改建议。
- 需确认项。
- 导出状态、导出质量状态、导出时间。
- 创建时间、更新时间、状态。

不保存到 DB：

- 原始简历文件。
- 原始简历解析全文。
- 临时 PDF/DOCX 文件。

可选保存：

- 导出 PDF 文件路径。如果第一版选择当次流式下载，则不保存文件路径；如果希望历史任务可重新下载，则保存导出文件路径和时间。
- 站内资料快照。第一版不保存，生成时实时读取公开资料、项目、时间线和学习画像摘要。

## 数据模型

接口和表结构在实现前必须写入 `docs/dev-harness/schema.md` 和 `docs/dev-harness/api-contract.md` 冻结。建议新增一张表。

### resume_tailor_session

核心字段：

- `id`：主键。
- `owner_id`：所属用户。
- `title`：任务标题。
- `company_name`：公司名，可由用户填写或 AI 从 JD 抽取后回填。
- `job_title`：岗位名，可由用户填写或 AI 从 JD 抽取后回填。
- `job_description`：JD 文本。
- `tailored_resume`：最终简历内容，建议保存结构化 JSON 或 Markdown。第一版推荐 JSON，前端编辑时按 section 渲染。
- `suggestions`：AI 修改建议 JSON。
- `confirmation_items`：需用户确认的内容 JSON。
- `source_format`：本次生成来源类型，`text` / `pdf` / `docx`。
- `export_quality`：导出质量状态，`template_preserved` / `template_approximated` / `fallback_template`。
- `export_file_path`：可选，导出 PDF 文件路径。
- `exported_at`：最近导出时间。
- `status`：`draft` / `generated` / `edited` / `exported` / `failed`。
- `created_at` / `updated_at` / `deleted_at`。

## API 设计

所有 Go API 走 `/api/private/*`，必须登录并校验 owner。

### POST /api/private/resume-tailor/parse-resume

上传 PDF/DOCX 并返回解析结果，不保存文件和解析全文。

请求：

- `multipart/form-data`
- 字段：`file`

响应 data：

```json
{
  "resumeText": "解析出的简历文本",
  "sourceFormat": "docx",
  "warnings": ["部分文本框内容可能未完整解析"]
}
```

### POST /api/private/resume-tailor/sessions

创建定制任务，保存 JD 和基础信息。

请求：

```json
{
  "title": "Acme Frontend Engineer",
  "companyName": "Acme",
  "jobTitle": "Frontend Engineer",
  "jobDescription": "JD text..."
}
```

响应：新建 session。

### GET /api/private/resume-tailor/sessions

获取历史任务列表。不返回原始简历信息。

### GET /api/private/resume-tailor/sessions/:id

获取 session 详情，包含 JD、最终简历、建议和需确认项。

### POST /api/private/resume-tailor/sessions/:id/generate

基于本次请求传入的原简历文本生成修改建议和最终简历。`resumeText` 不落库。

请求：

```json
{
  "resumeText": "原简历解析文本或粘贴文本",
  "sourceFormat": "text",
  "useSiteContext": true
}
```

响应 data：

```json
{
  "session": {
    "id": 1,
    "status": "generated",
    "tailoredResume": {}
  },
  "suggestions": [],
  "confirmationItems": []
}
```

### PUT /api/private/resume-tailor/sessions/:id

保存用户编辑后的最终简历、建议或状态。

### POST /api/private/resume-tailor/sessions/:id/export-pdf

导出 PDF。

请求：

```json
{
  "preferTemplatePreservation": true
}
```

响应：

- 第一版可以直接返回 PDF 文件流。
- 如果保存文件，返回 `{ "downloadUrl": "...", "exportQuality": "template_preserved" }`。

## Python Agent 服务

建议新增两个能力：

- `POST /api/resume-tailor/generate`
- `POST /api/resume-tailor/export`

文件解析可以放在 Python，也可以 Go 接收文件后转发给 Python。第一版推荐 Python 负责解析和导出，Go 只做鉴权代理和响应归一。

### 结构化生成

生成请求包含：

- JD。
- 本次传入的 `resumeText`。
- sourceFormat。
- 站内资料摘要：公开 profile、skills、projects、timeline、learning profile resume snapshot。

生成响应必须是结构化 JSON，避免前端解析 Markdown：

```json
{
  "tailoredResume": {
    "basics": {},
    "summary": "",
    "skills": [],
    "experiences": [],
    "projects": [],
    "education": []
  },
  "suggestions": [
    {
      "type": "strengthen",
      "section": "projects",
      "reason": "JD 强调 React 和 AI 工程经验",
      "before": "...",
      "after": "..."
    }
  ],
  "confirmationItems": [
    {
      "section": "skills",
      "content": "补充了 LangGraph 关键词",
      "reason": "站内学习资料显示相关经验，但原简历未明确列出",
      "riskLevel": "medium"
    }
  ],
  "warnings": []
}
```

## AI 规则

默认使用“增强表达模式”：

- 可以把已有经历改写成更贴近 JD 的表达。
- 可以补充合理技术关键词，但必须进入 `confirmationItems`。
- 不允许虚构公司、学历、工作年限、证书、奖项、量化指标。
- 不允许把学习中或计划中的技能写成已熟练掌握，除非原简历或站内资料明确支持。
- 对缺少证据的增强表达必须标记风险等级。
- 输出必须包含修改理由，便于用户人工复核。

## PDF/DOCX 策略

### DOCX 输入

DOCX 是主路径。目标是尽量保留母版主要排版：

- 保留字体、段落、表格、页边距和标题层级。
- 对常规段落和表格内容做文本替换或重建。
- 对复杂文本框、浮动图形、多栏嵌套、特殊图标可能降级处理。
- 导出质量状态优先返回 `template_preserved`。

### PDF 输入

PDF 是高风险路径。目标是解析和视觉接近：

- 尽量解析文本块和布局线索。
- 如果无法可靠原位修改，降级为相似模板重排。
- 不承诺与原 PDF 像素级一致。
- 导出质量状态可能为 `template_approximated` 或 `fallback_template`。

页面必须展示导出质量状态和解析/排版 warning，避免用户误判。

## 错误处理

- 上传格式不支持：返回 `40001`，提示仅支持 PDF/DOCX。
- 文件过大：返回 `40001`，第一版建议限制 5-10 MB。
- 解析失败：返回 `40001` 或 `50000`，建议用户改用 DOCX 或粘贴文本。
- LLM 返回非 JSON：Python 进行一次修复重试；仍失败则返回结构化错误。
- 生成内容为空：保持 session 为 `failed`，不覆盖已有最终简历。
- 导出失败：保存错误状态，前端展示失败原因和降级建议。

## 前端状态

页面本地状态建议：

- `idle`：未开始。
- `parsing`：解析上传文件。
- `ready`：已有 resumeText 和 JD，可生成。
- `generating`：AI 生成中。
- `generated`：生成完成。
- `editing`：用户编辑最终简历。
- `exporting`：导出中。
- `error`：解析、生成或导出失败。

不需要引入新的全局 store。沿用 `lib/api/private.ts` 增加 typed client，页面内部用 React state 管理。

## 权限与安全

- 所有接口必须登录。
- 所有 DB 查询按 `owner_id` 过滤。
- 原始简历文件和解析全文不落库。
- 临时文件必须放在服务端临时目录，处理完成后删除。
- 导出文件如果保存，路径不能暴露服务器真实文件系统路径。
- 日志中不得打印完整 JD、完整简历或生成后的完整简历。

## 验收标准

第一版完成后应满足：

- 登录后可从后台进入「简历定制」页面。
- 可粘贴 JD 和原简历文本生成修改建议与最终简历。
- 可上传 DOCX/PDF 并解析出简历文本，原始文件和解析全文不落库。
- 可保存 JD、最终简历、修改建议和需确认项。
- 可手动编辑最终简历并保存。
- 可导出 PDF。
- DOCX 输入尽量保留主要模板样式。
- PDF 输入无法保留时明确显示降级状态。
- `npm run build` 通过。
- `go build ./...` 通过。
- agent-service import 或启动验证通过。
- 关键接口完成 curl 验证。

## 分阶段落地建议

### Day 1：契约冻结

- 在 `schema.md` 冻结 `resume_tailor_session`。
- 在 `api-contract.md` 冻结 parse、session、generate、save、export 接口。
- 在 `stage-plan.md` 增加 Stage 12 Resume Tailor（FB-9）。
- 明确 Gate A/B/D；Gate C 由用户确认学习文件上传、DOCX/PDF 处理边界和结构化 AI 输出。

### Day 2：Go 后端骨架

- 实现 migration、model、repository、handler 和 router 注册。
- 先跑通 session CRUD、parse/generate/export 的请求结构和错误码。
- generate/export 可以先返回 mock，确认 Go 侧契约。

### Day 3：Python 结构化生成

- agent-service 新增 resume-tailor 生成接口。
- 接入 LLM，输出结构化 JSON。
- 加入事实约束、需确认项和 JSON 修复重试。

### Day 4：文件解析与导出

- 支持 DOCX/PDF 解析。
- 支持最终简历导出 PDF。
- 返回 exportQuality 和 warnings。
- 验证原始文件和解析全文未落库。

### Day 5：Next 后台页面

- 新增 `/admin/resume-tailor` 页面和后台菜单。
- 实现两栏编辑器、历史列表、上传/粘贴、生成、保存和导出。
- 完成浏览器验收。

## 已定实现决策

- `tailored_resume` 第一版保存 JSON。这样前端可以按 section 编辑，导出层也能用结构化内容渲染。
- 导出 PDF 第一版采用当次文件流返回，不保存导出文件路径。历史任务重新下载时重新导出，减少文件存储和清理边界。
- DOCX 模板保留第一版只承诺主路径能力：常规段落、表格、标题层级和页边距尽量保留；复杂文本框、浮动元素和图标不作为硬验收。
