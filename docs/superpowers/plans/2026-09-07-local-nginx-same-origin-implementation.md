# 本地 Nginx 同源代理实施计划

## 闭环 1：Compose Nginx 网关

1. 新增 `nginx/default.conf`，将 `/` 代理至 `frontend:3000`，将 `/api/` 代理至
   `backend:8080`，并设置必要的代理请求头。
2. 在 `docker-compose.yml` 新增 `nginx` 服务，发布 `80:80` 并等待 frontend 健康。
3. 删除 frontend、backend 和 mysql 的宿主机端口映射，保留它们在 `app-network`
   内的服务名和容器端口。
4. 使用 `docker compose config`、`docker compose up -d --build`、
   `docker compose ps`、`curl http://localhost/` 与
   `curl http://localhost/api/health` 验收网关。

## 闭环 2：浏览器 API 同源路径

1. 修改 `lib/api/client.ts`：浏览器使用相对路径 `/api`，Next.js 服务端使用
   `INTERNAL_API_BASE` 指向 `http://backend:8080`。
2. 调整 Compose 前端环境变量，移除错误的 Docker 服务名 `NEXT_PUBLIC_API_BASE`，
   注入非公开的 `INTERNAL_API_BASE`。
3. 通过公开页数据加载、后台登录和浏览器网络请求验证浏览器 API 均经过 `/api`，
   且不出现 CORS 错误。
4. 运行 `npm run build` 和 `npm run harness:check`，将本次事实结果写入
   `progress-log.md`；仅在出现可复用新问题时更新 `pitfalls.md`。

## 明确不做

- 不在本地或服务器添加域名、HTTPS、防火墙规则、备份脚本或定时任务。
- 不修改 Go API 路由、API 契约、数据库 schema、migration 或业务 handler。
- 不修改既有无关 Docker、博客或 Notion 工作区变更。
