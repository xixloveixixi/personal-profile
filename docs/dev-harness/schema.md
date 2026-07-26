# 数据库 Schema 契约

> 业务后端开发前必须先在此文件中冻结表结构。
> 权威源：`tech_design/ai-learning-platform/SDD-AI学习规划与成长记录平台.md` 第 10 章。
> 本文件是"将进入实现"的子集，必须先于 GORM model / migration 存在。

## 使用规则

- **未在本文件冻结表结构的表，禁止编写 GORM model 与 migration**（见 `AGENTS.md` 限制条款）。
- 字段类型、长度、索引、外键与 SDD 10.x 不一致时，以本文件为准并同步回 SDD。
- 表定稿后才允许进入 Gate D（编码闸门）。
- 字段删除/重命名必须在本文件保留 deprecated 说明，并在 migration 中走两步迁移（先兼容后清理）。

## 通用约定

参考 SDD 10.1，本仓库 Stage 2 实际落地版本：

- 主键：`id BIGINT UNSIGNED AUTO_INCREMENT`
- 软删除：`deleted_at DATETIME(3) NULL`（GORM 默认软删字段，与 SDD 10.1 的 `deleted` 字段统一为 `deleted_at`，更符合 GORM 习惯）
- 时间字段：`created_at DATETIME(3) NOT NULL`，`updated_at DATETIME(3) NOT NULL`
- 字符集：`utf8mb4`，排序规则 `utf8mb4_unicode_ci`
- 引擎：InnoDB
- 命名：表名小写蛇形（如 `public_profile`），字段同。
- 外键：先用应用层约束，不强制建 DB 外键（迁移友好）。
- `owner_id` 字段：Stage 2 不引入 `sys_user`，所有写入固定使用 `owner_id = 1`（从 `internal/config` 读取 `OWNER_ID`，默认 1）；Stage 3 引入 `sys_user` 后再建立 FK 关系。
- Stage 2 不落地 SDD 10.1 中的 `created_by` / `updated_by`（因没有 `sys_user`），Stage 3 再补。

## 已冻结表（Stage 2）

> 状态：✅ 已冻结于 2026-05-19，对应 SDD 10.3-10.6。

### public_profile

- **用途**：owner 公开个人信息（单条，按 owner_id 唯一）。
- **DDL**：
  ```sql
  CREATE TABLE public_profile (
    id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id        BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，Stage 2 固定为 1',
    display_name    VARCHAR(64)     NOT NULL              COMMENT '展示名称',
    headline        VARCHAR(255)    NOT NULL DEFAULT ''   COMMENT '首页主标题',
    bio             TEXT            NULL                  COMMENT '个人简介',
    avatar_url      VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT '头像 URL',
    current_focus   VARCHAR(255)    NOT NULL DEFAULT ''   COMMENT '当前定位',
    location        VARCHAR(128)    NOT NULL DEFAULT ''   COMMENT '所在城市',
    visibility      VARCHAR(32)     NOT NULL DEFAULT 'public' COMMENT 'public/private/hidden',
    created_at      DATETIME(3)     NOT NULL,
    updated_at      DATETIME(3)     NOT NULL,
    deleted_at      DATETIME(3)     NULL,
    UNIQUE KEY uk_owner (owner_id),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='公开个人信息';
  ```
- **索引**：
  - `uk_owner(owner_id)`：保证一个 owner 仅一条 profile，支撑 `GET /api/public/profile` 与 `PUT /api/admin/profile` 的 upsert 语义。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **关联接口**：`GET /api/public/profile`、`GET /api/admin/profile`、`PUT /api/admin/profile`。
- **备注**：单 owner 模型下 upsert 实现为"先按 owner_id First，无则 Create，有则 Save"。

### public_contact

- **用途**：owner 公开联系方式列表。
- **DDL**：
  ```sql
  CREATE TABLE public_contact (
    id          BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id    BIGINT UNSIGNED NOT NULL,
    platform    VARCHAR(64)     NOT NULL              COMMENT '平台标识：github/wechat/email 等',
    label       VARCHAR(128)    NOT NULL DEFAULT ''   COMMENT '展示文案',
    url         VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT '链接（可为空，如微信号）',
    icon        VARCHAR(64)     NOT NULL DEFAULT ''   COMMENT '图标标识',
    is_public   TINYINT(1)      NOT NULL DEFAULT 1    COMMENT '1 公开 0 隐藏',
    sort_order  INT             NOT NULL DEFAULT 0    COMMENT '排序，升序',
    created_at  DATETIME(3)     NOT NULL,
    updated_at  DATETIME(3)     NOT NULL,
    deleted_at  DATETIME(3)     NULL,
    KEY idx_owner_public_sort (owner_id, is_public, sort_order),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='公开联系方式';
  ```
- **索引**：
  - `idx_owner_public_sort`：支撑 `GET /api/public/contacts` 按 (owner_id, is_public=1) 过滤后按 sort_order 升序输出。
- **关联接口**：`GET /api/public/contacts`、`GET/POST/PUT/DELETE /api/admin/contacts(/:id)`。
- **备注**：`platform + label` 不强制唯一，允许同平台多账号。

### public_skill

- **用途**：owner 公开技能列表（含分类、熟练度）。
- **DDL**：
  ```sql
  CREATE TABLE public_skill (
    id                 BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id           BIGINT UNSIGNED NOT NULL,
    name               VARCHAR(64)     NOT NULL              COMMENT '技能名称',
    category           VARCHAR(64)     NOT NULL DEFAULT ''   COMMENT '技能类别：frontend/backend/ai 等',
    proficiency_level  VARCHAR(32)     NOT NULL DEFAULT ''   COMMENT '熟练 / 掌握 / 了解',
    description        VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT '描述',
    is_public          TINYINT(1)      NOT NULL DEFAULT 1    COMMENT '1 公开 0 隐藏',
    sort_order         INT             NOT NULL DEFAULT 0    COMMENT '排序，升序',
    created_at         DATETIME(3)     NOT NULL,
    updated_at         DATETIME(3)     NOT NULL,
    deleted_at         DATETIME(3)     NULL,
    KEY idx_owner_public_cat_sort (owner_id, is_public, category, sort_order),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='公开技能';
  ```
- **索引**：
  - `idx_owner_public_cat_sort`：支撑公开列表按 (owner_id, is_public=1, category) 过滤后 sort_order 升序输出。
- **关联接口**：`GET /api/public/skills`、`GET/POST/PUT/DELETE /api/admin/skills(/:id)`。
- **备注**：`category` 不在本阶段强约束枚举值，由前端写入约定决定。

### site_config

- **用途**：站点级 K-V 配置（导航、SEO、社交链接等结构化或非结构化值）。
- **DDL**：
  ```sql
  CREATE TABLE site_config (
    id            BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    config_key    VARCHAR(128)    NOT NULL              COMMENT '配置键',
    config_value  TEXT            NULL                  COMMENT '配置值（按 value_type 解释）',
    value_type    VARCHAR(32)     NOT NULL DEFAULT 'string' COMMENT 'string / json / boolean / number',
    description   VARCHAR(255)    NOT NULL DEFAULT ''   COMMENT '说明',
    created_at    DATETIME(3)     NOT NULL,
    updated_at    DATETIME(3)     NOT NULL,
    deleted_at    DATETIME(3)     NULL,
    UNIQUE KEY uk_config_key (config_key),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='站点配置';
  ```
- **索引**：
  - `uk_config_key`：保证 key 全局唯一，支撑按 key upsert 与 `GET /api/public/site-config` 全量返回。
- **关联接口**：`GET /api/public/site-config`、`GET /api/admin/site-config`、`PUT /api/admin/site-config/:key`。
- **备注**：`value_type=json` 时 `config_value` 内容须是合法 JSON；handler 不做强校验，前端按 `value_type` 自行解析。

### about_timeline

- **用途**：owner 公开时间线列表（教育 / 工作 / 项目经历），替代 `content/about/timeline.json`。
- **DDL**：
  ```sql
  CREATE TABLE about_timeline (
    id             BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id       BIGINT UNSIGNED NOT NULL,
    entry_id       VARCHAR(128)    NOT NULL              COMMENT '业务标识，如 education-hnust',
    entry_type     VARCHAR(32)     NOT NULL              COMMENT '类型：education / work',
    title          VARCHAR(128)    NOT NULL              COMMENT '标题',
    organization   VARCHAR(128)    NOT NULL              COMMENT '组织 / 学校 / 公司',
    location       VARCHAR(128)    NOT NULL DEFAULT ''   COMMENT '地点',
    start_date     DATE            NOT NULL              COMMENT '开始日期',
    end_date       DATE            NULL                  COMMENT '结束日期，可空表示至今',
    description    TEXT            NULL                  COMMENT '描述',
    achievements   JSON            NULL                  COMMENT '亮点数组',
    technologies   JSON            NULL                  COMMENT '技术栈数组',
    is_public      TINYINT(1)      NOT NULL DEFAULT 1    COMMENT '1 公开 0 隐藏',
    sort_order     INT             NOT NULL DEFAULT 0    COMMENT '排序，升序',
    created_at     DATETIME(3)     NOT NULL,
    updated_at     DATETIME(3)     NOT NULL,
    deleted_at     DATETIME(3)     NULL,
    UNIQUE KEY uk_owner_entry (owner_id, entry_id),
    KEY idx_owner_public_sort (owner_id, is_public, sort_order),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='About 时间线';
  ```
- **索引**：
  - `uk_owner_entry(owner_id, entry_id)`：保证同一 owner 下业务标识唯一，支撑 seed 幂等更新。
  - `idx_owner_public_sort(owner_id, is_public, sort_order)`：支撑公开列表过滤与排序。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **关联接口**：`GET /api/public/about/timeline`、`GET/POST/PUT/DELETE /api/admin/about/timeline(/:id)`。
- **备注**：
  - `achievements` 和 `technologies` 用 JSON 字段存储，不拆子表，保持与现有静态文件结构对齐。
  - `entry_type` 当前约束为 `education` / `work`；项目经历归入 `work`，避免额外枚举扩散。

## 已冻结表（Stage 3 / FB-3）

> 状态：✅ 已冻结于 2026-06-02。

### sys_user

- **用途**：系统用户表，支撑登录 DB 校验与 admin 接口 role 鉴权；Stage 3 仅有单条 owner 记录，不做多用户注册。
- **DDL**：
  ```sql
  CREATE TABLE sys_user (
    id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    username        VARCHAR(64)     NOT NULL              COMMENT '登录用户名',
    password_hash   VARCHAR(255)    NOT NULL              COMMENT 'bcrypt 哈希',
    role            VARCHAR(32)     NOT NULL DEFAULT 'owner' COMMENT '角色：owner（Stage 3 仅支持 owner）',
    display_name    VARCHAR(64)     NOT NULL DEFAULT ''   COMMENT '显示名称',
    email           VARCHAR(255)    NOT NULL DEFAULT ''   COMMENT '邮箱',
    status          TINYINT(1)      NOT NULL DEFAULT 1    COMMENT '1 启用 0 禁用',
    last_login_at   DATETIME(3)     NULL                  COMMENT '最后登录时间',
    created_at      DATETIME(3)     NOT NULL,
    updated_at      DATETIME(3)     NOT NULL,
    deleted_at      DATETIME(3)     NULL,
    UNIQUE KEY uk_username (username),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统用户';
  ```
