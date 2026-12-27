# 生产部署 SOP（自建服务器 Docker Compose 栈）

本文档是 http://106.54.21.252:3000 生产站点的唯一部署事实源。配置从服务器线上
状态回流进仓库：仓库自身即可完整表达生产部署，服务器不需要保留任何本地改动。

## 1. 架构总览

```text
浏览器 ──> 宿主 :3000 ──> nginx (nginx:1.27-alpine, 容器内 :80)
                            ├── /            ──> frontend:3000  (Next standalone, SSR)
                            ├── /_next/image ──> frontend:3000  (proxy_cache 30d + 对外 30d immutable)
                            ├── /_next/static──> frontend:3000  (对外 1y immutable)
                            └── /api/        ──> backend:8080   (Go API, 同源反代)

frontend ──(SSR 取数)──> backend:8080        INTERNAL_API_BASE=http://backend:8080
backend  ──────────────> mysql:3306          BACKEND_DB_DSN（密码来自 .env）
```

- 四个容器：`nginx`、`frontend`、`backend`、`mysql`，共享 `app-network`。
- **只有 nginx 暴露宿主端口 3000**；mysql/backend/frontend 的宿主端口在
  `deploy/docker-compose.override.yml` 中用 `!reset` 清空。
- 浏览器端 API 走同源相对路径 `/api`（`NEXT_PUBLIC_API_BASE` 构建期为空，
  由 nginx 反代到 Go 后端，无 CORS 问题）。

## 2. 文件与命令约定

| 文件 | 作用 |
| --- | --- |
| `docker-compose.yml`（仓库根） | 开发形态基础层：`docker compose up --build` 即可用（README 方式 A），不改 |
| `deploy/docker-compose.override.yml` | 生产层：清宿主端口、加 nginx、healthcheck、机密插值、logging/restart |
| `deploy/nginx/default.conf` | 生产 nginx 站点配置（只读挂载进 nginx 容器） |
| `deploy/.env.example` | 生产环境变量模板（变量名 + 占位说明，无真实值） |
| `.env`（仓库根，不入库） | 真实机密：`MYSQL_APP_PASSWORD`、`JWT_SECRET`、`NOTION_TOKEN`、`NOTION_DATABASE_ID` |
| `backups/`（服务器本地，不入库） | mysqldump 备份目录 |

**版本要求：Docker Compose >= v2.24.4**（override 使用 `!reset` 标签清空宿主端口，
旧版本会解析失败）。检查：`docker compose version`。

所有命令**必须在仓库根目录**（服务器上为 `/opt/personal-profile`）执行，项目目录
决定 compose 变量插值读取的 `.env` 位置与相对挂载路径的解析。下文用简写：

```bash
cd /opt/personal-profile
COMPOSE="docker compose -f docker-compose.yml -f deploy/docker-compose.override.yml"
```

> 项目名默认取目录名 `personal-profile`，容器名/卷名（含数据卷
> `personal-profile_mysql_data`）由此派生。**不要重命名目录**，否则 compose 会视为
> 新项目、挂不上既有数据卷。
>
> 可选便利：在根目录 `.env` 中加一行
> `COMPOSE_FILE=docker-compose.yml:deploy/docker-compose.override.yml`，
> 之后在服务器上直接 `docker compose up -d` 即为生产形态（注意这会让同目录的
> 裸 compose 命令全部变成生产语义）。

## 3. 首次部署

```bash
git clone https://github.com/xixloveixixi/personal-profile /opt/personal-profile
cd /opt/personal-profile
cp deploy/.env.example .env && chmod 600 .env
# 编辑 .env 填入真实值（MYSQL_APP_PASSWORD / JWT_SECRET / NOTION_TOKEN / NOTION_DATABASE_ID）
mkdir -p backups
$COMPOSE up -d --build
```

首次启动时 mysql 容器会按文件名顺序执行 `backend/migrations/*.sql`
（`docker-entrypoint-initdb.d`），完成建表与种子数据。

## 4. 日常更新 / 发版 SOP

### 4.1 更新前备份（必做）

