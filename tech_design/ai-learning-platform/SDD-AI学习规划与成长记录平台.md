# SDD：AI 学习规划与成长记录平台

## 1. 文档信息

| 项目 | 内容 |
| --- | --- |
| 文档名称 | AI 学习规划与成长记录平台软件设计文档 |
| 文档类型 | SDD / Software Design Document |
| 当前版本 | V1.3 |
| 编写日期 | 2026-05-10 |
| 最近更新 | 2026-07-23（Notion 标题感知章节切分设计） |
| 关联产品 | 个人作品集升级项目 |
| 技术方向 | Next.js 前台 + Notion 内容/私有证据 + Go 后端 + MySQL/Supabase + AI Agent |

## 2. 概要

### 2.1 背景

当前项目已经是一个个人作品集网站，具备公开展示能力，包括首页、关于页、项目页、博客页和 AI 聊天入口。现有实现中：

- 首页与聊天入口位于 `app/page.tsx`、`components/chat/ChatWindow.tsx`。
- 项目数据主要来自本地 JSON，读取逻辑位于 `lib/content/projects.ts`。
- 个人信息、技能、联系方式等主要来自 `content/about/*.json` 或页面硬编码，读取逻辑位于 `lib/content/about.ts`。
- 博客已经直接连接 Notion，读取逻辑位于 `lib/notion.ts`，列表页位于 `app/blog/page.tsx`。
- AI Agent 已具备基础 ReAct 能力，核心位于 `lib/ai/agent-core.ts`，流式接口位于 `app/api/chat-agent-stream/route.ts`。

本次升级的目标是在个人作品集基础上，扩展为一个“AI 学习规划与成长记录平台”：系统能够记住用户学习画像、持续记录学习目标和进度、自动生成学习计划，并支持周复盘与权限隔离。

### 2.2 功能目标

V1 需要完成以下能力：

- 保留公开作品集能力，面向访客 / 面试官展示个人信息、项目、博客和 AI 产品能力。
- 将当前写死或本地 JSON 的个人信息、联系方式、项目、站点配置逐步迁移到 Go 后端和数据库。
- 博客继续由 Next.js 直连 Notion，不纳入 Go 后台 CRUD。
- 新增私有学习工作台，支持学习画像、目标、计划、进度、周复盘。
- 新增基础权限控制，区分公开区、私有区、后台管理区。
- 扩展 AI Agent，使其可以基于长期画像和历史进度生成学习计划与复盘建议。
- 新增私有面试复盘：解析问答文档，结合本次简历、JD 和 Notion 私有证据库生成带来源的逐题报告，并把行动建议接回学习闭环。
- 在面试复盘之上建立跨复盘长期记忆：通过 Extract → Update → Projection → Retrieve → Next Training 形成结构化画像、历史事实检索和下一次训练重点调整闭环。

### 2.3 非功能目标

- 安全性：学习画像、目标、计划、进度、复盘、AI 对话记忆默认私有。
- 可维护性：公开展示数据、学习数据、AI 记忆数据统一结构化存储。
- 展示价值：体现 `Next.js + Notion + Go + 数据库 + AI Agent` 的全栈整合能力。
- 可扩展性：V1 不做复杂 RBAC，但数据模型需要支持后续扩展。
- 可演示性：保证“建档 → 生成计划 → 打卡 → 周复盘 → AI 调整建议”的闭环可演示。

## 3. 需求范围

### 3.1 用户角色

| 角色 | 说明 | 权限 |
| --- | --- | --- |
| `guest` | 未登录访客、面试官、普通浏览者 | 访问公开首页、作品集、博客、关于页；不能访问学习数据 |
| `owner` | 站点所有者，也就是用户本人 | 访问公开区、私有学习区、后台管理区；管理个人数据和学习数据 |

V1 只实现 `guest` 与 `owner` 两类角色，不设计复杂 RBAC。

### 3.2 页面范围

#### 公开页面

- `/`：首页，展示个人定位、社交入口、项目/博客/关于入口、AI 聊天入口。
- `/portfolio`：项目作品集，未来从 Go 后端获取项目数据。
- `/portfolio/[slug]`：项目详情页。
- `/about`：关于页，未来从 Go 后端获取公开个人信息、技能、经历、联系方式。
- `/blog`：博客列表页，继续从 Notion 获取数据。
- `/blog/[id]`：博客详情页，继续从 Notion 获取内容块。

#### 私有页面-也想搞成左菜单右内容的样式

- `/dashboard`：学习工作台首页，展示当前目标、今日任务、整体进度、AI 建议和快捷打卡。
- `/profile`：学习画像管理，包括技能基础、目标岗位、能力短板、学习偏好。
- `/goals`：学习目标管理，包括目标名称、截止日期、优先级、状态。
- `/plans`：学习计划管理，包括 AI 生成计划、阶段任务、任务状态和计划调整。
- `/progress`：学习进度记录，包括日/周打卡、任务完成情况、阻塞问题。
- `/review/weekly`：每周复盘，包括本周记录、自我反思、AI 总结、下周建议。
- `/admin/learning/interview-reviews`：面试复盘列表、新建入口和处理状态。
- `/admin/learning/interview-reviews/[id]`：问答校正、分析状态、带来源报告和待确认行动。

#### 后台管理页面

- `/admin/dashboard`：后台仪表盘。
- `/admin/profile`：公开个人信息管理。
- `/admin/projects`：项目管理。
- `/admin/site-config`：站点配置管理。
- `/admin/learning/*`：学习画像、目标、计划、进度、复盘数据管理。
- `/admin/system/*`：用户、权限、接口日志、系统配置。

## 4. 设计意义

### 4.1 用户价值

- 用户不需要每次向 AI 重新描述简历、技能、目标和历史进度。
- 用户可以连续记录学习过程，形成结构化成长轨迹。
- 用户可以获得基于真实进度的周计划、复盘建议和下一步调整。

### 4.2 产品价值

- 个人网站从静态作品集升级为可持续使用的 AI 学习产品。
- 访客仍然可以浏览公开内容，面试官可以看到完整全栈项目能力。
- 私有学习数据不对外暴露，兼顾展示价值和隐私保护。

### 4.3 技术价值

- 前台体现 Next.js App Router、流式 AI 交互、Notion 内容集成能力。
- 后端体现 Go、数据库建模、鉴权、接口设计、后台管理能力。
- AI 层体现 ReAct Agent、长期记忆、上下文隔离、结构化任务生成能力。
- 长期记忆层体现事件溯源、结构化画像投影、Transactional Outbox 和 Hybrid Search 的可恢复演进能力。

## 5. 总体架构设计

### 5.1 架构分层

```mermaid
graph TD
    Guest["guest 访客"] --> PublicApp["公开展示区 Next.js"]
    Owner["owner 用户"] --> PublicApp
    Owner --> PrivateApp["私有学习区 Next.js"]
    Owner --> AdminApp["后台管理区 Go管理接口"]

    PublicApp --> NotionSource["Notion Blog 数据源"]
    NotionEvidence["Notion 私有项目/实习证据库"] --> PrivateIndex["Elasticsearch 私有向量索引"]
    MemoryEvents["面试复盘记忆事件"] --> MemoryProjection["MySQL 画像投影"]
    MemoryEvents --> MemoryOutbox["Transactional Outbox"]
    MemoryOutbox --> InterviewMemoryIndex["Elasticsearch 面试记忆索引"]
    PublicApp --> GoApi["Go REST API"]
    PublicApp --> NextAgent["Next.js 公开 AI Agent 层"]
    PrivateApp --> PythonAgent["Python Learning Coach / 复盘 Agent"]
    PrivateApp --> GoApi
    AdminApp --> GoApi
    NextAgent --> GoApi
    NextAgent --> LLM["DeepSeek 或其他 LLM"]
    PythonAgent --> GoApi
    PythonAgent --> LLM
    PrivateIndex --> PythonAgent
    MemoryProjection --> PythonAgent
    InterviewMemoryIndex --> PythonAgent
    GoApi --> Database["MySQL 数据库"]
    GoApi --> ObjectStorage["对象存储 可选"]
```

### 5.2 系统模块

| 模块 | 所属层 | 说明 |
| --- | --- | --- |
| 公开展示模块 | Next.js | 首页、关于、作品集、博客、公开 AI 问答 |
| 博客模块 | Next.js + Notion | 博客数据继续由 Notion 提供，不进入 Go CRUD |
| 私有学习模块 | Next.js | Dashboard、学习画像、目标、计划、进度、周复盘 |
| 面试复盘模块 | Next.js + Go + Python Agent | 问答解析、校正、带来源分析、参考答案和待确认行动 |
| 跨复盘长期记忆模块 | Go + MySQL + Python Agent + Elasticsearch | 记忆候选、事件重放、画像投影、历史事实检索和下一次复盘上下文 |
| AI Agent 模块 | Next.js API + Python Agent | Next.js 保留公开问答；Python Agent 负责 Learning Coach、计划生成和私有面试复盘 |
| 后端服务模块 | Go | 鉴权、公开内容接口、学习数据接口、AI 数据持久化接口 |
| 后台管理模块 | Go 管理接口 | 管理个人信息、项目、站点配置、学习数据、系统日志 |
| 数据存储模块 | MySQL | 存储用户、公开配置、项目、学习数据、AI 记忆 |
| 私有证据检索模块 | Python Agent + Elasticsearch + Notion | 检索项目、实习和经历页面；与公开聊天知识库物理隔离 |