- **索引**：
  - `uk_username`：保证用户名唯一，支撑登录时 `WHERE username = ?` 查询。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **关联接口**：`POST /api/auth/login`（改为 DB 校验）、`GET /api/auth/me`（从 DB 读取用户信息）。
- **备注**：
  - 密码存储使用 bcrypt（cost=10），handler 不得存储明文。
  - Stage 3 不做注册接口，`sys_user` 通过种子 SQL 预灌 owner 记录。
  - `owner_id` 字段在其他表（public_profile 等）与 `sys_user.id` 形成应用层 FK。
  - Stage 3 admin 接口从"仅校验有效 Token"升级为"校验 Token 中 role=owner"。

## 已冻结表（Stage 6 / FB-4）

> 状态：✅ 已冻结于 2026-06-02。

### portfolio_project

- **用途**：owner 项目展示列表（对标前端 `content/projects/*.json`），含技术栈（JSON 数组）、gallery（JSON 数组）、详情文案。
- **DDL**：
  ```sql
  CREATE TABLE IF NOT EXISTS portfolio_project (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id          BIGINT UNSIGNED NOT NULL              COMMENT '所属用户',
    slug              VARCHAR(128)    NOT NULL              COMMENT 'URL 友好标识',
    title             VARCHAR(255)    NOT NULL              COMMENT '项目标题',
    short_description VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT '短描述（卡片展示）',
    long_description  TEXT            NULL                  COMMENT '长描述（详情页）',
    problem           TEXT            NULL                  COMMENT '解决的问题',
    solution          TEXT            NULL                  COMMENT '解决方案',
    challenges        TEXT            NULL                  COMMENT '技术挑战',
    results           TEXT            NULL                  COMMENT '成果',
    technologies      JSON            NOT NULL              COMMENT '技术栈 JSON 数组 ["React","Go"]',
    github_url        VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT 'GitHub 仓库链接',
    demo_url          VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT '演示地址',
    featured_image    VARCHAR(512)    NOT NULL DEFAULT ''   COMMENT '封面图 URL',
    gallery           JSON            NULL                  COMMENT '图库 JSON 数组 ["/img/1.png"]',
    published_at      DATE            NULL                  COMMENT '发布日期',
    featured          TINYINT(1)      NOT NULL DEFAULT 0    COMMENT '1 精选 0 普通',
    is_public         TINYINT(1)      NOT NULL DEFAULT 1    COMMENT '1 公开 0 隐藏',
    sort_order        INT             NOT NULL DEFAULT 0    COMMENT '排序，升序',
    created_at        DATETIME(3)     NOT NULL,
    updated_at        DATETIME(3)     NOT NULL,
    deleted_at        DATETIME(3)     NULL,
    UNIQUE KEY uk_owner_slug (owner_id, slug),
    KEY idx_owner_public_sort (owner_id, is_public, sort_order),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='项目展示';
  ```
- **索引**：
  - `uk_owner_slug(owner_id, slug)`：同一 owner 下 slug 唯一，支撑 `GET /api/public/projects/:slug` 路由。
  - `idx_owner_public_sort`：支撑公开列表按 sort_order 排序。
  - `idx_deleted_at`：GORM 软删除。
- **关联接口**：`GET /api/public/projects`、`GET /api/public/projects/:slug`、`GET/POST/PUT/DELETE /api/admin/projects(/:id)`。
- **备注**：
  - `technologies` 和 `gallery` 用 JSON 字段存储，不拆子表（SDD 10.8 `portfolio_project_tech` 简化），降低 JOIN 复杂度，数据量小无性能问题。
  - 与前端 `PortfolioProject` 接口完全对齐：`slug / title / shortDescription / longDescription / problem / solution / challenges / results / technologies / githubUrl / demoUrl / featuredImage / gallery / publishedAt / featured / order`。

## 已冻结表（Stage 7 / FB-5）

> 状态：✅ 已冻结于 2026-06-03。

### learning_profile

- **用途**：owner 学习画像（单条，按 owner_id 唯一）。
- **DDL**：
  ```sql
  CREATE TABLE learning_profile (
    id                  BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id            BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    target_role         VARCHAR(128)    NOT NULL DEFAULT ''   COMMENT '目标岗位',
    background_summary  TEXT            NULL                  COMMENT '背景摘要',
    skill_summary       TEXT            NULL                  COMMENT '技能摘要',
    weakness_summary    TEXT            NULL                  COMMENT '短板摘要',
    learning_preference TEXT            NULL                  COMMENT '学习偏好',
    resume_snapshot     TEXT            NULL                  COMMENT '简历快照',
    created_at          DATETIME(3)     NOT NULL,
    updated_at          DATETIME(3)     NOT NULL,
    deleted_at          DATETIME(3)     NULL,
    UNIQUE KEY uk_owner (owner_id),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习画像';
  ```
- **索引**：
  - `uk_owner(owner_id)`：保证一个 owner 仅一条学习画像，支撑 `GET /api/private/learning/profile` 与 `PUT /api/private/learning/profile` 的 upsert 语义。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **关联接口**：`GET /api/private/learning/profile`、`PUT /api/private/learning/profile`。
- **备注**：单 owner 模型下 upsert 实现为"先按 owner_id First，无则 Create，有则 Save"。

### learning_goal

- **用途**：owner 学习目标列表。
- **DDL**：
  ```sql
  CREATE TABLE learning_goal (
    id               BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id         BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    title            VARCHAR(128)    NOT NULL              COMMENT '目标标题',
    description      TEXT            NULL                  COMMENT '目标描述',
    goal_type        VARCHAR(64)     NOT NULL DEFAULT 'skill' COMMENT '目标类型：interview / project / skill',
    priority         INT             NOT NULL DEFAULT 0    COMMENT '优先级，升序',
    deadline         DATE            NULL                  COMMENT '截止日期',
    status           VARCHAR(32)     NOT NULL DEFAULT 'not_started' COMMENT '状态：not_started / active / completed / paused',
    created_at       DATETIME(3)     NOT NULL,
    updated_at       DATETIME(3)     NOT NULL,
    deleted_at       DATETIME(3)     NULL,
    KEY idx_owner_status (owner_id, status),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习目标';
  ```
- **索引**：
  - `idx_owner_status(owner_id, status)`：支撑按 owner 和状态过滤目标列表。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **关联接口**：`GET /api/private/learning/goals`、`POST /api/private/learning/goals`、`PUT /api/private/learning/goals/:id`、`DELETE /api/private/learning/goals/:id`。
- **备注**：`goal_type` 枚举值 `interview` / `project` / `skill`；`status` 枚举值 `not_started` / `active` / `completed` / `paused`。目标不再维护进度百分比；当同一目标下所有有效关联计划（未软删且 `status != archived`）均为 `completed` 时，后端自动将目标状态改为 `completed`。

## 已冻结表（Pipeline 验证 / REQ-20260603-01）

> 状态：✅ 已冻结于 2026-06-03。

### health_check_log

- **用途**：记录 `/api/health` 接口调用日志，支撑健康检查统计。
- **DDL**：
  ```sql
  CREATE TABLE health_check_log (
    id          BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    called_at   DATETIME(3)     NOT NULL COMMENT '调用时间',
    created_at  DATETIME(3)     NOT NULL,
    KEY idx_called_at (called_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='健康检查日志';
  ```
- **索引**：
  - `idx_called_at`：支撑按时间范围统计查询。
- **关联接口**：`GET /api/health`（写入）、`GET /api/admin/health-stats`（读取统计）。
- **备注**：不做软删除，日志表轻量化；未来可加定时清理。

## 已冻结表（Stage 8 / FB-6）

> 状态：✅ 已冻结于 2026-06-04。
> AI 调用方式：后端 Go 调用 DeepSeek API（OpenAI 兼容），API Key 通过 `DEEPSEEK_API_KEY` 环境变量配置。

### learning_plan

- **用途**：学习计划，可关联 learning_goal（可选），支持 AI 生成。
- **DDL**：
  ```sql
  CREATE TABLE learning_plan (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id          BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    goal_id           BIGINT UNSIGNED NULL                  COMMENT '关联目标，FK learning_goal.id，可为空',
    title             VARCHAR(255)    NOT NULL              COMMENT '计划标题',
    description       TEXT            NULL                  COMMENT '计划描述',
    source            VARCHAR(32)     NOT NULL DEFAULT 'manual' COMMENT '来源：manual / ai_generated',
    status            VARCHAR(32)     NOT NULL DEFAULT 'draft' COMMENT '状态：draft / active / completed / archived',
    start_date        DATE            NULL                  COMMENT '计划开始日期',
    end_date          DATE            NULL                  COMMENT '计划结束日期',
    total_tasks       INT             NOT NULL DEFAULT 0    COMMENT '任务总数（冗余）',
    completed_tasks   INT             NOT NULL DEFAULT 0    COMMENT '已完成任务数（冗余）',
    created_at        DATETIME(3)     NOT NULL,
    updated_at        DATETIME(3)     NOT NULL,
    deleted_at        DATETIME(3)     NULL,
    KEY idx_owner_status (owner_id, status),
    KEY idx_goal (goal_id),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习计划';
  ```
- **索引**：
  - `idx_owner_status(owner_id, status)`：支撑按 owner 和状态过滤计划列表。
  - `idx_goal(goal_id)`：支撑按目标查询关联计划。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **关联接口**：`GET/POST/PUT/DELETE /api/private/learning/plans`、`POST /api/private/learning/plans/generate`。
- **备注**：`goal_id` 可为空，允许独立计划；`source` 区分手动创建和 AI 生成。

### learning_task

