# 云服务器部署指南（生产）

本文档说明如何把「面试陪练 Agent」部署到一台 Linux 云服务器（腾讯云轻量 / CVM、阿里云 ECS、华为云等均可），对外提供 HTTPS 访问。

> 适用场景：单机单实例部署。项目把「每个用户的自定义 API Key」保存在本地卷 `app-data`，因此不支持多副本 / 负载均衡横向扩展（见文末「部署限制」）。
> 本地开发 / 演示仍使用根目录 `docker-compose.yml` 与 `run.bat`，不受本文影响。

## 1. 部署架构

```
浏览器 / 手机
     │  HTTPS :443（HTTP :80 自动跳转 HTTPS）
     ▼
Caddy（容器：自动申请 / 续期 Let's Encrypt 证书、反向代理、SSE 不缓冲）
     │  http://app:8100（Docker 内部网络）
     ▼
app（FastAPI 后端 + 托管 Vue 前端构建产物）
     │  mysql:3306（Docker 内部网络）
     ▼
mysql:8.0（仅内网，不对外暴露端口）
```

- 对外只暴露 **80 / 443**；`app:8100` 与 `mysql:3306` 不对公网开放。
- 数据持久化在 5 个命名卷：`mysql-data`（数据库）、`app-data`（每用户 API Key 配置 + 简历 / JD 源文件 `data/resumes`）、`app-logs`（日志）、`caddy-data`（证书）、`caddy-config`。
- `app` 容器内除 uvicorn 进程外，还会按需懒启动 1 个（每 worker）题库 MCP 子进程，通过 stdio 与主进程通信，不监听端口、不增加编排配置；子进程随 worker 退出自动回收。
- 相关文件：

| 文件 | 作用 |
|---|---|
| `docker-compose.prod.yml` | 生产编排：`mysql` + `app` + `caddy` |
| `deploy/Caddyfile` | Caddy 站点配置（反代到 `app:8100`、SSE 关闭缓冲、安全响应头） |
| `.env.production.example` | 生产环境变量模板，复制为 `.env` 后填写 |
| `Dockerfile` | 多阶段构建前端并打包后端，容器内已设 `APP_HOST=0.0.0.0` |

## 2. 前置准备

### 2.1 云服务器

- 配置建议：**2 核 2G 起**（1 核 2G 可跑但首次构建较慢），系统盘 40G+。
- 操作系统：**Ubuntu 22.04 / 24.04 LTS**（或 Debian 12）。
- 安全组 / 防火墙入站规则：
  - 放行 `22`（SSH）、`80`、`443`（TCP），可选放行 `443/UDP`（HTTP/3）；
  - **不要**放行 `3306`、`8100`、`3307`。
- 服务器无需预装 Python、Node.js、MySQL——全部在容器镜像内构建和运行，只需要 Docker。

### 2.2 域名（推荐）

- 在域名解析后台添加一条 **A 记录**：`interview.example.com` → 服务器公网 IP。
- 等待生效后验证：`dig +short interview.example.com`（Windows / 本地可用 `nslookup interview.example.com`）。
- **中国大陆服务器**：域名对外提供网站服务前需完成 **ICP 备案**，否则云厂商会拦截 80 / 443 访问；未备案期间可先用 IP + HTTP 临时验证（见 7 节）。
- 首次证书申请要求 80 端口能从公网访问到该服务器。

### 2.3 上传代码

在服务器上拉取仓库（或本地 `scp` / `rsync` 上传，排除 `.venv`、`node_modules`、`data`、`logs`、`.env`）：

```bash
sudo mkdir -p /opt/interview-coach
sudo chown $USER:$USER /opt/interview-coach
git clone <你的仓库地址> /opt/interview-coach
cd /opt/interview-coach
```

下文所有命令均在项目根目录执行，为方便可设置别名：

```bash
alias dc='docker compose -f docker-compose.prod.yml'
```

## 3. 安装 Docker 与 Compose 插件

```bash
# 官方一键脚本（国内网络较慢时可用云厂商镜像源，见下方提示）
curl -fsSL https://get.docker.com | sudo sh

# 让当前用户免 sudo 使用 docker（重新登录后生效），并设置开机自启
sudo usermod -aG docker $USER
sudo systemctl enable --now docker
```