### 5.3 数据源边界

| 数据类型 | 当前来源 | V1 目标来源 | 是否进入 Go 后台 |
| --- | --- | --- | --- |
| 博客文章 | Notion | Notion | 否 |
| 博客标签 | Notion | Notion | 否 |
| 首页文案 | 页面硬编码 / JSON | Go 后端 + 数据库 | 是 |
| 个人简介 | 页面硬编码 / JSON | Go 后端 + 数据库 | 是 |
| 联系方式 | `content/about/contact.json` | Go 后端 + 数据库 | 是 |
| 技能信息 | `content/about/skills.json` | Go 后端 + 数据库 | 是 |
| 项目作品 | `content/projects/*.json` | Go 后端 + 数据库 | 是 |
| 学习画像 | 暂无 | Go 后端 + 数据库 | 是 |
| 学习目标 | 暂无 | Go 后端 + 数据库 | 是 |
| 学习计划 | 暂无 | Go 后端 + 数据库 | 是 |
| 学习进度 | 暂无 | Go 后端 + 数据库 | 是 |
| 周复盘 | 暂无 | Go 后端 + 数据库 | 是 |
| 面试复盘 | 暂无 | Go 后端 + MySQL | 是 |
| 跨复盘长期记忆 | 当前仅有单次报告字段和 fingerprint 基础 | MySQL 事件/画像投影 + Elasticsearch 派生索引 | 是，默认私有 |
| 面试个人证据 | Notion 专用资料数据库 | Notion 真源 + Elasticsearch 私有派生索引 | 仅索引元数据进入私有检索层 |
| AI 对话与记忆 | 暂无持久化 | Go 后端 + 数据库 | 是 |

## 6. 权限与访问控制设计

### 6.1 路由权限

| 路由 | 权限 | 说明 |
| --- | --- | --- |
| `/` | 公开 | 首页 |
| `/portfolio` | 公开 | 项目列表 |
| `/portfolio/[slug]` | 公开 | 项目详情 |
| `/about` | 公开 | 关于页 |
| `/blog` | 公开 | Notion 博客列表 |
| `/blog/[id]` | 公开 | Notion 博客详情 |
| `/dashboard` | owner | 私有学习工作台布局入口，默认展示概览 |
| `/profile` | owner | 工作台内容区：学习画像 |
| `/goals` | owner | 工作台内容区：学习目标 |
| `/plans` | owner | 工作台内容区：学习计划 |
| `/progress` | owner | 工作台内容区：学习进度 |
| `/review/weekly` | owner | 工作台内容区：周复盘 |
| `/admin/learning/interview-reviews` | owner | 面试复盘列表与新建流程 |
| `/admin/learning/interview-reviews/[id]` | owner | 问答校正、报告与待确认行动 |
| `/admin/*` | owner | 后台管理 |

### 6.2 鉴权方案

V1 推荐采用 Go 后端签发 JWT，Next.js 前台保存登录态并在请求 Go API 时携带 Token。

- 登录成功后 Go 后端返回 `access_token` 和基础用户信息。
- Next.js 在私有页面请求前校验登录态。
- Go 后端所有私有接口通过 JWT 中间件校验 Token。
- 所有学习型数据查询必须带 `owner_id` / `user_id` 归属条件。
- 后台管理接口仅允许 `owner` 调用。

### 6.3 权限流转

```mermaid
graph TD
    Visit["访问站点"] --> PublicRoute{"是否公开路由"}
    PublicRoute -->|是| ShowPublic["展示公开页面"]
    PublicRoute -->|否| HasToken{"是否有登录态"}
    HasToken -->|否| RedirectLogin["跳转登录页"]
    HasToken -->|是| VerifyToken["Go后端校验Token"]
    VerifyToken --> ValidOwner{"是否owner"}
    ValidOwner -->|是| ShowPrivate["展示私有页面或后台"]
    ValidOwner -->|否| Forbidden["返回403或跳转公开首页"]
```

### 6.4 数据权限原则

- 学习画像、目标、计划、任务、进度、周复盘、AI 记忆默认私有。
- 项目、公开个人信息、站点配置默认公开，但由后台控制是否展示。
- 博客内容由 Notion 控制发布状态，Next.js 只读取已发布内容。
- 后续如需展示学习成果，只能展示摘要字段，不直接暴露原始复盘或 AI 记忆。

## 7. 前端设计

### 7.1 公开区

#### 首页 `/`

当前首页已经具备沉浸式视觉和 AI 聊天入口。V1 建议保留视觉风格，同时补充平台入口：

- Hero：个人定位、个性标签、联系方式。
- 项目预览：展示 2-3 个代表项目，来自 Go 公共项目接口。
- 博客预览：展示 Notion 最新文章，仍从 Notion 获取。
- AI 产品入口：说明“AI 学习规划与成长记录平台”的项目亮点。
- 工作台入口：登录后进入 `/dashboard`，未登录进入登录页。

#### 作品集 `/portfolio`

现有 `app/portfolio/page.tsx` 通过 `getAllProjects()` 读取本地 JSON。V1 迁移后：

- 服务端请求 Go 接口 `GET /api/public/projects`。
- 支持技术栈筛选。
- 项目卡片展示标题、短描述、技术栈、封面、GitHub/Demo 链接。
- 项目详情请求 `GET /api/public/projects/{slug}`。

#### 关于页 `/about`

现有 `app/about/page.tsx` 渲染 `AboutPageClient`，其中部分内容硬编码。V1 迁移后：

- 请求 Go 接口 `GET /api/public/profile`。
- 展示公开简介、技能、经历、联系方式。
- 后台可维护展示字段。

#### 博客 `/blog`

博客继续由 `lib/notion.ts` 对接 Notion：

- 列表：`getPublishedPosts()`。
- 详情：`getPostById()`、`getPostBlocks()` 或 `getPostContent()`。
- Go 后端不提供博客 CRUD，不存储博客正文。
- SDD 中只把 Blog 作为公开展示模块和外部内容源，不纳入后台内容管理。

### 7.2 私有学习区

私有学习区采用统一的“左侧菜单 + 右侧内容”工作台布局，而不是每个页面独立设计一套页面框架。

- 左侧菜单固定展示学习模块入口：概览、学习画像、学习目标、学习计划、AI 教练、面试复盘；周复盘和学习进度按阶段接入。
- 右侧内容区根据当前路由切换对应功能页面。
- `/dashboard` 作为工作台默认首页，展示总体概览、今日任务、AI 建议和快捷打卡。
- `/profile`、`/goals`、`/plans`、`/progress`、`/review/weekly` 作为工作台内容区的不同菜单页面。
- 移动端左侧菜单收起为抽屉菜单，避免影响记录进度和复盘。

```text
+----------------------+------------------------------------------------+
| 学习工作台            | 当前页面标题 / AI 助手入口 / 用户状态          |
+----------------------+------------------------------------------------+
| 概览 Dashboard        |                                                |
| 学习画像 Profile      |                                                |
| 学习目标 Goals        |              右侧内容区                         |
| 学习计划 Plans        |        根据当前路由展示对应模块                 |
| 学习进度 Progress     |                                                |
| 面试复盘 Interview    |                                                |
+----------------------+------------------------------------------------+
```

#### Dashboard `/dashboard`

核心信息：

- 当前主线目标。
- 整体进度。
- 今日待办。
- 最近打卡。
- AI 专属建议。
- 快捷进度提交入口。

#### Profile `/profile`

管理学习画像：

- 当前技能栈与熟练度。
- 目标岗位。
- 能力短板。
- 学习偏好。
- 当前简历摘要或项目背景。

#### Goals `/goals`

管理学习目标：

- 目标名称。
- 目标类型：秋招、项目、技术栈、面试、课程等。
- 截止日期。
- 优先级。
- 状态：未开始、进行中、已完成、已暂停。

#### Plans `/plans`

展示和管理 AI 生成计划：

- 计划标题。
- 计划周期。
- 阶段拆分。
- 任务列表。
- 任务状态。
- AI 重新生成或局部调整。

#### Progress `/progress`

记录学习进度：

- 选择关联目标或计划任务。
- 记录今日完成内容。
- 记录耗时。
- 记录问题与阻塞。
- 标记心情 / 难度 / 完成度。

#### Weekly Review `/review/weekly`

支持每周复盘：

- 自动汇总本周进度记录。
- 用户填写自我反思。
- AI 生成总结、问题归因、下周重点。
- 可选择将建议转化为下周计划。

#### Interview Review `/admin/learning/interview-reviews`

面试复盘是独立工作台模块，不塞进 AI 教练聊天消息流：

- 新建时填写公司、岗位、轮次、日期和可选 JD。
- 上传 `.txt` / `.md` / `.docx` / 可复制文字 `.pdf` 问答文档；不上传录音。
- 自由文本由模型识别问题与回答，用户在分析前增删、编辑和排序。
- 简历作为用户长期材料独立维护，上传新 PDF 后替换旧简历并重建 `resume_chunk` 向量；每题按需检索相关简历片段。
- 报告包含 0-10 分及评分理由，展示整体结论、亮点、风险、逐题证据、改进框架、关键知识点和历史对比。
- 报告来源固定区分本次回答、本次简历、Notion 页面和 AI 通用建议。
- Notion 是后台长期个人证据库，不是用户上传或同步材料的步骤。
- 本版不做双人/单人录音模式、语音转写、实时面试、模拟面试或自动追问。
- 桌面端报告采用左侧阅读、右侧待确认行动的双栏布局；移动端改为上下排列。
- 薄弱点和改进计划只生成 pending 建议，确认后才写入正式学习数据。