- **用途**：学习任务，关联 learning_plan。
- **DDL**：
  ```sql
  CREATE TABLE learning_task (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id          BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    plan_id           BIGINT UNSIGNED NOT NULL              COMMENT '关联计划，FK learning_plan.id',
    title             VARCHAR(255)    NOT NULL              COMMENT '任务标题',
    description       TEXT            NULL                  COMMENT '任务描述',
    task_type         VARCHAR(64)     NOT NULL DEFAULT 'learning' COMMENT '任务类型：learning / practice / review / project',
    status            VARCHAR(32)     NOT NULL DEFAULT 'pending' COMMENT '状态：pending / in_progress / completed / skipped',
    priority          INT             NOT NULL DEFAULT 0    COMMENT '优先级，升序',
    estimated_minutes INT             NOT NULL DEFAULT 0    COMMENT '预估耗时（分钟）',
    actual_minutes    INT             NOT NULL DEFAULT 0    COMMENT '实际耗时（分钟）',
    due_date          DATE            NULL                  COMMENT '截止日期',
    completed_at      DATETIME(3)     NULL                  COMMENT '完成时间',
    sort_order        INT             NOT NULL DEFAULT 0    COMMENT '排序',
    created_at        DATETIME(3)     NOT NULL,
    updated_at        DATETIME(3)     NOT NULL,
    deleted_at        DATETIME(3)     NULL,
    KEY idx_plan_status (plan_id, status),
    KEY idx_owner_status (owner_id, status),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习任务';
  ```
- **索引**：
  - `idx_plan_status(plan_id, status)`：支撑按计划和状态过滤任务。
  - `idx_owner_status(owner_id, status)`：支撑跨计划查询用户任务。
  - `idx_deleted_at`：GORM 软删除。
- **关联接口**：`GET/POST/PUT/DELETE /api/private/learning/plans/:planId/tasks`。
- **备注**：`task_type` 枚举 `learning` / `practice` / `review` / `project`。

### learning_progress

- **用途**：学习进度日志，记录任务的进度更新。
- **DDL**：
  ```sql
  CREATE TABLE learning_progress (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id          BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    task_id           BIGINT UNSIGNED NOT NULL              COMMENT '关联任务，FK learning_task.id',
    minutes_spent     INT             NOT NULL DEFAULT 0    COMMENT '本次耗时（分钟）',
    note              TEXT            NULL                  COMMENT '学习笔记',
    logged_at         DATETIME(3)     NOT NULL              COMMENT '记录时间',
    created_at        DATETIME(3)     NOT NULL,
    KEY idx_task (task_id),
    KEY idx_owner_logged (owner_id, logged_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习进度日志';
  ```
- **索引**：
  - `idx_task(task_id)`：支撑按任务查询进度历史。
  - `idx_owner_logged(owner_id, logged_at)`：支撑按时间查询用户学习记录。
- **关联接口**：`POST /api/private/learning/tasks/:taskId/progress`、`GET /api/private/learning/tasks/:taskId/progress`。
- **备注**：不做软删除（日志表轻量化）；每次 POST 累加 `learning_task.actual_minutes`。

## 已冻结表（Stage 9 / FB-7：Learning Coach Agent）

> 状态：✅ 已冻结于 2026-06-07。
> 设计文档：`docs/superpowers/specs/2026-06-07-learning-coach-agent-design.md`。

### agent_conversation

- **用途**：Agent 对话会话，存储用户与 Learning Coach Agent 的对话上下文。
- **DDL**：
  ```sql
  CREATE TABLE agent_conversation (
    id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id        BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    title           VARCHAR(255)    NOT NULL DEFAULT ''   COMMENT '对话标题（自动生成或用户设置）',
    status          VARCHAR(32)     NOT NULL DEFAULT 'active' COMMENT '状态：active/archived',
    metadata        JSON            NULL                  COMMENT '扩展元数据（如意图分类结果）',
    created_at      DATETIME(3)     NOT NULL,
    updated_at      DATETIME(3)     NOT NULL,
    KEY idx_owner_status (owner_id, status),
    KEY idx_created (created_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent 对话会话';
  ```
- **索引**：
  - `idx_owner_status(owner_id, status)`：支撑按用户和状态过滤对话列表。
  - `idx_created(created_at)`：支撑按时间排序。
- **关联接口**：`GET /api/private/agent/conversations`、`DELETE /api/private/agent/conversations/:id`。
- **备注**：不做软删除（对话可物理删除或归档）；`metadata` 存储扩展信息如对话意图、Token 消耗统计等。

### agent_message

- **用途**：Agent 对话消息，存储每条消息的内容和 Tool 调用记录。
- **DDL**：
  ```sql
  CREATE TABLE agent_message (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    conversation_id   BIGINT UNSIGNED NOT NULL              COMMENT '所属对话，FK agent_conversation.id',
    role              VARCHAR(32)     NOT NULL              COMMENT '角色：user/assistant/system/tool',
    content           TEXT            NOT NULL              COMMENT '消息内容',
    tool_calls        JSON            NULL                  COMMENT 'Tool 调用记录（assistant 消息）',
    tool_call_id      VARCHAR(64)     NULL                  COMMENT 'Tool 调用 ID（tool 消息）',
    tokens_used       INT             NOT NULL DEFAULT 0    COMMENT 'Token 消耗',
    created_at        DATETIME(3)     NOT NULL,
    KEY idx_conversation (conversation_id),
    KEY idx_created (created_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent 对话消息';
  ```
- **索引**：
  - `idx_conversation(conversation_id)`：支撑按对话查询消息历史。
  - `idx_created(created_at)`：支撑按时间排序。
- **关联接口**：Python Agent 服务内部读写，Go 后端不直接操作。
- **备注**：
  - `role` 枚举值：`user`（用户消息）、`assistant`（Agent 回复）、`system`（系统提示）、`tool`（Tool 返回结果）。
  - `tool_calls` 存储 assistant 消息中的 Tool 调用详情，格式：`[{"name": "get_learning_profile", "args": {}, "id": "call_xxx"}]`。
  - `tool_call_id` 用于 tool 消息关联到对应的 tool_call。
  - 不做软删除（消息随对话一起删除）。

### agent_stream_event

- **用途**：Agent 单次运行的 SSE 事件日志，支撑断线/刷新后的事件补发和续接。
- **DDL**：
  ```sql
  CREATE TABLE agent_stream_event (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    run_id            VARCHAR(64)     NOT NULL              COMMENT '一次用户消息对应的一次 Agent run',
    conversation_id   BIGINT UNSIGNED NOT NULL              COMMENT '所属对话，FK agent_conversation.id',
    owner_id          BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    seq               INT UNSIGNED    NOT NULL              COMMENT 'run 内递增序号，从 1 开始',
    event_type        VARCHAR(32)     NOT NULL              COMMENT 'run_started/token/tool_call/tool_result/done/error',
    payload           JSON            NOT NULL              COMMENT 'SSE data JSON',
    created_at        DATETIME(3)     NOT NULL,
    UNIQUE KEY uk_run_seq (run_id, seq),
    KEY idx_run_created (run_id, created_at),
    KEY idx_conversation (conversation_id),
    KEY idx_owner_run (owner_id, run_id)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent SSE 事件日志';
  ```
- **索引**：
  - `uk_run_seq(run_id, seq)`：保证同一 run 内事件顺序唯一，支撑按 `seq > after_seq` 补流。
  - `idx_run_created(run_id, created_at)`：支撑按 run 顺序回放事件。
  - `idx_owner_run(owner_id, run_id)`：支撑补流接口的 owner 鉴权。
- **关联接口**：`POST /api/chat`、`GET /api/chat/runs/{run_id}/events`。
- **备注**：
  - `payload.type` 与 `event_type` 保持一致。
  - `payload` 内必须包含 `run_id` 和 `seq`，前端可直接持久化续接进度。
  - `done` / `error` 事件代表 run 终止；服务重启后如果没有终止事件且内存中没有 active run，只能回放已落库事件并返回不可继续错误。

## 本阶段不做

- 不做 `agent_memory` 表（Agent 长期记忆，留 Phase 6）。
- 不做 `weekly_review` 周复盘表（留 Phase 4）。
- 不做用户注册接口 / 多用户体系。
- 不做 `portfolio_project_tech` 子表（technologies 用 JSON 字段存储）。

## 已冻结表（Stage 12 / FB-9：私有学习知识图谱）

> 状态：✅ 已冻结于 2026-06-24。
> 设计文档：`docs/superpowers/specs/2026-06-15-learning-knowledge-graph-design.md`。

### knowledge_node

- **用途**：学习知识图谱节点，表达技能、知识点、项目、目标、薄弱点和资源等可被 AI Coach 读取的结构化上下文。
- **DDL**：
  ```sql
  CREATE TABLE knowledge_node (
    id             BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id       BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    node_type      VARCHAR(32)     NOT NULL              COMMENT 'skill/concept/project/goal/weakness/resource',
    name           VARCHAR(128)    NOT NULL              COMMENT '节点名称',
    slug           VARCHAR(160)    NOT NULL              COMMENT '稳定标识，用于初始化幂等 upsert',
    description    TEXT            NULL                  COMMENT '节点说明',
    status         VARCHAR(32)     NOT NULL DEFAULT 'active' COMMENT 'active/archived',
    mastery_level  VARCHAR(32)     NOT NULL DEFAULT 'unknown' COMMENT 'unknown/learning/familiar/proficient',
    importance     INT             NOT NULL DEFAULT 0    COMMENT '重要度，数值越大越优先',
    metadata       JSON            NULL                  COMMENT '扩展元数据，如来源表、来源 ID、外部链接',
    created_at     DATETIME(3)     NOT NULL,
    updated_at     DATETIME(3)     NOT NULL,
    deleted_at     DATETIME(3)     NULL,
    UNIQUE KEY uk_owner_slug (owner_id, slug),
    KEY idx_owner_type_status (owner_id, node_type, status),
    KEY idx_owner_importance (owner_id, importance),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习知识图谱节点';
  ```
- **索引**：
  - `uk_owner_slug(owner_id, slug)`：支撑初始化幂等 upsert，避免重复造节点。
  - `idx_owner_type_status(owner_id, node_type, status)`：支撑节点管理页按类型和状态筛选。
  - `idx_owner_importance(owner_id, importance)`：支撑摘要与推荐路径按重要度排序。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **枚举约定**：
  - `node_type`：`skill` / `concept` / `project` / `goal` / `weakness` / `resource`。
  - `status`：`active` / `archived`。
  - `mastery_level`：`unknown` / `learning` / `familiar` / `proficient`。