验证：

```bash
docker version && docker compose version    # Compose 需 v2.x（docker compose 子命令）
```

> 国内网络拉取镜像慢或失败时，可在 `/etc/docker/daemon.json` 配置镜像加速器（腾讯云 / 阿里云均提供专属加速地址），然后 `sudo systemctl restart docker`。
> 若 `docker` 提示权限不足，先执行 `newgrp docker` 或重新 SSH 登录。

## 4. 配置环境变量 `.env`

```bash
cp .env.production.example .env
chmod 600 .env

# 生成两个随机密码，分别填入 MYSQL_ROOT_PASSWORD 与 MYSQL_PASSWORD（仅字母数字）
openssl rand -hex 24
openssl rand -hex 24

vim .env
```

必填 / 关键项：

| 变量 | 示例 | 说明 |
|---|---|---|
| `SITE_ADDRESS` | `interview.example.com` | 已解析到服务器的域名；Caddy 自动 HTTPS。纯 IP 临时验证填 `:80` |
| `MYSQL_ROOT_PASSWORD` | 24 位随机串 | MySQL root 密码 |
| `MYSQL_PASSWORD` | 24 位随机串 | 应用账号 `interview` 的密码；**只用字母数字**，避免 `@ : / ? # %` 破坏连接串 |
| `COOKIE_SECURE` | `true` | HTTPS 生产必须为 `true`；仅纯 HTTP 临时验证时改 `false` |
| `LLM_API_KEY` 等 | 可空 | 不填默认 Mock 模式；也可以登录后在页面「我的 Key」按账号配置 |
| `RESUME_DIR` | `/app/data/resumes` | 简历 / JD 源文件留存目录（默认已在镜像与编排中指向 `app-data` 卷）；可空串关闭文件上传 |
| `MAX_RESUME_BYTES` | `5242880` | 单个上传文件（简历 / JD）上限（字节，默认 5MB） |
| `MAX_RESUMES_PER_USER` | `10` | 每用户简历份数上限 / JD 份数上限（按类型分别计数） |
| `MAX_RESUME_VERSIONS` | `10` | 每份简历 / JD 版本数上限 |
| `AGENT_TOOLS_ENABLED` | `1` | 是否允许真实模型调用 MCP 题库 / 技能包工具（`0` 关闭，退化为普通 JSON 调用，不启动 MCP 子进程） |
| `AGENT_TOOL_MAX_ROUNDS` | `2` | 单次生成最多工具调用轮数（0~5，`0` 等同关闭；最后一轮强制不传工具以确保收敛） |
| `MCP_TIMEOUT_SECONDS` | `15` | MCP 子进程启动与单次工具调用超时（秒） |

> MCP 工具服务是 `app` 容器内按需拉起的子进程（`python -m backend.mcp_server`，stdio 通信，**不监听任何端口**）：每个 uvicorn worker 在首次工具调用时懒启动 1 个，空闲常驻、随 worker 退出回收；无需额外容器、端口或环境变量。容器内可用 `docker compose -f docker-compose.prod.yml exec app ps aux | grep backend.mcp_server` 确认，日志搜「MCP 工具不可用，暂时退化为无工具模式」判断是否退化。

> 应用连接串由编排自动拼装为 `mysql+pymysql://interview:${MYSQL_PASSWORD}@mysql:3306/interview_coach?charset=utf8mb4`，无需手动填写。
> `MYSQL_*_PASSWORD` 只在**首次创建 `mysql-data` 数据卷**时写入数据库；之后修改 `.env` 不会自动改库中密码（见「常见问题」）。

## 5. 构建并启动

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

首次构建约 3~6 分钟（下载基础镜像 + 构建前端 + 安装 Python 依赖）。

```bash
docker compose -f docker-compose.prod.yml ps
```

期望看到 `interview-coach-mysql`、`interview-coach-agent` 为 `Up (healthy)`，`interview-coach-caddy` 为 `Up`。

查看启动日志：

```bash
docker compose -f docker-compose.prod.yml logs -f app caddy
```

## 6. 验证上线