### 7.3 Chat 双模式

| 场景 | 模式 | 数据上下文 |
| --- | --- | --- |
| 公开区 | 阿菥的数字分身 | 项目、技能、经历、公开博客摘要 |
| 私有区 | 学习助理 | 学习画像、目标、计划、进度、周复盘、面试复盘和私有 Notion 证据 |

公开区 Chat 不能读取私有学习数据。私有区 Chat 必须登录后可用。

## 8. 后台管理设计

### 8.1 后台定位

后台优先由 Go 后端提供管理接口，前期可使用 Swagger / Postman / 数据库管理工具完成最小管理能力；后续如需要后台页面，再基于前端或管理模板补充，不替代 Next.js 前台体验。

V1 推荐技术组合：

- Go。
- Gin。
- GORM。
- MySQL。
- JWT 中间件。
- Swagger，可使用 `swaggo/swag`。
- 后台页面 V1 可暂缓，优先保证管理接口可用。

### 8.2 后台菜单

```text
AI 成长平台后台
├── 仪表盘
├── 公开内容管理
│   ├── 个人信息管理
│   ├── 联系方式管理
│   ├── 技能标签管理
│   ├── 项目管理
│   ├── 项目技术栈管理
│   └── 站点配置管理
├── 学习数据管理
│   ├── 学习画像
│   ├── 学习目标
│   ├── 学习计划
│   ├── 学习任务
│   ├── 学习进度
│   └── 周复盘
├── AI 数据管理
│   ├── 对话记录
│   ├── 长期记忆
│   └── AI 建议记录
└── 系统管理
    ├── 用户管理
    ├── 登录日志
    ├── 接口日志
    └── 系统配置
```

### 8.3 博客管理边界

后台不提供博客管理菜单。博客由 Notion 维护，原因：

- 当前项目已经接入 Notion。
- Notion 更适合作为写作和发布工具。
- 避免 Go 后台与 Notion 出现双写和内容源冲突。
- 前台 Blog 模块继续基于 Notion 发布状态读取文章。

## 9. 后端接口设计

### 9.1 接口通用约定

#### 请求头

| Header | 说明 |
| --- | --- |
| `Authorization: Bearer <token>` | 私有接口、后台接口必填 |
| `Content-Type: application/json` | JSON 请求必填 |

#### 通用响应

```json
{
  "code": 0,
  "message": "success",
  "data": {},
  "traceId": "20260510120000-xxxx"
}
```

#### 分页响应

```json
{
  "code": 0,
  "message": "success",
  "data": {
    "list": [],
    "pageNo": 1,
    "pageSize": 10,
    "total": 100
  }
}
```

#### 常见错误码

| code | HTTP | 说明 |
| --- | --- | --- |
| `0` | 200 | 成功 |
| `40001` | 400 | 参数错误 |
| `40100` | 401 | 未登录或 Token 失效 |
| `40300` | 403 | 无权限 |
| `40400` | 404 | 资源不存在 |
| `40900` | 409 | 状态冲突 |
| `50000` | 500 | 服务端错误 |

### 9.2 认证接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `POST` | `/api/auth/login` | 公开 | 登录并返回 Token |
| `POST` | `/api/auth/logout` | owner | 退出登录 |
| `GET` | `/api/auth/me` | owner | 获取当前用户信息 |
| `GET` | `/api/auth/permissions` | owner | 获取当前用户权限 |

### 9.3 公开个人信息接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/public/profile` | 公开 | 获取公开个人简介、技能、联系方式 |
| `GET` | `/api/public/site-config` | 公开 | 获取站点配置、导航、SEO、社交链接 |

### 9.4 公开项目接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/public/projects` | 公开 | 获取项目列表，支持技术栈筛选 |
| `GET` | `/api/public/projects/{slug}` | 公开 | 获取项目详情 |
| `GET` | `/api/public/project-tags` | 公开 | 获取项目技术栈标签 |

`GET /api/public/projects` 查询参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `tag` | string | 否 | 技术栈标签 |
| `featured` | boolean | 否 | 是否精选 |
| `pageNo` | number | 否 | 页码 |
| `pageSize` | number | 否 | 每页数量 |

### 9.5 后台个人信息管理接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/admin/profile` | owner | 获取后台个人信息配置 |
| `PUT` | `/api/admin/profile` | owner | 更新个人简介、头像、首页文案 |
| `GET` | `/api/admin/contacts` | owner | 获取联系方式列表 |
| `POST` | `/api/admin/contacts` | owner | 新增联系方式 |
| `PUT` | `/api/admin/contacts/{id}` | owner | 更新联系方式 |
| `DELETE` | `/api/admin/contacts/{id}` | owner | 删除联系方式 |
| `GET` | `/api/admin/skills` | owner | 获取技能列表 |
| `POST` | `/api/admin/skills` | owner | 新增技能 |
| `PUT` | `/api/admin/skills/{id}` | owner | 更新技能 |
| `DELETE` | `/api/admin/skills/{id}` | owner | 删除技能 |

### 9.6 后台项目管理接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/admin/projects` | owner | 后台项目列表 |
| `POST` | `/api/admin/projects` | owner | 新增项目 |
| `PUT` | `/api/admin/projects/{id}` | owner | 更新项目 |
| `DELETE` | `/api/admin/projects/{id}` | owner | 删除项目 |
| `POST` | `/api/admin/projects/{id}/publish` | owner | 发布项目 |
| `POST` | `/api/admin/projects/{id}/unpublish` | owner | 下线项目 |
| `POST` | `/api/admin/assets/upload` | owner | 上传封面、附件、图片 |

### 9.7 学习画像接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/learning/profile` | owner | 获取学习画像 |
| `PUT` | `/api/learning/profile` | owner | 更新学习画像 |
| `POST` | `/api/learning/profile/diagnose` | owner | 基于画像生成 AI 诊断建议 |

### 9.8 学习目标接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/learning/goals` | owner | 查询目标列表 |
| `POST` | `/api/learning/goals` | owner | 新增目标 |
| `GET` | `/api/learning/goals/{id}` | owner | 查询目标详情 |
| `PUT` | `/api/learning/goals/{id}` | owner | 更新目标 |
| `DELETE` | `/api/learning/goals/{id}` | owner | 删除目标 |

### 9.9 学习计划接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/learning/plans` | owner | 查询计划列表 |
| `POST` | `/api/learning/plans/generate` | owner | AI 生成学习计划 |
| `GET` | `/api/learning/plans/{id}` | owner | 查询计划详情 |
| `PUT` | `/api/learning/plans/{id}` | owner | 手动调整计划 |
| `POST` | `/api/learning/plans/{id}/regenerate` | owner | 基于新条件重新生成计划 |
| `PUT` | `/api/learning/tasks/{id}` | owner | 更新任务状态 |

### 9.10 学习进度接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/learning/progress` | owner | 查询进度记录 |
| `POST` | `/api/learning/progress` | owner | 新增打卡记录 |
| `GET` | `/api/learning/progress/summary` | owner | 获取进度统计 |
| `PUT` | `/api/learning/progress/{id}` | owner | 编辑进度记录 |
| `DELETE` | `/api/learning/progress/{id}` | owner | 删除进度记录 |

### 9.11 周复盘接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/learning/reviews/weekly` | owner | 查询周复盘列表 |
| `POST` | `/api/learning/reviews/weekly` | owner | 新增周复盘 |
| `GET` | `/api/learning/reviews/weekly/{id}` | owner | 查询复盘详情 |
| `POST` | `/api/learning/reviews/weekly/{id}/ai-summary` | owner | 生成 AI 周总结与下周建议 |

### 9.12 AI Agent 持久化接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `POST` | `/api/agent/conversations` | owner | 保存对话记录 |
| `GET` | `/api/agent/conversations` | owner | 查询对话历史 |
| `POST` | `/api/agent/memory` | owner | 写入长期记忆 |
| `GET` | `/api/agent/memory` | owner | 读取长期记忆 |
| `POST` | `/api/agent/suggestions` | owner | 保存 AI 建议 |
| `GET` | `/api/agent/suggestions` | owner | 查询 AI 建议历史 |

AI 建议接口只保存“待确认建议”，不能绕过用户确认直接改写学习画像、学习目标、学习计划、长期记忆或 AI 教练上下文。涉及卡点归纳、推荐资料、能力短板、目标相关背景等上下文写入时，必须先生成建议记录；用户确认或编辑后确认，才允许由后端写入正式业务表或上下文图谱。

AI 建议必须按写入目标做语义分流，不能把所有学习相关信息都塞进 `learning_profile.learning_preference`。同一次对话可以拆出多张待确认卡片，例如“秋招后端岗冲刺”写入学习目标，“2026 年 7 月秋招学习计划”写入学习计划。第一版建议类型与写入目标如下：