- **关联接口**：`GET/POST/PUT/DELETE /api/private/learning/knowledge/nodes`、`POST /api/private/learning/knowledge/initialize`、`GET /api/private/learning/knowledge/summary`、`GET /api/private/learning/knowledge/goals/:goalId/graph`、`GET /api/private/learning/knowledge/goals/:goalId/next-path`。
- **备注**：
  - `metadata` 可记录 `{ "source": "learning_goal", "sourceId": 1 }`、项目链接或资源链接，第一版不对 JSON 内容做强 schema。
  - AI 第一版只读此表，不直接写入节点。
  - Day 10 图谱同步不新增表，继续使用 `metadata` 记录系统生成节点来源：
    - 目标节点：`{ "source": "learning_goal", "sourceId": 13, "syncSource": "graph_sync" }`，slug 固定为 `goal-<goalId>`。
    - 任务节点：`{ "source": "learning_task", "sourceId": 61, "goalId": 13, "planId": 17, "planStartDate": "2026-07-01", "planEndDate": "2026-07-31", "taskSortOrder": 1, "taskStatus": "pending", "syncSource": "graph_sync" }`，slug 固定为 `plan-task-<taskId>`。
    - 任务资料节点：`{ "source": "learning_task_resource", "sourceId": 61, "goalId": 13, "planId": 17, "taskId": 61, "text": "Go 官方并发教程", "extractedFrom": "learning_task.description", "syncSource": "graph_sync" }`，slug 固定为 `resource-task-<taskId>-<hash>`。
  - 从任务描述解析资料时必须有明确前缀，如 `资料：`、`参考资料：`、`资源：` 或 `recommendedResources:`；不得从普通描述中猜测资料节点。

### knowledge_edge

- **用途**：学习知识图谱关系，表达节点之间的依赖、包含、支撑目标、项目证明、下一步学习等关系。
- **DDL**：
  ```sql
  CREATE TABLE knowledge_edge (
    id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id        BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    source_node_id  BIGINT UNSIGNED NOT NULL              COMMENT '源节点 ID，应用层关联 knowledge_node.id',
    target_node_id  BIGINT UNSIGNED NOT NULL              COMMENT '目标节点 ID，应用层关联 knowledge_node.id',
    edge_type       VARCHAR(64)     NOT NULL              COMMENT 'depends_on/contains/supports_goal/used_in_project/has_weakness/recommended_resource/next_step/proves',
    weight          INT             NOT NULL DEFAULT 0    COMMENT '权重，数值越大越优先',
    description     TEXT            NULL                  COMMENT '关系说明',
    metadata        JSON            NULL                  COMMENT '扩展元数据',
    created_at      DATETIME(3)     NOT NULL,
    updated_at      DATETIME(3)     NOT NULL,
    deleted_at      DATETIME(3)     NULL,
    UNIQUE KEY uk_owner_edge (owner_id, source_node_id, target_node_id, edge_type),
    KEY idx_owner_source (owner_id, source_node_id, edge_type),
    KEY idx_owner_target (owner_id, target_node_id, edge_type),
    KEY idx_owner_type_weight (owner_id, edge_type, weight),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习知识图谱关系';
  ```
- **索引**：
  - `uk_owner_edge(owner_id, source_node_id, target_node_id, edge_type)`：避免同一关系重复写入，支撑初始化幂等。
  - `idx_owner_source(owner_id, source_node_id, edge_type)`：支撑从目标或概念向外查一跳子图。
  - `idx_owner_target(owner_id, target_node_id, edge_type)`：支撑反查某目标的支撑技能、项目证据和薄弱点。
  - `idx_owner_type_weight(owner_id, edge_type, weight)`：支撑推荐路径按关系类型和权重排序。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **枚举约定**：
  - `edge_type`：`depends_on` / `contains` / `supports_goal` / `used_in_project` / `has_weakness` / `recommended_resource` / `next_step` / `proves`。
- **关联接口**：`GET/POST/PUT/DELETE /api/private/learning/knowledge/edges`、`GET /api/private/learning/knowledge/goals/:goalId/graph`、`GET /api/private/learning/knowledge/goals/:goalId/next-path`。
- **备注**：
  - 第一版不建 DB 外键，沿用项目现有“应用层约束”策略，降低迁移成本。
  - 第一版目标子图最多查询一跳关系，二跳或复杂图算法后续再扩展。
  - Day 10 图谱同步生成的关系必须在 `metadata` 中记录来源，便于幂等、诊断和 next-path 排序：
    - 任务支撑目标：`taskNode -> goalNode`，`edge_type=supports_goal`，metadata 包含 `{ "source": "learning_task", "sourceId": 61, "goalId": 13, "planId": 17, "syncSource": "graph_sync" }`。
    - 任务推荐资料：`taskNode -> resourceNode`，`edge_type=recommended_resource`，metadata 包含 `{ "source": "learning_task_resource", "sourceId": 61, "goalId": 13, "planId": 17, "taskId": 61, "syncSource": "graph_sync" }`。
    - 目标推荐资料：`resourceNode -> goalNode`，`edge_type=recommended_resource`，metadata 包含 `{ "source": "learning_task_resource", "sourceId": 61, "goalId": 13, "planId": 17, "taskId": 61, "syncSource": "graph_sync" }`。
    - 目标薄弱点：`weaknessNode -> goalNode`，`edge_type=has_weakness`，metadata 包含 `{ "source": "knowledge_suggestion" 或 "graph_sync", "sourceId": <suggestionId 或 nodeId>, "goalId": 13, "syncSource": "graph_sync" }`。

### knowledge_suggestion

- **用途**：AI Coach 从对话、计划生成或上下文分析中提出的待确认上下文建议。该表只保存 AI 推断和候选写入内容，不直接代表已确认事实；用户确认后才允许后端写入 `knowledge_node` / `knowledge_edge`、`learning_profile` 白名单字段、`learning_goal` 或 `learning_plan` / `learning_task`。
- **DDL**：
  ```sql
  CREATE TABLE knowledge_suggestion (
    id                       BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id                 BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    suggestion_type          VARCHAR(64)     NOT NULL              COMMENT 'weakness/resource/context_update/edge/goal_update/plan_update',
    status                   VARCHAR(32)     NOT NULL DEFAULT 'pending' COMMENT 'pending/accepted/rejected/expired',
    goal_id                  BIGINT UNSIGNED NULL                  COMMENT '关联 learning_goal.id，可空',
    source_conversation_id   BIGINT UNSIGNED NULL                  COMMENT '来源 agent_conversation.id，可空',
    source_message_id        BIGINT UNSIGNED NULL                  COMMENT '来源 agent_message.id，可空',
    title                    VARCHAR(128)    NOT NULL              COMMENT '面向用户的建议标题',
    description              TEXT            NULL                  COMMENT '面向用户的建议说明',
    payload                  JSON            NOT NULL              COMMENT '确认后要写入的结构化内容',
    reason                   TEXT            NULL                  COMMENT 'AI 给出该建议的依据',
    dedupe_key               VARCHAR(191)    NOT NULL              COMMENT '去重键，避免同一上下文重复建议',
    created_at               DATETIME(3)     NOT NULL,
    updated_at               DATETIME(3)     NOT NULL,
    resolved_at              DATETIME(3)     NULL                  COMMENT '确认、拒绝或过期时间',
    deleted_at               DATETIME(3)     NULL,
    UNIQUE KEY uk_owner_dedupe (owner_id, dedupe_key),
    KEY idx_owner_status_created (owner_id, status, created_at),
    KEY idx_owner_goal_status (owner_id, goal_id, status),
    KEY idx_owner_source (owner_id, source_conversation_id, source_message_id),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='AI 教练上下文待确认建议';
  ```
- **索引**：
  - `uk_owner_dedupe(owner_id, dedupe_key)`：避免同一 owner 下重复建议；被拒绝建议保留为 `rejected`，同一 `dedupe_key` 不再重复创建 pending。
  - `idx_owner_status_created(owner_id, status, created_at)`：支撑待确认建议列表按状态和创建时间查询。
  - `idx_owner_goal_status(owner_id, goal_id, status)`：支撑目标详情页查询相关待确认建议。
  - `idx_owner_source(owner_id, source_conversation_id, source_message_id)`：支撑从 AI Coach 对话回溯建议来源。
  - `idx_deleted_at`：GORM 软删除查询过滤。
- **枚举约定**：
  - `suggestion_type`：`weakness` / `resource` / `context_update` / `edge` / `goal_update` / `plan_update`。
  - `status`：`pending` / `accepted` / `rejected` / `expired`。
- **payload 约定**：
  - **语义分流优先级**：计划 > 目标 > 画像。出现明确时间、频率、周次或任务列表时必须优先生成 `plan_update`；只有稳定长期特征才进入 `context_update/profile_update`，禁止把具体月份计划、周计划或任务列表塞进 `learningPreference`。
  - `weakness`：描述目标或技能上的卡点，确认后可写入 `knowledge_node(node_type=weakness)` 和 `has_weakness` 关系。
  - `resource`：描述推荐资料，确认后可写入 `knowledge_node(node_type=resource)` 和 `recommended_resource` 关系。
  - `context_update`：第一版只支持画像更新建议，payload 必须是 `{ "target": "learning_profile", "updateType": "profile_update", "patch": { ... } }`；确认后只允许 patch `learning_profile` 白名单字段。
  - `edge`：描述两个既有上下文节点之间的新关系，确认后可写入 `knowledge_edge`。
  - `goal_update`：描述学习目标新增或更新，payload 必须是 `{ "target": "learning_goal", "updateType": "goal_update", "goal": { ... } }`；`goal` 只允许 `title`、`description`、`goalType`、`priority`、`deadline`、`status`。若建议本身带 `goal_id`，确认后更新该目标；否则创建新目标。
  - `plan_update`：描述学习计划新增或更新，payload 必须是 `{ "target": "learning_plan", "updateType": "plan_update", "plan": { ... }, "tasks": [ ... ] }`；`plan` 只允许 `goalId`、`title`、`description`、`source`、`status`、`startDate`、`endDate`，`tasks` 只允许 `title`、`description`、`taskType`、`status`、`priority`、`estimatedMinutes`、`dueDate`、`sortOrder`。确认后写入 `learning_plan`，并可创建关联 `learning_task`。
- **关联接口**：`GET/POST /api/private/learning/knowledge/suggestions`、`POST /api/private/learning/knowledge/suggestions/:id/accept`、`POST /api/private/learning/knowledge/suggestions/:id/reject`。
- **备注**：
  - AI / Agent 只能创建 `pending` 建议，不能直接写 `knowledge_node` / `knowledge_edge`。
  - `accept` 动作由 Go 后端在事务中将建议转换为正式上下文，并将 `status` 改为 `accepted`。
  - `context_update/profile_update` 的白名单字段固定为 `targetRole`、`backgroundSummary`、`skillSummary`、`weaknessSummary`、`learningPreference`、`resumeSnapshot`；非白名单字段、非 `learning_profile` target、非 `profile_update` updateType 必须拒绝。
  - `goal_update` / `plan_update` 必须独立成卡片展示，前端文案分别为“更新学习目标 / 新增学习计划”。同一次对话中若同时出现目标和计划，允许拆成两张待确认建议。
  - `reject` 动作只标记 `rejected` 和 `resolved_at`，不删除记录，避免同一建议反复出现。
  - `dedupe_key` 由服务端根据 `owner_id + goal_id + suggestion_type + payload` 规范化后计算，客户端传入值仅作参考或忽略。

## 已冻结表（Stage 13 / FB-10）

