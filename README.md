# 面试陪练 Agent

[![CI](https://github.com/Lhk0001/interview-coach-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Lhk0001/interview-coach-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> 随时陪你练面试的 AI 面试官：按岗位与级别出题、根据回答追问、逐题打分点评、结束后生成复盘报告。

后端 **Python + FastAPI**，前端 **Vue 3 + Vite**，数据落盘 **MySQL 8**（SQLAlchemy 2.0 + PyMySQL），依赖与环境由 **uv** 统一管理（`pyproject.toml` + `uv.lock`），大模型走 **OpenAI 兼容接口**。不填 API Key 也能以 **Mock 模式**完整跑通全流程（适合演示和本地体验）。

## 功能特性（简单版）

- **多用户账号与登录隔离**：注册 / 登录 / 退出 / 修改密码 / 注销账号（scrypt 加盐密码哈希 + HttpOnly Cookie 会话，支持 Bearer 令牌；注销时级联清理全部数据）；每个账号的面试记录、评估、报告与自定义 API Key 完全隔离，互不可见、互不可改
- **面试配置**：8 个岗位预设 + 自定义岗位、级别、面试类型（技术面 / 行为面 / 综合面 / 压力面）、难度、题目数量（3~10），可选填简历与岗位 JD（粘贴文本或上传文件）
- **简历文件上传与版本管理**：支持上传 PDF / DOCX / TXT / MD 简历，后台提取文本并注入出题上下文；源文件按版本原样留存（默认每份简历 10 个版本、每用户 10 份、单文件 5MB），可在「简历库」查看版本、下载源文件、设为当前版本、重命名或删除；新建面试可直接选择已上传的简历及版本，会话记录来源快照（删除简历后历史会话仍保留）
- **岗位 JD 文件上传与版本管理**：与简历共用上传 / 解析 / 多版本 / 简历库能力，按类型（简历 / JD）分别计数与隔离；新建面试可选择已上传的 JD 及版本，服务端取该版本文本作为岗位要求（截断 6000 字）并记录来源快照，会话头部显示来源标签
- **追问式面试**：每题最多 2 次针对性追问，回答充分则进入下一题
- **岗位技能包（Skill）**：按岗位提供结构化面试官技能（核心考察能力、出题角度、5 个维度评分权重、面试官提示），并按面试类型（技术面 / 行为面 / 综合面 / 压力面）与级别（初 / 中 / 高级）注入策略；支持岗位别名匹配（如「后端开发工程师」命中 Java 后端技能包），自定义岗位兜底通用岗位；Mock 出题与评分侧重也按技能包生效
- **工具调用与题库 MCP（Agent Tools）**：真实模型下开场与出题可先调用独立 stdio MCP 服务中的 `search_questions`（岗位 + 关键词检索 64 题题库）与 `get_role_skill`（查询岗位技能包）工具，再输出题目；最多 2 轮工具调用，MCP 不可用 / 工具报错 / 关闭开关时自动退化为普通提示词出题，Mock 模式不拉起子进程
- **流式输出**：面试官回复以 SSE 流式逐字输出（打字机效果），评估与追问实时呈现
- **逐题评估**：0~100 分 + 五维度评分 + 亮点 / 不足 / 参考回答要点
- **复盘报告**：综合得分、维度均分、核心优势、主要短板、改进建议、逐题回顾，支持一键导出 Markdown
- **辅助能力**：答题提示、跳过本题、提前结束、历史会话查看 / 重命名 / 分页搜索与删除
- **双模式**：配置 Key 走真实模型；无 Key 自动 Mock，不消耗额度
- **多用户自定义 API Key**：登录后在页面点击「我的 Key」填写 Key、Base URL 与模型（内置 DeepSeek / 通义千问 / OpenAI / 本地 Ollama 预设），配置按账号隔离保存到 `data/users/<用户ID>.json`（权限 0600，重启后仍生效），保存后立即生效；也支持 API 客户端通过请求头临时指定 Key，或使用 `.env` 作为服务器默认配置
- **容错**：JSON 解析兜底、分数裁剪、追问次数二次校验、评估失败回滚消息、报告生成失败本地兜底
- **日志与可观测性**：集中式日志配置、每条日志带请求 ID（`X-Request-ID`）、访问日志（状态码/耗时/会话 ID）、模型调用耗时与 token 统计、结构化 JSON 输出、按大小轮转的文件日志（不记录提示词正文与 API Key）

## 技术栈

| 层 | 选型 |
|---|---|
| 运行环境与依赖 | uv（`pyproject.toml` + `uv.lock`，依赖分 runtime / dev 组）|
| 后端 | Python 3.11 · FastAPI · Uvicorn · Pydantic v2 |
| 数据库 | MySQL 8.0（InnoDB / utf8mb4）· SQLAlchemy 2.0 ORM · PyMySQL |
| 认证与隔离 | Python 标准库 scrypt 密码哈希 · 随机令牌（库内仅存 SHA-256）· HttpOnly Cookie / Bearer · 按用户 ID 过滤的数据隔离 |
| 大模型 | OpenAI 兼容接口（DeepSeek / 通义千问 / OpenAI / 本地 Ollama，支持 function calling） |
| Agent 技能与工具 | 岗位技能包（`backend/skill_packs/*.json` + `skills.py`）· MCP stdio 题库服务（官方 `mcp` SDK，`mcp_server.py` / `mcp_client.py` / `tools.py`） |
| 前端 | Vue 3（`<script setup>`）· Vite 5 · 原生 CSS |
| 测试与质量 | pytest · ruff · 端到端冒烟脚本 · GitHub Actions（uv + MySQL service） |
| 日志 | Python 标准库 logging（text / JSON、请求 ID、轮转文件） |
| 部署 | `run.bat` 一键启动 · Docker 多阶段构建 · docker-compose（app + mysql）· `docker-compose.prod.yml`（Caddy 自动 HTTPS 生产编排，见 [docs/deployment.md](docs/deployment.md)） |

## 目录结构

```
interview-coach-agent/
├── backend/                    # FastAPI 后端
│   ├── main.py                 # 路由 / 鉴权依赖 / 请求级 Key 中间件 / 错误映射 / 静态托管
│   ├── auth.py                 # 登录令牌签发与撤销、HttpOnly Cookie、当前用户依赖
│   ├── resumes.py              # 简历 / JD 文件解析（PDF/DOCX/TXT/MD 提取文本）、源文件按版本留存与清理
│   ├── skills.py               # 岗位技能包加载与匹配（岗位/面试类型/级别/权重）、提示词片段拼装
│   ├── skill_packs/            # 技能包数据：roles.json / strategies.json / question_bank.json
│   ├── tools.py                # Agent 工具层：MCP 工具转 OpenAI schema、tool-calling 循环与降级
│   ├── mcp_server.py           # 题库 MCP 服务（stdio，独立子进程，工具 search_questions / get_role_skill）
│   ├── mcp_client.py           # MCP stdio 客户端管理（后台线程持久会话，同步接口 + 超时 + 回收）
│   ├── security.py             # scrypt 密码哈希校验、随机令牌与哈希
│   ├── agent.py                # InterviewAgent 状态机编排（所有操作按 user_id 校验归属；出题可走工具循环）
│   ├── prompts.py              # 人设、提示词模板、预设、Mock 题库（技能包注入 system prompt）
│   ├── llm.py                  # OpenAI 兼容封装 + JSON 解析
│   ├── store.py                # 数据读写：用户 / 登录令牌 / 会话 / 消息 / 评估 / 报告（按用户隔离）
│   ├── db.py                   # SQLAlchemy 引擎、事务、建库建表与旧库兼容迁移
│   ├── models.py               # ORM 模型（users / auth_tokens / resumes / resume_versions / sessions / messages / evaluations / reports）
│   ├── config.py               # 集中配置（路径 / 端口 / 数据库 / LLM / 每用户自定义 Key / 简历上传限制 / 日志）
│   ├── logging_config.py       # 日志系统：JSON/文本格式、请求 ID、轮转文件
│   └── schemas.py              # 请求体模型
├── frontend/                   # Vue 3 + Vite 前端
│   ├── src/
│   │   ├── App.vue             # 登录态、页面布局与状态
│   │   ├── api.js              # 接口封装与 401 统一处理
│   │   ├── style.css           # 页面与布局样式（设计变量在 ui/tokens.css）
│   │   ├── ui/                 # 内部组件库：tokens.css、AppButton / AppSelect / AppSegmented / AppChipGroup、feedback.js（对话框与 Toast）
│   │   └── components/         # 业务组件：LoginView / SessionForm / ResumePicker / ResumeLibraryModal / SessionList / ChatPanel / EvalCard / ReportDrawer / LlmSettingsModal / DialogHost / ToastHost
│   ├── vite.config.js
│   └── package.json
├── tests/                      # pytest：单元 / 流程 / 接口测试（MySQL 测试库）
├── scripts/
│   ├── smoke_test.py           # 端到端冒烟测试（真实 HTTP）
│   ├── init_db.py              # 初始化数据库与数据表（幂等）
│   └── mysql/init/01-init.sql  # MySQL 首次启动建库 / 授权脚本（供 docker compose 挂载）
├── docs/
│   ├── development-guide.md    # 开发规范：开发流程、数据/后端/前端/测试/文档/提交发布规范与自检清单
│   ├── architecture.md         # 架构、状态机、数据模型、提示词设计
│   ├── api.md                  # 接口文档与示例
│   ├── code-walkthrough.md     # 代码讲解：模块职责、请求链路、二次开发与调试
│   ├── design-system.md        # 设计系统：配色 / 字体 / 布局 / 组件规范 / AI 套路自检
│   ├── ui-kit.md               # 内部组件库：组件 API、设计变量、样式归属与新增组件约定
│   ├── deployment.md           # 云服务器 / 生产部署指南（Caddy + HTTPS + 备份 + 排障）
│   └── requirements.md         # 需求清单与状态追踪（各版本功能、状态、对应提交）
├── deploy/
│   └── Caddyfile               # 生产环境 Caddy 反代配置（自动 HTTPS、SSE 不缓冲）
├── AGENTS.md                   # 开发约定入口（指向 docs/development-guide.md）
├── .github/workflows/ci.yml    # CI：uv sync + ruff + pytest + 冒烟 + 前端构建
├── .env.example                # 大模型与数据库配置样例（本地 / compose）
├── .env.production.example     # 生产部署环境变量样例（docker-compose.prod.yml）
├── .python-version             # Python 版本约束（3.11）
├── pyproject.toml              # 项目元数据 + 依赖（含 dev 分组）+ pytest / ruff 配置
├── uv.lock                     # 锁文件（保证依赖可复现）
├── .editorconfig / .gitattributes / .gitignore / .dockerignore
├── Dockerfile / docker-compose.yml / docker-compose.prod.yml
├── run.bat                     # Windows 一键启动
├── CHANGELOG.md
└── LICENSE
```

## 快速开始

### 环境要求

- **uv**：负责安装 Python、创建 `.venv` 与同步依赖（[安装方式](https://docs.astral.sh/uv/getting-started/installation/)）：
  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
- Node.js 18+
- MySQL 8.0+：最简单的方式是用项目自带 `docker-compose.yml` 启动（需要 Docker Desktop）；也可以使用你自己已有的 MySQL 实例（见下文「使用自己的 MySQL」）

> 数据库默认连接 **127.0.0.1:3307** 上的 `interview_coach` 库（对应 compose 中 mysql 容器的 3306 端口映射到宿主机 3307，避免与本机已有 MySQL 3306 冲突）。

### 一键启动（Windows）

双击根目录 `run.bat`，脚本会自动：

1. 检查 uv（未安装时尝试 `pip install uv`）
2. `uv sync`：创建 `.venv` 并按 `uv.lock` 安装依赖
3. 检查 MySQL 连接并初始化数据表；若连不上且本机有 Docker，会尝试 `docker compose up -d mysql` 并等待就绪
4. 首次安装前端依赖
5. 启动后端（8100）与前端（5173）并打开浏览器

### 手动启动

```powershell
# 0) 启动 MySQL（首次会自动建库、建用户、授权并创建测试库）
docker compose up -d mysql

# 1) 后端（项目根目录）
uv sync                                  # 创建 .venv 并安装依赖（含 dev 分组）
uv run python scripts/init_db.py         # 建库（如权限允许）+ 建表，可重复执行
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8100 --reload

# 2) 前端（另开终端）
cd frontend
npm install
npm run dev
```

- 访问 <http://localhost:5173>，接口文档 <http://127.0.0.1:8100/docs>
- 首次访问先注册账号（用户名 2~32 位，密码至少 6 位），登录后每个账号的面试记录与 Key 相互隔离
- 后端端口可用环境变量 `APP_PORT` 覆盖；Vite 代理目标可用 `VITE_API_TARGET` 覆盖
- 也可以 `cd frontend && npm run build`，构建产物由后端直接托管，访问 <http://127.0.0.1:8100>

### 使用自己的 MySQL

```sql
CREATE DATABASE `interview_coach` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE `interview_coach_test` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'interview'@'%' IDENTIFIED BY 'interview';
GRANT ALL PRIVILEGES ON `interview_coach`.* TO 'interview'@'%';
GRANT ALL PRIVILEGES ON `interview_coach_test`.* TO 'interview'@'%';
FLUSH PRIVILEGES;
```

然后复制 `.env.example` 为 `.env`，把 `DATABASE_URL` 改为你的地址（示例端口 3306）：

```dotenv
DATABASE_URL=mysql+pymysql://interview:interview@127.0.0.1:3306/interview_coach?charset=utf8mb4
```

再执行 `uv run python scripts/init_db.py` 建表即可（建表幂等，应用启动时也会自动检查建表）。

### Docker 启动（app + mysql）

```powershell
# 可选：先在项目根目录建好 .env（不建则默认 Mock 模式）
docker compose up -d --build
# 访问 http://localhost:8100
```

`docker-compose.yml` 包含两个服务：`mysql`（MySQL 8.0，数据持久化到命名卷 `mysql-data`，初始化脚本自动建 `interview_coach` 与测试库）和 `app`（多阶段构建：Node 构建前端 → Python 镜像内通过 `uv sync --frozen --no-dev` 安装运行依赖 → 托管前端产物，等待 mysql 健康后启动）。

### 云服务器部署（生产）

单机部署到 Linux 云服务器的完整步骤（域名解析、Docker、HTTPS、备份、排障、安全清单）见 **[docs/deployment.md](docs/deployment.md)**。最简流程：

```bash
cp .env.production.example .env    # 填写 SITE_ADDRESS（域名）与两个随机数据库密码
docker compose -f docker-compose.prod.yml up -d --build
```

生产编排 `docker-compose.prod.yml` 额外包含 Caddy 反向代理（自动申请 HTTPS 证书，只有 80/443 对外暴露，app 与 mysql 仅走 Docker 内网），登录 Cookie 默认 `Secure`，日志默认 JSON 格式。

## 账号与登录隔离

- **注册 / 登录**：页面首次访问进入登录页，可切换「登录 / 注册」；后端接口 `POST /api/auth/register`、`POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me`。
- **修改密码 / 注销**：登录后在侧栏用户区可「改密」（`POST /api/auth/change-password`，验证旧密码后更新哈希并踢出其他设备）或「注销」（`DELETE /api/auth/account`，级联删除本人会话 / 消息 / 评估 / 报告 / 令牌与本地 Key 配置，不可恢复）。
- **凭证安全**：密码使用 `scrypt` 加盐哈希（`backend/security.py`），数据库不存明文；登录令牌随机生成，服务端只存 `SHA-256` 哈希（`auth_tokens` 表），有效期 7 天，登出即撤销。
- **会话保持**：浏览器使用 `HttpOnly` + `SameSite=Lax` Cookie（`ic_session`），生产 HTTPS 部署可设置 `COOKIE_SECURE=true`；API 客户端也可用 `Authorization: Bearer <token>`（令牌可从登录响应的 `Set-Cookie` 获取）。
- **数据隔离**：`sessions` 增加 `user_id`；列表、详情、回答、提示、跳过、结束、删除全部按 `user_id` 过滤，访问他人会话统一返回 404；每个用户的 Key 配置文件也按用户 ID 独立存放。
- **兼容旧库**：已有旧版数据库启动时会自动为 `sessions` 表补充 `user_id` 列（历史会话无归属，迁移后对所有用户不可见），新表结构通过 `create_all` 自动创建。

## 接入真实大模型

有三种方式，优先级：请求头（API 客户端）> 登录用户自定义配置 > 环境变量 / `.env`。

**方式一：页面「我的 Key」（推荐，按账号隔离）**

登录后点击侧栏状态徽章旁的「我的 Key」，选择服务商预设（DeepSeek / 通义千问 / OpenAI / 本地 Ollama）或自定义，填入 API Key、Base URL 与模型名称，保存后立即生效，无需重启后端；徽章会显示「已接入模型 · 模型名 · 我的 Key」。点击弹窗中的「清除我的 Key」可恢复默认配置。

- Key 保存在服务端 `data/users/<用户ID>.json`（`0600` 权限，`LLM_CONFIG_DIR` 可改目录，空串则仅存内存），重启后仍生效；按账号隔离，A 用户看不到也改不了 B 用户的配置。
- 不写数据库、不返回明文、不写日志明文（接口与日志只展示脱敏 Key `sk-****abcd`）；A 用户清除自己的 Key 不影响 B 用户。
- 服务端运行时不会把用户 Key 写进全局 Agent 模板：每次请求按当前登录用户配置浅拷贝并绑定专属 LLM 客户端。

**方式二：API 客户端请求头临时指定**

不落盘、仅当次请求生效，支持多用户并发：

| 请求头 | 说明 |
|---|---|
| `X-LLM-API-Key` | 用户的 API Key（为空/占位符/长度不足 8 时忽略） |
| `X-LLM-Base-URL` | 可选，OpenAI 兼容接口地址 |
| `X-LLM-Model` | 可选，模型名称 |

**方式三：`.env` / 环境变量（服务器默认配置）**

```powershell
copy .env.example .env
```

编辑 `.env`：

```dotenv
LLM_MODE=auto
LLM_API_KEY=sk-你的真实Key
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
```

重启后端即可；未单独配置 Key 的用户会使用该默认配置（未配置任何 Key 时为 Mock 模式）。

- 任意 OpenAI 兼容接口均可：通义千问 `https://dashscope.aliyuncs.com/compatible-mode/v1`、OpenAI `https://api.openai.com/v1`、本地 Ollama 等
- `LLM_MODE=mock` 强制 Mock，不消耗额度（登录用户或请求头显式指定的 Key 优先级更高）
- `.env` 已在 `.gitignore` 中，**不要提交 API Key 或数据库密码**

详见 [API 文档](docs/api.md)。

## 依赖管理（uv）

依赖统一定义在 `pyproject.toml`，锁定版本在 `uv.lock`（两者都提交到仓库），不再单独维护 requirements 文件。

```powershell
uv sync                    # 按 uv.lock 同步 .venv（含 dev 分组：pytest / httpx / ruff）
uv sync --no-dev           # 只装运行时依赖（Docker 镜像里使用）
uv add <包名>              # 新增运行时依赖并更新 lock
uv add --dev <包名>        # 新增开发依赖并更新 lock
uv lock --upgrade          # 升级依赖并更新 lock
uv run <命令>              # 在项目环境中执行命令
```

## 开发与测试

> 运行测试前需要 MySQL 可用（`docker compose up -d mysql`）。pytest 会自动连接到 `interview_coach_test` 测试库，每个用例删表重建，不影响业务库数据。

```powershell
# 代码检查
uv run ruff check .

# 单元 + 流程 + 接口测试（MySQL 测试库，默认 127.0.0.1:3307/interview_coach_test）
uv run pytest

# 端到端冒烟测试（Mock 模式，真实 HTTP，使用业务库 interview_coach）
uv run python scripts/smoke_test.py

# 前端构建校验
cd frontend; npm run build
```

环境变量说明：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DATABASE_URL` | `mysql+pymysql://interview:interview@127.0.0.1:3307/interview_coach?charset=utf8mb4` | MySQL 连接串（SQLAlchemy URL） |
| `TEST_DATABASE_URL` | 同上但库名为 `interview_coach_test` | pytest 使用的测试库（CI 用 root 账号） |
| `LLM_MODE` | `auto` | `auto` 有 Key 用真实模型、无 Key 自动 Mock；`mock` 强制 Mock |
| `LLM_API_KEY` | 空 | 大模型 API Key |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容接口地址 |
| `LLM_MODEL` | `deepseek-chat` | 模型名 |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8100` | 后端监听地址与端口 |
| `LOG_LEVEL` | `INFO` | 日志级别：`DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL` |
| `LOG_FORMAT` | `text` | `text` 本地可读；`json` 单行 JSON（容器/日志采集推荐） |
| `LOG_FILE` | `logs/app.log` | 日志文件路径（按大小轮转）；设为空串关闭文件输出 |
| `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT` | `10485760` / `5` | 单文件轮转阈值与保留份数 |
| `LLM_CONFIG_DIR` | `data/users` | 每用户自定义 Key 的存储目录（`<user_id>.json`，0600）；设为空串则仅存内存（Docker 中默认 `/app/data/users`） |
| `COOKIE_SECURE` | `false` | 登录 Cookie 是否仅通过 HTTPS 发送；生产 HTTPS 部署请设为 `true` |
| `RESUME_DIR` | `data/resumes` | 简历 / JD 源文件留存目录（按 `<user_id>/<resume_id>/v<版本>-<sha256前12位>.<ext>` 存放）；设为空串关闭文件上传功能（Docker 中默认 `/app/data/resumes`） |
| `MAX_RESUME_BYTES` | `5242880` | 单个上传文件（简历 / JD）大小上限（字节，最小 1024，默认 5MB） |
| `MAX_RESUMES_PER_USER` | `10` | 每个用户最多保存的简历份数 / JD 份数（按类型分别计数） |
| `MAX_RESUME_VERSIONS` | `10` | 每份简历 / JD 最多保留的历史版本数 |
| `AGENT_TOOLS_ENABLED` | `1` | 真实模型下是否启用题库 MCP 工具调用；设为 `0` / `false` 关闭，退化为纯提示词出题 |
| `AGENT_TOOL_MAX_ROUNDS` | `2` | 单次出题最多允许的 tool-calling 轮数（`0` 关闭工具，最大 5） |
| `MCP_TIMEOUT_SECONDS` | `15` | MCP 服务启动与单次工具调用超时（秒） |

## 日志与可观测性

- 启动时自动初始化日志：默认同时输出到控制台与 `logs/app.log`（`RotatingFileHandler`，10MB × 5 份，中文 UTF-8）。
- 每个 HTTP 请求分配/沿用 `X-Request-ID`（响应头回传），访问日志包含 `method/path/status/duration_ms/client/session_id`；`/api/health` 降为 DEBUG 避免刷屏。
- 业务日志记录关键动作：创建会话、评估结果与分支（followup/next/finished）、提示/跳过/结束、报告来源（llm/mock/local/fallback）；模型调用记录耗时、字符数与 token 用量。
- 异常分级：业务 4xx 记 WARNING、模型/服务端 5xx 记 ERROR（带堆栈），未捕获异常统一返回 500 JSON 并落日志；数据库回滚、报告兜底均有记录。
- 安全约束：不打印提示词与回答正文、不打印 API Key，数据库连接串统一隐藏密码，`httpx/httpcore/openai` 固定压到 WARNING 防止 DEBUG 泄露请求头。

```powershell
# 实时查看后端日志（text 格式示例）
Get-Content .\logs\app.log -Wait -Tail 50

# 临时切换 JSON 输出 + DEBUG 级别
$env:LOG_FORMAT="json"; $env:LOG_LEVEL="DEBUG"; uv run uvicorn backend.main:app --port 8100
```

## 文档

- [开发规范](docs/development-guide.md)：开发前必读——流程、数据表与迁移、后端/前端/组件库规范、测试、文档同步矩阵、提交发布与自检清单（`AGENTS.md` 为摘要入口）
- [架构设计](docs/architecture.md)：模块职责、状态机、MySQL 数据模型、提示词与评分设计、测试策略
- [API 文档](docs/api.md)：接口列表、请求/响应示例、错误约定
- [部署指南](docs/deployment.md)：云服务器部署（Docker Compose + Caddy HTTPS）、备份恢复、升级、排障与安全清单
- [代码讲解](docs/code-walkthrough.md)：逐模块代码导读、请求链路、设计取舍、二次开发指引与调试方法
- [需求清单](docs/requirements.md)：功能需求列表、实现状态与对应提交
- [更新日志](CHANGELOG.md)

## 后续规划（P1）

- ~~简历 / JD 文件上传解析（PDF、Word）~~（简历已支持 PDF / DOCX / TXT / MD 上传、提取文本与多版本留存，见上）
- 语音作答与朗读（Web Speech API）
- 报告导出 PDF
- 多面试官人设（风格切换）、题库 RAG 检索增强（当前已完成岗位技能包与 MCP 题库检索，可按面试类型 / 级别进一步细化）

## 许可证

[MIT](LICENSE)