| 语义类别 | 识别标准 | 建议类型 | 确认后写入 |
| --- | --- | --- | --- |
| 学习计划 | 明确时间安排、频率、周次、任务列表，例如 7 月计划、W1-W4、每天 2h | `plan_update` | `learning_plan`，必要时同时创建 `learning_task` |
| 学习目标 | 结果导向、阶段目标、职业目标、截止时间、主攻方向，例如秋招冲刺、后端岗、Go 主学 Java 辅学 | `goal_update` | `learning_goal` |
| 学习画像 | 稳定背景、长期偏好、技能现状、长期弱点，例如更适合碎片化学习、MySQL 基础薄弱 | `context_update` + `profile_update` | `learning_profile` 白名单字段 |
| 知识图谱上下文 | AI 推断出的卡点、资源、技能关系、依赖关系 | `weakness` / `resource` / `edge` | `knowledge_node` / `knowledge_edge` |

分类优先级为：计划 > 目标 > 画像。只要出现明确时间、频率、周次或任务列表，就优先生成 `plan_update`；只有稳定、长期的特征才允许进入画像字段。提示词必须明确禁止把具体月份计划、周计划、任务列表或短期频率写入 `learningPreference`。

### 9.13 面试复盘接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/api/private/learning/interview-reviews` | owner | 分页查询复盘 |
| `PUT` | `/api/private/learning/resume` | owner | 上传并替换当前简历，异步重建 resume_chunk 向量 |
| `GET` | `/api/private/learning/resume` | owner | 查询当前简历元数据和向量处理状态 |
| `POST` | `/api/private/learning/interview-reviews` | owner | 创建 metadata 草稿 |
| `POST` | `/api/private/learning/interview-reviews/{id}/materials/parse` | owner | multipart 解析自由文本问答和 JD；简历通过独立 PDF 管理接口维护 |
| `PUT` | `/api/private/learning/interview-reviews/{id}/draft` | owner | 保存校正后的问答和摘要 |
| `POST` | `/api/private/learning/interview-reviews/{id}/analyze` | owner | 异步开始分析 |
| `GET` | `/api/private/learning/interview-reviews/{id}` | owner | 查询草稿、状态、报告、引用和建议 |
| `POST` | `/api/private/learning/interview-reviews/{id}/retry` | owner | 重试 analysis 失败任务 |
| `POST` | `/api/private/learning/interview-reviews/{id}/questions/{questionId}/reference-answer` | owner | 按需生成参考答案 |
| `DELETE` | `/api/private/learning/interview-reviews/{id}` | owner | 软删除复盘并过期 pending 建议 |

状态机固定为 `draft -> parsing -> ready -> analyzing -> completed`，解析或分析失败进入 `failed`。解析失败需要重新上传；分析失败可基于结构化草稿 retry。完整字段、multipart 限制、响应 DTO 和错误语义以 `docs/dev-harness/api-contract.md` Stage 13 为准。

现有 suggestions 查询增加 `reviewId`，创建建议增加 `sourceInterviewReviewId`。复盘只能创建 pending 建议，accept/reject 继续使用 Stage 12 已冻结事务。

#### 9.13.1 跨复盘长期记忆接口边界（设计确认，待 Phase 1 冻结）

跨复盘长期记忆只接收面试复盘作为事实来源，不接入 AI Coach 对话、学习目标完成记录或其他学习行为。建议的接口能力分为四组，具体路径、请求字段、响应 DTO、错误码和分页语义必须在进入编码前冻结到 `docs/dev-harness/api-contract.md`：

| 能力 | 设计职责 | 写入边界 |
| --- | --- | --- |
| 画像查询 | 查询主题掌握度、薄弱点、强项、行为模式、趋势、来源和事件时间线 | owner 只读当前投影，不直接编辑模型字段 |
| 画像修正 | 标记错误、归档、合并、恢复或撤销修正 | 只能追加 correction event，不直接 UPDATE 画像快照 |
| 记忆状态/运维 | 查询 memory event、outbox 投递状态和重试结果 | 只返回当前 owner 的脱敏状态 |
| 复盘记忆应用 | 在分析成功事务内应用 `memoryCandidates` | 只能由后端校验后生成一个不可变 `memory_event` |

普通分析 retry 必须幂等；只有复盘材料、题目分类或分析输入发生实质变化时，才生成新的记忆事件。复盘删除、重分析替代和人工修正都必须支持事件失效与画像重放，不能只删除当前展示字段。

### 9.14 博客接口边界

Go 后端不提供以下接口：

- 不提供 `/api/public/blogs`。
- 不提供 `/api/admin/blogs`。
- 不提供博客新增、编辑、删除。

博客读取方式保持现状：Next.js 通过 `lib/notion.ts` 连接 Notion API 获取文章列表和详情。

## 10. 数据库设计

### 10.1 通用字段

除特殊说明外，业务表统一包含：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `created_at` | datetime | 创建时间 |
| `updated_at` | datetime | 更新时间 |
| `deleted` | tinyint | 逻辑删除 |
| `created_by` | bigint | 创建人 |
| `updated_by` | bigint | 更新人 |

私有学习表必须包含：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `owner_id` | bigint | 数据归属用户 |

公开展示表建议包含：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `visibility` | varchar | `public` / `private` / `hidden` |
| `status` | varchar | `draft` / `published` / `archived` |
| `sort_order` | int | 排序 |

### 10.2 用户表 `sys_user`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 用户 ID |
| `username` | varchar(64) | 登录名 |
| `password_hash` | varchar(255) | 密码哈希 |
| `display_name` | varchar(64) | 昵称 |
| `role` | varchar(32) | `owner` |
| `status` | varchar(32) | `enabled` / `disabled` |
| `last_login_at` | datetime | 最近登录时间 |

### 10.3 公开个人信息表 `public_profile`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `display_name` | varchar(64) | 展示名称 |
| `headline` | varchar(255) | 首页主标题 |
| `bio` | text | 个人简介 |
| `avatar_url` | varchar(512) | 头像 |
| `current_focus` | varchar(255) | 当前定位，如前端 Agent 工程师 |
| `location` | varchar(128) | 所在城市 |
| `visibility` | varchar(32) | 展示状态 |

### 10.4 联系方式表 `public_contact`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `platform` | varchar(64) | 平台，如 GitHub / WeChat |
| `label` | varchar(128) | 展示文案 |
| `url` | varchar(512) | 链接 |
| `icon` | varchar(64) | 图标标识 |
| `is_public` | tinyint | 是否公开 |
| `sort_order` | int | 排序 |

### 10.5 技能表 `public_skill`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `name` | varchar(64) | 技能名称 |
| `category` | varchar(64) | 技能类别 |
| `proficiency_level` | varchar(32) | 熟练度等级：熟练 / 掌握 / 了解 |
| `description` | varchar(512) | 描述 |
| `is_public` | tinyint | 是否公开 |
| `sort_order` | int | 排序 |

### 10.6 站点配置表 `site_config`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `config_key` | varchar(128) | 配置键 |
| `config_value` | text | 配置值 |
| `value_type` | varchar(32) | string / json / boolean |
| `description` | varchar(255) | 说明 |

### 10.7 项目表 `portfolio_project`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `slug` | varchar(128) | URL 标识 |
| `title` | varchar(128) | 项目标题 |
| `short_description` | varchar(512) | 短描述 |
| `long_description` | text | 长描述 |
| `problem` | text | 问题背景 |
| `solution` | text | 解决方案 |
| `challenges` | text | 技术挑战 |
| `results` | text | 项目成果 |
| `github_url` | varchar(512) | GitHub 链接 |
| `demo_url` | varchar(512) | Demo 链接 |
| `featured_image` | varchar(512) | 封面图 |
| `featured` | tinyint | 是否精选 |
| `published_at` | datetime | 发布时间 |
| `status` | varchar(32) | draft / published / archived |
| `sort_order` | int | 排序 |

### 10.8 项目技术栈标签表

`project_tag`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `name` | varchar(64) | 标签名 |
| `category` | varchar(64) | 标签类别 |
| `color` | varchar(32) | 展示颜色 |

`project_tag_relation`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `project_id` | bigint | 项目 ID |
| `tag_id` | bigint | 标签 ID |

### 10.9 学习画像表 `learning_profile`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `target_role` | varchar(128) | 目标岗位 |
| `background_summary` | text | 背景摘要 |
| `skill_summary` | text | 技能摘要 |
| `weakness_summary` | text | 短板摘要 |
| `learning_preference` | text | 学习偏好 |
| `resume_snapshot` | text | 简历快照 |

### 10.10 学习目标表 `learning_goal`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `title` | varchar(128) | 目标标题 |
| `description` | text | 目标描述 |
| `goal_type` | varchar(64) | interview / project / skill |
| `priority` | int | 优先级 |
| `deadline` | date | 截止日期 |
| `status` | varchar(32) | not_started / active / completed / paused |

学习目标不再维护进度百分比。目标状态由绑定学习计划聚合：同一目标下所有有效关联计划（未软删且 `status != archived`）均为 `completed` 时，后端自动将目标状态更新为 `completed`。

### 10.11 学习计划表 `learning_plan`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `goal_id` | bigint | 关联目标 |
| `title` | varchar(128) | 计划标题 |
| `description` | text | 计划描述 |
| `start_date` | date | 开始日期 |
| `end_date` | date | 结束日期 |
| `source` | varchar(32) | ai / manual |
| `status` | varchar(32) | active / completed / archived |
| `ai_prompt` | text | 生成计划时的提示词 |
| `ai_result` | text | AI 原始结果 |

### 10.12 学习任务表 `learning_task`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `plan_id` | bigint | 所属计划 |
| `title` | varchar(128) | 任务标题 |
| `description` | text | 任务说明 |
| `due_date` | date | 截止日期 |
| `estimated_minutes` | int | 预计耗时 |
| `status` | varchar(32) | todo / doing / done / skipped |
| `sort_order` | int | 排序 |

