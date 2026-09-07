# OpenCloudOS Nginx 同源部署设计

## 目标

将已在本地验证的 Nginx 同源架构部署到 OpenCloudOS 服务器，同时保留服务器已有的
宝塔宿主机 Nginx 与 Maker 网站。

## 已知服务器边界

- 服务器为 OpenCloudOS 9.4，Docker 与 Docker Compose 已可用。
- 宿主机 `80` 已由宝塔管理的 Nginx 占用，服务现有 Maker 网站，不能占用或改写。
- 个人主页当前使用 `106.54.21.252:3000`，Go API 当前额外暴露于 `:18080`。
- 服务器 `/opt/personal-profile` 有未提交的部署修改，不允许通过 Git reset、checkout 或
  pull 覆盖。

## 目标架构

```text
浏览器
  -> http://106.54.21.252:3000
  -> 服务器宿主机 3000
  -> Docker Nginx 容器 80
     -> /      -> frontend:3000
     -> /api/* -> backend:8080
                   -> mysql:3306
```

Compose 中 Nginx 使用 `3000:80`。左侧是服务器宿主机端口，右侧是 Nginx 容器内部
端口；不复用宿主机现有 `80`。

浏览器访问 `/` 与 `/api/...` 的协议、IP 和端口相同，因此是同源访问。Nginx 根据
路径转发：`/` 到 Next.js，`/api/` 到 Go backend。frontend、backend 与 MySQL 不再
直接发布宿主机端口。

## 部署策略

1. 在服务器生成 MySQL 逻辑备份并验证文件存在；不执行 `docker compose down -v`，不
   删除生产数据卷。
2. 为服务器当前 Compose 文件创建带时间戳的远程备份。
3. 定向同步本次需要的 Nginx 配置、Compose 和 API client 改动；不使用会覆盖远程
   未提交修改的 Git 操作。
4. 服务端前端使用 `INTERNAL_API_BASE=http://backend:8080` 进行 Server Component
   内网访问；浏览器使用相对 `/api` 路径。
5. 移除 backend 的 `18080:8080` 与 frontend 的 `3000:3000` 直接映射，新增 Nginx
   的 `3000:80` 映射。
6. 构建并滚动重建 Compose 服务，验证健康状态、`/`、`/api/health`、公开数据和后台
   登录，再确认 `:18080` 不可访问。

## 安全与回滚

- 不读取或输出服务器 `.env` 中的密钥。
- 不修改宝塔宿主机 Nginx 或 Maker 网站配置。
- 任何远程 Compose 配置修改前先保留时间戳备份；若新服务无法启动，恢复该 Compose
  配置并以原端口映射重建。
- 数据库逻辑备份独立保存，回滚部署不删除或重建 MySQL 卷。

## 验收标准

1. 宿主机 Nginx 仍监听 `:80`，Maker 网站不受影响。
2. `docker compose ps` 显示 mysql、backend、frontend 健康，Nginx 正常运行。
3. `curl http://127.0.0.1:3000/` 返回 Next.js 页面。
4. `curl http://127.0.0.1:3000/api/health` 返回 Go 健康响应。
5. 公开数据和后台登录通过 `http://106.54.21.252:3000` 正常使用，浏览器不出现 CORS
   错误。
6. `:18080` 不再对外监听，MySQL 不发布宿主机端口。

## 不在本次范围

- 域名、HTTPS、宝塔 Nginx vhost 改造。
- 云安全组或防火墙规则变更。
- 数据库 schema/migration 重建、数据卷删除或备份恢复演练。