> 状态：✅ 已重冻于 2026-07-20；后续业务代码必须以本节新契约为准。
> 设计源：`docs/superpowers/specs/2026-07-14-interview-review-notion-knowledge-design.md`。

### resume_document

- **用途**：保存当前 owner 的简历文件元数据和 embedding 处理状态；每个 owner 只有一条当前记录，上传新简历替换旧版本。
- **DDL**：
  ```sql
  CREATE TABLE resume_document (
    id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id          BIGINT UNSIGNED NOT NULL,
    version           INT             NOT NULL DEFAULT 1,
    original_filename VARCHAR(255)    NOT NULL,
    storage_key       VARCHAR(512)    NOT NULL COMMENT 'resume/<owner_id>/current.pdf',
    mime_type         VARCHAR(128)    NOT NULL DEFAULT 'application/pdf',
    file_size_bytes   BIGINT UNSIGNED NOT NULL,
    sha256            CHAR(64)        NOT NULL,
    status            VARCHAR(32)     NOT NULL DEFAULT 'processing' COMMENT 'processing/ready/failed',
    chunk_count       INT             NOT NULL DEFAULT 0,
    failure_message   VARCHAR(512)    NULL,
    created_at        DATETIME(3)     NOT NULL,
    updated_at        DATETIME(3)     NOT NULL,
    deleted_at        DATETIME(3)     NULL,
    UNIQUE KEY uk_resume_owner (owner_id),
    UNIQUE KEY uk_resume_storage (storage_key),
    KEY idx_resume_status (owner_id, status),
    KEY idx_resume_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='当前用户简历元数据';
  ```
- **替换约束**：同一 owner 的新上传必须在事务中删除旧文件、删除旧 `memory_vectors` 中 `source_type=resume_chunk` 的记录，再写入新文件和新版本；失败不能暴露半成品向量。
- **隐私约束**：查询接口不返回简历全文、storage 真实路径或 embedding；`storage_key` 仅由服务端生成。
- **关联接口**：`PUT/GET /api/private/learning/resume`。

### `memory_vectors`（SQLite / `source_type=resume_chunk`）

- **用途**：保存可重建的简历向量缓存，不是业务真源；Notion 向量仍使用独立 Elasticsearch 私有索引。
- **DDL**：
  ```sql
  CREATE TABLE memory_vectors (
    id             TEXT PRIMARY KEY,
    owner_id       INTEGER NOT NULL,
    source_type    TEXT NOT NULL,
    source_id      TEXT NOT NULL,
    chunk_index    INTEGER NOT NULL,
    content        TEXT NOT NULL,
    embedding_json TEXT NOT NULL,
    metadata_json  TEXT NOT NULL DEFAULT '{}',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    UNIQUE (owner_id, source_type, source_id, chunk_index)
  );
  ```
- **约束**：`source_type` 第一版只允许 `resume_chunk`；embedding 维度由 provider 配置冻结，当前为 1536；chunk 约 1000 字符、overlap 约 150 字符；查询必须过滤 `owner_id` 和当前 `source_id`。
- **删除约束**：替换简历或 owner 删除简历时，按 `owner_id + source_type + source_id` 删除全部旧 chunk，不能只删除第一块或保留孤立向量。

### interview_review

- **用途**：保存一次私有面试复盘的元数据、状态、材料摘要和整体报告；问答原始文件不落库，简历文件由 `resume_document` 按 owner 目录维护，全文不写入 MySQL 或模型上下文。
- **DDL**：
  ```sql
  CREATE TABLE interview_review (
    id                    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id              BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
    title                 VARCHAR(128)    NOT NULL              COMMENT '复盘标题',
    company               VARCHAR(128)    NOT NULL DEFAULT ''   COMMENT '面试公司',
    position              VARCHAR(128)    NOT NULL DEFAULT ''   COMMENT '面试岗位',
    interview_round       VARCHAR(64)     NOT NULL DEFAULT ''   COMMENT '轮次，如一面/二面/HR面',
    interview_date        DATE            NULL                  COMMENT '面试日期',
    status                VARCHAR(32)     NOT NULL DEFAULT 'draft' COMMENT 'draft/parsing/ready/analyzing/completed/failed',
    failure_stage         VARCHAR(32)     NULL                  COMMENT 'parse/analysis',
    failure_message       VARCHAR(512)    NULL                  COMMENT '脱敏后的失败说明',
    jd_summary            TEXT            NULL                  COMMENT 'JD 摘要，不保存原始 JD 全文',
    resume_id             BIGINT UNSIGNED NULL                  COMMENT '分析时使用的 resume_document.id',
    resume_version        INT             NULL                  COMMENT '分析时使用的简历版本',
    resume_summary        JSON            NULL                  COMMENT '当前简历的结构化摘要快照',
    report_payload        JSON            NULL                  COMMENT '含平均分、评分理由、证据和整体总结的报告',
    knowledge_status      VARCHAR(32)     NOT NULL DEFAULT 'not_used' COMMENT 'not_used/fresh/cached/unavailable',
    knowledge_snapshot_at DATETIME(3)     NULL                  COMMENT '本次分析使用的私有 Notion 索引时间',
    analysis_version      VARCHAR(64)     NOT NULL DEFAULT ''   COMMENT '分析 prompt/schema 版本',
    created_at            DATETIME(3)     NOT NULL,
    updated_at            DATETIME(3)     NOT NULL,
    deleted_at            DATETIME(3)     NULL,
    KEY idx_owner_date (owner_id, interview_date, id),
    KEY idx_owner_status_updated (owner_id, status, updated_at),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='私有面试复盘';
  ```
- **状态约束**：正常流转为 `draft -> parsing -> ready -> analyzing -> completed`；解析或分析失败进入 `failed`，并用 `failure_stage` 区分。解析失败必须重新上传，分析失败可直接 retry。
- **报告 schema**：`report_payload` 至少包含 `averageScore`、`overallSummary`、`expressionHabits[]`、`thinkingStrengths[]`、`thinkingWeaknesses[]`、`historicalProgress[]`、`persistentProblems[]`、`newFindings[]`、`strengths[]`、`risks[]`、`actionSuggestionIds[]`。
- **关联接口**：Stage 13 全部 `/api/private/learning/interview-reviews*` 接口。

### interview_review_question

- **用途**：保存用户校正后的逐题问答、逐题分析和按需参考答案。
- **DDL**：
  ```sql
  CREATE TABLE interview_review_question (
    id                            BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id                      BIGINT UNSIGNED NOT NULL,
    review_id                     BIGINT UNSIGNED NOT NULL,
    sort_order                    INT             NOT NULL DEFAULT 0,
    question                      TEXT            NOT NULL,
    answer                        LONGTEXT        NOT NULL,
    question_type                 VARCHAR(32)     NOT NULL DEFAULT 'general_technical' COMMENT 'project_experience/internship_experience/general_technical/mixed',
    question_type_source          VARCHAR(16)     NOT NULL DEFAULT 'model' COMMENT 'model/user',
    analysis_payload              JSON            NULL              COMMENT '逐题结构化分析',
    reference_answer              LONGTEXT        NULL              COMMENT '按需生成的参考答案',
    reference_answer_generated_at DATETIME(3)     NULL,
    created_at                    DATETIME(3)     NOT NULL,
    updated_at                    DATETIME(3)     NOT NULL,
    deleted_at                    DATETIME(3)     NULL,
    KEY idx_review_sort (review_id, sort_order, id),
    KEY idx_owner_review (owner_id, review_id),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘逐题问答';
  ```
- **分类字段**：`question_type` 只允许 `project_experience`、`internship_experience`、`general_technical`、`mixed`；`question_type_source` 只允许 `model`、`user`。历史数据迁移为 `general_technical + model`。
- **逐题 schema**：`analysis_payload` 固定包含 `score`、`scoreRationale`、`answerEvidence`、`understanding`、`strengths[]`、`weaknesses[]`、`improvementAdvice[]`、`missingKeyPoints[]`、`summary`、`findings[]`、`improvementFramework[]`、`keyPoints[]`、`evidenceCitationIds[]`、`personalEvidenceStatus`、`questionType`、`questionTypeSource`、`retrievalStatus`、`evidenceUsage`；`score` 为 0-10 数字，锚点为 0/3/5/7/10，中间分数必须有理由。
- **归属约束**：所有查询和写入必须同时校验 `owner_id` 与 `review_id`；不依赖前端传入 owner。

### interview_review_citation

- **用途**：保存报告与本次回答、简历摘要、Notion 页面或 AI 通用建议之间的来源关联。
- **DDL**：
  ```sql
  CREATE TABLE interview_review_citation (
    id                    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id              BIGINT UNSIGNED NOT NULL,
    review_id             BIGINT UNSIGNED NOT NULL,
    question_id           BIGINT UNSIGNED NULL,
    scope_key             VARCHAR(128)    NOT NULL              COMMENT 'overall/question:<id>:analysis/question:<id>:reference',
    source_type           VARCHAR(32)     NOT NULL              COMMENT 'answer/resume/notion/ai_general',
    source_key            VARCHAR(128)    NOT NULL              COMMENT '本次分析 allowlist 中的稳定来源 key',
    source_title          VARCHAR(255)    NOT NULL DEFAULT '',
    source_url            VARCHAR(1024)   NULL                  COMMENT 'Notion 页面 URL，其他来源可空',
    notion_page_id        VARCHAR(64)     NULL,
    source_last_edited_at DATETIME(3)     NULL,
    content_hash          CHAR(64)        NULL,
    retrieved_at          DATETIME(3)     NOT NULL,
    created_at            DATETIME(3)     NOT NULL,
    updated_at            DATETIME(3)     NOT NULL,
    deleted_at            DATETIME(3)     NULL,
    UNIQUE KEY uk_review_scope_source (review_id, scope_key, source_key),
    KEY idx_owner_review (owner_id, review_id),
    KEY idx_question (question_id),
    KEY idx_notion_page (owner_id, notion_page_id),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘来源引用';
  ```
- **引用约束**：`source_type=notion` 时 `notion_page_id/source_title/source_url` 必填；模型返回的 `source_key` 必须存在于服务端本轮 allowlist。
- **引用粒度**：第一版只展示页面标题与 URL，不保存或展示 block 级定位。

### interview_review_action（Stage 13 去图谱闭环修订）