### 10.13 学习进度表 `learning_progress`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `goal_id` | bigint | 关联目标 |
| `plan_id` | bigint | 关联计划 |
| `task_id` | bigint | 关联任务 |
| `record_date` | date | 记录日期 |
| `content` | text | 完成内容 |
| `blockers` | text | 阻塞问题 |
| `duration_minutes` | int | 学习时长 |
| `difficulty` | int | 难度 1-5 |
| `mood` | varchar(32) | 心情标识 |

### 10.14 周复盘表 `weekly_review`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `week_start` | date | 周开始 |
| `week_end` | date | 周结束 |
| `self_summary` | text | 自我总结 |
| `good_points` | text | 做得好的地方 |
| `problems` | text | 问题 |
| `next_week_focus` | text | 下周重点 |
| `ai_summary` | text | AI 总结 |
| `ai_suggestions` | text | AI 建议 |

### 10.15 AI 对话表 `agent_conversation`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `mode` | varchar(32) | public_assistant / learning_assistant |
| `title` | varchar(128) | 对话标题 |
| `summary` | text | 对话摘要 |
| `created_at` | datetime | 创建时间 |

### 10.16 AI 消息表 `agent_message`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `conversation_id` | bigint | 所属对话 |
| `owner_id` | bigint | 所属用户 |
| `role` | varchar(32) | user / assistant / tool |
| `content` | text | 消息内容 |
| `tool_name` | varchar(128) | 工具名 |
| `tool_params` | text | 工具参数 |
| `created_at` | datetime | 创建时间 |

### 10.17 AI 长期记忆表 `agent_memory`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `memory_type` | varchar(64) | profile / preference / progress / insight |
| `content` | text | 记忆内容 |
| `source_type` | varchar(64) | profile / review / chat / progress |
| `source_id` | bigint | 来源 ID |
| `visibility` | varchar(32) | private / public_summary |
| `valid_from` | datetime | 生效时间 |
| `valid_to` | datetime | 失效时间 |

### 10.18 AI 教练上下文节点表 `knowledge_node`

该表是 Learning Coach 使用的内部上下文层，不是用户需要直接理解的功能页面。它用于把技能、知识点、项目、目标、薄弱点和资料沉淀为结构化节点，供计划生成、目标差距分析、路径推荐和聊天回答读取。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `node_type` | varchar(32) | skill / concept / project / goal / weakness / resource |
| `name` | varchar(128) | 节点名称 |
| `slug` | varchar(160) | 稳定标识，用于初始化幂等 upsert |
| `description` | text | 节点说明 |
| `status` | varchar(32) | active / archived |
| `mastery_level` | varchar(32) | unknown / learning / familiar / proficient |
| `importance` | int | 重要度 |
| `metadata` | json | 来源表、来源 ID、链接等扩展信息 |

### 10.19 AI 教练上下文关系表 `knowledge_edge`

该表表达上下文节点之间的关系，例如某技能支撑某目标、某项目证明某能力、某目标缺少资料或存在薄弱点。关系类型是内部建模语言，用户侧页面必须翻译成自然语言。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `source_node_id` | bigint | 源节点 ID |
| `target_node_id` | bigint | 目标节点 ID |
| `edge_type` | varchar(64) | depends_on / contains / supports_goal / used_in_project / has_weakness / recommended_resource / next_step / proves |
| `weight` | int | 权重 |
| `description` | text | 关系说明 |
| `metadata` | json | 来源、证据和同步信息 |

### 10.20 AI 上下文建议表 `knowledge_suggestion`（规划）

> 该表用于后续“AI 建议确认流”。进入实现前必须先在 `docs/dev-harness/schema.md` 冻结 DDL；未冻结前不得编写 model / migration。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `suggestion_type` | varchar(64) | weakness / resource / context_update / edge / goal_update / plan_update |
| `status` | varchar(32) | pending / accepted / rejected / expired |
| `goal_id` | bigint | 关联学习目标，可空 |
| `source_conversation_id` | bigint | 来源对话，可空 |
| `source_message_id` | bigint | 来源消息，可空 |
| `source_interview_review_id` | bigint | 来源面试复盘，可空 |
| `title` | varchar(128) | 建议标题 |
| `description` | text | 面向用户的说明 |
| `payload` | json | 待写入的结构化内容 |
| `reason` | text | AI 给出该建议的依据 |
| `resolved_at` | datetime | 确认、忽略或过期时间 |