```bash
# 记录当前可运行的 HEAD（回滚锚点）
git rev-parse HEAD | tee -a backups/HEAD.log

# 导出数据库（--single-transaction 不锁 InnoDB 表）
set -a; . ./.env; set +a   # 让当前 shell 拿到 MYSQL_APP_PASSWORD
$COMPOSE exec -T -e MYSQL_PWD="$MYSQL_APP_PASSWORD" mysql \
  mysqldump -upp_app --single-transaction --default-character-set=utf8mb4 personal_profile \
  > "backups/personal_profile_$(date +%Y%m%d_%H%M%S).sql"
```

### 4.2 拉取代码并重建

```bash
git pull
$COMPOSE build
$COMPOSE up -d
```

`up -d` 只会重建配置/镜像有变化的容器；mysql 容器不受影响（数据在卷里）。

构建如遇网络超时（`go mod download` / `npm ci`），见第 10 节：构建默认走国内
镜像源，并可用 `--build-arg` 覆盖。

### 4.3 数据库 migration 必须手工灌（重要）

`docker-entrypoint-initdb.d` **只在数据卷首次初始化时执行**。对已运行的生产库，
新增的 `backend/migrations/*.sql` 不会自动生效，发版前须逐个手工执行：

```bash
set -a; . ./.env; set +a
# 先看本次 pull 新增了哪些 migration
git diff --name-only HEAD@{1} HEAD -- backend/migrations/

# 对每个新增文件执行（按文件名顺序）：
$COMPOSE exec -T -e MYSQL_PWD="$MYSQL_APP_PASSWORD" mysql \
  mysql -upp_app --default-character-set=utf8mb4 personal_profile \
  < backend/migrations/<新增文件>.sql
```

> 含中文的 SQL 必须以 utf8mb4 解析：全部 migration/seed 文件首行已内置
> `SET NAMES utf8mb4;`（与线上初始化行为一致；服务器侧曾误加为重复两行，
> 仓库已去重为单行）。手工灌库时仍建议带 `--default-character-set=utf8mb4`
> 双保险。

## 5. 发版验证清单

```bash
# 1) 后端健康检查（走 nginx 同源入口；生产 backend 无宿主端口，不要 curl :8080）
curl -s http://127.0.0.1:3000/api/health

# 2) 公开数据接口
curl -s http://127.0.0.1:3000/api/public/profile | head -c 300

# 3) 首页 SSR 正常（有 <title> 且非错误页）
curl -s http://127.0.0.1:3000/ | grep -o '<title>[^<]*</title>'

# 4) 四容器状态：mysql/backend/frontend 应为 healthy，nginx 为 Up
$COMPOSE ps
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
```

浏览器侧抽查：打开 http://106.54.21.252:3000 ，DevTools Network 中 `/api/*` 请求
应指向同源 `106.54.21.252:3000`（而不是 `backend:8080` 或 `localhost:8080`）。

### 构建期变量验证（NEXT_PUBLIC_* 烤入检查）

`NEXT_PUBLIC_API_BASE` 是构建期烤入浏览器 bundle 的，运行时改环境变量无效。
按本仓库构建的生产镜像默认烤入空值（同源 `/api`）。构建后可静态验证 bundle 中
没有烤入任何绝对 API 地址：

```bash
$COMPOSE exec -T frontend \
  sh -c "grep -rho 'http://[A-Za-z0-9.:_-]*8080[A-Za-z0-9./_-]*' .next/static/chunks | sort -u"
# 期望：无输出
```

## 6. 回滚

```bash
# 代码回滚：checkout 更新前记录的 HEAD，重建并拉起
git checkout <旧HEAD>
$COMPOSE build
$COMPOSE up -d

# 数据库回滚（仅当本次发版灌过 migration 且需要撤销时）：
set -a; . ./.env; set +a
$COMPOSE exec -T -e MYSQL_PWD="$MYSQL_APP_PASSWORD" mysql \
  mysql -upp_app --default-character-set=utf8mb4 personal_profile \
  < backups/<发版前的dump>.sql
```

回滚后重新执行第 5 节验证清单。

## 7. 共享服务器警示（必读）

这台服务器**不是本项目的专用机**，还运行着：

- 宝塔面板及其管理服务
- maker-iot 站点
- 宿主机自己的 `mysqld`（:3306）和 `mongod`
- 多个与本项目无关的容器

因此：

- **只允许操作 personal-profile 栈**：`docker compose -f docker-compose.yml -f deploy/docker-compose.override.yml ...`、
  `/opt/personal-profile` 目录内的文件、以及明确属于本栈的容器。