- **用途**：保存面试复盘生成的待确认训练行动。该表替代 Stage 13 对 `knowledge_suggestion` 的依赖，但不替代 Stage 12 AI Coach 的聊天建议基础设施。
- **DDL**：
  ```sql
  CREATE TABLE interview_review_action (
    id                    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id              BIGINT UNSIGNED NOT NULL,
    review_id             BIGINT UNSIGNED NOT NULL,
    finding_fingerprint   VARCHAR(128)    NOT NULL DEFAULT '',
    action_type           VARCHAR(32)     NOT NULL COMMENT 'goal_update / plan_update',
    status                VARCHAR(32)     NOT NULL DEFAULT 'pending' COMMENT 'pending / accepted / rejected / expired',
    goal_id               BIGINT UNSIGNED NULL,
    title                 VARCHAR(128)    NOT NULL,
    description           TEXT            NULL,
    reason                TEXT            NULL,
    payload               JSON            NOT NULL,
    evidence              JSON            NULL,
    dedupe_key            VARCHAR(128)    NOT NULL,
    resolved_at           DATETIME(3)     NULL,
    created_at            DATETIME(3)     NOT NULL,
    updated_at            DATETIME(3)     NOT NULL,
    deleted_at            DATETIME(3)     NULL,
    UNIQUE KEY uk_owner_dedupe (owner_id, dedupe_key),
    KEY idx_owner_review_status (owner_id, review_id, status),
    KEY idx_owner_goal_status (owner_id, goal_id, status),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘待确认训练行动';
  ```
- **约束**：`action_type` 仅允许 `goal_update` / `plan_update`。Agent 只能创建 `pending` 行动；只有用户 accept 后才允许写 `learning_goal`、`learning_plan`、`learning_task`。accept 不创建、更新或同步 `knowledge_node` / `knowledge_edge`。
- **payload 白名单**：`goal_update` 只允许 `title`、`description`、`goalType`、`priority`、`deadline`、`status`；`plan_update` 的 `plan` 只允许 `goalId`、`title`、`description`、`source`、`status`、`startDate`、`endDate`，`tasks` 只允许 `title`、`description`、`taskType`、`status`、`priority`、`estimatedMinutes`、`dueDate`、`sortOrder`。
- **关联接口**：`GET /api/private/learning/interview-reviews/:id`（返回 actions）、`POST /api/private/learning/interview-reviews/:id/actions/:actionId/accept`、`POST /api/private/learning/interview-reviews/:id/actions/:actionId/reject`。
- **删除语义**：删除复盘时将其 pending action 改为 `expired`；已确认 action 及其产生的学习目标、计划、任务和进度保留。

### interview_review_run（Stage 13 运行追踪）

- **用途**：保存一次面试复盘分析、重试或参考答案生成的脱敏运行摘要，支持 owner 按 `run_id` 排查检索状态、模型版本、耗时和失败原因；不保存简历全文、问答正文、Notion 正文、prompt、密钥或完整模型响应。
- **DDL**：
  ```sql
  CREATE TABLE interview_review_run (
    id                 BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
    owner_id           BIGINT UNSIGNED NOT NULL,
    review_id          BIGINT UNSIGNED NOT NULL,
    run_id             VARCHAR(96)     NOT NULL COMMENT '一次分析/重试/参考答案运行标识',
    run_type           VARCHAR(32)     NOT NULL COMMENT 'analyze / retry / reference_answer',
    status             VARCHAR(32)     NOT NULL DEFAULT 'running' COMMENT 'running / completed / failed',
    prompt_version     VARCHAR(64)     NOT NULL DEFAULT '',
    retrieval_summary  JSON            NULL COMMENT '固定 query 版本、按题来源状态/命中数、候选数和 citation 数量等脱敏摘要',
    tool_summary       JSON            NULL COMMENT '调用阶段和调用次数等脱敏摘要',
    tokens_used        INT UNSIGNED    NULL,
    duration_ms        BIGINT UNSIGNED NULL,
    error_type         VARCHAR(64)     NULL,
    error_message      VARCHAR(512)    NULL,
    started_at          DATETIME(3)    NOT NULL,
    finished_at         DATETIME(3)    NULL,
    created_at          DATETIME(3)    NOT NULL,
    updated_at          DATETIME(3)    NOT NULL,
    deleted_at          DATETIME(3)    NULL,
    UNIQUE KEY uk_owner_run (owner_id, run_id),
    KEY idx_owner_review_started (owner_id, review_id, started_at),
    KEY idx_owner_status (owner_id, status, updated_at),
    KEY idx_deleted_at (deleted_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘运行追踪';
  ```
- **写入边界**：Go 在分析/重试/参考答案开始时创建 `running` 记录，完成或失败时更新；重复的 analyzing 请求不创建第二条运行记录。
- **隐私边界**：`retrieval_summary` 只允许 `queryVersion`、整体计数和 `notion`/`resume` 来源级状态计数与最终选中计数；禁止题目 ID、问答正文、source key、URL、正文、embedding、prompt 和完整模型响应。`tool_summary` 只允许工具/阶段名称和次数；失败信息必须脱敏并截断到 512 字。
- **retrieval_summary 最小 JSON 形态**：`{ queryVersion, questionCount, hitCount, noMatchCount, unavailableCount, citationCount, notion: { hitCount, noMatchCount, unavailableCount, selectedCount }, resume: { hitCount, noMatchCount, unavailableCount, selectedCount } }`。每道题在每个来源的状态计数最多增加 1；`selectedCount` 只统计经过同页去重、来源 Top 3 和题型过滤后进入 citation/model context 的候选数量，不代表原始召回池大小。
- **关联接口**：`GET /api/private/learning/interview-reviews/:id/runs/:runId`。

### knowledge_suggestion Stage 13 来源扩展（历史契约，复盘闭环不再使用）

- **用途**：让复盘生成的 `weakness` / `plan_update` 建议可回溯到来源报告。
- **迁移 DDL**：
  ```sql
  ALTER TABLE knowledge_suggestion
    ADD COLUMN source_interview_review_id BIGINT UNSIGNED NULL
      COMMENT '来源 interview_review.id，可空' AFTER source_message_id,
    ADD KEY idx_owner_review_status (owner_id, source_interview_review_id, status);
  ```
- **删除语义**：软删除复盘时，同一事务把该复盘来源的 pending 建议改为 `expired`；accepted/rejected 建议和已经写入的正式学习数据保留。
- 2026-07-19 起，Stage 13 面试复盘不再创建或确认 `knowledge_suggestion`；面试复盘训练行动使用 `interview_review_action`，Stage 12 AI Coach 聊天仍可继续使用本表。

## 已冻结派生索引（Stage 13 / Elasticsearch）

### `private_notion_chunks_v1` / `private_notion_chunks_current`

- **用途**：保存 Notion 专用项目/实习/经历数据库的私有检索分块。ES 是可从 Notion 重建的派生缓存，不是业务真源；MySQL 不保存 chunk 正文。
- **索引 alias**：写入/读取使用 `private_notion_chunks_current`；实际物理索引使用版本名，当前 alias 已于 2026-07-26 原子切换到 `private_notion_chunks_v2`，旧 `private_notion_chunks_v1` 保留用于回滚。
- **Elasticsearch 8.x mapping**：
  ```json
  {
    "settings": {
      "number_of_shards": 1,
      "number_of_replicas": 0,
      "analysis": {
        "analyzer": {
          "private_notion_zh": { "type": "custom", "tokenizer": "ik_max_word" },
          "private_notion_search": { "type": "custom", "tokenizer": "ik_smart" }
        }
      }
    },
    "mappings": {
      "dynamic": "strict",
      "properties": {
        "owner_id": { "type": "keyword" },
        "notion_database_id": { "type": "keyword" },
        "notion_page_id": { "type": "keyword" },
        "page_title": {
          "type": "text", "analyzer": "private_notion_zh", "search_analyzer": "private_notion_search",
          "fields": { "keyword": { "type": "keyword" } }
        },
        "page_url": { "type": "keyword", "index": false },
        "last_edited_time": { "type": "date" },
        "content_hash": { "type": "keyword" },
        "chunk_index": { "type": "integer" },
        "content": { "type": "text", "analyzer": "private_notion_zh", "search_analyzer": "private_notion_search" },
        "embedding": { "type": "dense_vector", "dims": 1536, "index": true, "similarity": "cosine" },
        "indexed_at": { "type": "date" },
        "index_version": { "type": "keyword" }
      }
    }
  }
  ```
- **文档 ID**：`interview-notion:<owner_id>:<notion_database_id>:<notion_page_id>:<chunk_index>`，服务端生成，保证 bulk upsert 幂等。
- **隔离约束**：每次 BM25、kNN 或混合检索都必须硬过滤 `owner_id` 和 `notion_database_id`；ES 不对浏览器开放，不复用公开索引或公开查询接口。
- **检索约束**：第一版使用 BM25 + dense vector 混合检索，优先采用 ES RRF；返回结果必须再次经过 citation allowlist，模型不能覆盖页面标题和 URL。
- **同步约束**：页面 `last_edited_time` 或 `content_hash` 变化时，先按 owner/database/page 删除旧 chunk，再 bulk 写入新 chunk；页面删除必须删除其全部 chunk。`index_version` 变化时缓存失效。
- **降级约束**：ES 或 embedding 不可用时返回 `unavailable` 或使用最近私有索引，不得查询公开 `knowledge_vectors`。
- **环境变量**：`NOTION_INTERVIEW_KNOWLEDGE_DATABASE_ID`、`NOTION_TOKEN`、`ELASTICSEARCH_URL`、`ELASTICSEARCH_API_KEY`、`ELASTICSEARCH_INDEX_ALIAS`、`ELASTICSEARCH_INDEX_VERSION` 和 embedding provider 配置。`ELASTICSEARCH_INDEX_VERSION` 默认为 `v1` 兼容旧环境；当前本地生产 runtime 设置为 `v2`。当前用户确认的候选 database ID 由本地环境变量注入，不写入仓库。

### `private_notion_chunks_v2`（Stage 13 Parent-Child 派生索引）

- **状态**：✅ Parent-Child v2 mapping 已冻结并于 2026-07-26 完成真实重建；当前 `private_notion_chunks_current` alias 已切换到 v2。
- **物理索引**：`private_notion_chunks_v2`；真实重建为 9 页面、591 文档（238 parent、353 child），旧版 `private_notion_chunks_v1` 保留用于回滚。
- **版本字段**：新版文档统一使用 `chunking_version = 'parent-child-v1'` 和 `index_version = 'v2'`。
- **文档类型**：`doc_kind = 'parent'` 保存章节完整上下文，不写 embedding；`doc_kind = 'child'` 保存精确检索片段，必须带 `parent_id`，只有 child 写入 embedding。
- **新增字段**：`heading_path keyword[]`、`heading_path_text text + keyword`、`section_title text + keyword`、`heading_level integer`、`segment_index integer`、`doc_kind keyword`、`parent_id keyword`、`parent_index integer`、`parent_segment_index integer`、`chunking_version keyword`、`search_text text`。
- **检索约束**：BM25 和 kNN 必须同时过滤 `owner_id + notion_database_id + doc_kind=child`；命中 child 后使用同一 scope 的 `_mget` 按 `parent_id` 批量回填 parent，任一 parent 缺失、越权或版本错误时整次检索返回 `unavailable`。
- **ID 约束**：child 继续使用 `interview-notion:<owner>:<database>:<page>:<chunk_index>`；parent 使用 `interview-notion-parent:<owner>:<database>:<page>:<parent_index>:<parent_segment_index>`，服务端生成且不可由模型覆盖。
- **关联产物**：`elasticsearch/index-mapping-v2.json`、`elasticsearch/bootstrap-private-index-v2.sh`、`elasticsearch/rebuild-private-index-v2.sh`、`elasticsearch/switch-private-index-alias.sh`、`agent-service/scripts/rebuild_notion_index_v2.py`，以及 Agent v2 writer/retriever/snapshot/rebuild 自动化测试。