```bash
# 1) 健康检查（返回 status: ok）
curl -fsS https://interview.example.com/api/health

# 2) HTTP 自动跳 HTTPS（应返回 308）
curl -I http://interview.example.com

# 3) 服务状态
docker compose -f docker-compose.prod.yml ps
```

浏览器验证：

1. 打开 `https://interview.example.com`，地址栏有有效证书锁标志；
2. 注册账号 → 登录 → 新建一场面试 → 发送回答，确认面试官回复**逐字流式输出**（不是整段一次性出现）；
3. 刷新页面仍保持登录态（验证 Cookie 与 HTTPS 配置正常）；
4. 可选：访问 `/api/health` 与 `/docs`（Swagger，公网可见；不需要可在 `deploy/Caddyfile` 中屏蔽，见第 10 节）。

## 7. 无域名时用 IP 临时验证

仅用于上线前快速验证，**明文 HTTP 会暴露登录密码与 API Key**，验证完请尽快绑定域名：

1. `.env` 中改 `SITE_ADDRESS=:80`、`COOKIE_SECURE=false`；
2. 重新启动：`docker compose -f docker-compose.prod.yml up -d`；
3. 浏览器访问 `http://服务器公网IP`；
4. 绑定域名后改回 `SITE_ADDRESS=你的域名`、`COOKIE_SECURE=true` 并再次 `up -d`。

## 8. 日常运维

### 8.1 日志

```bash
# 实时查看
docker compose -f docker-compose.prod.yml logs -f app

# 查看最近 100 行
docker compose -f docker-compose.prod.yml logs --tail=100 app

# 容器内轮转日志文件（JSON 格式，10MB × 5 份，卷 app-logs）
docker compose -f docker-compose.prod.yml exec app tail -n 50 /app/logs/app.log
```

日志已对 API Key 脱敏、不记录提示词与回答正文；`X-Request-ID` 贯穿每条日志便于排查。

**日志清理 / 容量上限（默认都会自动清理，无需手工删）**：

| 日志 | 存放位置 | 上限 | 清理方式 |
|---|---|---|---|
| 应用文件日志 | `app-logs` 卷 `/app/logs/app.log` | 10MB × 6 个文件（1 个当前 + 5 个轮转备份，约 60MB） | 按大小自动轮转，超出删除最旧文件；`LOG_MAX_BYTES` / `LOG_BACKUP_COUNT` 可调 |
| 容器标准输出（`docker compose logs`） | Docker json-file | 单容器 10MB × 3 个文件（约 30MB） | 由编排中 `logging.options.max-size/max-file` 控制，超出自动轮转清理 |
| 定时数据库备份（若按 8.4 配置） | `/opt/backups/db_*.sql` | 保留 7 天 | crontab 中 `find ... -mtime +7 -delete` 自动清理 |
| 接入云日志服务（可选） | 腾讯云 CLS | 由 CLS 保留策略决定 | 在 CLS 控制台设置保留天数 |

> 若不用编排里的 `logging` 限制，也可以全局配置 `/etc/docker/daemon.json` 的 `log-opts`（`max-size` / `max-file`）；两种方式生效其一即可。

### 8.2 更新升级

先备份数据库（见 8.4），再按下面任一方式发布。两种方式都会保留 `mysql-data` 等命名卷和 `.env`，数据不受影响；仅修改 `.env` 时无需 `--build`，执行 `up -d` 即可让 `app` 重建生效。

**方式 A：一键发布脚本（推荐，不依赖服务器访问 GitHub）**

在本地仓库根目录执行（Git Bash）：

```bash
# 可选：配置 SSH 免密，之后发布不用输密码
ssh-copy-id ubuntu@服务器公网IP

# 把本地已提交的代码打包 → 上传 → 服务器解压替换 → 重建 → 健康检查
bash scripts/deploy-prod.sh
# 覆盖默认值示例：
# SERVER=1.2.3.4 HEALTH_URL=https://interview.example.com/api/health bash scripts/deploy-prod.sh
```

