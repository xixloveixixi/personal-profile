# 本地 Nginx 同源代理设计

## 目标

在 Docker Compose 中将 Nginx 作为浏览器唯一访问入口。Nginx 在 `/` 转发
Next.js 前端，在 `/api/` 将 Go API 请求转发到后端服务，让本地环境拥有与
服务器部署一致的公网访问边界。

## 范围

本次只实现本地 Nginx 网关与同源 API 访问。不包含域名、HTTPS、云防火墙规则、
数据库定时备份或服务器自动化部署。

## 架构

```text
Browser
  -> http://localhost/
  -> nginx:80
     -> /      -> frontend:3000
     -> /api/* -> backend:8080
                   -> mysql:3306
```

`nginx` 将宿主机的 `80` 端口发布出来。`frontend`、`backend` 与 `mysql` 只
能在 Compose bridge 网络内访问。MySQL 保留命名数据卷，但不再发布宿主机端口。

## API 地址规则

浏览器代码请求相对路径 `/api/...`，因此网页和 API 属于同一来源。Nginx 将该请求
转发给 `backend:8080`。

Next.js Server Component 运行在 `frontend` 容器内，那里没有浏览器来源，不能用
相对 URL 请求 API。因此服务端 API 请求继续使用只在容器网络内有效的
`http://backend:8080`。API client 应在服务端选择内部地址，在浏览器中选择相对路径。

`NEXT_PUBLIC_*` 是浏览器构建期变量，不能存放仅 Docker 内部可解析的服务名。内部
API 地址应使用非公开环境变量。

## Nginx 行为

Nginx 配置两个 `location`：

- `/` 转发到 `frontend:3000`。
- `/api/` 转发到 `backend:8080`，并保留 `/api/` 请求路径。

Nginx 向上游转发原始主机、客户端 IP 与协议等请求头。访问日志和错误日志通过
`docker compose logs nginx` 查看。

## 异常处理

- 上游服务不存在或不健康时，由 Nginx 返回标准 `502` 响应。
- Go API 返回的业务错误仍由既有前端 API 错误处理逻辑负责。
- CORS 配置继续保持明确、收紧的直接访问策略；经由 Nginx 的链路为同源访问，不依赖
  CORS。

## 验收标准

1. `docker compose up -d --build` 能成功启动 `mysql`、`backend`、`frontend` 与
   `nginx`。
2. `curl http://localhost/` 返回成功的前端响应。
3. `curl http://localhost/api/health` 经由 Nginx 返回 Go 健康检查响应。
4. 公开页面仍能加载数据，后台登录在浏览器中可正常使用且不出现 CORS 错误。
5. `docker compose ps` 显示 frontend、backend 和 MySQL 没有宿主机端口映射，Nginx
   是唯一公开的 Web 入口。

## 延后工作

本地网关验收后，再单独完成域名与 HTTPS、生产密钥、云防火墙或安全组规则、数据库
备份排程与恢复验证，以及部署监控。
