# 公开 Daily 与 Agent 下架设计

## 目标

暂时移除公开站点的 Daily 和首页 Agent 入口，同时保留实现和后台能力，便于后续恢复。

## 方案

- 从公开导航移除 `Daily` 链接。
- 让 middleware 对 `/daily` 直接返回 HTTP 404；页面本身也调用 `notFound()` 作为兜底，不再读取 Notion Daily 数据。
- 从首页移除 `ChatWindow` 挂载，隐藏右下角“阿菥的 AI 助手”浮窗。
- 保留 `DailyClient`、Daily Notion 读取函数、`ChatWindow`、聊天 API 和后台私有 Agent 能力。

## 边界

本次只调整公开前端入口，不修改 API contract、数据库 schema、Notion 数据或 Agent 服务。公开聊天 API 仍可能被直接调用，但不会再从首页暴露入口。

## 验收

- 公开导航不再显示 `Daily`。
- 访问 `/daily` 返回 404，且不触发 Daily Notion 查询。
- 首页不显示 Agent 浮动按钮或聊天抽屉。
- `/blog` 等其他公开页面不受影响。
- `npm run type-check`、`npm run build`、`npm run harness:check` 通过。