脚本行为：工作区有未提交改动会拒绝执行（只发布 `HEAD`）→ `git archive` 打包 → `scp` 上传 → 服务器把旧目录移到 `/tmp/interview-coach-agent.old` 作备份 → 保留原 `.env` → `docker compose -f docker-compose.prod.yml up -d --build` → 轮询 `HEALTH_URL` 直到返回 ok。若登录账号（默认 `ubuntu`）没有 docker 权限但支持免密 `sudo -n`，脚本会自动改用 `sudo` 执行远端步骤。回滚时在服务器执行 `sudo rm -rf /opt/interview-coach && sudo mv /tmp/interview-coach-agent.old /opt/interview-coach && cd /opt/interview-coach && sudo docker compose -f docker-compose.prod.yml up -d --build`。

**方式 B：服务器上 `git pull`（服务器能直连代码仓库时）**

```bash
cd /opt/interview-coach
git pull
docker compose -f docker-compose.prod.yml up -d --build
docker image prune -f        # 清理旧镜像（可选）
```

> 服务器用 git 方式时，首次部署建议直接 `git clone` 到 `/opt/interview-coach`；`.env` 不进仓库，需在服务器上单独维护。本机（大陆网络）push 到 GitHub 需要代理，若本地 `git push` 不通可改用方式 A，或先把代理启动再推。

### 8.3 停止 / 重启 / 删除

```bash
docker compose -f docker-compose.prod.yml restart app     # 重启单个服务
docker compose -f docker-compose.prod.yml down            # 停止并删除容器（保留数据卷）
docker compose -f docker-compose.prod.yml down -v         # ⚠️ 连同数据卷一起删除，数据全部丢失
```

### 8.4 备份与恢复

**数据库备份**（导出到当前目录）：

```bash
docker compose -f docker-compose.prod.yml exec -T mysql \
  sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines interview_coach' \
  > backup_$(date +%F).sql
```

**数据库恢复**（会覆盖同名表数据）：

```bash
cat backup_2026-12-24.sql | docker compose -f docker-compose.prod.yml exec -T mysql \
  sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" interview_coach'
```

**用户自定义 Key 配置与简历 / JD 源文件（`app-data` 卷）备份 / 恢复**：

> `app-data` 卷包含 `users/<user_id>.json`（每用户 API Key 配置）与 `resumes/<user_id>/<resume_id>/...`（简历与 JD 源文件版本原件）；数据库里的 `resumes` / `resume_versions` 表只存元数据、提取文本与相对路径，**请将数据库备份与 `app-data` 卷备份成对保存**，以便恢复后能下载源文件。

```bash
# 卷名为「编排 name + 卷名」= interview-coach-prod_app-data
docker run --rm \
  -v interview-coach-prod_app-data:/data:ro \
  -v "$PWD:/backup" alpine \
  tar czf /backup/app-data_$(date +%F).tgz -C /data .

# 恢复
docker run --rm \
  -v interview-coach-prod_app-data:/data \
  -v "$PWD:/backup" alpine \
  sh -c 'tar xzf /backup/app-data_2026-12-24.tgz -C /data'
```

**定时备份**（`crontab -e`，每天 03:30 备份并保留 7 天）：

```cron
30 3 * * * cd /opt/interview-coach && /usr/bin/docker compose -f docker-compose.prod.yml exec -T mysql sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines interview_coach' > /opt/backups/db_$(date +\%F).sql && find /opt/backups -name 'db_*.sql' -mtime +7 -delete
```

（先 `mkdir -p /opt/backups`；定时任务中的 `%` 需写成 `\%`。）

### 8.5 HTTPS 证书

- Caddy 自动向 Let's Encrypt 申请证书并到期前自动续期，无需手动操作；证书保存在 `caddy-data` 卷，重建容器不丢失。
- 查看签发情况：`docker compose -f docker-compose.prod.yml logs caddy | grep -i -E 'certificate|acme|tls'`。

## 9. 常见问题