- 严禁 `docker system prune -a`、`docker volume prune`、批量重启容器等全机操作。
- 严禁改动宿主 `mysqld`(:3306)/`mongod`/宝塔/其他站点。本项目 mysql 容器不映射
  宿主端口，与宿主 mysqld 不冲突。
- 端口占用：本栈只占宿主 :3000。

## 8. Vercel 维护页 middleware 不会在本服务器触发

仓库 `middleware.ts` 中的维护页逻辑只在满足以下任一条件时把请求重写到
`/maintenance`：

- `VERCEL_MAINTENANCE_MODE === 'true'`（本服务器未设置）；或
- 请求 hostname 以 `.vercel.app` 结尾（本服务器通过 IP `106.54.21.252` 访问）。

所以自建服务器部署不受维护页影响；Vercel 上的部署则恒定展示维护页（现状即如此）。
**不要**在生产 `.env` 或 compose 中设置 `VERCEL_MAINTENANCE_MODE`。

## 9. 已知边界与遗留事项

- `app/api/*` 的 Next 路由处理器（AI chat 等，已随学习工作台下线）在生产被
  nginx `/api/ → backend` 整体遮蔽，不可达；重新启用需在 nginx 增加更精确的
  location 区分。
- `BACKEND_CORS_ENABLED=false`：后端已实现该开关（默认 `true`）。同源 POST 浏览器
  仍会携带 `Origin`，开启校验且白名单未含生产入口时会返回 403 空响应（服务器登录
  曾实际触发，见 progress-log 2026-09-07）。生产经 nginx 同源反代故关闭校验；
  backend 无宿主端口，暴露面限于 nginx 入口。本地开发（方式 A）不受影响：
  默认 `true` + `BACKEND_CORS_ALLOWED_ORIGINS` / localhost:3000-3009 白名单仍生效。
- 历史设计/计划文档（`docs/superpowers/` 下 2026-09-07 nginx 同源系列）描述的是
  早期根级方案（根 `nginx/default.conf` + `docker-compose.server.override.yml`），
  该方案已统一进 `deploy/` 层并删除根级文件；语义一致且更完整（生产缓存块、机密
  插值、logging、SOP），部署一律以本目录为准。
- `MYSQL_ROOT_PASSWORD` 仍沿用基础 compose 中的历史默认值（生产数据卷首次初始化
  时已固化，事后改 compose 不影响既有卷）。生产 mysql 无宿主端口，暴露面限于
  docker 内部网络；后续加固可在维护窗口内 `ALTER USER` 并同步修改基础 compose。
- 备份目录 `backups/` 与 `.env` 均为服务器本地文件，已在 `.gitignore` 忽略，
  严禁提交。

## 10. 构建期网络（默认国内镜像源，可覆盖）

服务器（腾讯云，大陆网络）直连 `proxy.golang.org` / `registry.npmjs.org` 会超时
（旧镜像构建于网络环境不同的时期）。构建链路默认走国内镜像源，均为可覆盖的
构建参数：

| 环节 | ARG | 默认值 | 位置 |
| --- | --- | --- | --- |
| backend `go mod download` | `GOPROXY` | `https://goproxy.cn,direct` | `backend/Dockerfile` builder 阶段（`ENV GOPROXY=$GOPROXY`） |
| frontend `npm ci` | `NPM_REGISTRY` | `https://registry.npmmirror.com` | `Dockerfile` deps 阶段（`npm config set registry`；builder 阶段不跑 npm install，无需声明） |

覆盖示例（海外环境或内网制品库）：

```bash
$COMPOSE build \
  --build-arg GOPROXY=https://proxy.golang.org,direct \
  --build-arg NPM_REGISTRY=https://registry.npmjs.org
```

compose 级 `--build-arg` 会传给所有被构建的服务，Dockerfile 未声明的 ARG 会被
忽略（仅告警），可安全整包传。

其余构建期网络依赖已排查：两个 Dockerfile 无 `apk add`/字体/二进制下载，前端
无 `next/font/google`，lockfile 无需本地编译的原生依赖。基础镜像（node:20-alpine、
golang:1.26-alpine、alpine:3.19、nginx:1.27-alpine、mysql:8）的拉取由 Docker
daemon 配置决定，与上述 ARG 无关；如 pull 失败请给 daemon 配 registry-mirrors
或按 `docs/dev-harness/pitfalls.md` 的镜像源经验处理。
