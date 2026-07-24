# API 契约文档

> 业务后端开发前必须先在此文件中冻结接口契约。
> 当前阶段：Stage 13 / FB-10 面试复盘与 Notion 证据库 — 冻结文档复盘、来源引用和待确认行动接口契约。
> 权威源：`tech_design/ai-learning-platform/SDD-AI学习规划与成长记录平台.md` 第 9 章。
> 本文件是"将进入实现"的子集，必须先于 handler 代码存在。

## 使用规则

- **未在本文件冻结契约的接口，禁止编写 handler / service 代码**（见 `AGENTS.md` 限制条款）。
- 接口字段、错误码、鉴权要求与 SDD 9.x 不一致时，以本文件为准并同步回 SDD。
- 一个接口在本文件定稿后才允许进入 Gate D（编码闸门）。
- 删除/重命名接口必须在本文件保留一行 deprecated 说明，避免前端误调。

## 全局约定

- Base URL：`http://localhost:8080`
- Content-Type：`application/json`
- 鉴权：`Authorization: Bearer <token>`，token 由 `POST /api/auth/login` 颁发。
- 统一响应：`{ code, message, data, traceId }`（详见 `backend/docs/api.md`）。
- 错误码：沿用 SDD 9.1（0 / 40001 / 40100 / 40300 / 40400 / 50000）。
- Stage 2 鉴权降级：`/api/admin/*` 仅校验"有效 Bearer Token"，不校验 role；待 Stage 3 引入 `sys_user` 后再校验 `role=owner`。

## 已冻结接口（Stage 1）

详见 `backend/docs/api.md`，本文件不再重复：

- `GET /api/health`
- `POST /api/auth/login`
- `GET /api/auth/me`

## 已冻结接口（Stage 2）

> 状态：✅ 已冻结于 2026-05-19。下列接口允许进入 Gate D 编码。

### 公开读接口（`/api/public/*`）

#### GET /api/public/profile

- **作用**：获取 owner 公开个人信息（单条）。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  {
    "id": 1,
    "displayName": "Yixi Jiang",
    "headline": "Frontend × AI Agent Engineer",
    "bio": "...",
    "avatarUrl": "https://...",
    "currentFocus": "前端 Agent 工程师",
    "location": "Beijing",
    "visibility": "public"
  }
  ```
- **错误码**：`40400` 当 owner 尚未配置 profile 时返回（data 为空对象 `{}` 或 `null`，由 handler 统一返回 `40400`）。
- **关联表**：`public_profile`。
- **备注**：`visibility != "public"` 时仍返回（前端根据字段决定渲染），Stage 2 不做服务端过滤。

#### GET /api/public/contacts

- **作用**：获取 owner 公开联系方式列表。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 10,
      "platform": "github",
      "label": "GitHub",
      "url": "https://github.com/jiangyixi",
      "icon": "github",
      "sortOrder": 1
    }
  ]
  ```
- **错误码**：`50000` DB 异常。
- **关联表**：`public_contact`。
- **备注**：仅返回 `is_public=1` 的记录；按 `sort_order ASC, id ASC` 排序；不分页，全量返回。

#### GET /api/public/skills

- **作用**：获取 owner 公开技能列表（含分类、熟练度）。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 20,
      "name": "React",
      "category": "frontend",
      "proficiencyLevel": "熟练",
      "description": "Hooks/Server Components",
      "sortOrder": 1
    }
  ]
  ```
- **错误码**：`50000` DB 异常。
- **关联表**：`public_skill`。
- **备注**：仅返回 `is_public=1`；按 `category ASC, sort_order ASC, id ASC` 排序；不分页。

#### GET /api/public/site-config

- **作用**：获取站点配置（K-V 全集）。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "key": "site.title",
      "value": "Yixi's Personal Profile",
      "valueType": "string",
      "description": "站点标题"
    },
    {
      "key": "nav.items",
      "value": "[{\"label\":\"项目\",\"href\":\"/projects\"}]",
      "valueType": "json",
      "description": "导航菜单"
    }
  ]
  ```
- **错误码**：`50000` DB 异常。
- **关联表**：`site_config`。
- **备注**：返回数组（非字典），便于前端按需查找；`value` 始终为字符串，前端按 `valueType` 解析。

### Owner 写接口（`/api/admin/*`）

> 共同要求：必须携带有效 Bearer Token，否则返回 `40100`。

#### GET /api/admin/profile

- **作用**：获取后台个人信息（同 public，但允许返回非 public 字段，便于编辑回显）。
- **鉴权**：Bearer Token。
- **请求参数**：无。
- **成功响应 data**：同 `GET /api/public/profile`。
- **错误码**：`40100` 未登录；`40400` 未初始化 profile。
- **关联表**：`public_profile`。

#### PUT /api/admin/profile

- **作用**：更新（upsert）owner 个人信息。
- **鉴权**：Bearer Token。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | displayName  | string | 是 | 展示名称，1-64 字 |
  | headline     | string | 否 | 首页主标题，<=255 字 |
  | bio          | string | 否 | 简介，<=10000 字 |
  | avatarUrl    | string | 否 | 头像 URL，<=512 字 |
  | currentFocus | string | 否 | <=255 字 |
  | location     | string | 否 | <=128 字 |
  | visibility   | string | 否 | `public`/`private`/`hidden`，默认 `public` |
- **成功响应 data**：更新后的完整 profile（同 GET）。
- **错误码**：`40001` 字段校验失败；`40100` 未登录；`50000` DB 异常。
- **关联表**：`public_profile`。
- **备注**：按 `owner_id` upsert（无则 Create，有则 Save），始终单条。

#### GET /api/admin/contacts

- **作用**：获取联系方式列表（含非公开项）。
- **鉴权**：Bearer Token。
- **请求参数**：无。
- **成功响应 data**：数组，结构在 public 基础上额外含 `isPublic`。
  ```json
  [{ "id": 10, "platform": "github", "label": "GitHub", "url": "...", "icon": "github", "isPublic": true, "sortOrder": 1 }]
  ```
- **错误码**：`40100` 未登录；`50000` DB 异常。
- **关联表**：`public_contact`。
- **备注**：按 `sort_order ASC, id ASC` 全量返回。

#### POST /api/admin/contacts

- **作用**：新增联系方式。
- **鉴权**：Bearer Token。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | platform   | string | 是 | <=64 字 |
  | label      | string | 否 | <=128 字 |
  | url        | string | 否 | <=512 字 |
  | icon       | string | 否 | <=64 字 |
  | isPublic   | bool   | 否 | 默认 true |
  | sortOrder  | int    | 否 | 默认 0 |
- **成功响应 data**：新增后的完整 contact 对象。
- **错误码**：`40001` 校验失败；`40100` 未登录；`50000` DB 异常。
- **关联表**：`public_contact`。

#### PUT /api/admin/contacts/:id

- **作用**：更新联系方式。
- **鉴权**：Bearer Token。
- **请求参数**：path `id`；body 字段同 POST，全部可选（仅更新传入字段）。
- **成功响应 data**：更新后的完整 contact 对象。
- **错误码**：`40001` 校验失败；`40100` 未登录；`40400` 资源不存在；`50000` DB 异常。
- **关联表**：`public_contact`。

#### DELETE /api/admin/contacts/:id

- **作用**：删除联系方式（软删）。
- **鉴权**：Bearer Token。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 10 }`。
- **错误码**：`40100` 未登录；`40400` 资源不存在；`50000` DB 异常。
- **关联表**：`public_contact`。
- **备注**：GORM 软删，写入 `deleted_at`。

#### GET /api/admin/skills

- **作用**：获取技能列表（含非公开项）。
- **鉴权**：Bearer Token。
- **请求参数**：无。
- **成功响应 data**：数组，含 `isPublic` 字段。
- **错误码**：`40100` 未登录；`50000` DB 异常。
- **关联表**：`public_skill`。

#### POST /api/admin/skills

- **作用**：新增技能。
- **鉴权**：Bearer Token。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | name             | string | 是 | <=64 字 |
  | category         | string | 否 | <=64 字 |
  | proficiencyLevel | string | 否 | 熟练 / 掌握 / 了解 |
  | description      | string | 否 | <=512 字 |
  | isPublic         | bool   | 否 | 默认 true |
  | sortOrder        | int    | 否 | 默认 0 |
- **成功响应 data**：新增后的完整 skill 对象。
- **错误码**：`40001` / `40100` / `50000`。
- **关联表**：`public_skill`。

#### PUT /api/admin/skills/:id

- **作用**：更新技能。
- **鉴权**：Bearer Token。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后的完整 skill 对象。
- **错误码**：`40001` / `40100` / `40400` / `50000`。
- **关联表**：`public_skill`。

#### DELETE /api/admin/skills/:id

- **作用**：删除技能（软删）。
- **鉴权**：Bearer Token。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 20 }`。
- **错误码**：`40100` / `40400` / `50000`。
- **关联表**：`public_skill`。

#### GET /api/admin/site-config

- **作用**：获取站点配置全集（同 public，便于后台编辑列出 key）。
- **鉴权**：Bearer Token。
- **请求参数**：无。
- **成功响应 data**：同 `GET /api/public/site-config`。
- **错误码**：`40100` / `50000`。
- **关联表**：`site_config`。

#### PUT /api/admin/site-config/:key

- **作用**：按 key upsert 单条配置。
- **鉴权**：Bearer Token。
- **请求参数**：path `key`；JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | value       | string | 是 | 配置值（按 valueType 序列化后的字符串） |
  | valueType   | string | 否 | `string`/`json`/`boolean`/`number`，默认沿用已有值或 `string` |
  | description | string | 否 | <=255 字 |
- **成功响应 data**：写入后的完整 config 对象。
- **错误码**：`40001` 校验失败；`40100` 未登录；`50000` DB 异常。
- **关联表**：`site_config`。
- **备注**：按 `config_key` 唯一索引 upsert。

#### GET /api/public/about/timeline

- **作用**：获取公开时间线列表（教育 / 工作 / 项目经历）。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "entryId": "education-hnust",
      "type": "education",
      "title": "本科",
      "organization": "湖南科技大学",
      "location": "湖南湘潭",
      "startDate": "2021-09-01",
      "endDate": "2027-06-30",
      "description": "数据科学与大数据技术专业...",
      "achievements": ["系统学习计算机基础课程"],
      "technologies": ["数据科学", "大数据技术"],
      "sortOrder": 0
    }
  ]
  ```
- **错误码**：`50000` DB 异常。
- **关联表**：`about_timeline`。
- **备注**：仅返回 `is_public=1`；按 `sort_order ASC, id ASC` 排序；`achievements` / `technologies` 返回数组。

#### GET /api/admin/about/timeline

- **作用**：获取时间线列表（含非公开项）。
- **鉴权**：Bearer Token。
- **请求参数**：无。
- **成功响应 data**：数组，结构在 public 基础上额外含 `isPublic`。
- **错误码**：`40100` 未登录；`50000` DB 异常。
- **关联表**：`about_timeline`。
- **备注**：按 `sort_order ASC, id ASC` 全量返回。

#### POST /api/admin/about/timeline

- **作用**：新增时间线条目。
- **鉴权**：Bearer Token。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | entryId       | string   | 是 | 业务标识，<=128 字 |
  | type          | string   | 是 | `education` / `work` |
  | title         | string   | 是 | <=128 字 |
  | organization  | string   | 是 | <=128 字 |
  | location      | string   | 否 | <=128 字 |
  | startDate     | string   | 是 | `YYYY-MM-DD` |
  | endDate       | string   | 否 | `YYYY-MM-DD`，可空 |
  | description   | string   | 否 | <=5000 字 |
  | achievements  | string[] | 否 | 默认 `[]` |
  | technologies  | string[] | 否 | 默认 `[]` |
  | isPublic      | bool     | 否 | 默认 true |
  | sortOrder     | int      | 否 | 默认 0 |
- **成功响应 data**：新增后的完整 timeline 对象。
- **错误码**：`40001` 校验失败；`40100` 未登录；`50000` DB 异常。
- **关联表**：`about_timeline`。

#### PUT /api/admin/about/timeline/:id

- **作用**：更新时间线条目。
- **鉴权**：Bearer Token。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后的完整 timeline 对象。
- **错误码**：`40001` 校验失败；`40100` 未登录；`40400` 资源不存在；`50000` DB 异常。
- **关联表**：`about_timeline`。

#### DELETE /api/admin/about/timeline/:id

- **作用**：删除时间线条目（软删）。
- **鉴权**：Bearer Token。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` 未登录；`40400` 资源不存在；`50000` DB 异常。
- **关联表**：`about_timeline`。
- **备注**：GORM 软删，写入 `deleted_at`。

## 待冻结接口（Stage 3 / FB-3）

> 状态：✅ 已冻结于 2026-06-02。

### 变更接口（原 Stage 1 接口改造）

#### POST /api/auth/login（改造）

- **作用**：登录认证，从 DB 校验用户名密码（替代硬编码）。
- **鉴权**：公开。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | username | string | 是 | 登录用户名 |
  | password | string | 是 | 明文密码（HTTPS 传输） |