| 现象 | 可能原因 | 处理 |
|---|---|---|
| `up` 报 `请在 .env 中设置 SITE_ADDRESS / MYSQL_PASSWORD` | `.env` 未创建或不在项目根目录 | 在项目根目录执行 `cp .env.production.example .env` 并填写 |
| 浏览器访问超时 | 安全组未放行 80 / 443 | 到云控制台安全组添加入站规则 |
| 证书申请失败 / 浏览器提示不安全 | 域名未解析到本机、80 端口不通、国内域名未备案、刚改解析未生效 | `dig +short 域名` 确认；确认安全组放行 80；看 `logs caddy` 中 ACME 报错；备案通过后重试 |
| 502 Bad Gateway | `app` 尚未 healthy（数据库连不上等） | `docker compose -f docker-compose.prod.yml ps` 看状态，`logs app` 看报错；确认 `MYSQL_PASSWORD` 与数据库一致 |
| 登录提示成功，刷新又回到登录页 | 用 HTTP 访问但 `COOKIE_SECURE=true`，浏览器丢弃了 Secure Cookie | 绑定域名走 HTTPS；临时 IP 验证时把 `COOKIE_SECURE=false` |
| 改了 `.env` 中的数据库密码后 `app` 连不上库 | 数据卷已按旧密码初始化，MySQL 不会随环境变量改密码 | 改回旧密码，或进入 MySQL 执行 `ALTER USER 'interview'@'%' IDENTIFIED BY '新密码';` 再同步 `.env` |
| 面试官回复不是逐字出现，而是一次性整段 | 反向代理缓冲了 SSE 响应 | 确认挂载的是仓库内 `deploy/Caddyfile`（含 `flush_interval -1`）；若换 Nginx 需 `proxy_buffering off` |
| 页面自定义 Key 保存后重启丢失 | `app-data` 卷未挂载或被 `down -v` 删除 | 确认 `docker-compose.prod.yml` 中 `app` 的 `app-data:/app/data` 挂载；被删需重新填写 |
| `port is already allocated`（80 / 443 被占用） | 服务器已有 Nginx / Apache 占用端口 | 停掉宿主机 Web 服务，或改用第 11 节的 Nginx 方案并复用现有反代 |
| 真实模型模式下日志出现「MCP 工具不可用，暂时退化为无工具模式」 | `mcp` 依赖缺失 / `skill_packs/*.json` 缺失或损坏 / 子进程启动超时（`MCP_TIMEOUT_SECONDS`） | 不影响主流程（退化为普通 JSON 调用，60 秒内不重试）；重新构建镜像后 `docker compose -f docker-compose.prod.yml exec app python -m backend.mcp_server` 应无报错并等待输入；确认镜像内 `/app/backend/skill_packs/` 存在 JSON 文件 |
| 想临时关闭工具调用（排查模型 / 降本） | — | `.env` 设 `AGENT_TOOLS_ENABLED=0`（或 `AGENT_TOOL_MAX_ROUNDS=0`），`up -d` 重启 `app`；`GET /api/presets` 的 `tools.enabled` 应变为 `false` |

## 10. 安全清单

上线前逐项确认：

- [ ] 已用强随机密码替换默认口令（生产编排已强制从 `.env` 注入，不再使用 `interview/interview`）
- [ ] 云安全组只放行 22 / 80 / 443，`8100`、`3306`、`3307` 未对公网开放
- [ ] 使用域名 + HTTPS，`COOKIE_SECURE=true`
- [ ] `.env` 权限设为 `600`，未提交到 Git（`.gitignore` 已忽略 `.env*`）
- [ ] SSH 使用密钥登录，建议关闭密码登录并配置 fail2ban
- [ ] 已设置数据库与 `app-data` 定时备份并演练过一次恢复
- [ ] 按需屏蔽公网接口文档：在 `deploy/Caddyfile` 的站点块内加入
  ```caddyfile
  @docs path /docs /docs/* /openapi.json /redoc
  respond @docs 404
  ```
  然后 `docker compose -f docker-compose.prod.yml restart caddy`
- [ ] `LLM_API_KEY` 只放在服务器 `.env` 或由用户在页面「我的 Key」自行配置；页面不会回显明文 Key
- [ ] 若使用 1Panel / 宝塔等面板，不要把 3306 直接暴露到公网

## 11. 可选：已有 Nginx 时复用现有反代

服务器已有 Nginx / 证书（certbot）时，可以不启动 Caddy：

1. 给 `docker-compose.prod.yml` 中 `app` 临时加一行端口映射 `"127.0.0.1:8100:8100"`（只绑定本机回环），并跳过 `caddy` 服务（`up -d --build mysql app`）；
2. Nginx 站点配置：