## 变更记录

| 日期 | 变更 | 触发原因 |
|------|------|----------|
| 2026-05-17 | 初始化文件，列出 Stage 2 候选表清单 | Harness 优化 P0 |
| 2026-05-19 | 冻结 4 张公开表 DDL；将 SDD 10.1 的 `deleted` 统一为 `deleted_at`（GORM 习惯）；明确 Stage 2 单 owner 模型下 `owner_id` 固定为 1；Stage 2 暂不落地 `created_by` / `updated_by` | Stage 2 Day 2 进入 Gate B |
| 2026-06-24 | 冻结 `knowledge_node` / `knowledge_edge` 两张私有学习知识图谱表；确认 MySQL 表结构表达图谱、不引入图数据库，AI 第一版只读图谱 | Stage 12 Day 1 进入 Gate B |
| 2026-07-04 | 冻结 `knowledge_suggestion` 待确认建议表；确认 AI 只能创建 pending 建议，用户确认后才写入正式上下文 | Stage 12 Day 7 建议确认流进入 Gate B |
| 2026-07-05 | 补充 `context_update/profile_update` payload 约定：确认后只 patch `learning_profile` 已冻结字段，不引入新表或新字段 | Stage 12 Day 11 画像更新建议契约补充 |
| 2026-07-07 | 补充建议语义分流：新增 `goal_update` / `plan_update` 建议类型，明确计划 > 目标 > 画像的分类优先级和写入边界 | Stage 12 语义分流设计补充 |
| 2026-07-10 | 补充 Day 10 图谱同步 metadata 约定：不新增表，使用 `source/sourceId/goalId/planId/taskId/syncSource` 记录系统同步来源，并冻结任务资料节点 slug 与 `recommended_resource` 边来源字段 | 支撑 `integrity` / `sync` 幂等修复当前目标图谱缺口 |
| 2026-07-14 | 冻结 Stage 13 面试复盘三张 MySQL 表、`knowledge_suggestion` 来源扩展和 Supabase 私有 Notion 向量索引 | 支撑文档复盘、页面级来源追溯和待确认学习行动闭环 |
| 2026-07-19 | 将 Stage 13 私有派生索引从 Supabase/pgvector 切换为 Elasticsearch 8.x + IK；冻结 mapping、alias、混合检索、owner/database 隔离和幂等文档 ID | 用户确认需要中文分词、BM25 + 向量混合检索和后续排序扩展 |
| 2026-07-21 | 冻结 `interview_review_run` 运行追踪表；只存脱敏检索/工具摘要、模型版本、token、耗时和错误，不保存原始材料或 prompt | 补齐 Stage 13 trace Gate E |
| 2026-07-24 | 冻结 `retrieval_summary` 的固定 query 版本、按题来源状态/命中数和候选计数；禁止正文、source key、URL、embedding 和 prompt | 支持 Stage 13 检索质量优化的脱敏 trace 统计 |
| 2026-07-20 | 重冻 `resume_document`、SQLite `memory_vectors.resume_chunk`、简历替换清理和逐题/整场 0-10 评分字段 | 简历独立长期维护，按题检索上下文，旧契约不得继续实现 |
| 2026-07-21 | 增加面试问题分类与可编辑来源字段；分析结果记录检索状态和个人证据使用状态 | 支持首次模型分类、用户校正，以及普通八股命中个人资料时仍禁止生成个人 citation |

## 已冻结表（跨复盘长期记忆 Phase 1）

> 本区块冻结面试复盘跨记忆链路的 schema。既有 Stage 13 表和语义不变；memory_event、当前投影、correction event 与 transactional_outbox 是新闭环的事件溯源边界。

### 1. 总体不变量

- 第一版事实来源只有 interview_review 分析；长期记忆不复用 agent_memory、knowledge_node、knowledge_edge 或 knowledge_suggestion 承载事件溯源。
- memory_event 和 memory_correction_event 是不可变事件；不得 UPDATE 业务内容、owner、owner_sequence、输入哈希、操作类型或证据。纠错、删除、重分析替代和恢复都追加事件。
- memory_topic_mastery_current 与 memory_finding_current 是可删除重建的查询投影，不是真源。正常写入可以增量更新；发生删除、替代、MERGE、RESTORE 或重放校验时按 owner_sequence 全量重放。
- 事件、投影和 transactional_outbox 必须在同一 MySQL 事务中提交。事务回滚不能留下半个事件、半份投影或孤立 outbox。
- 所有表都带 owner_id，所有唯一键、索引和查询都必须包含 owner 语义；服务端从 JWT 注入 owner，不能信任客户端字段。
- 所有时间使用 DATETIME(3) UTC；JSON 字段只存结构化、脱敏且有上限的内容，不存问答全文、完整简历、Notion 正文、prompt、密钥或完整模型响应。

### 2. memory_event

用途：保存一次通过后端校验的面试复盘记忆增量，包括合法候选、NOOP 和删除/重分析替代产生的失效语义。它是画像重放、审计和 ES 重建的唯一事实事件源。