`context_update` 的第一版落库边界限定为学习画像更新建议，不做任意长期记忆写入。建议 payload 必须显式声明 `target = learning_profile`、`updateType = profile_update`，并且 `patch` 只能包含当前 `learning_profile` 已冻结字段：`targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。后端确认写入时只允许 patch/merge 这些白名单字段，不允许整条画像替换、不允许新增任意 JSON 字段、不允许绕过用户确认直接写入。

`goal_update` 的落库边界限定为学习目标建议。确认后写入 `learning_goal`，只允许写入 `title`、`description`、`goalType`、`priority`、`deadline`、`status`。如果建议关联了已有 `goal_id`，确认后更新该目标；如果没有 `goal_id`，确认后创建新目标。`plan_update` 的落库边界限定为学习计划建议。确认后写入 `learning_plan`，并可按 payload 中的任务列表创建 `learning_task`；短期计划、周安排、频率和任务列表不得写入 `learning_profile.learning_preference`。

### 10.21 面试复盘主表 `interview_review`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `title` | varchar(128) | 复盘标题 |
| `company` | varchar(128) | 公司 |
| `position` | varchar(128) | 岗位 |
| `interview_round` | varchar(64) | 面试轮次 |
| `interview_date` | date | 面试日期 |
| `status` | varchar(32) | draft / parsing / ready / analyzing / completed / failed |
| `failure_stage` | varchar(32) | parse / analysis |
| `jd_summary` | text | JD 摘要，不保存原文 |
| `resume_summary` | json | 用户确认的结构化简历摘要 |
| `report_payload` | json | 含逐题 0-10 评分、理由、证据和整场总结的整体报告 |
| `knowledge_status` | varchar(32) | not_used / fresh / cached / unavailable |
| `knowledge_snapshot_at` | datetime | 本次使用的私有索引时间 |

问答原始文件解析后删除；长期简历 PDF 按用户目录保存，上传新简历替换旧文件并清除旧 `resume_chunk` 向量。简历全文不直接进入模型上下文，完整 DDL、索引和状态约束以 `docs/dev-harness/schema.md` Stage 13 为准。

### 10.22 面试复盘逐题表 `interview_review_question`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `review_id` | bigint | 关联复盘 |
| `sort_order` | int | 用户确认后的顺序 |
| `question` | text | 问题 |
| `answer` | longtext | 本次回答 |
| `question_type` | varchar(32) | project_experience / internship_experience / general_technical / mixed |
| `question_type_source` | varchar(16) | model / user；用户校正后覆盖模型判断 |
| `analysis_payload` | json | 证据、问题、改进框架、关键知识点和个人证据状态 |
| `reference_answer` | longtext | 按需生成的参考答案 |

`analysis_payload` 中 `personalEvidenceStatus` 只允许 `supported/conflict/missing`；同时记录 `questionType`、`questionTypeSource`、`retrievalStatus` 和 `evidenceUsage`。普通八股即使命中个人资料，也不得使用 `resume` / `notion` citation。

### 10.23 面试复盘引用表 `interview_review_citation`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigint | 主键 |
| `owner_id` | bigint | 所属用户 |
| `review_id` | bigint | 关联复盘 |
| `question_id` | bigint | 关联问题，可空 |
| `scope_key` | varchar(128) | 整体、逐题分析或参考答案作用域 |
| `source_type` | varchar(32) | answer / resume / notion / ai_general |
| `source_key` | varchar(128) | 本轮 citation allowlist key |
| `source_title` | varchar(255) | 用户可读来源标题 |
| `source_url` | varchar(1024) | Notion 页面 URL，可空 |
| `notion_page_id` | varchar(64) | Notion 页面 ID，可空 |
| `source_last_edited_at` | datetime | 来源版本时间 |
| `content_hash` | char(64) | 来源内容指纹 |

第一版引用粒度为 Notion 页面级。模型返回的 `source_key` 必须存在于服务端 allowlist；不允许模型生成任意页面标题或 URL。

### 10.24 私有 Notion 派生索引 `private_notion_chunks_current`

该索引位于 Elasticsearch 8.x，不属于 MySQL 业务真源。它保存 Notion 专用项目、实习和经历数据库的章节 chunk、页面元数据、标题路径、更新时间、内容指纹和 embedding。

#### 数据来源与章节切分

- 私有 RAG 直接读取 Notion database/page/block API 返回的 block JSON；不依赖 Markdown/HTML 转换。公开博客的 `notion-to-md` 路径与私有 RAG 保持边界。
- database query 和 block children API 分页读取；带 `has_children` 的 block 递归展开，最大递归深度为 24，并检测重复 block/cycle 风险。
- `heading_1` / `heading_2` / `heading_3` 维护标题栈。每个 chunk 对应一个标题下的直接正文，直到下一个标题；父级不重复包含所有子级正文。
- chunk metadata 保存 `heading_path`、`heading_path_text`、`section_title`、`heading_level`、`segment_index` 和 `chunking_version`。示例路径为 `产品手册 > 退款政策 > 申请流程`。
- 页面没有标题时保留 `char-v1` 的 1200 字符固定切分；标题前正文归入页面标题路径。单章节默认上限为 4000 字符，超长时优先按段落边界拆分，并保留相同标题路径。
- `content` 保存章节正文；`search_text` 为标题路径 + 正文；embedding 对 `search_text` 生成，避免标题信息在向量检索中丢失。

#### 索引版本与字段

- 当前 alias 为 `private_notion_chunks_current`，旧物理索引为 `private_notion_chunks_v1`；新版使用 `private_notion_chunks_v2`，完成全量重建、评测和 smoke 后再原子切换 alias。
- v2 mapping 增加 `heading_path`（keyword 数组）、`heading_path_text`（text + keyword）、`section_title`（text + keyword）、`heading_level`（integer）、`segment_index`（integer）、`chunking_version`（keyword）和 `search_text`（text）。
- v2 仍与公开 `knowledge_vectors` 物理隔离，ES 不对浏览器开放，只允许服务端访问。
- 每次查询必须过滤 `owner_id + notion_database_id`；使用 IK 中文分词、BM25 + dense vector 混合检索，检索结果仍需经过 citation allowlist。
- 页面内容、标题层级或规范化 block 结构变化时，`content_hash` 变化并触发整页重切。snapshot reader 遇到缺少 `chunking_version` 或非 `heading-v2` 文档时必须判定为 stale，不能错误跳过。
- Notion 不可用时可以读取最近私有缓存，但不能降级到公开索引；解析、embedding 或 bulk 失败时保留旧 alias 数据。

### 10.25 跨复盘长期记忆数据模型（设计确认，待 Phase 1 冻结）

长期记忆采用“不可变事件 + 当前投影 + 派生检索”的三层模型：

1. **memory_event**：保存经过后端校验的单次复盘记忆增量、来源复盘、分析输入哈希、事件类型、owner_sequence 和规范化 JSON。它是画像重放和审计的事件真源，不可修改。
2. **结构化画像投影**：保存 topic_mastery、薄弱点生命周期、强项、行为信号、沟通模式、思维模式、分数趋势及其来源摘要，供 Go API 和下一次复盘快速读取。它是 memory_event 的查询投影，不是独立事实源。
3. **transactional_outbox**：与事件和画像投影在同一 MySQL 事务中写入，记录 ES 同步操作、租约、重试、退避和 dead-letter 状态，避免 MySQL 已提交而 ES 任务丢失。
4. **private_interview_memory_current**：独立的 Elasticsearch 版本化 alias，按记忆事实追加文档，保存主题掌握度证据、薄弱点、改善/regression、强项和行为信号的可检索内容。ES 可从 MySQL 事件重建，不是真源。

该模型与已有 AI Coach 的 agent_memory 有明确边界：agent_memory 继续服务通用 Agent 记忆接口；本节的 memory_event 和画像投影只服务面试复盘跨记忆链路，不复用旧表来承载事件溯源、薄弱点生命周期或面试记忆检索。

事件重放规则：当前画像等于按 owner 的单调 owner_sequence 重放所有有效 memory_event 与 correction event；同一复盘中多道题支持同一 finding 时，times_seen 按复盘事件增加一次，evidence_count 可累计多条题目证据。单次主题掌握度变化使用 0–100 的渐进 delta，后端限制单次正向最多 +10、单次 regression 最多 -5。

薄弱点使用 canonical fingerprint、alias 和语义候选匹配；不能可靠匹配时宁可新增，不强行合并。用户的错误标记、归档、合并和恢复都追加 correction event，并立即影响下一次复盘的上下文。

ES 召回采用精确 fingerprint/topic、BM25、kNN embedding 和 MySQL 当前 active 画像四路结果；BM25 与 kNN 使用 RRF 融合，再加入时间衰减。时间只影响排序，不自动使长期未改善问题失效；ES 故障时由 MySQL 画像兜底，并记录检索降级状态。

以上表和索引名称、字段、DDL、唯一约束及迁移顺序仅在本 SDD 中表达架构意图，正式实现前必须同步冻结到 `docs/dev-harness/schema.md`，冻结前禁止编写 model、repository、handler 或 migration。

## 11. AI Agent 设计

### 11.1 当前基础

现有 Agent 基于 ReAct 范式，具备：

- `PersonalAIAgent`：多轮 Thought / Action / Observation 执行。
- `search_knowledge`：搜索个人知识库。
- `get_project_detail`：查询项目详情。
- `get_skill_info`：查询技能信息。
- `chat-agent-stream`：通过 SSE 返回思考、工具调用、工具结果和最终回答。

### 11.2 V1 扩展目标

新增学习助理模式：

- 读取学习画像。
- 读取当前目标。
- 读取历史计划和进度。
- 生成结构化计划。
- 生成周复盘总结。
- 将关键结论写入长期记忆。

### 11.3 Agent 工作流

```mermaid
graph TD
    UserAsk["用户请求"] --> ModeCheck{"公开区还是私有区"}
    ModeCheck -->|公开区| PublicContext["读取公开项目/技能/博客摘要"]
    ModeCheck -->|私有区| PrivateContext["读取画像/目标/计划/进度/记忆"]
    PublicContext --> LLMReason["LLM推理"]
    PrivateContext --> LLMReason
    LLMReason --> ToolCall["调用工具或Go API"]
    ToolCall --> Result["生成回答或结构化结果"]
    Result --> Persist{"是否需要持久化"}
    Persist -->|业务结果| SaveData["写入计划/进度/复盘/记忆"]
    Persist -->|上下文建议| CreateSuggestion["生成待确认上下文建议"]
    Persist -->|否| ReturnAnswer["直接返回"]
    CreateSuggestion --> UserConfirm{"用户确认"}
    UserConfirm -->|确认或编辑后确认| SaveContext["写入AI教练上下文"]
    UserConfirm -->|忽略| RejectSuggestion["标记忽略"]
    SaveData --> ReturnAnswer
    SaveContext --> ReturnAnswer
    RejectSuggestion --> ReturnAnswer