```nginx
server {
    listen 80;
    server_name interview.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name interview.example.com;

    ssl_certificate     /etc/letsencrypt/live/interview.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/interview.example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8100;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # SSE 流式输出必需
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 300s;
    }
}
```

3. `nginx -t && systemctl reload nginx`，`.env` 保持 `COOKIE_SECURE=true`。

## 12. 并发能力与扩展

### 12.1 单机并发能力（2 核 2G，默认配置）

| 场景 | 量级 | 说明 |
|---|---|---|
| 打开页面 / 静态资源 | 200~500 并发 | gzip 后 JS 约 49KB + CSS 7KB，带宽 200Mbps 不是瓶颈 |
| `/api/health` 等纯接口 | 数百 req/s | 双 worker 实测约 500 req/s（随机器浮动） |
| 普通业务接口（登录后列表 / 详情） | 100~200 req/s，50~100 人同时在线轻度使用 | 每 worker 连接池 10+20，2 worker 合计最多 60 连接 |
| 同时进行的流式对话 | 10~20 个（受上游大模型限流与 2 核 CPU 限制） | 已修复事件循环阻塞；Mock 模式更快 |
| 登录 / 注册 | 默认每 IP 10 次 / 分钟 | 超出返回 429，`AUTH_RATE_LIMIT_PER_MINUTE` 可调 |

相关环境变量（`.env`，均有默认值，可不填）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `APP_WORKERS` | `2` | uvicorn 进程数；2 核建议 2，每进程约 150~200M 内存 |
| `DATABASE_POOL_SIZE` | `10` | 每进程常驻数据库连接数 |
| `DATABASE_MAX_OVERFLOW` | `20` | 每进程突发连接数（2 worker 合计最多 60，MySQL 默认上限 151） |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `10` | 每 IP 每分钟登录 / 注册上限，`0` 关闭 |

> 开启工具调用（默认）后，每个 worker 在首次需要工具时会懒启动 1 个 MCP 子进程（`python -m backend.mcp_server`，仅用于题库 / 技能包查询），每个约增加 30~50M 内存与首次调用约 0.5~1 秒的启动延迟，之后常驻复用；内存紧张时可用 `AGENT_TOOLS_ENABLED=0` 关闭（Mock 模式不拉子进程）。

压测（服务启动后，在服务器或本地执行）：

```bash
uv run python scripts/loadtest.py --url http://127.0.0.1:8100 --mode health --concurrency 10 --duration 5
uv run python scripts/loadtest.py --url http://127.0.0.1:8100 --mode api --concurrency 5 --duration 5
uv run python scripts/loadtest.py --url http://127.0.0.1:8100 --mode stream --concurrency 3 --duration 10
```

> `api` / `stream` 模式每个并发会注册一个临时账号，默认限流 10 次/分钟下并发超过 10 会被 429 挡住（可临时调大 `AUTH_RATE_LIMIT_PER_MINUTE`）；`stream` 结果还取决于所配大模型的速率限制。

### 12.2 横向扩展限制

- **同容器多 worker 已支持**：`APP_WORKERS` 默认 2；用户 Key 的 `data/users/<user_id>.json` 在同一 `app-data` 卷内共享，文件带 (mtime, size) 指纹，跨 worker 改动即时生效。
- **多个 app 副本（不同机器 / 多容器）仍不支持直接共享**：每用户 Key 存在本机 `app-data` 卷，多个副本之间不共享；会话、报告等业务数据在 MySQL，可共享。
- 如需横向扩展（多副本 / 负载均衡 / K8s），需要先把每用户 Key 配置迁移到共享存储或数据库，并把日志改为纯 stdout 采集（`LOG_FILE=` 留空）。
- 部署到**托管容器服务**（如云厂商容器服务、Serverless 容器）时思路相同：镜像用根目录 `Dockerfile` 构建，数据库用托管 MySQL 并把 `DATABASE_URL` 改为其连接串，进程监听 `0.0.0.0:8100`，再用平台网关或反代做 HTTPS。

## 13. 快速检查清单

```bash
cd /opt/interview-coach
cp .env.production.example .env && chmod 600 .env && vim .env   # 填域名 + 两个随机密码
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
curl -fsS https://你的域名/api/health
```

全部正常后，在浏览器注册账号即可开始使用。