~~~sql
CREATE TABLE memory_event (
  id                       BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id                 BIGINT UNSIGNED NOT NULL,
  owner_sequence           BIGINT UNSIGNED NOT NULL,
  review_id                BIGINT UNSIGNED NOT NULL,
  run_id                   VARCHAR(96)     NOT NULL,
  event_type               VARCHAR(32)     NOT NULL,
  event_status              VARCHAR(32)     NOT NULL DEFAULT 'effective',
  memory_schema_version    VARCHAR(32)     NOT NULL,
  normalized_input_hash    CHAR(64)        NOT NULL,
  idempotency_key          VARCHAR(256)    NOT NULL,
  candidate_count          SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  accepted_candidate_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  rejected_candidate_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  payload                  JSON            NOT NULL,
  validation_summary       JSON            NULL,
  created_at               DATETIME(3)     NOT NULL,
  UNIQUE KEY uk_memory_owner_sequence (owner_id, owner_sequence),
  UNIQUE KEY uk_memory_owner_idempotency (owner_id, idempotency_key),
  KEY idx_memory_owner_review_sequence (owner_id, review_id, owner_sequence),
  KEY idx_memory_owner_hash (owner_id, normalized_input_hash),
  KEY idx_memory_owner_status_sequence (owner_id, event_status, owner_sequence),
  KEY idx_memory_owner_created (owner_id, created_at, id),
  CONSTRAINT chk_memory_event_type CHECK (event_type IN ('REVIEW_APPLY','REVIEW_REPLACE','REVIEW_DELETE')),
  CONSTRAINT chk_memory_event_status CHECK (event_status IN ('effective','superseded','invalidated')),
  CONSTRAINT chk_memory_event_hash CHECK (normalized_input_hash REGEXP '^[0-9a-f]{64}$')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='跨复盘长期记忆不可变事件';
~~~

- event_status 是重放查询得到的派生状态；如果数据库实现需要保存状态缓存，也只能由重放器按事件生成，不能被业务 handler 任意编辑。事件的原始内容仍不可变。
- event_type=REVIEW_APPLY 用于首次或普通新的分析；REVIEW_REPLACE 携带被替代事件 ID 列表，旧事件不删除但不再参与当前投影；REVIEW_DELETE 携带该 review 的有效事件 ID 列表，使其来源事实失效。列表存于 payload，事件本身仍可审计。
- payload 顶层包含 normalizedCandidates、sourceReviewId、sourceQuestionIds、inputSnapshot（仅版本/哈希/计数）和 supersedesEventIds；normalizedCandidates 最多 32 个，字符串/证据长度遵守 API 契约。
- validation_summary 只保存 accepted/rejected 数量、候选 ID、机器错误类型和最多 512 字符的脱敏原因；不保存原始模型响应。
- NOOP 必须作为合法 candidate 进入 payload，以便证明一次分析已被处理；retry 不新增相同幂等键的事件。
- review_id、run_id 必须指向当前 owner 的现有复盘/运行记录；删除复盘时保持既有 Stage 13 软删除和 pending action 过期语义，并在同一事务追加 REVIEW_DELETE。

### 3. memory_topic_mastery_current

用途：按 owner 和规范化主题保存最新掌握度投影，供画像查询和下一次复盘上下文读取；它由 memory_event/correction event 重放产生。

~~~sql
CREATE TABLE memory_topic_mastery_current (
  id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id        BIGINT UNSIGNED NOT NULL,
  topic_key       VARCHAR(128)    NOT NULL,
  topic_label     VARCHAR(128)    NOT NULL,
  mastery_score   DECIMAL(5,2)    NOT NULL DEFAULT 0.00,
  confidence      DECIMAL(4,3)    NOT NULL DEFAULT 0.000,
  trend           VARCHAR(16)     NOT NULL DEFAULT 'unknown',
  status          VARCHAR(16)     NOT NULL DEFAULT 'active',
  times_seen      INT UNSIGNED    NOT NULL DEFAULT 0,
  evidence_count  INT UNSIGNED    NOT NULL DEFAULT 0,
  first_seen_at   DATETIME(3)     NULL,
  last_seen_at    DATETIME(3)     NULL,
  last_event_id   BIGINT UNSIGNED NULL,
  updated_at      DATETIME(3)     NOT NULL,
  UNIQUE KEY uk_topic_owner_topic (owner_id, topic_key),
  KEY idx_topic_owner_status_trend (owner_id, status, trend, updated_at),
  KEY idx_topic_owner_last_seen (owner_id, last_seen_at, id),
  KEY idx_topic_last_event (owner_id, last_event_id),
  CONSTRAINT chk_topic_mastery_score CHECK (mastery_score >= 0.00 AND mastery_score <= 100.00),
  CONSTRAINT chk_topic_confidence CHECK (confidence >= 0.000 AND confidence <= 1.000),
  CONSTRAINT chk_topic_trend CHECK (trend IN ('improving','stable','declining','unknown')),
  CONSTRAINT chk_topic_status CHECK (status IN ('active','archived','invalid'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='跨复盘主题掌握度当前投影';
~~~

- mastery_score 永远限制在 0-100；单个 candidate 的 masteryDelta 由后端限制为 -5.00..10.00 后再应用，不能由模型直接覆盖。
- 同一复盘的多道题支持同一 topic 时，times_seen 每个 memory event 最多增加 1，evidence_count 可按合法证据条数增加。
- trend 由最近有效事件序列确定，不能由客户端写入；缺少足够历史时为 unknown。

### 4. memory_finding_current

用途：保存薄弱点、强项、表达/沟通模式和思维模式的当前 canonical 投影，支持 active/improved/regressed/archived/invalid/merged 查询、来源计数和下一次复盘过滤。

~~~sql
CREATE TABLE memory_finding_current (
  id                        BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id                  BIGINT UNSIGNED NOT NULL,
  canonical_fingerprint    VARCHAR(128)    NOT NULL,
  subject_type              VARCHAR(32)     NOT NULL,
  title                     VARCHAR(160)    NOT NULL,
  observation               VARCHAR(1000)   NOT NULL,
  aliases                   JSON            NULL,
  severity                  VARCHAR(16)     NOT NULL DEFAULT 'none',
  status                    VARCHAR(16)     NOT NULL DEFAULT 'active',
  confidence                DECIMAL(4,3)    NOT NULL DEFAULT 0.000,
  times_seen                INT UNSIGNED    NOT NULL DEFAULT 0,
  evidence_count            INT UNSIGNED    NOT NULL DEFAULT 0,
  first_seen_at             DATETIME(3)     NULL,
  last_seen_at              DATETIME(3)     NULL,
  last_event_id             BIGINT UNSIGNED NULL,
  merged_into_fingerprint   VARCHAR(128)    NULL,
  evidence_summary          JSON            NULL,
  updated_at                DATETIME(3)     NOT NULL,
  UNIQUE KEY uk_finding_owner_fingerprint (owner_id, canonical_fingerprint),
  KEY idx_finding_owner_status_type (owner_id, status, subject_type, updated_at),
  KEY idx_finding_owner_last_seen (owner_id, last_seen_at, id),
  KEY idx_finding_owner_merged_into (owner_id, merged_into_fingerprint),
  KEY idx_finding_owner_last_event (owner_id, last_event_id),
  CONSTRAINT chk_finding_type CHECK (subject_type IN ('finding','strength','behavior_signal','communication_pattern','thinking_pattern')),
  CONSTRAINT chk_finding_severity CHECK (severity IN ('none','low','medium','high')),
  CONSTRAINT chk_finding_status CHECK (status IN ('active','improved','regressed','archived','invalid','merged')),
  CONSTRAINT chk_finding_confidence CHECK (confidence >= 0.000 AND confidence <= 1.000)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='跨复盘事实当前投影';
~~~

- canonical_fingerprint 是 owner 内稳定业务键，不得使用随机值；无法可靠匹配时创建新 finding，不强行合并。
- aliases 最多 8 项，每项最多 128 字符；evidence_summary 只保存最多 8 条 question/citation/quote 摘要，单条 quote 最多 500 字符。
- MERGE 不删除源 finding：源行变为 merged，写入 merged_into_fingerprint；目标 finding 的计数、证据和生命周期由完整重放得到。MARK_INVALID 和 ARCHIVE 也保留源行和历史证据。
- status 是当前投影状态，不能被普通 CRUD 修改；唯一合法变化来自 memory event 或 correction event 重放。

### 5. memory_correction_event

用途：保存 owner 对长期记忆的人工修正。它是不可变事件，不直接覆盖画像值，重放时与 memory_event 按 owner_sequence 一起应用。

~~~sql
CREATE TABLE memory_correction_event (
  id                         BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id                   BIGINT UNSIGNED NOT NULL,
  owner_sequence             BIGINT UNSIGNED NOT NULL,
  correction_type            VARCHAR(16)     NOT NULL,
  target_type                VARCHAR(32)     NOT NULL,
  target_key                 VARCHAR(128)    NOT NULL,
  target_event_id            BIGINT UNSIGNED NULL,
  merge_target_fingerprint   VARCHAR(128)    NULL,
  reversal_of_correction_id  BIGINT UNSIGNED NULL,
  reason                     VARCHAR(500)    NOT NULL,
  payload                    JSON            NOT NULL,
  idempotency_key            VARCHAR(128)    NOT NULL,
  created_at                 DATETIME(3)     NOT NULL,
  UNIQUE KEY uk_correction_owner_sequence (owner_id, owner_sequence),
  UNIQUE KEY uk_correction_owner_idempotency (owner_id, idempotency_key),
  KEY idx_correction_owner_target (owner_id, target_type, target_key, created_at),
  KEY idx_correction_owner_type_sequence (owner_id, correction_type, owner_sequence),
  KEY idx_correction_owner_review_event (owner_id, target_event_id),
  CONSTRAINT chk_correction_type CHECK (correction_type IN ('MARK_INVALID','ARCHIVE','MERGE','RESTORE')),
  CONSTRAINT chk_correction_target CHECK (target_type IN ('finding','topic_mastery','memory_event')),
  CONSTRAINT chk_correction_reason CHECK (CHAR_LENGTH(reason) BETWEEN 1 AND 500)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='跨复盘人工修正不可变事件';
~~~

- MARK_INVALID 使目标事件/事实不进入默认画像或 ES 召回；ARCHIVE 保留历史但排除默认训练重点；MERGE 把 finding 指向已存在 canonical fingerprint；RESTORE 只撤销一条尚未撤销的 correction event 的效果。
- MERGE 必须有 merge_target_fingerprint 且不能等于 target_key；RESTORE 必须有 reversal_of_correction_id，并且目标修正属于同一 owner、尚未被另一 RESTORE 撤销。
- payload 保存修正时的目标快照哈希、校验结果和必要的 merge/reversal 信息，不保存完整原始材料。事件插入后不得修改 reason 或 payload。
- 修正接口的 Idempotency-Key 由应用写入 idempotency_key；相同 owner/key 且请求等价时复用原 correction event，不重复重放；相同 key 对应不同 payload 返回冲突。

### 6. transactional_outbox

用途：记录从 MySQL 事件/投影到 Elasticsearch 私有记忆派生索引的可靠投递任务。它不是事实源，不承载画像状态，也不允许浏览器直接修改。

~~~sql
CREATE TABLE transactional_outbox (
  id                 BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id           BIGINT UNSIGNED NOT NULL,
  aggregate_type     VARCHAR(32)     NOT NULL,
  aggregate_id       BIGINT UNSIGNED NOT NULL,
  event_id           BIGINT UNSIGNED NULL,
  operation_type     VARCHAR(32)     NOT NULL,
  status             VARCHAR(16)     NOT NULL DEFAULT 'pending',
  attempts           SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  lease_token        VARCHAR(96)     NULL,
  lease_expires_at   DATETIME(3)     NULL,
  next_retry_at      DATETIME(3)     NULL,
  last_error_type    VARCHAR(64)     NULL,
  last_error_message VARCHAR(512)    NULL,
  sent_at            DATETIME(3)     NULL,
  created_at         DATETIME(3)     NOT NULL,
  updated_at         DATETIME(3)     NOT NULL,
  UNIQUE KEY uk_outbox_owner_aggregate_operation (owner_id, aggregate_type, aggregate_id, operation_type),
  KEY idx_outbox_worker_status_retry (status, next_retry_at, id),
  KEY idx_outbox_owner_status_updated (owner_id, status, updated_at),
  KEY idx_outbox_owner_event (owner_id, event_id),
  KEY idx_outbox_lease_expiry (status, lease_expires_at),
  CONSTRAINT chk_outbox_aggregate_type CHECK (aggregate_type IN ('memory_event','memory_correction_event')),
  CONSTRAINT chk_outbox_operation CHECK (operation_type IN ('INDEX_UPSERT','INDEX_INVALIDATE','OWNER_REBUILD')),
  CONSTRAINT chk_outbox_status CHECK (status IN ('pending','leased','sent','retry','dead_letter')),
  CONSTRAINT chk_outbox_attempts CHECK (attempts >= 0 AND attempts <= 20)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='跨复盘长期记忆 transactional outbox';
~~~

- 新事件与 outbox 在同一事务中插入；worker 通过租约领取 pending/retry，租约过期可重新领取。成功为 sent，暂时失败按指数退避为 retry，超过 20 次为 dead_letter。
- ES 文档 ID 固定为 memory:<owner_id>:<event_id>:<fact_index>；重复投递必须 upsert 到同一文档 ID，不得产生重复事实。OWNER_REBUILD 用于从 MySQL 有效事件重建派生索引，不能改变 MySQL 投影。
- last_error_message 最多 512 字符且必须脱敏；不保存 ES 响应正文、凭据或 embedding。lease_token 仅供 worker 内部使用，不通过 API 返回。
- outbox retry/dead_letter 只代表派生层投递状态，不代表复盘报告或 MySQL 画像失败。ES 恢复后必须能从未失效事件和当前 correction 状态补齐或重建。

### 7. 删除、重分析替代、幂等和 owner 隔离

- 复盘删除：沿用 Stage 13 的复盘软删除和 pending action 过期；同一事务追加 memory_event.event_type=REVIEW_DELETE，引用该 review 的所有有效事件。事件和 evidence 不物理删除，重放后对应 topic/finding 不再作为 active/default recall。
- 重分析替代：输入哈希未变化时是 retry，只复用原事件；输入材料、题型、简历版本或分析输入发生实质变化时追加 REVIEW_REPLACE，新事件携带被替代事件 ID，旧事件保持可审计但不再参与当前投影。新的合法候选重新计算计数，不能对旧投影做反向扣除。
- 事件幂等：memory_event 使用 (owner_id, idempotency_key)，其中 idempotency key 由 review_id + normalized_input_hash + memory_schema_version 组成；owner_sequence 在同一事务内单调递增。普通 retry 不新增事件、投影计数或 outbox。
- 修正幂等：memory_correction_event 使用 (owner_id, idempotency_key)；相同请求复用事件，不同请求冲突。修正事件也占用 owner_sequence，保证 correction 与 memory event 的重放顺序确定。
- owner 隔离：所有五张表的读写必须在 SQL 条件中带 owner_id；跨 owner 的 review、event、finding、topic、correction 或 outbox ID 按不存在处理。索引 worker、重建任务和 ES 查询也必须强制 owner 过滤。
- 删除与恢复：删除/失效只改变重放结果，不删除共享 finding 的其他复盘证据；RESTORE 只撤销对应人工修正，不能恢复已经被其他事件替代或删除的来源事实。

### 8. Phase 1 schema 验收边界

- 本区块已冻结五个持久化边界、字段/枚举/索引、不可变事件、删除/替代、幂等、重放和 owner 隔离。
- 后续可按本 schema 创建 migration、GORM model、repository、handler、worker 和 ES index；不得改变已有 Stage 13 DDL 或绕过事件重放边界。