```

### 11.4 上下文隔离

- 公开区 Agent 只能访问公开项目、公开个人信息、公开技能、Notion 已发布博客摘要。
- 私有区 Agent 可以访问学习画像、目标、进度、复盘和长期记忆。
- 私有区 Agent 返回内容不得被公开区复用。
- 长期记忆默认 `visibility = private`。

#### 11.4.1 AI 教练上下文写入确认流

AI 教练上下文是 Learning Coach 生成建议时读取的结构化背景层，可以来自学习画像、目标、计划、进度、项目、技能、长期记忆和学习知识图谱。该层面向 AI 使用，不作为普通用户需要主动管理的独立功能。用户侧主入口是 AI 教练对话页，只展示“AI 想记下什么、为什么建议这样做、是否确认”，不直接暴露 `node` / `edge` / `recommended_resource` / `has_weakness` 等内部术语。

第一版不新增“上下文中心”业务表。Agent 通过薄的 `get_coach_context` 工具在回答前聚合现有业务真源和目标相关图谱，包括学习画像、目标、计划、任务、进度、技能、图谱摘要、目标上下文、下一步路径和待确认建议。业务表继续作为事实来源，知识图谱作为关系索引，`get_coach_context` 只负责压缩和组织 AI 可读上下文。

AI 不允许直接把对话中的推断写成正式上下文。凡是从对话中归纳出的薄弱点、推荐资料、目标背景或关系补充，必须进入“AI 生成建议 → 用户确认 / 编辑后确认 / 忽略 → 后端写入或拒绝”的流程：

- AI 可以创建 `pending` 状态的上下文建议，并给出来源、理由和待写入内容。
- 待确认建议优先跟随相关 AI 回复展示在消息下方，不要求用户进入知识图谱或上下文管理页，也不在聊天页顶部形成独立队列。
- 用户确认后，Go 后端负责把建议转换成正式上下文，例如写入学习画像白名单字段，或写入 `knowledge_node` / `knowledge_edge`。
- 用户编辑后确认时，以用户编辑内容为准。
- 用户忽略或拒绝后，建议需保留状态，避免 AI 在同一上下文下反复推荐。
- 第一版 Agent 只能读取正式上下文；若后续开放写入能力，也只能写入建议草稿，不能直接改正式节点和关系。

##### 建议语义分流边界

AI 教练生成建议时必须先判断用户表达的是“计划、目标、画像还是图谱上下文”。同一次回答允许创建多张 pending 建议卡片，不能为了减少卡片数量把目标、计划和画像混合进同一个 `learningPreference` 字段。

- 出现明确月份、周次、频率、每天/每周投入时间或任务列表时，优先生成 `suggestion_type = plan_update`，确认后写入 `learning_plan`，必要时创建 `learning_task`。
- 出现结果导向、职业方向、阶段目标、主攻技术栈或截止时间时，生成 `suggestion_type = goal_update`，确认后写入 `learning_goal`。
- 只有稳定背景、长期学习偏好、技能现状或长期弱点，才生成 `context_update/profile_update` 并 patch `learning_profile`。
- AI 推断出的卡点、资料、技能依赖和关系补充继续使用 `weakness` / `resource` / `edge` 写入知识图谱上下文。

分类优先级为：计划 > 目标 > 画像。典型拆分示例：

- `goal_update`：标题“秋招后端岗冲刺”，描述“Go 主学，Java 辅学，结合实习代码阅读补齐工程能力”。
- `plan_update`：标题“2026 年 7 月秋招学习计划”，内容“周中每天 2h，W1 Go 并发，W2 MySQL，W3 Agent，W4 后端实战整合，实习间隙读 Java 代码”。
- 仅当用户表达“我长期更适合周中碎片化、周末整块学习”这类稳定偏好时，才允许更新 `learningPreference`。

##### 画像更新建议边界

AI 教练可以在对话中推断“这条信息适合补充到学习画像”，但不能直接调用 `PUT /api/private/learning/profile` 改写画像。它只能创建 `suggestion_type = context_update` 的待确认建议：

- `target` 固定为 `learning_profile`。
- `updateType` 固定为 `profile_update`。
- `patch` 只允许包含 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。
- 用户确认后，后端按字段白名单 merge 到当前 `learning_profile`；未出现在 patch 中的字段保持不变。
- 用户编辑后确认时，仍需要经过同一白名单校验。
- 不支持任意长期记忆、任意 JSON、任意字段名或整条画像替换；未来如需扩展字段，必须先更新 `schema.md` 与 `api-contract.md`。

### 11.5 面试复盘分析与来源约束

面试复盘 Agent 的输入包括校正后的问答、JD 摘要、简历摘要和每题检索到的私有 Notion 证据。分析输出使用固定 JSON Schema，不允许自由 Markdown 直接落库。

来源优先级和事实边界：

1. 本次回答用于判断当前表达。
2. 本次简历和 Notion 页面用于支撑或质疑个人项目、实习和经历事实。
3. Notion 与回答冲突时标记“待确认”，不自动判定哪一方错误。
4. Notion 未命中时，大模型可以补充通用技术知识和回答框架，但必须标记 `ai_general`。
5. 没有任何个人依据时，不得生成新的个人经历、职责、成果或业务数据。
6. citation key 必须来自服务端本轮 allowlist；无效引用由服务端移除并降级标记。

复盘评分采用 TechSpar 已验证的固定刻度：`0=完全跑偏`、`3=有印象但理解有误`、`5=大方向对但浅`、`7=理解正确且有自己思考`、`10=深入透彻`。评分不是唯一结果；每题必须同时输出评分理由、候选人原话证据、理解判断、技术错误/遗漏点和可执行改进建议。

Agent 编排采用一次性批处理 pipeline：材料提取 → 自由文本 Q&A 解析 → 读取当前画像并按题检索简历、Notion 和历史面试记忆 → citation allowlist → 逐题分析 → 整体总结 → 同轮生成 memoryCandidates → Go 确定性校验、事件重放和画像投影 → transactional outbox → pending 训练行动。第一版不引入为交互式模拟面试设计的 LangGraph 阶段图；Agent 不直接写正式学习数据，Go 负责状态机、校验、幂等、事务和确认写入。

分析成功后可以创建 `weakness` 和 `plan_update` pending 建议，但不能直接写正式知识上下文、计划或任务。按需参考答案复用同一检索与引用规则。

### 11.7 计划生成输出格式

AI 生成学习计划时必须输出结构化 JSON，便于落库：

```json
{
  "title": "秋招全栈冲刺计划",
  "startDate": "2026-05-10",
  "endDate": "2026-06-10",
  "phases": [
    {
      "title": "Next.js 与权限基础",
      "tasks": [
        {
          "title": "实现公开区与私有区路由隔离",
          "dueDate": "2026-05-12",
          "estimatedMinutes": 120
        }
      ]
    }
  ]
}
```

## 12. 非功能设计

### 12.1 安全性

- 密码必须哈希存储，不允许明文保存。
- 私有接口必须校验 JWT。
- 私有数据查询必须附带 `owner_id` 条件。
- 后台接口必须校验 owner 权限。
- AI Prompt 中不能向公开区注入私有学习数据。
- 上传文件需要限制大小、类型和访问路径。
- 日志不得记录完整 Token、密码、私密复盘原文。
- 面试问答单文件最大 10 MB，只允许 `.txt` / `.md` / `.docx` / `.pdf`，并同时校验 MIME 与文件签名；临时文件必须在所有退出路径删除。长期简历单独只允许 PDF，最大 20 MB，并校验 `%PDF-` 文件头；替换简历后清除旧 `resume_chunk` 向量。
- 私有 Notion 索引不得与公开 `knowledge_vectors` 共表，公开 Chat 和公开 API 不得查询该索引。

### 12.2 性能

- 公开项目、个人信息、站点配置可在 Next.js 层缓存。
- Notion 博客读取继续使用 `unstable_cache`，保持现有缓存策略。
- 私有学习数据以实时性优先，缓存时间不宜过长。
- 后台列表接口必须分页。
- AI 生成接口使用流式响应或异步任务，避免长时间阻塞。
- 面试复盘 analyze 使用异步状态机和详情轮询；重复请求幂等，stale analyzing 任务可恢复为失败并重试。
- 简历文本使用 pypdf 提取后按约 1000 字符分块、保留约 150 字符重叠，再由 embedding provider 生成可按题检索的 `resume_chunk` 向量。

### 12.3 可维护性

- Go API 按模块分包：auth、public、admin、learning、agent。
- 数据库表命名清晰区分 `public_*`、`learning_*`、`agent_*`。
- 前端接口调用封装为 service 层，避免组件直接拼接接口。
- 博客 Notion 逻辑独立保留，不和 Go 内容接口混用。
- 面试复盘 Agent 的职责拆分为材料提取、Q&A 解析、证据检索、逐题分析、画像更新建议和训练行动建议；每个阶段使用固定结构化输入输出，便于单独测试。
- 面试证据 Notion 数据库与博客数据库使用不同 database id；前者只进入私有派生索引。

### 12.4 可观测性

需要记录：

- 登录日志。
- 接口访问日志。
- AI 调用日志。
- Agent 工具调用日志。
- 计划生成失败日志。
- 周复盘生成失败日志。
- 面试材料解析失败、分析失败、Notion 私有索引状态和 citation 校验失败日志；日志只记录 ID、状态和脱敏错误。
- 跨复盘 memory event 应用、画像重放、outbox 投递、ES Hybrid Search、召回降级和 memory update 失败日志；不记录原始 prompt、完整模型响应或敏感材料。

关键监控指标：

- 登录成功率。
- 私有接口 401 / 403 数量。
- AI 生成耗时。
- AI 生成失败率。
- Notion 博客拉取失败率。
- 私有 Notion 索引命中率、缓存降级率、无效 citation 数量和面试分析耗时。
- 面试记忆精确/BM25/kNN 命中率、RRF 召回质量、outbox pending/dead-letter 数量和画像更新失败率。
- Go API 平均响应时间。

### 12.5 数据备份与隐私

- 学习数据、复盘数据、AI 记忆需要定期备份。
- 支持导出学习画像、目标、计划、进度、复盘。
- 后续可支持一键清除私有学习数据。
- 公开摘要字段与私有原文字段分离。

## 13. 部署设计

### 13.1 推荐部署

| 模块 | 部署方式 |
| --- | --- |
| Next.js 前台 | Vercel 或 Node Server |
| Go 后端 | 云服务器 / 容器 / PaaS |
| MySQL | 云数据库或本地容器 |
| Notion | 外部 SaaS |
| Elasticsearch 私有索引 | Elasticsearch 8.x + IK，与公开索引隔离 |
| 文件资源 | 对象存储或 Go 静态资源服务 |

### 13.2 环境变量

Next.js：

- `NOTION_TOKEN`
- `NOTION_DATABASE_ID`
- `NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID`
- `DEEPSEEK_API_KEY`
- `JAVA_API_BASE_URL`

Go：

- `DB_URL`
- `DB_USERNAME`
- `DB_PASSWORD`
- `JWT_SECRET`
- `FILE_STORAGE_CONFIG`
- `AGENT_SERVICE_URL`
- `INTERNAL_SERVICE_TOKEN`

Python Agent：

- `NOTION_TOKEN`
- `NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID`
- `ELASTICSEARCH_URL`
- `ELASTICSEARCH_API_KEY`
- `ELASTICSEARCH_INDEX_ALIAS`
- embedding provider key/base URL/model
- `INTERNAL_SERVICE_TOKEN`

## 14. 测试方案

### 14.1 单元测试

- Go Service 层：目标、计划、进度、复盘核心逻辑。
- 数据权限：确保 owner 只能访问自己的数据。
- Agent 结果解析：AI 计划 JSON 解析失败时可降级处理。
- 面试 parser fixtures：`.docx` 段落/表格、Markdown、纯文本、空问答和伪造扩展名。
- 面试分析 schema、citation allowlist、个人经历缺少依据和 Notion 冲突规则。

### 14.2 接口测试

- 认证接口。
- 公开个人信息接口。
- 公开项目接口。
- 学习画像、目标、计划、进度、复盘接口。
- AI 持久化接口。
- 面试复盘草稿、multipart parse、异步 analyze、analysis retry、按需参考答案和删除接口。

### 14.3 前端测试

- 未登录访问私有路由应跳转登录。
- 登录后可访问 Dashboard。
- 公开区不展示私有学习数据。
- 博客在 Notion 环境变量配置后可正常读取。
- 面试复盘桌面双栏、移动端上下布局、来源链接和 pending 行动状态可用。

### 14.4 端到端验收

V1 核心验收链路：

1. owner 登录。
2. 录入学习画像。
3. 创建学习目标。
4. AI 生成学习计划。
5. 提交每日学习进度。
6. 生成周复盘总结。
7. 退出登录。
8. guest 访问公开区，无法进入私有页面。

Stage 13 面试复盘验收链路：

1. owner 创建复盘并上传问答文档；简历通过独立 PDF 接口上传、按用户目录替换旧文件并重建向量。
2. 系统解析问答，用户校正后开始分析。
3. 报告命中真实 Notion 页面并显示标题与链接。
4. 无 Notion 命中的内容明确显示 AI 通用建议，不生成个人经历。
5. 用户确认复盘训练行动后，学习目标/计划/任务写入成功，知识图谱保持不变。
6. guest 与公开 Chat 均无法访问复盘和私有 Notion 索引。

跨复盘长期记忆验收链路（Phase 1-5 完成后）：

1. 连续三次面试复盘能够观察同一问题的 ADD → UPDATE/IMPROVE → REGRESSION 生命周期，且同一次 retry 不重复累计。
2. 复盘成功后 MySQL 的 memory_event、画像投影和 transactional_outbox 在同一事务内存在；ES 暂不可用不阻塞复盘，恢复后由 Worker 补齐。
3. 下一次复盘能够读取 active 薄弱点、主题趋势和相关历史事实；同义表达可通过精确/BM25/kNN + RRF 召回。
4. 用户标记错误、归档或合并后，下一次复盘立即使用修正后的画像，且事件时间线可审计、可重放。
5. 训练行动仍为 pending，只有用户确认后才写入学习目标、计划和任务。

长期记忆评测验收补充：

1. 建立版本化、脱敏的跨复盘评测集，覆盖 ADD、UPDATE、IMPROVE、REGRESSION、NOOP、同义表达、错误合并、删除重算、重分析替代、retry 幂等和人工合并。
2. 固定对比“不读取历史”“MySQL 画像 only”“BM25-only”和“精确召回 + BM25 + kNN + RRF + 时间衰减”四种方案，至少记录记忆操作 Macro-F1、finding 合并 F1、Recall@K/MRR/nDCG、重复/无效召回率。
3. 记录画像重放 P50/P95、历史记忆查询 P50/P95、Outbox 最终一致性延迟和补偿成功率；性能结果必须绑定事件量、索引规模、并发度和运行环境。
4. 每次评测保存数据集、模型、Prompt、memory schema、ES alias、代码 commit 和失败样本版本；设计阶段不填写未经实测的准确率、延迟或上线结论。

### 14.5 私有 Notion chunk A/B 评测

标题感知章节切分必须与旧版固定字符切分进行同语料对比，不能只凭单元测试或主观检索样例宣称收益：

1. `char-v1` 使用旧版 1200 字符、无 overlap 固定切分；`heading-v2` 使用标题层级章节切分、标题路径 metadata 和路径增强 `search_text`。两者使用相同页面、问题集、embedding provider、ES 版本、owner/database 过滤和 top-k。
2. 固定脱敏评测集版本为 `notion-chunking-v1`，至少包含 10 个页面和 40 个带 expected page / expected heading path 的问题，覆盖 H1/H2/H3、标题跳级、重复标题、无标题页面、标题前正文、嵌套 block、表格和超长章节。
3. 同时评测 BM25-only 与 hybrid 路径，记录页面级/章节级 `Recall@1/3/5`、`MRR@5`、`nDCG@5`、正确标题路径命中率和 citation 可回溯率。
4. 记录标题路径准确率、章节边界完整率、孤立正文比例、重复文本比例、平均 chunks/page、embedding 文档数、索引大小以及 ES 检索 P50/P95。
5. 报告 `docs/evals/notion-chunking-report.md` 必须记录旧版绝对值、新版绝对值、百分点变化、相对变化、样本量、运行环境、provider、ES 版本和失败 case ID；真实 Notion benchmark 只保留脱敏聚合指标。
6. 固定评测集上的标题路径准确率必须为 100%，新版页面级 `Recall@5` 不得低于旧版，章节级 `Recall@5`、`MRR@5` 或 `nDCG@5` 至少有一项提升且其他主要指标无明显回退。只有真实报告中的数字才能用于简历表述。

## 15. 实施计划

### V1：最小闭环

目标：完成“公开内容后端化 + 学习闭环 + 基础权限”。

范围：

- Go 登录鉴权。
- 个人信息、联系方式、技能、项目、站点配置接口。
- 项目和个人信息后台管理。
- 学习画像、目标、计划、任务、进度、周复盘表和接口。
- Next.js 私有区基础页面。
- AI 计划生成和周复盘总结。
- 博客继续保留 Notion，不迁移。

### V2：增强分析

目标：提升学习分析能力。

范围：

- 面试复盘：问答文档解析、Notion 私有证据引用、逐题报告、按需参考答案和待确认改进计划（Stage 13 / FB-10）。
- 跨复盘长期记忆：Extract 候选、事件溯源画像、Transactional Outbox、面试记忆 Hybrid Search 和后台修正（Stage 13 后续迭代）。
- 技能短板分析。
- 学习热力图。
- 学习趋势图。
- 项目与技能后台管理增强。

### V3：展示与智能化增强

目标：提高项目展示和 Agent 能力。

范围：

- 部分学习成果公开摘要。
- 更多 Agent 协作能力。
- 后台运营能力增强。
- 更细粒度权限。

## 16. 风险与待确认问题

| 风险 / 问题 | 说明 | 建议 |
| --- | --- | --- |
| 后台页面选型未定 | Go 管理接口 + Swagger / Postman / 自研前端后台均可 | V1 优先保证管理接口可用，后台页面可后置 |
| 登录方案未定 | JWT、NextAuth、第三方 Auth 均可 | 若 Go 是主后端，建议 Go 签发 JWT |
| 面试记忆召回质量 | 单纯关键词召回可能漏掉同义表达，错误关联会污染长期画像 | 使用精确召回 + BM25 + kNN + RRF；证据不足时 NOOP，不强行合并 |
| MySQL 与 ES 一致性 | MySQL 画像成功但 ES 投递可能丢失 | memory_event、画像投影和 transactional_outbox 同事务；Worker 重试、租约和 dead-letter |
| 向量索引可用性 | ES 或 embedding 不可用会降低历史召回 | MySQL 当前画像兜底，记录 retrieval_status，ES 作为可重建派生层 |
| AI 输出不稳定 | 计划生成可能格式不合法 | 使用 JSON Schema 校验和失败重试 |
| Notion 稳定性 | Notion API 失败会影响博客 | 保留缓存和错误降级页面 |
| 数据源迁移成本 | 项目和个人信息从 JSON 迁移到 DB | 先支持 DB，保留 JSON fallback |

## 17. PRD 覆盖检查

| PRD 功能点 | SDD 覆盖位置 | 状态 |
| --- | --- | --- |
| 学习画像管理 | 7.2、9.7、10.9 | 已覆盖 |
| 学习目标管理 | 7.2、9.8、10.10 | 已覆盖 |
| 个性化学习计划生成 | 9.9、11.5 | 已覆盖 |
| 学习进度记录 | 9.10、10.13 | 已覆盖 |
| 每周复盘 | 9.11、10.14 | 已覆盖 |
| 基础权限控制 | 6、9.2 | 已覆盖 |
| 公开区 / 私有区隔离 | 6.1、6.3 | 已覆盖 |
| 访客浏览公开内容 | 7.1、9.3、9.4 | 已覆盖 |
| 学习数据隐私 | 6.4、12.1 | 已覆盖 |
| 后台管理 | 8、9.5、9.6 | 已覆盖 |
| 博客 Notion 数据源 | 5.3、7.1、9.13 | 已覆盖 |
| 现有 JSON / 硬编码迁移 | 5.3、8.2、9.3-9.6、10.3-10.8 | 已覆盖 |

## 18. 参考资料

### PRD 与计划

- `/Users/jiangyixi/.comate/plans/轻量PRD含权限_fd27d90a.plan.md`
- `/Users/jiangyixi/.comate/plans/ai-platform-prototype_cb2f9429.plan.md`
- `/Users/jiangyixi/.comate/plans/backend-admin-plan_531a722e.plan.md`
- `/Users/jiangyixi/.comate/plans/sdd-generation_7f31a867.plan.md`

### 当前代码参考

- `README.md`
- `app/page.tsx`
- `app/blog/page.tsx`
- `app/portfolio/page.tsx`
- `app/about/page.tsx`
- `components/chat/ChatWindow.tsx`
- `app/api/chat-agent-stream/route.ts`
- `lib/ai/agent-core.ts`
- `lib/ai/tools.ts`
- `lib/notion.ts`
- `lib/content/about.ts`
- `lib/content/projects.ts`

## 19. 结论

本设计将当前个人作品集升级为“公开展示 + 私有学习工作台 + 后台管理 + AI Agent”的完整全栈项目。V1 的关键不是一次性实现复杂平台，而是优先打通：

```text
录入画像 → 设置目标 → AI 生成计划 → 执行任务 → 记录进度 → 周复盘 → AI 调整建议
```

同时，系统明确数据源边界：博客继续由 Notion 管理；个人信息、项目、站点配置和学习数据进入 Go 后端与数据库。这样既保留当前博客工作流，又能体现后端、数据库、权限和 AI 应用落地能力。