- **成功响应 data**：
  ```json
  {
    "accessToken": "eyJ...",
    "expiresIn": 86400,
    "user": {
      "id": 1,
      "username": "owner",
      "role": "owner",
      "displayName": "Yixi Jiang"
    }
  }
  ```
- **错误码**：`40001` 参数缺失/空；`40100` 用户名或密码错误；`50000` DB 异常。
- **关联表**：`sys_user`。
- **备注**：
  - 密码校验使用 `bcrypt.CompareHashAndPassword`。
  - 登录成功时更新 `sys_user.last_login_at`。
  - JWT claims 增加 `user_id` 字段（从 DB 读取 `sys_user.id`）。
  - 硬编码 `OwnerUsername` / `OwnerPassword` 常量删除。

#### GET /api/auth/me（改造）

- **作用**：获取当前登录用户信息（从 DB 读取）。
- **鉴权**：Bearer Token。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  {
    "id": 1,
    "username": "owner",
    "role": "owner",
    "displayName": "Yixi Jiang",
    "email": "contact@example.com"
  }
  ```
- **错误码**：`40100` 未登录/Token 无效；`40400` 用户不存在（DB 中 ID 匹配失败）；`50000` DB 异常。
- **关联表**：`sys_user`。
- **备注**：从 JWT claims 中取 `user_id`，查 `sys_user` 表返回。

### 新增中间件

#### RequireOwnerRole 中间件

- **作用**：在 `middleware.Auth()` 之后追加 role 校验，确保只有 `role=owner` 的用户能访问 `/api/admin/*`。
- **实现**：从 Gin context 读取 `role`（Auth 中间件已注入），非 `owner` 返回 `40300`。
- **影响范围**：`/api/admin/*` 全部路由组。
- **错误码**：`40300` 权限不足。

### 前端兼容变更

- `lib/api/admin.ts`：无需改动（Bearer token 格式不变）。
- `lib/stores/auth.ts`：登录响应中 `user` 字段新增 `id`，store 可选存储 `userId`。
- `middleware.ts`：无需改动（仍判断 cookie 是否存在）。

## 待冻结接口（Stage 7 / FB-5：学习工作台）

> 状态：✅ 已冻结于 2026-06-03。

### 私有接口（`/api/private/*`）

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。
> 与 `/api/admin/*` 区别：admin 是后台管理，private 是私有学习工作台。

#### GET /api/private/learning/profile

- **作用**：获取学习画像（单条）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  {
    "id": 1,
    "targetRole": "前端架构师",
    "backgroundSummary": "...",
    "skillSummary": "...",
    "weaknessSummary": "...",
    "learningPreference": "...",
    "resumeSnapshot": "..."
  }
  ```
- **错误码**：`40100` 未登录；`40300` 权限不足；`40400` 未初始化画像；`50000` DB 异常。
- **关联表**：`learning_profile`。

#### PUT /api/private/learning/profile

- **作用**：更新（upsert）学习画像。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | targetRole        | string | 否 | 目标角色 |
  | backgroundSummary | string | 否 | 背景摘要 |
  | skillSummary      | string | 否 | 技能摘要 |
  | weaknessSummary   | string | 否 | 弱点摘要 |
  | learningPreference| string | 否 | 学习偏好 |
  | resumeSnapshot    | string | 否 | 简历快照 |
- **成功响应 data**：更新后完整 profile。
- **错误码**：`40001` 校验失败；`40100` / `40300` / `50000`。
- **关联表**：`learning_profile`。

#### GET /api/private/learning/goals

- **作用**：获取学习目标列表。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "title": "掌握 React Server Components",
      "description": "...",
      "goalType": "skill",
      "priority": 1,
      "deadline": "2026-07-01",
      "status": "active"
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`learning_goal`。
- **备注**：按 `priority ASC, id ASC` 全量返回。

#### POST /api/private/learning/goals

- **作用**：新增学习目标。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | title           | string | 是 | 目标标题 |
  | description     | string | 否 | 目标描述 |
  | goalType        | string | 否 | 目标类型 |
  | priority        | int    | 否 | 优先级，默认 0 |
  | deadline        | string | 否 | 截止日期 `YYYY-MM-DD` |
  | status          | string | 否 | 状态，默认 `not_started` |
- **成功响应 data**：新增后完整 goal。
- **错误码**：`40001` / `40100` / `40300` / `50000`。
- **关联表**：`learning_goal`。

#### PUT /api/private/learning/goals/:id

- **作用**：更新学习目标。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后完整 goal。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_goal`。

#### DELETE /api/private/learning/goals/:id

- **作用**：删除学习目标（软删）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_goal`。
- **备注**：GORM 软删，写入 `deleted_at`。

## 已冻结接口（Pipeline 验证 / REQ-20260603-01）

> 状态：✅ 已冻结于 2026-06-03。

### GET /api/health（改造）

- **作用**：健康检查 + 记录调用日志。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  { "status": "ok" }
  ```
- **副作用**：写入一条 `health_check_log` 记录。
- **关联表**：`health_check_log`。

### GET /api/admin/health-stats

- **作用**：查询最近 24 小时健康检查调用次数。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  {
    "totalCount": 1440,
    "startTime": "2026-06-02T11:15:00Z",
    "endTime": "2026-06-03T11:15:00Z"
  }
  ```
- **错误码**：`40100` 未登录；`40300` 权限不足。
- **关联表**：`health_check_log`。

## 待冻结接口（Stage 8 / FB-6：学习计划功能）

> 状态：✅ 已冻结于 2026-06-04。
> AI 调用方式：后端 Go 调用 DeepSeek API（OpenAI 兼容），SDK 使用 `github.com/sashabaranov/go-openai`。

### 私有接口（`/api/private/*`）

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。

#### GET /api/private/learning/plans

- **作用**：获取学习计划列表。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "goalId": 1,
      "title": "React Server Components 学习计划",
      "description": "...",
      "source": "ai_generated",
      "status": "active",
      "startDate": "2026-06-01",
      "endDate": "2026-06-30",
      "totalTasks": 10,
      "completedTasks": 3
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`learning_plan`。
- **备注**：按 `created_at DESC` 全量返回。

#### POST /api/private/learning/plans

- **作用**：新增学习计划。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | goalId      | int    | 否 | 关联目标 ID |
  | title       | string | 是 | 计划标题 |
  | description | string | 否 | 计划描述 |
  | source      | string | 否 | 来源，默认 `manual` |
  | status      | string | 否 | 状态，默认 `draft` |
  | startDate   | string | 否 | 开始日期 `YYYY-MM-DD` |
  | endDate     | string | 否 | 结束日期 `YYYY-MM-DD` |
- **成功响应 data**：新增后完整 plan。
- **错误码**：`40001` / `40100` / `40300` / `50000`。
- **关联表**：`learning_plan`。

#### PUT /api/private/learning/plans/:id

- **作用**：更新学习计划。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后完整 plan。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_plan`。

#### DELETE /api/private/learning/plans/:id

- **作用**：删除学习计划（软删）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_plan`。
- **备注**：级联软删关联的 `learning_task`。

#### POST /api/private/learning/plans/generate

- **作用**：AI 生成学习计划草稿。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | goalId      | int    | 是 | 目标 ID，用于获取目标信息 |
  | preferences | string | 否 | 额外偏好说明 |
- **成功响应 data**：
  ```json
  {
    "plan": {
      "title": "AI 生成的计划标题",
      "description": "计划描述...",
      "startDate": "2026-06-05",
      "endDate": "2026-06-30"
    },
    "tasks": [
      {
        "title": "学习 RSC 基础概念",
        "description": "阅读官方文档...",
        "taskType": "learning",
        "estimatedMinutes": 60,
        "sortOrder": 1
      }
    ]
  }
  ```
- **错误码**：`40001` goalId 缺失或目标不存在；`40100` / `40300` / `50000`。
- **关联表**：`learning_goal`、`learning_profile`（读取画像作为上下文）。
- **备注**：返回草稿，不自动保存；用户确认后调 `POST /plans` + `POST /plans/:id/tasks` 批量保存。

#### GET /api/private/learning/plans/:planId/tasks

- **作用**：获取计划下的任务列表。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `planId`。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "planId": 1,
      "title": "学习 RSC 基础概念",
      "description": "...",
      "taskType": "learning",
      "status": "completed",
      "priority": 1,
      "estimatedMinutes": 60,
      "actualMinutes": 75,
      "dueDate": "2026-06-10",
      "completedAt": "2026-06-08T14:30:00Z",
      "sortOrder": 1
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `40400` plan 不存在 / `50000`。
- **关联表**：`learning_task`。
- **备注**：按 `sort_order ASC, id ASC` 返回。

#### POST /api/private/learning/plans/:planId/tasks

- **作用**：新增任务。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `planId`；JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | title            | string | 是 | 任务标题 |
  | description      | string | 否 | 任务描述 |
  | taskType         | string | 否 | 类型，默认 `learning` |
  | status           | string | 否 | 状态，默认 `pending` |
  | priority         | int    | 否 | 优先级，默认 0 |
  | estimatedMinutes | int    | 否 | 预估耗时，默认 0 |
  | dueDate          | string | 否 | 截止日期 `YYYY-MM-DD` |
  | sortOrder        | int    | 否 | 排序，默认 0 |
- **成功响应 data**：新增后完整 task。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_task`。
- **备注**：新增时自动更新 `learning_plan.total_tasks`。

#### PUT /api/private/learning/tasks/:id

- **作用**：更新任务。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后完整 task。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_task`。
- **备注**：状态改为 `completed` 时自动更新 `completed_at` 和 `learning_plan.completed_tasks`。

#### DELETE /api/private/learning/tasks/:id

- **作用**：删除任务（软删）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_task`。
- **备注**：删除时自动更新 `learning_plan.total_tasks`。

#### POST /api/private/learning/tasks/:taskId/progress

- **作用**：记录学习进度。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `taskId`；JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | minutesSpent | int    | 是 | 本次耗时（分钟） |
  | note         | string | 否 | 学习笔记 |
- **成功响应 data**：新增后完整 progress 记录。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_progress`、`learning_task`。
- **备注**：自动累加 `learning_task.actual_minutes`。

#### GET /api/private/learning/tasks/:taskId/progress

- **作用**：获取任务的进度历史。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `taskId`。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "taskId": 1,
      "minutesSpent": 30,
      "note": "完成了基础概念的学习",
      "loggedAt": "2026-06-05T10:30:00Z"
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_progress`。
- **备注**：按 `logged_at DESC` 返回。

## 待冻结接口（Stage 9 / FB-7：Learning Coach Agent）

> 状态：✅ 已冻结于 2026-06-07。
> 设计文档：`docs/superpowers/specs/2026-06-07-learning-coach-agent-design.md`。
> 技术栈：Python 微服务（FastAPI + LangGraph + DeepSeek）。

### Python Agent 服务接口（FastAPI）

> Base URL：`http://localhost:8000`
> Content-Type：`application/json`
> 鉴权：`Authorization: Bearer <token>`（前端直连时校验，Go 代理时透传）

#### POST /chat（流式对话）

- **作用**：与 Learning Coach Agent 进行流式对话。
- **鉴权**：Bearer Token（owner role）。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | conversation_id | int | 否 | 对话 ID，空则新建对话 |
  | message | string | 是 | 用户消息 |
- **成功响应**：SSE 流
  ```
  id: run_xxx:1
  event: run_started
  data: {"type":"run_started","run_id":"run_xxx","conversation_id":123,"user_message_id":456,"seq":1}
  id: run_xxx:2
  event: token
  data: {"type":"token","run_id":"run_xxx","seq":2,"content":"好"}
  id: run_xxx:3
  event: token
  data: {"type":"token","run_id":"run_xxx","seq":3,"content":"的"}
  id: run_xxx:4
  event: tool_call
  data: {"type":"tool_call","run_id":"run_xxx","seq":4,"name":"get_learning_profile","args":{},"id":"call_xxx"}
  id: run_xxx:5
  event: tool_result
  data: {"type":"tool_result","run_id":"run_xxx","seq":5,"name":"get_learning_profile","result":{...}}
  id: run_xxx:6
  event: token
  data: {"type":"token","run_id":"run_xxx","seq":6,"content":"根据你的画像..."}
  id: run_xxx:7
  event: done
  data: {"type":"done","run_id":"run_xxx","conversation_id":123,"tokens_used":150,"seq":7}
  ```
- **错误码**：`40100` 未登录；`40300` 权限不足；`50000` LLM 调用失败。
- **关联表**：`agent_conversation`、`agent_message`。
- **备注**：流式响应，前端需处理 SSE；Tool 调用过程对用户可见；SSE `id` 由 `run_id:seq` 组成，便于断线后按 `Last-Event-ID` 或 `after_seq` 补流。

#### GET /chat/runs/{run_id}/events

- **作用**：补发或续接某次 Agent run 的事件流。
- **鉴权**：Bearer Token（owner role）。
- **请求参数**：
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | run_id | string | 是 | run 标识 |
  | after_seq | int | 否 | 仅返回 `seq > after_seq` 的事件 |
- **成功响应**：SSE 流，格式与 `POST /chat` 一致。
- **错误码**：`40100` 未登录；`40400` run 不存在或不属于当前 owner；`50000` 补流失败。
- **关联表**：`agent_conversation`、`agent_message`、`agent_stream_event`。
- **备注**：支持 `Last-Event-ID: run_xxx:12`；当 run 仍在执行时继续推送实时事件，run 已结束则只回放历史事件。

#### POST /generate/plan

- **作用**：生成学习计划（替换 Go 后端 mock，Go 代理调用此接口）。
- **鉴权**：Bearer Token（owner role）。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | goal_id | int | 是 | 目标 ID |
  | preferences | string | 否 | 额外偏好说明 |
- **成功响应 data**：
  ```json
  {
    "plan": {
      "title": "React Server Components 学习计划",
      "description": "基于你的画像和目标...",
      "startDate": "2026-06-08",
      "endDate": "2026-07-08"
    },
    "tasks": [
      {
        "title": "学习 RSC 基础概念",
        "description": "阅读官方文档...",
        "taskType": "learning",
        "estimatedMinutes": 60,
        "sortOrder": 1
      }
    ]
  }
  ```
- **错误码**：`40001` goal_id 缺失或目标不存在；`40100` / `40300` / `50000`。
- **关联表**：`learning_goal`、`learning_profile`（读取画像作为上下文）。
- **备注**：返回草稿，不自动保存；用户确认后调 Go `POST /api/private/learning/plans` + `POST /api/private/learning/plans/:planId/tasks` 保存。

#### GET /chat/history/:conversation_id

- **作用**：获取对话历史。
- **鉴权**：Bearer Token（owner role）。
- **请求参数**：path `conversation_id`。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "role": "user",
      "content": "帮我生成一个学习计划",
      "createdAt": "2026-06-07T10:00:00Z"
    },
    {
      "id": 2,
      "role": "assistant",
      "content": "好的，让我先看一下你的学习画像...",
      "toolCalls": [{"name": "get_learning_profile", "args": {}, "id": "call_xxx"}],
      "createdAt": "2026-06-07T10:00:05Z"
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`agent_message`。

### Go 后端接口（代理 + 对话管理）

#### POST /api/private/learning/plans/generate（改造）

- **作用**：代理调用 Python `/generate/plan`，替换现有 mock 实现。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：同 Python `/generate/plan`。
- **成功响应 data**：同 Python `/generate/plan`。
- **错误码**：同 Python `/generate/plan`（代理透传）。
- **备注**：Go 后端不处理 LLM 调用，仅做代理。

#### GET /api/private/agent/conversations

- **作用**：获取用户的对话列表。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "title": "React 学习计划",
      "status": "active",
      "createdAt": "2026-06-07T10:00:00Z",
      "updatedAt": "2026-06-07T10:30:00Z"
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`agent_conversation`。
- **备注**：按 `updated_at DESC` 返回。

#### GET /api/private/agent/conversations/:id/history

- **作用**：通过 Go 后端代理获取指定对话历史，供前端历史回放使用。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | id | int | 是 | path，对话 ID |
  | limit | int | 否 | query，默认 100，最大 100 |
  | before_id | int | 否 | query，只返回该消息 ID 之前的更早消息 |
- **成功响应 data**：
  ```json
  {
    "messages": [
      {
        "id": 1,
        "role": "user",
        "content": "帮我生成一个学习计划",
        "toolCalls": null,
        "createdAt": "2026-06-07T10:00:00Z"
      }
    ],
    "hasMore": false,
    "nextBeforeId": 1
  }
  ```
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50200` / `50000`。
- **关联表**：`agent_conversation`、`agent_message`。
- **备注**：Go 先校验对话归属，再透传到 Python `/api/chat/history/:conversation_id`，避免前端历史回放直接跨域访问 `localhost:8000`。

#### DELETE /api/private/agent/conversations/:id

- **作用**：删除对话（物理删除）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`agent_conversation`、`agent_message`（级联删除）。
- **备注**：删除对话时同时删除关联的所有消息。

---

## 待冻结接口（Stage 6 / FB-4：portfolio_project）

> 状态：✅ 已冻结于 2026-06-02。下列接口允许进入 Gate D 编码。

### 公开读接口

#### GET /api/public/projects

- **作用**：获取公开项目列表。
- **鉴权**：公开。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "slug": "cream-design",
      "title": "Cream-Design 组件库",
      "shortDescription": "从零构建的 React 组件库...",
      "technologies": ["React 19", "TypeScript", "Rollup"],
      "githubUrl": "https://github.com/...",
      "demoUrl": "",
      "featuredImage": "/images/cream-design-1.png",
      "gallery": ["/images/cream-design-1.png", "/images/cream-design-2.png"],
      "publishedAt": "2025-01-15",
      "featured": true,
      "sortOrder": 1
    }
  ]
  ```
- **错误码**：`50000` DB 异常。
- **关联表**：`portfolio_project`。
- **备注**：仅返回 `is_public=1`；按 `sort_order ASC, id ASC` 排序；不分页。列表不返回 longDescription/problem/solution/challenges/results（体积控制）。

#### GET /api/public/projects/:slug

- **作用**：获取单个项目详情（含完整描述字段）。
- **鉴权**：公开。
- **请求参数**：path `slug`。
- **成功响应 data**：
  ```json
  {
    "id": 1,
    "slug": "cream-design",
    "title": "Cream-Design 组件库",
    "shortDescription": "...",
    "longDescription": "详细介绍...",
    "problem": "...",
    "solution": "...",
    "challenges": "...",
    "results": "...",
    "technologies": ["React 19", "TypeScript"],
    "githubUrl": "https://...",
    "demoUrl": "",
    "featuredImage": "/images/cream-design-1.png",
    "gallery": ["/images/cream-design-1.png"],
    "publishedAt": "2025-01-15",
    "featured": true,
    "sortOrder": 1
  }
  ```
- **错误码**：`40400` slug 对应项目不存在或非公开；`50000` DB 异常。
- **关联表**：`portfolio_project`。
- **备注**：仅返回 `is_public=1` 的记录，非公开项目返回 40400。

### Owner 写接口

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。

#### GET /api/admin/projects

- **作用**：获取全部项目列表（含非公开项）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：数组，在公开列表基础上额外含 `isPublic`、`longDescription` 等全字段。
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`portfolio_project`。
- **备注**：按 `sort_order ASC, id ASC` 全量返回。

#### POST /api/admin/projects

- **作用**：新增项目。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | slug             | string   | 是 | URL 友好标识，<=128 字，仅 `[a-z0-9-]` |
  | title            | string   | 是 | <=255 字 |
  | shortDescription | string   | 否 | <=512 字 |
  | longDescription  | string   | 否 | 无限制 |
  | problem          | string   | 否 | 无限制 |
  | solution         | string   | 否 | 无限制 |
  | challenges       | string   | 否 | 无限制 |
  | results          | string   | 否 | 无限制 |
  | technologies     | string[] | 否 | 技术栈数组，默认 [] |
  | githubUrl        | string   | 否 | <=512 字 |
  | demoUrl          | string   | 否 | <=512 字 |
  | featuredImage    | string   | 否 | <=512 字 |
  | gallery          | string[] | 否 | 图库数组，默认 [] |
  | publishedAt      | string   | 否 | ISO date `YYYY-MM-DD` |
  | featured         | bool     | 否 | 默认 false |
  | isPublic         | bool     | 否 | 默认 true |
  | sortOrder        | int      | 否 | 默认 0 |
- **成功响应 data**：新增后的完整 project 对象。
- **错误码**：`40001` 校验失败（slug/title 缺失或格式不合法）；`40100` / `40300` / `50000`。
- **关联表**：`portfolio_project`。
- **备注**：slug 重复返回 `40001`。

#### PUT /api/admin/projects/:id

- **作用**：更新项目。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；body 字段同 POST，全部可选（仅更新传入字段）。
- **成功响应 data**：更新后的完整 project 对象。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`portfolio_project`。
- **备注**：slug 更新时若与其他记录冲突返回 `40001`。

#### DELETE /api/admin/projects/:id

- **作用**：删除项目（软删）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`portfolio_project`。
- **备注**：GORM 软删，写入 `deleted_at`。

## 已冻结接口（Stage 12 / FB-9：私有学习知识图谱）

> 状态：✅ 已冻结于 2026-06-24。下列接口允许进入 Gate D 编码。
> 设计定位：知识图谱是 Learning Coach 的统一上下文层和关系层，不替代 `learning_goal`、`learning_plan`、`learning_task`、`public_skill`、`portfolio_project` 等业务真源表。

### 真源与同步规则

- **业务真源表**：
  - `learning_goal`：目标主数据真源。
  - `learning_plan` / `learning_task` / `learning_progress`：学习执行主数据真源。
  - `public_skill`：技能展示与部分能力证据真源。
  - `portfolio_project`：项目证据真源。
- **图谱上下文层**：
  - `knowledge_node` / `knowledge_edge` 只承担统一关系表达、Agent 检索和解释，不作为原业务数据的唯一真源。
- **初始化与同步原则**：
  - 初始化通过 `slug` + `metadata.source` + `metadata.sourceId` 幂等 upsert 节点和关系。
  - 初始化只新增或更新系统生成节点/关系，不删除用户手工维护的数据。
  - AI 第一版只读图谱，不直接写入节点和关系。
  - `initialize` 是全量初始化/补齐入口，主要用于开发、迁移和高级调试。
  - Day 10 起新增目标级 `sync` 与 `integrity`：`sync` 负责把某个学习目标下的计划、任务、已确认薄弱点和资料补齐到图谱；`integrity` 负责解释当前目标图谱是否可被 AI Coach 使用。
  - `plan_update` 建议被用户确认后，后端必须自动同步该目标的计划任务和资料图谱，避免“计划已创建但目标子图为空”的状态再次出现。

### 节点管理

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。

#### GET /api/private/learning/knowledge/nodes

- **作用**：获取知识图谱节点列表。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：query 可选
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | nodeType | string | 否 | `skill/concept/project/goal/weakness/resource` |
  | status   | string | 否 | `active/archived` |
  | keyword  | string | 否 | 按 `name` 模糊过滤 |
- **成功响应 data**：
  ```json
  [
    {
      "id": 1,
      "nodeType": "skill",
      "name": "Go",
      "slug": "skill-go",
      "description": "Gin + GORM 后端能力",
      "status": "active",
      "masteryLevel": "familiar",
      "importance": 80,
      "metadata": {
        "source": "public_skill",
        "sourceId": 12
      },
      "createdAt": "2026-06-24T10:00:00Z",
      "updatedAt": "2026-06-24T10:00:00Z"
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`knowledge_node`。
- **备注**：默认按 `importance DESC, id ASC` 返回。

#### POST /api/private/learning/knowledge/nodes

- **作用**：新增知识图谱节点。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | nodeType     | string | 是 | 枚举：`skill/concept/project/goal/weakness/resource` |
  | name         | string | 是 | 1-128 字 |
  | slug         | string | 是 | 稳定标识，1-160 字，仅 `[a-z0-9-]` |
  | description  | string | 否 | 节点说明 |
  | status       | string | 否 | `active/archived`，默认 `active` |
  | masteryLevel | string | 否 | `unknown/learning/familiar/proficient`，默认 `unknown` |
  | importance   | int    | 否 | 默认 0 |
  | metadata     | object | 否 | JSON 对象 |
- **成功响应 data**：新增后的完整节点对象。
- **错误码**：`40001` 校验失败（必填字段缺失、slug 非法或重复）；`40100` / `40300` / `50000`。
- **关联表**：`knowledge_node`。
- **备注**：用户手工新增节点时，`metadata.source` 可为空。

#### PUT /api/private/learning/knowledge/nodes/:id

- **作用**：更新知识图谱节点。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后的完整节点对象。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`knowledge_node`。
- **备注**：若更新 `slug` 与同 owner 其他节点冲突，返回 `40001`。

#### DELETE /api/private/learning/knowledge/nodes/:id

- **作用**：删除知识图谱节点（软删）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 1 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`knowledge_node`、`knowledge_edge`。
- **备注**：第一版节点删除后，不强制级联物理删除 edge；实现时需同步软删关联边或在查询层过滤悬挂边。

### 关系管理

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。

#### GET /api/private/learning/knowledge/edges

- **作用**：获取知识图谱关系列表。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：query 可选
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | edgeType     | string | 否 | 指定关系类型 |
  | sourceNodeId | int    | 否 | 按源节点过滤 |
  | targetNodeId | int    | 否 | 按目标节点过滤 |
- **成功响应 data**：
  ```json
  [
    {
      "id": 10,
      "sourceNodeId": 1,
      "targetNodeId": 2,
      "edgeType": "depends_on",
      "weight": 90,
      "description": "学习 LangGraph 前先掌握 Python 基础",
      "metadata": {
        "source": "manual"
      },
      "createdAt": "2026-06-24T10:10:00Z",
      "updatedAt": "2026-06-24T10:10:00Z"
    }
  ]
  ```
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`knowledge_edge`。
- **备注**：默认按 `weight DESC, id ASC` 返回。

#### POST /api/private/learning/knowledge/edges

- **作用**：新增知识图谱关系。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | sourceNodeId | int    | 是 | 源节点 ID |
  | targetNodeId | int    | 是 | 目标节点 ID |
  | edgeType     | string | 是 | 枚举：`depends_on/contains/supports_goal/used_in_project/has_weakness/recommended_resource/next_step/proves` |
  | weight       | int    | 否 | 默认 0 |
  | description  | string | 否 | 关系说明 |
  | metadata     | object | 否 | JSON 对象 |
- **成功响应 data**：新增后的完整关系对象。
- **错误码**：`40001` 校验失败（节点不存在、source=target、边重复、edgeType 非法）；`40100` / `40300` / `50000`。
- **关联表**：`knowledge_edge`、`knowledge_node`。
- **备注**：handler 需校验 source/target 节点都属于当前 owner。

#### PUT /api/private/learning/knowledge/edges/:id

- **作用**：更新知识图谱关系。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；body 字段同 POST，全部可选。
- **成功响应 data**：更新后的完整关系对象。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`knowledge_edge`。

#### DELETE /api/private/learning/knowledge/edges/:id

- **作用**：删除知识图谱关系（软删）。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`。
- **成功响应 data**：`{ "id": 10 }`。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`knowledge_edge`。

### 初始化与 Agent 读取

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。

#### POST /api/private/learning/knowledge/initialize

- **作用**：从业务真源表初始化或补齐知识图谱节点和关系。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body，可空；若不空则允许指定来源。
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | sources       | string[] | 否 | `goals/plans/skills/projects` 的子集；默认全量 |
  | overwriteAuto | bool     | 否 | 是否覆盖系统生成节点/关系字段，默认 `true` |
- **成功响应 data**：
  ```json
  {
    "nodeSummary": {
      "created": 4,
      "updated": 7,
      "skipped": 2
    },
    "edgeSummary": {
      "created": 6,
      "updated": 3,
      "skipped": 1
    },
    "sources": ["goals", "skills", "projects"]
  }
  ```
- **错误码**：`40001` 参数非法；`40100` / `40300` / `50000`。
- **关联表**：`knowledge_node`、`knowledge_edge`、`learning_goal`、`learning_plan`、`learning_task`、`public_skill`、`portfolio_project`。
- **备注**：
  - 第一版只从 `learning_goal`、`public_skill`、`portfolio_project` 初始化为必选来源。
  - `learning_plan` / `learning_task` 仅初始化明显可映射的 `concept` / `resource` 候选，不强制全量转换。

#### GET /api/private/learning/knowledge/integrity

- **作用**：检查某个学习目标的知识图谱上下文是否完整，解释为什么 AI Coach 无法基于图谱回答差距、薄弱点、资料或 next path。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：query
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | goalId | int | 是 | 要检查的 `learning_goal.id` |
- **成功响应 data**：
  ```json
  {
    "goal": {
      "id": 13,
      "title": "秋招双线冲刺（互联网 + 央国企）",
      "graphNodeId": 193
    },
    "summary": {
      "nodeCount": 10,
      "edgeCount": 9,
      "repairableIssueCount": 2,
      "blockingIssueCount": 0
    },
    "issues": [
      {
        "type": "task_resource_text_not_synced",
        "severity": "warning",
        "message": "任务描述中存在资料文本，但尚未同步为 resource 节点和 recommended_resource 关系",
        "repairable": true,
        "evidence": {
          "goalId": 13,
          "planId": 17,
          "taskId": 61
        }
      }
    ],
    "suggestedAction": {
      "type": "sync",
      "endpoint": "/api/private/learning/knowledge/sync",
      "body": {
        "goalId": 13,
        "scope": ["plans", "weaknesses", "resources"],
        "dryRun": false
      }
    }
  }
  ```
- **错误码**：`40001` 参数非法；`40100` / `40300` / `40400` 目标不存在或不属于当前 owner；`50000`。
- **关联表**：`learning_goal`、`learning_plan`、`learning_task`、`knowledge_node`、`knowledge_edge`、`knowledge_suggestion`。
- **备注**：
  - 第一版 issue type 固定为：
    - `goal_node_missing`：当前目标没有 `goal` 图谱节点。
    - `goal_deleted_but_plan_active`：未软删除计划仍指向软删除目标。
    - `plan_task_missing_supports_goal`：当前目标有计划任务，但缺少任务节点或 `supports_goal` 边。
    - `accepted_weakness_missing_edge`：已确认 weakness 建议，但当前目标缺少 `has_weakness` 边。
    - `accepted_resource_missing_edge`：已确认 resource 建议，但当前目标缺少 `recommended_resource` 边。
    - `task_resource_text_not_synced`：任务描述存在明确资料文本，但没有 resource 节点或推荐资料边。
    - `next_path_order_mismatch`：next path 顺序与计划时间线或任务 `sortOrder` 不一致。
    - `orphan_goal_edges`：图谱边仍指向软删除或不存在目标节点。
  - `severity` 枚举为 `error/warning/info`；`repairable=true` 表示可由 `sync` 自动修复。
  - 该接口只读，不写任何表。

#### POST /api/private/learning/knowledge/sync

- **作用**：按目标幂等同步知识图谱，把当前目标相关的计划任务、已确认薄弱点和资料补齐到 `knowledge_node` / `knowledge_edge`。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | goalId | int | 是 | 要同步的 `learning_goal.id` |
  | scope | string[] | 否 | `plans/weaknesses/resources` 的子集；默认全量 |
  | dryRun | bool | 否 | 默认 `false`；为 `true` 时只返回预览，不写库 |
- **成功响应 data**：
  ```json
  {
    "goalId": 13,
    "dryRun": false,
    "nodeSummary": {
      "created": 3,
      "updated": 6,
      "skipped": 4
    },
    "edgeSummary": {
      "created": 4,
      "updated": 7,
      "skipped": 5
    },
    "issuesBefore": [
      { "type": "task_resource_text_not_synced", "severity": "warning", "repairable": true }
    ],
    "issuesAfter": [],
    "actions": [
      {
        "action": "create_node",
        "nodeType": "resource",
        "slug": "resource-task-61-a1b2c3d4",
        "source": "learning_task_resource",
        "sourceId": 61
      }
    ]
  }
  ```
- **错误码**：`40001` 参数非法；`40100` / `40300` / `40400` 目标不存在或不属于当前 owner；`50000`。
- **关联表**：`learning_goal`、`learning_plan`、`learning_task`、`knowledge_node`、`knowledge_edge`、`knowledge_suggestion`。
- **备注**：
  - 必须幂等：重复调用不得创建重复节点或重复边。
  - `plans` scope：upsert 目标节点、计划任务节点，并补齐 `taskNode -> goalNode` 的 `supports_goal`。
  - `resources` scope：从任务描述中明确的 `资料：` / `参考资料：` / `资源：` / `recommendedResources:` 片段提取资料，upsert `resource` 节点，并补齐 `taskNode -> resourceNode` 与 `resourceNode -> goalNode` 的 `recommended_resource`。
  - `weaknesses` scope：只同步已确认的 weakness 建议或已存在且可归属当前目标的 weakness 节点，不从 `learning_profile.weaknessSummary` 文本直接猜测薄弱点。
  - `dryRun=true` 时不得写库；`actions` 只作为调试预览。
  - 对软删除目标返回 `40400`，不创建新图谱关系。

#### GET /api/private/learning/knowledge/summary

- **作用**：获取知识图谱整体摘要，供管理页概览和 Agent 工具读取。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应 data**：
  ```json
  {
    "nodeCount": 18,
    "edgeCount": 26,
    "goalCount": 4,
    "weaknessCount": 3,
    "resourceCount": 5,
    "coverage": {
      "goalsLinked": 3,
      "skillsLinked": 7,
      "projectsLinked": 4
    }
  }
  ```
- **错误码**：`40100` / `40300` / `50000`。
- **关联表**：`knowledge_node`、`knowledge_edge`。

#### GET /api/private/learning/knowledge/goals/:goalId/graph

- **作用**：获取某个学习目标的一跳相关子图，供 AI 使用预览和 Agent 工具读取。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `goalId`。
- **成功响应 data**：
  ```json
  {
    "goal": {
      "id": 21,
      "title": "成为 AI Agent 应用工程师"
    },
    "nodes": [
      { "id": 101, "nodeType": "goal", "name": "AI Agent 应用工程师" },
      { "id": 102, "nodeType": "skill", "name": "Python" },
      { "id": 103, "nodeType": "project", "name": "personal-profile" }
    ],
    "edges": [
      { "id": 201, "sourceNodeId": 102, "targetNodeId": 101, "edgeType": "supports_goal", "weight": 90 },
      { "id": 202, "sourceNodeId": 103, "targetNodeId": 102, "edgeType": "proves", "weight": 70 }
    ],
    "missingSignals": [
      "该目标尚未关联 recommended_resource"
    ]
  }
  ```
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_goal`、`knowledge_node`、`knowledge_edge`。
- **备注**：第一版只返回一跳关系，不展开递归子图。

#### GET /api/private/learning/knowledge/goals/:goalId/next-path

- **作用**：获取某个学习目标的下一步学习路径建议，供 AI 使用预览和 Agent 工具读取。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `goalId`。
- **成功响应 data**：
  ```json
  {
    "goal": {
      "id": 21,
      "title": "成为 AI Agent 应用工程师"
    },
    "steps": [
      {
        "nodeId": 102,
        "name": "Python",
        "nodeType": "skill",
        "source": "learning_task",
        "planId": 17,
        "taskId": 61,
        "planStartDate": "2026-07-01",
        "taskSortOrder": 1,
        "status": "pending",
        "reason": "该技能通过 supports_goal 直接支撑目标，且存在薄弱点关联",
        "relatedWeaknesses": ["后端 API 基础薄弱"],
        "recommendedResources": ["FastAPI 官方教程"]
      }
    ]
  }
  ```
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`learning_goal`、`knowledge_node`、`knowledge_edge`。
- **备注**：
  - Day 10 起，若 step 来源为 `learning_task` 同步节点，排序优先级为：未完成任务优先、当前日期所在计划或更早未完成计划优先、`learning_plan.start_date ASC`、`learning_task.sort_order ASC`、`learning_task.due_date ASC`、图谱边 `weight DESC`、节点 `importance DESC`、`node.id ASC`。
  - 若节点不是由 `learning_task` 同步而来，则回退到原有图谱规则：`next_step`、`has_weakness`、`recommended_resource`、`weight`、`importance`。
  - 响应中的 `source/planId/taskId/planStartDate/taskSortOrder/status` 用于让 AI Coach 解释排序依据；字段无法从 metadata 解析时可为 `null` 或省略。
  - 不做复杂图算法。

### AI 上下文建议确认流

> 共同要求：Bearer Token + role=owner，否则返回 `40100` / `40300`。
> 核心约束：AI / Agent 只能创建 `pending` 建议，不能直接写入 `knowledge_node` / `knowledge_edge`。只有用户调用 accept 后，Go 后端才允许把建议转换为正式上下文。
> 语义分流：建议必须按写入目标拆分，分类优先级为计划 > 目标 > 画像。出现明确时间、频率、周次或任务列表时必须优先生成 `plan_update`；结果导向、职业方向、阶段目标生成 `goal_update`；只有稳定长期特征才允许进入 `context_update/profile_update`。禁止把具体月份计划、周计划、任务列表或短期频率写入 `learningPreference`。

#### GET /api/private/learning/knowledge/suggestions

- **作用**：查询 AI Coach 提出的上下文待确认建议。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：query 可选
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | status | string | 否 | `pending/accepted/rejected/expired`，默认 `pending` |
  | suggestionType | string | 否 | `weakness/resource/context_update/edge/goal_update/plan_update` |
  | goalId | int | 否 | 按学习目标过滤 |
  | conversationId | int | 否 | 按来源对话过滤 |
  | reviewId | int | 否 | 按来源面试复盘过滤（Stage 13） |
- **成功响应 data**：
  ```json
  [
    {
      "id": 301,
      "suggestionType": "weakness",
      "status": "pending",
      "goalId": 21,
      "sourceConversationId": 88,
      "sourceMessageId": 991,
      "sourceInterviewReviewId": null,
      "title": "你可能卡在 Graph-RAG 的评估方式",
      "description": "AI 根据刚才的对话判断，你对如何验证 Graph-RAG 效果还缺少明确方法。",
      "payload": {
        "targetNode": {
          "type": "weakness",
          "name": "Graph-RAG 效果评估不清楚"
        },
        "edge": {
          "type": "has_weakness",
          "goalId": 21
        }
      },
      "reason": "用户连续追问如何验收 Graph-RAG，但没有已有验证指标。",
      "createdAt": "2026-07-04T12:00:00Z",
      "updatedAt": "2026-07-04T12:00:00Z",
      "resolvedAt": null
    }
  ]
  ```
- **错误码**：`40001` 参数非法；`40100` / `40300` / `50000`。
- **关联表**：`knowledge_suggestion`。
- **备注**：默认按 `created_at DESC, id DESC` 返回；第一版可不分页，若数量增长再补分页。

#### POST /api/private/learning/knowledge/suggestions

- **作用**：创建 AI 上下文待确认建议。该接口面向 AI Coach / Agent 工具和前端建议草稿，不会写入正式图谱。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | suggestionType | string | 是 | `weakness/resource/context_update/edge/goal_update/plan_update` |
  | goalId | int | 否 | 关联学习目标 |
  | sourceConversationId | int | 否 | 来源对话 ID |
  | sourceMessageId | int | 否 | 来源消息 ID |
  | sourceInterviewReviewId | int | 否 | 来源面试复盘 ID（Stage 13） |
  | title | string | 是 | 1-128 字，用户可读标题 |
  | description | string | 否 | 用户可读说明 |
  | payload | object | 是 | 确认后要写入的结构化内容 |
  | reason | string | 否 | AI 给出建议的依据 |
- **成功响应 data**：
  ```json
  {
    "id": 301,
    "suggestionType": "weakness",
    "status": "pending",
    "goalId": 21,
    "title": "你可能卡在 Graph-RAG 的评估方式",
    "description": "AI 根据刚才的对话判断，你对如何验证 Graph-RAG 效果还缺少明确方法。",
    "payload": {
      "targetNode": {
        "type": "weakness",
        "name": "Graph-RAG 效果评估不清楚"
      }
    },
    "reason": "用户连续追问如何验收 Graph-RAG，但没有已有验证指标。",
    "createdAt": "2026-07-04T12:00:00Z",
    "updatedAt": "2026-07-04T12:00:00Z",
    "resolvedAt": null
  }
  ```
- **错误码**：`40001` 校验失败（类型非法、标题为空、payload 为空、重复建议）；`40100` / `40300` / `50000`。
- **关联表**：`knowledge_suggestion`、可选校验 `learning_goal`、`agent_conversation`、`agent_message`。
- **备注**：
  - 服务端必须根据规范化后的 `owner_id + goal_id + suggestion_type + payload` 计算 `dedupe_key`，不信任客户端传入 dedupe 值。
  - 若相同 `dedupe_key` 已存在，第一版固定返回 `40001`，避免前端误以为创建成功。
  - Agent 工具只能调用该接口创建 `pending` 建议，不得调用节点/关系写接口。
  - 同一次对话允许创建多条 pending 建议。例如用户表达“秋招后端岗冲刺 + 7 月每周安排”时，应拆成一条 `goal_update` 和一条 `plan_update`，不能用单个 `context_update` 兜底。
  - `context_update` 第一版只支持学习画像更新建议，payload 必须符合：
    ```json
    {
      "target": "learning_profile",
      "updateType": "profile_update",
      "patch": {
        "learningPreference": "项目驱动实战、面试导向",
        "skillSummary": "React + Go + LangGraph 项目实践"
      }
    }
    ```
  - `patch` 只允许包含 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`；不允许任意字段、任意长期记忆或整条画像替换。
  - `goal_update` payload 必须符合：
    ```json
    {
      "target": "learning_goal",
      "updateType": "goal_update",
      "goal": {
        "title": "秋招后端岗冲刺",
        "description": "Go 主学，Java 辅学，结合实习代码阅读补齐工程能力",
        "goalType": "interview",
        "priority": 1,
        "deadline": "2026-09-01",
        "status": "active"
      }
    }
    ```
  - `goal` 只允许包含 `title`、`description`、`goalType`、`priority`、`deadline`、`status`；若请求字段 `goalId` 有值，accept 更新该目标，否则创建新目标。目标进度不再落库，由绑定学习计划状态聚合目标状态。
  - `plan_update` payload 必须符合：
    ```json
    {
      "target": "learning_plan",
      "updateType": "plan_update",
      "plan": {
        "goalId": 21,
        "title": "2026 年 7 月秋招学习计划",
        "description": "周中每天 2h，实习间隙读 Java 代码",
        "source": "ai_generated",
        "status": "draft",
        "startDate": "2026-07-01",
        "endDate": "2026-07-31"
      },
      "tasks": [
        { "title": "W1 Go 并发", "taskType": "learning", "estimatedMinutes": 600, "sortOrder": 1 },
        { "title": "W2 MySQL", "taskType": "learning", "estimatedMinutes": 600, "sortOrder": 2 },
        { "title": "W3 Agent", "taskType": "learning", "estimatedMinutes": 600, "sortOrder": 3 },
        { "title": "W4 后端实战整合", "taskType": "practice", "estimatedMinutes": 600, "sortOrder": 4 }
      ]
    }
    ```
  - `plan` 只允许包含 `goalId`、`title`、`description`、`source`、`status`、`startDate`、`endDate`；`tasks` 只允许包含 `title`、`description`、`taskType`、`status`、`priority`、`estimatedMinutes`、`dueDate`、`sortOrder`。`tasks` 可为空；非空时 accept 创建关联 `learning_task`。

#### POST /api/private/learning/knowledge/suggestions/:id/accept

- **作用**：用户确认 AI 建议，并由后端将建议转换为正式上下文。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；JSON Body 可选
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | editedPayload | object | 否 | 用户编辑后的结构化内容；不传则使用原 `payload` |
  | note | string | 否 | 用户确认备注 |
- **成功响应 data**：
  ```json
  {
    "id": 301,
    "status": "accepted",
    "resolvedAt": "2026-07-04T12:10:00Z",
    "applied": {
      "nodes": [
        { "id": 401, "nodeType": "weakness", "name": "Graph-RAG 效果评估不清楚" }
      ],
      "edges": [
        { "id": 501, "edgeType": "has_weakness", "sourceNodeId": 101, "targetNodeId": 401 }
      ],
      "profileUpdates": [],
      "goal": null,
      "plan": null,
      "tasks": [],
      "sync": null
    }
  }
  ```
- **错误码**：`40001` 建议状态不是 `pending`、payload 非法或转换失败；`40100` / `40300` / `40400` / `50000`。
- **关联表**：`knowledge_suggestion`、`knowledge_node`、`knowledge_edge`、`learning_profile`、`learning_goal`、`learning_plan`、`learning_task`。
- **备注**：
  - accept 必须在事务中执行：读取 pending 建议、应用 `editedPayload`、写正式上下文、更新建议状态。
  - `weakness` / `resource` 第一版转换为节点 + 目标关系。
  - `context_update` 第一版只支持 `target=learning_profile` 且 `updateType=profile_update`；后端必须校验白名单字段后 patch/merge 到当前 `learning_profile`。
  - 学习画像白名单字段为 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`。未出现在 patch 中的字段保持不变。
  - `context_update` 的其他 target / updateType / 非白名单字段仍返回 `40001`，避免任意长期记忆或任意画像字段落库。
  - `goal_update` 只支持 `target=learning_goal` 且 `updateType=goal_update`；后端必须校验字段白名单和当前 owner 目标归属。若建议带 `goalId` 则更新已有目标，否则创建新目标。
  - `plan_update` 只支持 `target=learning_plan` 且 `updateType=plan_update`；后端必须校验字段白名单、`goalId` 归属、目标未软删除和任务字段。确认后创建或更新学习计划，并可创建关联任务。
  - `plan_update` 确认成功后必须同步当前目标图谱，至少执行 `plans` 与 `resources` scope，补齐任务节点、`supports_goal`、任务描述资料节点和 `recommended_resource` 边。
  - `plan_update` 的 accept 响应中，`applied.sync` 应返回同步统计，结构与 `POST /api/private/learning/knowledge/sync` 的核心统计一致；非 `plan_update` 建议可返回 `null`。
  - 推荐实现将 `plan_update` 写入与图谱同步放在同一事务内；若实现选择事务后同步，同步失败必须在 accept 响应中返回明确 `syncWarning`，并可被 `integrity` 检测出来，不能静默遗漏。
  - 前端展示类型文案：`goal_update` 为“更新学习目标”，`plan_update` 为“新增学习计划”，`context_update/profile_update` 为“更新学习画像”。
  - `edge` 第一版只允许连接当前 owner 已存在节点，不自动创建未知节点。

#### POST /api/private/learning/knowledge/suggestions/:id/reject

- **作用**：用户忽略或拒绝 AI 建议，保留拒绝状态以避免重复推荐。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：path `id`；JSON Body 可选
  | 字段 | 类型 | 必填 | 说明 |
  |------|------|------|------|
  | reason | string | 否 | 用户拒绝原因或备注 |
- **成功响应 data**：
  ```json
  {
    "id": 301,
    "status": "rejected",
    "resolvedAt": "2026-07-04T12:12:00Z"
  }
  ```
- **错误码**：`40001` 建议状态不是 `pending`；`40100` / `40300` / `40400` / `50000`。
- **关联表**：`knowledge_suggestion`。
- **备注**：reject 不删除记录，不写正式上下文；相同 `dedupe_key` 后续不得再次创建 pending 建议，除非用户主动清理或重新打开建议。

## 已冻结接口（Stage 13 / FB-10）

> 状态：✅ 已重冻于 2026-07-20；Gate C 已由用户确认，后续业务代码必须以本节新契约为准。
> 共同要求：Bearer Token + role=owner；所有 review/question/citation 查询必须附带当前 `owner_id`。
> 设计源：`docs/superpowers/specs/2026-07-14-interview-review-notion-knowledge-design.md`。

### Stage 13 契约重冻（2026-07-20）

本节替换 2026-07-14 旧契约中的“每次复盘上传简历”和“禁止数值评分”约束。以下接口和字段是后续业务代码唯一依据；重冻前的旧字段只保留在变更历史中，不得继续新增实现。

- 问答材料支持 `.txt`、`.md`、`.docx` 和可复制文字 `.pdf`；允许完全自由文本，由 Agent 识别问题与回答，用户校正后才能分析。
- 简历是独立的当前用户资源，不属于复盘材料上传字段；只接受 PDF，最大 20 MB，文件头必须包含 `%PDF-`，按 `owner_id` 保存和替换。
- 简历由 `pypdf` 提取，按约 1000 字符切块并保留约 150 字符重叠，写入 SQLite `memory_vectors` 的 `source_type=resume_chunk`；复盘按题检索 chunk，不发送整份简历。
- 分析使用持久化 session、异步任务和轮询；Agent 只返回结构化 JSON，Go 负责 owner 隔离、幂等、状态机、事务和 pending action 确认。
- 第一版不引入 LangGraph，不做音频、语音转写、双人/单人模式、实时 Copilot、模拟面试或自动追问。

### 当前简历

#### PUT /api/private/learning/resume

- **作用**：替换当前 owner 的简历并异步重建简历向量。
- **鉴权**：Bearer Token + owner role。
- **Content-Type**：`multipart/form-data`。
- **请求字段**：`resume`，必填，唯一文件字段。
- **校验**：扩展名必须为 `.pdf`；大小不超过 `20 MB`；MIME 仅作辅助判断；文件头前五个字节必须为 `%PDF-`；文件内容必须能被 `pypdf` 提取出非空文本。
- **替换事务**：服务端先锁定当前 owner 的简历，删除旧文件和 `source_type=resume_chunk` 向量，再保存新文件并开始提取/分块/embedding；失败时不得留下可被检索的半成品。
- **成功响应**：HTTP 202，返回 `{ "id": 8, "status": "processing", "version": 3 }`；前端通过 GET 轮询 `processing/ready/failed`。
- **错误码**：`40001`（扩展名、大小、文件头、PDF 解析或空文本失败）/ `40100` / `40300` / `50000`。

#### GET /api/private/learning/resume

- **作用**：查询当前 owner 的简历元数据和向量处理状态，不返回简历全文或 embedding。
- **成功响应 data**：`null`（尚未上传）或 `{ "id": 8, "version": 3, "filename": "resume.pdf", "sizeBytes": 123456, "status": "ready", "chunkCount": 12, "updatedAt": "2026-07-20T12:00:00Z" }`。
- **错误码**：`40100` / `40300` / `50000`。

### 通用复盘 DTO

```json
{
  "id": 41,
  "title": "字节跳动后端二面复盘",
  "company": "字节跳动",
  "position": "后端开发",
  "interviewRound": "二面",
  "interviewDate": "2026-07-14",
  "status": "completed",
  "failureStage": null,
  "failureMessage": null,
  "jdSummary": "负责高并发服务与消息系统建设",
  "resumeSummary": {
    "targetRole": "后端开发",
    "skills": ["Go", "MySQL", "Kafka"],
    "experiences": [
      { "organization": "示例公司", "role": "后端实习生", "highlights": ["参与消息平台建设"] }
    ],
    "projects": [
      { "name": "消息平台重构", "role": "核心开发", "highlights": ["补充幂等与失败补偿"] }
    ]
  },
  "knowledgeStatus": "fresh",
  "knowledgeSnapshotAt": "2026-07-14T16:00:00+08:00",
  "analysisVersion": "interview-review-v1",
  "report": {
    "averageScore": 6.5,
    "overallSummary": "项目背景扎实，但技术取舍依据表达不足。",
    "expressionHabits": ["先讲结论，较少说明验证过程"],
    "thinkingStrengths": ["能够连接业务场景与技术方案"],
    "thinkingWeaknesses": ["失败边界和指标意识不足"],
    "historicalProgress": ["相比上次更能说明技术取舍"],
    "persistentProblems": ["仍缺少可验证的失败处理细节"],
    "newFindings": ["开始主动说明幂等边界"],
    "findings": [
      {
        "fingerprint": "validation-and-failure-boundary",
        "title": "工程方案验证与失败边界仍不完整",
        "observation": "回答能描述方案，但没有说明如何验证稳定性和处理失败场景。",
        "evidenceQuestionIds": [501],
        "evidenceCitationKeys": ["answer:question:501"],
        "status": "candidate",
        "score": 5,
        "scoreRationale": "大方向正确，但没有说明幂等键生命周期和失败补偿。",
        "answerEvidence": "通过业务唯一键做幂等。",
        "understanding": "理解基本正确，但回答停留在概念层。",
        "strengths": ["能指出业务唯一键"],
        "weaknesses": ["没有说明去重窗口"],
        "improvementAdvice": ["补充键的生命周期、异常补偿和验证方式"],
        "missingKeyPoints": ["去重窗口", "失败补偿"]
      }
    ],
    "strengths": [
      { "title": "真实项目证据充分", "description": "能够连接业务场景与技术方案。", "citationIds": [901] }
    ],
    "risks": [
      { "title": "故障补偿边界不清晰", "description": "遗漏幂等键生命周期。", "citationIds": [902, 903] }
    ],
    "actionSuggestionIds": [301, 302]
  },
  "questions": [
    {
      "id": 501,
      "sortOrder": 1,
      "question": "如何处理消息重复消费？",
      "answer": "通过业务唯一键做幂等。",
      "analysis": {
        "score": 5,
        "scoreRationale": "大方向正确但回答较浅，缺少生命周期和失败补偿。",
        "answerEvidence": ["通过业务唯一键做幂等。"],
        "understanding": "理解基本正确，但未覆盖完整边界。",
        "summary": "方向正确，但缺少生命周期和失败补偿。",
        "findings": ["没有说明唯一键保存周期"],
        "improvementFramework": ["先说明重复来源", "再说明幂等边界", "最后说明补偿与验证"],
        "keyPoints": ["幂等键", "去重窗口", "失败补偿"],
        "evidenceCitationIds": [902, 903],
        "personalEvidenceStatus": "supported"
      },
      "referenceAnswer": null,
      "referenceAnswerGeneratedAt": null,
      "citations": [
        {
          "id": 902,
          "sourceType": "answer",
          "sourceTitle": "本次回答",
          "sourceUrl": null
        },
        {
          "id": 903,
          "sourceType": "notion",
          "sourceTitle": "消息平台重构",
          "sourceUrl": "https://www.notion.so/example"
        }
      ]
    }
  ],
  "suggestions": [],
  "createdAt": "2026-07-14T15:30:00+08:00",
  "updatedAt": "2026-07-14T16:01:00+08:00"
}
```

- `status`：`draft/parsing/ready/analyzing/completed/failed`。
- `failureStage`：`parse/analysis/null`。
- `knowledgeStatus`：`not_used/fresh/cached/unavailable`。
- `sourceType`：`answer/resume/notion/ai_general`。
- `personalEvidenceStatus`：`supported/conflict/missing`。
- `questionType`：`project_experience/internship_experience/general_technical/mixed`。
- `questionTypeSource`：`model/user`；首次识别使用 `model`，用户修改后使用 `user`。
- `retrievalStatus`：`hit/no_match/unavailable`；它只表示检索结果，不代表个人证据最终被采用。
- `evidenceUsage`：`used/discarded/not_applicable`；普通八股即使检索命中，也必须是 `discarded`。
- `score` 为 0-10 数字；固定锚点为 `0=完全跑偏`、`3=有印象但理解有误`、`5=大方向对但浅`、`7=理解正确且有自己思考`、`10=深入透彻`。中间分数必须附插值理由。
- 每道题必须返回 `score`、`scoreRationale`、`answerEvidence`、`understanding`、`strengths`、`weaknesses`、`improvementAdvice`、`missingKeyPoints`。
- 整体报告必须返回 `averageScore`、`overallSummary`、`expressionHabits`、`thinkingStrengths`、`thinkingWeaknesses`、`historicalProgress`、`persistentProblems`、`newFindings`。

### GET /api/private/learning/interview-reviews

- **作用**：分页查询 owner 的面试复盘历史。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：
  | 字段 | 类型 | 必填 | 说明 |
  | --- | --- | --- | --- |
  | page | int | 否 | 默认 1，最小 1 |
  | pageSize | int | 否 | 默认 20，范围 1-50 |
  | status | string | 否 | 复盘状态 |
  | keyword | string | 否 | 匹配 title/company/position |
- **成功响应 data**：
  ```json
  {
    "items": [
      {
        "id": 41,
        "title": "字节跳动后端二面复盘",
        "company": "字节跳动",
        "position": "后端开发",
        "interviewRound": "二面",
        "interviewDate": "2026-07-14",
        "status": "completed",
        "knowledgeStatus": "fresh",
        "questionCount": 6,
        "pendingActionCount": 2,
        "updatedAt": "2026-07-14T16:01:00+08:00"
      }
    ],
    "page": 1,
    "pageSize": 20,
    "total": 1
  }
  ```
- **错误码**：`40001` / `40100` / `40300` / `50000`。
- **关联表**：`interview_review`、`interview_review_question`、`interview_review_action`。

### POST /api/private/learning/interview-reviews

- **作用**：创建一条 metadata 草稿；原始 JD 不在此接口持久化。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  ```json
  {
    "title": "字节跳动后端二面复盘",
    "company": "字节跳动",
    "position": "后端开发",
    "interviewRound": "二面",
    "interviewDate": "2026-07-14"
  }
  ```
- **字段约束**：`title` 必填 1-128 字；其他字符串分别不超过 128/64 字；`interviewDate` 可空。
- **成功响应 data**：复盘 DTO 基础字段，`status=draft`，questions/report 为空。
- **错误码**：`40001` / `40100` / `40300` / `50000`。
- **关联表**：`interview_review`。

### POST /api/private/learning/interview-reviews/:id/materials/parse

- **作用**：上传并解析问答文档和可选 JD；简历不在本接口上传，解析成功后保存结构化草稿并删除问答原文件。
- **鉴权**：Bearer Token + owner role。
- **Content-Type**：`multipart/form-data`（Stage 13 对全局 JSON 约定的唯一例外）。
- **请求字段**：
  | 字段 | 类型 | 必填 | 说明 |
  | --- | --- | --- | --- |
  | qaDocument | file | 是 | `.pdf/.docx/.md/.txt`，最大 10 MB；PDF 仅支持可复制文字 |
  | jdText | string | 否 | 最大 50,000 字，仅用于生成 `jdSummary`，原文不落库 |
- **成功响应 data**：
  ```json
  {
    "id": 41,
    "status": "ready",
    "jdSummary": "负责高并发服务与消息系统建设",
    "resumeSummary": { "skills": ["Go", "MySQL"], "experiences": [], "projects": [] },
    "questions": [
      { "id": 501, "sortOrder": 1, "question": "如何处理消息重复消费？", "answer": "通过业务唯一键做幂等。", "questionType": "general_technical", "questionTypeSource": "model" }
    ]
  }
 ```
- **简历边界**：解析返回的 `resumeSummary` 只允许来自当前 `resume_document` 的摘要快照；本接口不得从 multipart 读取简历文件。
- **状态语义**：进入时改为 `parsing`；成功为 `ready`；失败为 `failed` + `failureStage=parse`。无论成功、失败或超时，问答临时文件都必须删除。
- **错误码**：`40001`（格式、大小、MIME/签名、PDF 无可提取文字、空文档、无有效问答）；`40100` / `40300` / `40400` / `50000`。
- **备注**：解析失败无法调用 retry 恢复，用户必须重新调用本接口上传文件。

### PUT /api/private/learning/interview-reviews/:id/draft

- **作用**：保存用户校正后的 metadata、问答、JD 摘要和简历摘要。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：JSON Body
  ```json
  {
    "title": "字节跳动后端二面复盘",
    "company": "字节跳动",
    "position": "后端开发",
    "interviewRound": "二面",
    "interviewDate": "2026-07-14",
    "jdSummary": "负责高并发服务与消息系统建设",
    "resumeSummary": { "skills": ["Go", "MySQL"], "experiences": [], "projects": [] },
    "questions": [
      { "id": 501, "sortOrder": 1, "question": "如何处理消息重复消费？", "answer": "通过业务唯一键做幂等。", "questionType": "general_technical", "questionTypeSource": "model" }
    ]
  }
  ```
- **约束**：至少一组非空 question + answer；仅允许 `draft/ready/failed(parse)` 保存；保存成功统一变为 `ready` 并清空 parse failure。
- **成功响应 data**：复盘 DTO（report/analysis 仍为空）。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：`interview_review`、`interview_review_question`。

### POST /api/private/learning/interview-reviews/:id/analyze

- **作用**：异步开始结构化复盘分析。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无。
- **成功响应**：HTTP 202，data：
  ```json
  { "id": 41, "status": "analyzing" }
  ```
- **前置条件**：当前状态必须为 `ready`；至少一组有效问答。
- **幂等**：状态已经是 `analyzing` 时返回当前状态，不重复创建任务；`completed` 返回 `40001`，第一版不支持 regenerate。
- **处理要求**：分析自动检索私有 Notion 索引，校验 citation allowlist，持久化 report/questions/citations/findings，并创建 pending `interview_review_action` goal/plan 行动；不创建或同步知识图谱节点和关系。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。

### GET /api/private/learning/interview-reviews/:id

- **作用**：获取复盘草稿、分析状态、完整报告、逐题引用和来源建议。
- **鉴权**：Bearer Token + owner role。
- **成功响应 data**：通用复盘 DTO。
- **轮询**：前端在 `parsing/analyzing` 时可每 2 秒调用，页面失焦后停止；第一版不新增 SSE。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：三张 review 表、`interview_review_action`。

### POST /api/private/learning/interview-reviews/:id/retry

- **作用**：重试分析失败任务。
- **鉴权**：Bearer Token + owner role。
- **前置条件**：仅允许 `status=failed && failureStage=analysis`；解析失败必须重新上传。
- **成功响应**：HTTP 202，data `{ "id": 41, "status": "analyzing" }`。
- **幂等**：复用 analyze 状态锁；不得重复生成 report/citation/suggestion。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。

### POST /api/private/learning/interview-reviews/:id/questions/:questionId/reference-answer

- **作用**：按需生成并保存某题的完整参考答案。
- **鉴权**：Bearer Token + owner role。
- **请求参数**：无；第一版不支持 regenerate。
- **前置条件**：review 必须 `completed`，question 必须属于当前 owner/review。
- **成功响应 data**：
  ```json
  {
    "questionId": 501,
    "referenceAnswer": "可以按重复来源、幂等边界、补偿机制和验证方式回答……",
    "generatedAt": "2026-07-14T16:10:00+08:00",
    "citations": [
      { "id": 910, "sourceType": "notion", "sourceTitle": "消息平台重构", "sourceUrl": "https://www.notion.so/example" }
    ]
  }
  ```
- **来源规则**：优先使用本次回答、简历摘要和真实 Notion 检索结果；无个人依据的通用部分标记 `ai_general`。
- **幂等**：已有 referenceAnswer 时直接返回已存结果。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。

### GET /api/private/learning/interview-reviews/:id/runs/:runId

- **作用**：查询当前 owner 某次分析、重试或参考答案生成的脱敏运行追踪。
- **鉴权**：Bearer Token + owner role。
- **路径参数**：`id` 为复盘 ID；`runId` 为本次运行 ID。
- **成功响应 data**：
  ```json
  {
    "id": 901,
    "reviewId": 41,
    "runId": "interview-review-41-abc123",
    "runType": "analyze",
    "status": "completed",
    "promptVersion": "interview-review-llm-v1",
    "retrievalSummary": {
      "queryVersion": "fixed-labeled-v1",
      "questionCount": 3,
      "hitCount": 2,
      "noMatchCount": 1,
      "unavailableCount": 0,
      "citationCount": 5,
      "notion": {
        "hitCount": 2,
        "noMatchCount": 1,
        "unavailableCount": 0,
        "selectedCount": 2
      },
      "resume": {
        "hitCount": 1,
        "noMatchCount": 2,
        "unavailableCount": 0,
        "selectedCount": 1
      }
    },
    "toolSummary": { "phase": "analysis", "llmCalls": 1 },
    "tokensUsed": null,
    "durationMs": 1840,
    "errorType": null,
    "errorMessage": null,
    "startedAt": "2026-07-21T10:00:00Z",
    "finishedAt": "2026-07-21T10:00:02Z"
  }
  ```
- **隐私约束**：不返回 prompt、问答正文、简历全文、Notion 正文、密钥或完整模型响应；`retrievalSummary` 只允许固定 query 版本、来源级状态计数和最终选中计数，不允许题目 ID、source key、URL、正文或 embedding；`toolSummary` 只能返回脱敏阶段和调用次数。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：`interview_review_run`。

### DELETE /api/private/learning/interview-reviews/:id

- **作用**：软删除复盘、问题和引用，并过期来源于该复盘的 pending 建议。
- **鉴权**：Bearer Token + owner role。
- **成功响应 data**：`{ "id": 41 }`。
- **事务语义**：pending 建议改为 `expired`；accepted/rejected 建议和已写入的知识上下文、计划、任务保留。
- **错误码**：`40100` / `40300` / `40400` / `50000`。
- **关联表**：三张 review 表、`interview_review_action`。

### POST /api/private/learning/interview-reviews/batch-delete

- **作用**：批量软删除当前 owner 选中的面试复盘，并过期来源于这些复盘的 pending 行动。
- **鉴权**：Bearer Token + owner role。
- **请求体**：`{ "ids": [41, 42, 43] }`；`ids` 至少 1 个，原始数组最多 50 个，ID 必须为正整数；服务端对重复 ID 去重。
- **原子性**：去重后的所有 ID 必须属于当前 owner 且未被软删除；任一 ID 不存在时返回 `40400`，整批不做任何修改。
- **成功响应 data**：`{ "ids": [41, 42, 43], "count": 3 }`。
- **事务语义**：复盘、问题和引用软删除；pending 行动改为 `expired` 并写入 `resolved_at`；accepted/rejected 行动和已写入的知识上下文、计划、任务保留。语义与单条删除一致。
- **错误码**：`40001` / `40100` / `40300` / `40400` / `50000`。
- **关联表**：三张 review 表、`interview_review_action`。

### Python Agent 内部契约

> 仅 Go 后端可调用，不暴露给浏览器。请求必须带 `X-Internal-Service-Token`，生产环境仅允许容器内网访问。

- `POST /internal/interview-reviews/parse`：multipart 只接收问答文档和可选 JD，返回自由文本识别后的 questions/jdSummary；每道题必须包含 `questionType`，首次来源为 `model`。简历通过 owner 的 `resume_chunk` 检索注入分析上下文。
- `POST /internal/interview-reviews/analyze`：接收 review metadata、结构化问答和摘要；每道题携带最终的 `questionType/questionTypeSource`。内部仍先检索私有 Notion/简历候选片段，再按最终分类过滤个人证据，返回 report/questions/citations/findings/suggestions JSON。`suggestions` 仅允许生成 `goal_update` / `plan_update` 训练行动草稿，不得直接写入学习表。
- `POST /internal/interview-reviews/reference-answer`：接收单题与复盘上下文，返回 referenceAnswer/citations。
- 所有结构化输出必须通过 Pydantic schema；模型 citation key 必须是内部传入 allowlist 的子集。

### Stage 13 去图谱闭环修订（2026-07-19）

- Stage 13 不再通过 `knowledge_suggestion` 保存复盘行动；使用 `interview_review_action` 表。
- `GET /api/private/learning/interview-reviews/:id` 在 `actions` 字段返回当前 owner/review 的行动，按 `createdAt DESC, id DESC` 排序。
- `POST /api/private/learning/interview-reviews/:id/actions/:actionId/accept`：用户确认行动。Body 可选 `{ "editedPayload": {}, "note": "" }`；后端必须校验 action 属于当前 owner/review、状态为 pending 和 payload 白名单。
- `goal_update` accept 创建或更新当前 owner 的 `learning_goal`；`plan_update` accept 创建或更新 `learning_plan` 并创建关联 `learning_task`。两者均在一个 DB 事务中执行，不调用任何 knowledge graph API。
- `POST /api/private/learning/interview-reviews/:id/actions/:actionId/reject`：用户拒绝行动。Body 可选 `{ "reason": "" }`；只更新 action 状态，不写正式学习数据。
- `report.findings[]` 是复盘观察历史，不是自动写入的长期事实；第一版状态只返回 `candidate`。
- `interview_review_action.dedupeKey` 必须由服务端根据 `owner_id + review_id + findingFingerprint + actionType + normalizedPayload` 计算，不能信任客户端。

## 变更记录

| 日期 | 变更 | 触发原因 |
|------|------|----------|
| 2026-05-17 | 初始化文件，纳入 Stage 1 已冻结接口 | Harness 优化 P0 |
| 2026-05-19 | 冻结 Stage 2 全部公开读 + owner 写接口（profile / contacts / skills / site-config）；将 site-config 路径从候选清单的 `/api/site/config` 修正为 SDD 9.3 的 `/api/public/site-config`；admin 写路径统一到 `/api/admin/site-config(/:key)`；明确 Stage 2 owner 校验降级为"有效 Token" | Stage 2 Day 2 进入 Gate B |
| 2026-06-24 | 冻结 Stage 12 私有学习知识图谱节点/关系 CRUD、初始化、summary、goal graph、next path 契约；确认图谱是上下文层而非业务真源，AI 第一版只读 | Stage 12 Day 1 进入 Gate B |
| 2026-07-04 | 冻结 Stage 12 AI 上下文建议确认流接口：suggestions 查询/创建/接受/拒绝；确认 AI 只能创建 pending 建议，accept 后才写正式上下文 | Stage 12 Day 7 进入 Gate B |
| 2026-07-05 | 补充 `context_update/profile_update` 契约：用户确认后仅允许 patch `learning_profile` 白名单字段，不支持任意长期记忆或任意字段写入 | Stage 12 Day 11 画像更新建议边界冻结 |
| 2026-07-07 | 补充建议语义分流契约：新增 `goal_update` / `plan_update`，确认后分别写 `learning_goal` 与 `learning_plan` / `learning_task`，禁止将短期计划塞进 `learningPreference` | Stage 12 语义分流设计补充 |
| 2026-07-10 | 冻结 Stage 12 Day 10 图谱同步与完整性检查接口：新增 `integrity` / `sync`，并明确 `plan_update.accept` 后自动同步当前目标图谱和 `next-path` 时间线排序规则 | 用户已补充薄弱点和资料，但当前目标子图仍缺少 `has_weakness` / `recommended_resource`，需要补齐业务真源到图谱上下文层的生命周期 |
| 2026-07-14 | 冻结 Stage 13 面试复盘列表、草稿、材料解析、异步分析、分析重试、按需参考答案、删除和建议来源扩展接口 | 支撑文档复盘、Notion 页面级证据和待确认学习行动闭环 |
| 2026-07-20 | 重冻 Stage 13：简历独立 PDF 资源、20 MB/%PDF- 校验、resume_chunk 分块向量、按题检索和逐题/整场 0-10 评分；旧契约不得继续实现 | 对齐当前产品需求，作为业务代码开发前置条件 |
| 2026-07-21 | 冻结 `interview_review_run` 脱敏追踪表和按 `run_id` 查询接口；只记录检索/工具摘要、模型版本、token、耗时和错误，不保存原始材料 | 补齐 Stage 13 trace Gate E |
| 2026-07-24 | 扩展 `retrievalSummary`：冻结固定 query 版本、按来源状态/命中数和最终选中计数；禁止正文、source key、URL、embedding 和 prompt | 支持 Stage 13 检索质量优化的脱敏 trace 统计 |
| 2026-07-21 | 新增面试复盘批量删除接口：当前 owner 选中的 ID 原子软删除，最多 50 条，pending 行动过期 | 补齐后台列表批量清理能力 |

## 已冻结接口（跨复盘长期记忆 Phase 1）

> 本区块冻结“面试复盘 → memoryCandidates → 不可变 memory_event → 当前画像投影 → transactional_outbox”的接口边界。既有 Stage 13 接口、状态机、报告字段、行动确认和删除接口语义保持不变；后续实现只能在本契约范围内增加记忆查询、修正、派生索引和 Retrieve 能力。

### 1. 适用范围与通用约束

- 事实来源第一版仅为面试复盘分析；AI Coach 对话、学习目标完成记录、普通学习行为和公开 Chat 不产生本模型事件。
- 所有公开 API 使用现有响应封装 {code,message,data,traceId}。所有记忆 API 使用 Bearer Token + owner role；owner_id 只从已验证 JWT 取得，忽略请求体、查询参数和路径中的 owner 标识。
- 所有分页参数沿用 page 默认 1、pageSize 默认 20、范围 1-50；时间参数使用 RFC 3339；ID 使用正整数；空结果返回空数组而不是 null。
- 记忆事件、画像投影和 outbox 必须在同一个 MySQL 事务内提交。ES 不可用、outbox 暂时失败或重试不会阻塞已经完成的复盘报告；MySQL 事务失败时报告的记忆部分和投影全部回滚。
- 单个候选校验失败不阻塞报告完成：后端跳过该候选并记录脱敏的 rejected candidate 摘要；至少一个合法候选或合法 NOOP 候选时仍可生成一个 memory event。若数据库事务失败，则整批事件、投影和 outbox 均不提交。
- 模型不能直接提交完整掌握度；只能提交有限范围的 delta。后端重新计算投影值并执行上下界裁剪，不能信任模型传入的 owner、状态、事件时间或最终分数。

### 2. memoryCandidates 内部 JSON 契约

memoryCandidates 是 Agent 分析结果的一部分，仅由 Go 后端接收、校验和归一化；浏览器不能直接提交。顶层必须是数组，最多 32 个元素；未知字段拒绝该候选，不影响同一报告的其他合法候选。

每个元素必须符合以下字段约束：

| 字段 | 类型/长度 | 必填 | 约束 |
| --- | --- | --- | --- |
| candidateId | string，1-64 | 是 | 仅用于本次报告内诊断，服务端不把它当主键 |
| operation | enum | 是 | ADD / UPDATE / IMPROVE / REGRESSION / NOOP |
| subjectType | enum | 是 | topic_mastery / finding / strength / behavior_signal / communication_pattern / thinking_pattern |
| topicKey | string，1-128 | 是 | 小写、稳定、不可含 owner 或复盘 ID；同一主题必须使用同一规范化 key |
| topicLabel | string，1-128 | 是 | 面向用户的主题名 |
| canonicalFingerprint | string，1-128 | 条件必填 | subjectType=topic_mastery 时可空；其他类型必填，使用稳定 fingerprint，不得使用随机 UUID 或占位值 |
| title | string，1-160 | 条件必填 | finding、strength、行为/表达/思维类必须有；NOOP 也必须保留可读标题 |
| observation | string，1-1000 | 是 | 只描述本次复盘可解释的观察，不写未经证实的个人事实 |
| aliases | string[]，最多 8 个，每项 1-128 | 否 | 只用于匹配同义表达，不得替代 canonical fingerprint |
| masteryDelta | number | 条件必填 | topic_mastery 必填；范围 -5.00..10.00，最多两位小数；ADD/UPDATE 可为 0，IMPROVE 必须大于 0，REGRESSION 必须小于 0，NOOP 必须为 0 |
| confidence | number | 是 | 范围 0..1，最多三位小数；不能因缺少证据而填 1 |
| severity | enum | 条件必填 | finding/风险类为 low / medium / high；strength 和模式类固定为 none |
| evidence | object[] | 条件必填 | 见下方证据规则；NOOP 也必须有至少一条证据 |
| sourceReviewId | integer | 是 | 必须等于当前分析的 review ID，服务端不接受跨复盘来源 |

候选的条件规则如下：

- ADD 只能用于本 owner 下不存在的规范化事实；若后端发现已有同一 fingerprint，会将其按 UPDATE 语义归一化，而不会制造第二条 current finding。
- UPDATE 表示同一事实的新证据或表述变化；IMPROVE 表示已有薄弱点得到当前回答的正向证据；REGRESSION 表示旧问题在当前回答再次出现；NOOP 表示证据不足以改变画像，不能借此创建新的 finding。
- subjectType=topic_mastery 只允许 ADD/UPDATE/IMPROVE/REGRESSION/NOOP；masteryDelta 只能影响主题掌握度。finding 和行为类候选不能直接提交主题完整分数。
- confidence、severity、aliases 和 canonicalFingerprint 均由服务端按白名单归一化；模型不能覆盖已有 finding 的 canonical 主键或把两个不可靠的近似问题强行合并。
- 单次分析同一 topicKey + canonicalFingerprint + subjectType 最多保留一个候选；重复候选按 evidence 合并，evidence_count 可累计，但同一复盘对 times_seen 只计一次。

#### 证据对象与证据规则

每个候选的 evidence 数组最多 8 条；除 NOOP 外至少 1 条，NOOP 必须至少 1 条反证或证据不足说明。每条证据字段为：

~~~json
{
  "questionId": 501,
  "citationKey": "answer:question:501",
  "evidenceType": "answer",
  "quote": "通过业务唯一键做幂等。"
}
~~~

- questionId 必须是当前 review 中存在且未删除的问题；citationKey 必须属于本轮服务端 citation allowlist；evidenceType 只能是 answer / resume / notion / ai_general。
- quote 长度为 1-500 个 Unicode 字符，必须是本轮允许的来源摘录或脱敏的证据不足说明；不得提交整份简历、Notion 正文、prompt、密钥或完整模型响应。
- 同一候选不得重复 questionId + citationKey；最多引用 8 道题、最多 8 个 citation key。证据不足时允许使用 evidenceType=ai_general，但不能据此声称个人经历事实成立。
- 后端保存 question/citation 关联和有限长度 quote 的脱敏摘要；来源归属、标题和 URL 仍以服务端 allowlist 为准，模型返回值不能覆盖它们。

### 3. 复盘事务中的记忆应用、幂等与重放

分析成功的既有 Stage 13 事务在本 Phase 1 增加以下顺序：校验并归一化 memoryCandidates → 为本次分析分配 owner sequence → 插入一个不可变 memory_event（允许事件内容只有 NOOP）→ 更新或全量重建当前画像投影 → 为每个需要索引的事件插入 outbox → 提交。一个成功的分析输入最多产生一个 memory event。

规范化输入哈希固定覆盖：复盘结构化问答及排序、最终题型和来源、JD 摘要、当前简历版本/摘要、分析契约版本、memory schema 版本，以及会影响候选的检索快照标识。哈希使用 UTF-8 JSON canonicalization 后 SHA-256，输出 64 位小写十六进制字符串。

幂等身份固定为：

~~~text
owner_id + review_id + normalized_input_hash + memory_schema_version
~~~

- Go 内部把上述身份编码为 idempotencyKey，长度 1-256；持久化字段 idempotency_key 长度 256，唯一约束始终包含 owner_id。
- 同一 owner、review、normalized input hash 和 schema version 的 retry 返回已有分析/记忆结果，不新增事件、不增加 times_seen、evidence_count 或 outbox；重复请求可以返回 HTTP 200，响应中 replayed=true。
- 同一幂等键但 payload/hash 不一致返回 HTTP 409 和错误码 40901（MEMORY_IDEMPOTENCY_CONFLICT），不得覆盖旧事件。
- 材料、题型、简历版本或分析输入发生实质变化时生成新 hash 和新事件。旧事件保持不可变，由新事件的替代关系在重放时失效；不得物理删除旧事件。
- 每个 owner 的 owner_sequence 从 1 开始严格递增；分配必须在事务内串行化，唯一约束为 (owner_id, owner_sequence)。投影重放按该序号升序，不能按客户端时间或模型时间排序。
- 事件重放必须可重复：同一 owner 的同一有效事件集合和 correction event 集合必须得到相同投影。删除、替代、MERGE、RESTORE 都通过追加事件重算，不做不可逆的“反向扣分”。

### 4. 画像查询接口

#### GET /api/private/learning/memory/profile

- 作用：返回当前 owner 的结构化画像，不返回 ES 原始文档，不允许直接编辑投影字段。
- 查询参数：topicKey 可选；findingStatus 可选，枚举 active / improved / regressed / archived / invalid / merged；subjectType 可选；page、pageSize；include 可选，逗号分隔 topics,findings,signals,timelineSummary，默认全部。
- 成功响应 data：

~~~json
{
  "topics": [{
    "topicKey": "distributed-idempotency",
    "topicLabel": "分布式幂等",
    "masteryScore": 62.5,
    "confidence": 0.82,
    "trend": "improving",
    "timesSeen": 3,
    "evidenceCount": 5,
    "firstSeenAt": "2026-07-14T08:00:00Z",
    "lastSeenAt": "2026-07-22T08:00:00Z",
    "lastEventId": 801
  }],
  "findings": [{
    "canonicalFingerprint": "idempotency-failure-boundary",
    "subjectType": "finding",
    "title": "幂等失败边界仍不完整",
    "status": "active",
    "severity": "medium",
    "confidence": 0.78,
    "timesSeen": 2,
    "evidenceCount": 3,
    "aliases": ["幂等补偿边界"],
    "mergedIntoFingerprint": null,
    "firstSeenAt": "2026-07-14T08:00:00Z",
    "lastSeenAt": "2026-07-22T08:00:00Z",
    "lastEventId": 801
  }],
  "page": 1,
  "pageSize": 20,
  "totalTopics": 1,
  "totalFindings": 1,
  "projectionVersion": 801,
  "replayedAt": "2026-07-22T08:00:01Z"
}
~~~

- 错误码：40100 未登录；40300 非 owner；40001 查询参数非法；50000 投影读取失败。不存在的 topic/filter 返回空结果。

#### GET /api/private/learning/memory/events

- 作用：查询当前 owner 的脱敏 memory event 时间线，支持审计和重放诊断。
- 查询参数：reviewId、eventType、effective（all / effective / superseded / invalidated）、from、to、page、pageSize；事件详情默认不返回原始问答全文。
- 成功响应 data：每项返回 eventId、ownerSequence、reviewId、eventType、eventStatus（派生值）、normalizedInputHash、memorySchemaVersion、candidateCount、acceptedCandidateCount、rejectedCandidateCount、createdAt、supersededByEventId 和脱敏 validationSummary。
- 错误码：40100 / 40300 / 40001 / 40400（指定 review 不属于当前 owner 时统一按不存在处理）/ 50000。

### 5. 记忆修正查询与修正接口

#### GET /api/private/learning/memory/corrections

- 作用：查询当前 owner 的不可变人工修正事件。
- 查询参数：reviewId、correctionType、targetType、page、pageSize；correctionType 为 MARK_INVALID / ARCHIVE / MERGE / RESTORE。
- 成功响应 data：每项返回 correctionEventId、ownerSequence、correctionType、targetType、targetKey、mergeTargetFingerprint、reversalOfCorrectionEventId、reason、createdAt；不返回越权对象或原始材料。
- 错误码：40100 / 40300 / 40001 / 50000。

#### POST /api/private/learning/memory/corrections

- 作用：追加一条人工修正事件，并在同一事务中重放当前 owner 的受影响投影。该接口不直接 UPDATE memory_topic_mastery_current 或 memory_finding_current。
- 请求头：Idempotency-Key 必填，1-128 个 ASCII 可打印字符；同一 owner 下重复使用相同 key 必须得到相同结果。
- 请求 Body：

~~~json
{
  "correctionType": "MERGE",
  "targetType": "finding",
  "targetKey": "idempotency-failure-boundary",
  "mergeTargetFingerprint": "idempotency-correct-canonical",
  "reversalOfCorrectionEventId": null,
  "reason": "两个 finding 描述的是同一个问题"
}
~~~

- correctionType 只能是 MARK_INVALID、ARCHIVE、MERGE、RESTORE；reason 为 1-500 字符，必须说明修正原因。
- targetType 只能是 finding、topic_mastery、memory_event；targetKey 为 1-128 字符，必须能在当前 owner 的投影或事件中找到。MERGE 必须提供 mergeTargetFingerprint，长度 1-128，且不能与 targetKey 相同；RESTORE 必须提供 reversalOfCorrectionEventId，且该修正属于当前 owner、尚未被撤销。
- MARK_INVALID 使目标事件/事实不再进入默认画像和检索；ARCHIVE 保留历史并从默认训练重点排除；MERGE 将目标 finding 映射到已存在的 canonical finding，证据和计数在重放中归并；RESTORE 只撤销指定的上一条修正效果，恢复由全部有效事件重放得到的状态。
- 成功响应：HTTP 201，返回 correctionEventId、ownerSequence、correctionType、projectionVersion、replayed=true；重复幂等请求返回 HTTP 200 和原响应。
- 错误码：40001 字段/目标/状态非法；40100 / 40300；40400 目标不存在；40901 幂等键冲突；40902 MERGE 目标不存在或 RESTORE 已被撤销；50000 事务或重放失败。

### 6. Outbox 状态查询与错误语义

#### GET /api/private/learning/memory/outbox

- 作用：查询当前 owner 的 ES 派生投递状态，供诊断和有限重试展示；不允许客户端直接改状态。
- 查询参数：eventId、status（pending / leased / sent / retry / dead_letter）、page、pageSize。
- 成功响应 data：每项返回 outboxId、eventId、operationType、status、attempts、nextRetryAt、leaseExpiresAt、lastErrorType、脱敏且最多 512 字符的 lastErrorMessage、createdAt、updatedAt。不返回 lease token、ES 凭据或文档正文。
- Worker 使用指数退避；同一 outbox 记录最多 20 次自动尝试，超过后为 dead_letter，人工/运维重试只能重新调度原记录，不创建第二个事件。ES 写入按 memory:<owner_id>:<event_id>:<fact_index> 幂等。
- 错误码：40100 / 40300 / 40001 / 50000。outbox 为 retry 或 dead_letter 不表示复盘失败；客户端应显示“记忆检索派生层待补偿”，当前 MySQL 画像仍为准。

### 6.1 内部历史 Retrieve 与 MySQL fallback

#### POST /api/internal/learning/memory/retrieve

- 作用：供 Agent 的私有历史 Retrieve 在 Elasticsearch 明确不可用时读取 MySQL 真源；该接口只服务内部编排，不对浏览器或公开 Chat 开放。
- 认证：必须携带 `X-Internal-Service-Token`，服务端与 Agent 使用配置项 `AGENT_INTERNAL_SERVICE_TOKEN` 比对；缺失或不匹配返回 HTTP 401。请求体中的 `ownerId` 只允许由已认证的内部调用方传入，不能作为公开 API 的 owner 越权入口。
- 请求 Body：

~~~json
{
  "ownerId": 1,
  "query": "幂等失败边界",
  "topK": 5
}
~~~

- 字段约束：`ownerId` 为正整数；`query` 去除首尾空白后不能为空且最多 500 个字符；`topK` 可选，默认 5，范围 1-50。该 fallback 只做 lexical 检索，不接受 query embedding。
- 成功响应 data：

~~~json
{
  "status": "hit",
  "source": "mysql_fallback",
  "reason": null,
  "hits": [{
    "documentId": "memory:1:801:0",
    "ownerId": 1,
    "eventId": 801,
    "factIndex": 0,
    "subjectType": "finding",
    "canonicalFingerprint": "idempotency-failure-boundary",
    "topicKey": "go-concurrency",
    "title": "幂等失败边界仍不完整",
    "observation": "没有说明失败后的恢复方案",
    "status": "active",
    "createdAt": "2026-07-22T08:00:00Z",
    "score": 12.5
  }]
}
~~~

- `status` 只能是 `hit`、`no_match`、`unavailable`；合法无命中必须返回 `no_match` 与空数组，不得用 `unavailable` 表示无命中。
- Go 必须按 owner 读取完整 memory event/correction history，并复用 `memoryworker.FactsFromHistory`；只能返回 `active`、`improved`、`regressed` facts。不得直接把 archived、invalid、merged、superseded 或 invalidated 事实返回给 Agent。
- lexical 排序优先 exact canonical fingerprint/alias，其次 title/topic/observation/content 的 query 命中；同分按 `createdAt DESC`、`eventId DESC`、`factIndex ASC`。`score` 仅用于当前响应排序，不是可写画像分数。
- MySQL、历史 payload、重放或响应构造失败返回 `status=unavailable`、`source=mysql_fallback`，不查询公开索引、不写 projection/outbox。内部 HTTP 可返回 503，Agent 必须将其归一为 `unavailable + fallback_required=true`。
- 内部接口错误只记录 traceId、owner 内部诊断标识、错误类型和计数；不得记录问答、简历、Notion 正文、prompt 或完整模型响应。

### 7. 统一错误与 owner 隔离规则

- 40001：请求字段、枚举、长度、范围、证据 allowlist 或分页参数不合法；不得部分写入。
- 40100：缺少或无效 Bearer Token。
- 40300：Token 有效但不是 owner；不得通过错误信息泄露资源存在性。
- 40400：资源不属于当前 owner 或不存在，统一返回，不暴露其他 owner 的 ID、事件数或时间线。
- 40901：幂等 key 已绑定不同 payload/hash；原事件和投影保持不变。
- 40902：修正目标状态与操作不相容，例如合并到不存在的 canonical finding 或恢复已恢复的修正。
- 50000：事务、投影重放或持久化失败；调用方可按 retry policy 重试，服务端必须保证相同幂等身份不会重复累计。
- 任何错误日志只能记录 traceId、owner 内部诊断标识、事件/运行 ID、错误类型和计数；不能记录问答全文、简历正文、Notion 正文、prompt、Token 或完整模型响应。

### 8. Phase 1 契约验收边界

- 本区块已冻结 memoryCandidates、查询/修正接口、幂等、owner 隔离、owner_sequence、retry 和错误语义。
- 本区块允许按既有契约实现 migration、GORM model、repository、handler、worker、ES mapping 和历史 Retrieve；不得修改 Stage 13 既有接口语义。
