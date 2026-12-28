# 架构设计

## 1. 总览

```
Vue3 + Vite (frontend, 5173)
        │  /api 代理（开发模式）；生产模式由后端直接托管 frontend/dist
        │  登录态：HttpOnly Cookie（ic_session），API 客户端可用 Bearer
        ▼
FastAPI (backend, 8100)
 ├─ main.py      路由 / 鉴权依赖（CurrentUser）/ 请求级 Key 中间件 / 错误映射 / 静态托管
 ├─ auth.py      登录令牌签发与撤销、Cookie 读写、当前用户依赖
 ├─ security.py  scrypt 密码哈希校验、随机令牌与 SHA-256
 ├─ schemas.py   请求体模型（Pydantic）
 ├─ resumes.py   简历 / JD 文件解析（PDF/DOCX/TXT/MD 提取文本）、类型校验（kind）、源文件按版本留存 / 读取 / 清理
 ├─ skills.py    岗位技能包加载与匹配（岗位 / 别名、面试类型策略、级别预期、评分维度权重）
 ├─ tools.py     Agent 工具层：MCP 工具转 OpenAI tools、tool-calling 循环、失败退避
 ├─ mcp_server.py 题库 MCP 服务（stdio 子进程：search_questions / get_role_skill）
 ├─ mcp_client.py MCP stdio 客户端（后台线程持久会话，同步接口）
 ├─ agent.py     InterviewAgent：状态机编排、追问策略、评估与报告（按 user_id 校验归属）
 ├─ prompts.py   面试官人设、出题 / 评估 / 提示 / 报告提示词（注入岗位技能包）、Mock 题库
 ├─ llm.py       OpenAI 兼容接口封装、JSON 稳健解析、Mock 降级
 ├─ logging_config.py 集中日志：JSON/文本格式、请求 ID、访问日志中间件支撑、轮转文件
 ├─ config.py    集中配置（路径、端口、DATABASE_URL、LLM 参数、每用户 Key、上传限制、日志参数、Cookie 安全）
 ├─ store.py     数据读写：用户 / 登录令牌 / 简历与版本 / 会话 / 消息 / 评估 / 报告（按 user_id 隔离）
 ├─ db.py        SQLAlchemy 引擎、事务上下文、建库建表、旧库兼容迁移
 └─ models.py    ORM 模型（8 张 MySQL 表）
        │
        ▼
  MySQL 8.0（InnoDB / utf8mb4 / utf8mb4_unicode_ci）
```

## 2. 后端模块职责

| 模块 | 职责 | 不负责 |
|---|---|---|
| `security.py` | 密码 scrypt 加盐哈希与常量时间校验、随机登录令牌、令牌 SHA-256、用户名/密码格式校验 | 数据库、HTTP |
| `auth.py` | 从 Cookie / Bearer 提取令牌、解析当前用户、签发与撤销令牌、设置/清除 HttpOnly Cookie | 业务逻辑 |
| `config.py` | 解析项目路径、服务端口、`DATABASE_URL`、Cookie 安全开关、大模型配置与 Mock 判定；请求级 Key（ContextVar）与每用户 Key（`data/users/<uid>.json`）及其优先级、Key 脱敏、日志参数 | 业务逻辑 |
| `schemas.py` | HTTP 请求体定义与基础长度/范围校验（`SessionCreate`、`AnswerIn`、`AuthIn`、`LlmConfigIn`） | 业务校验（如空岗位、弱密码在路由层拦截） |
| `models.py` | 八张表的 ORM 定义、索引、唯一约束、外键级联、JSON 列、MySQL 表参数 | 查询与业务判断 |
| `db.py` | 引擎单例（URL 变化自动重建）、`session_scope` 事务、`ensure_database`、`init_db`、旧库兼容补列（`sessions.user_id`、`resume_*` / `jd_*` 快照列、`resumes.kind`）、错误提示 | 业务 CRUD |
| `resumes.py` | 资料类型校验（`kind`: `resume` / `jd`）；文件校验与文本提取（PDF `pypdf`、DOCX 标准库 zip/XML、TXT/MD 编码回退）、源文件按 `<user_id>/<resume_id>/v<版本>-<sha256前12位>.<ext>` 原子留存与读取、路径越界防护、按简历/用户清理文件 | HTTP 路由、数据库事务 |
| `store.py` | 用户与令牌 CRUD；简历 / JD 与版本 CRUD（按 `kind` 列表与计数上限、当前版本切换、重命名、删除、去重校验）；会话 CRUD（`user_id` 归属校验）；消息 / 评估 upsert / 报告保存、聚合查询 | HTTP、LLM 调用 |
| `skills.py` | 加载 `backend/skill_packs/{roles,strategies,question_bank}.json`（进程内缓存）；岗位精确/别名匹配与通用岗位兜底；评分维度权重校验与归一化；拼装【岗位技能包】提示词段落；提供 `/api/presets` 展示数据与启动校验 | 调用模型、读写数据库 |
| `tools.py` | 把 MCP 工具转为 OpenAI function-calling schema（懒加载 + 失败退避）；tool-calling 循环 `chat_json_with_tools`（最多 `AGENT_TOOL_MAX_ROUNDS` 轮，最后一轮强制不带工具）；工具调用异常回填给模型 | 面试状态流转、MCP 协议细节 |
| `mcp_client.py` | 后台线程事件循环 + 官方 MCP SDK `stdio_client` 维护每进程一条持久会话；同步 `list_tools` / `call_tool`（超时）；`shutdown()` 回收子进程；异常只影响当次调用 | 工具业务逻辑、提示词 |
| `mcp_server.py` | 独立 stdio MCP 服务（`python -m backend.mcp_server`）：`search_questions`（岗位 + 关键词检索题库）、`get_role_skill`（查询岗位技能包）；只读、无网络、无数据库 | HTTP 服务、会话状态 |
| `agent.py` | 编排一次面试的生命周期（所有方法接收 `user_id`，越权统一 404）；追问次数控制；评估归一化（按岗位权重加权）；报告汇总与兜底；开场 / 下一题（真实模型）通过工具循环出题；业务日志 | HTTP 协议细节 |
| `llm.py` | 调用 OpenAI 兼容 Chat Completions（`build_llm(user_id)` 按当前请求 / 用户配置构造）；`complete()` 支持 `tools` 与 `tool_calls`；容错解析 JSON；无 Key 时表示 Mock | 提示词内容、状态流转 |
| `prompts.py` | 系统人设、各环节提示词模板（拼接岗位技能包）、岗位预设、Mock 题库（读技能包题库）与模板文案 | 调用模型、读写数据库 |
| `logging_config.py` | 根日志器初始化、JSON/文本格式化、`request_id` 上下文与过滤器、uvicorn 日志接入 | 业务日志内容 |
| `main.py` | 暴露 REST 接口；认证/业务路由鉴权；访问日志 / 请求 ID / 请求级 Key 中间件；未捕获异常兜底；`get_request_agent(user_id)` 绑定用户专属 LLM；托管前端构建产物 | 业务逻辑 |

## 3. 认证与多用户隔离

```
注册/登录 POST /api/auth/*
  ├─ 校验用户名(2~32 位)、密码(6~72 位)；密码 scrypt 加盐哈希存 users.password_hash
  ├─ 生成随机令牌（secrets.token_urlsafe(32)），数据库 auth_tokens 只存 SHA-256(token_hash)
  ├─ Set-Cookie: ic_session=<token>; HttpOnly; SameSite=Lax; Max-Age=7天; Secure 取决于 COOKIE_SECURE
  └─ 返回 {user: {id, username, created_at}}

后续请求
  ├─ auth.get_current_user：Cookie 优先，其次 Authorization: Bearer；校验 token 存在且未过期
  ├─ 所有会话与模型配置接口声明 CurrentUser 依赖（未登录 401）
  └─ 每个接口只操作 user_id == 当前用户 的数据；他人会话查询/操作统一 404
```

- 两张认证表：`users`（`id`、`username` 唯一、`password_hash`、`created_at`）、`auth_tokens`（`token_hash` 主键、`user_id` FK CASCADE、`expires_at`、`created_at`）。
- 令牌有效期 7 天，登出时按哈希删除记录并清 Cookie；过期令牌不会被解析为登录态，登录/注册时顺带清理过期令牌。
- 多用户隔离范围：会话列表/详情/回答/提示/跳过/结束/删除（`sessions.user_id` + 服务层过滤）、每用户自定义 API Key（`data/users/<user_id>.json`）、请求级 Key（ContextVar 按请求隔离）。
- 第三方反向代理 / HTTPS 部署：设置 `COOKIE_SECURE=true`；前端与后端同源部署（或 Vite 代理）以保证 Cookie 正常发送，CORS 不开启凭证跨域。
- **旧库迁移**：`db._migrate_schema()` 在启动建表后检查 `sessions` 是否缺少 `user_id`，缺失时自动 `ALTER TABLE` 补列/索引/外键；旧会话 `user_id` 为 NULL，对任何用户不可见。同一迁移流程用 `_add_column`（容忍并发/列已存在）补齐 `sessions.resume_id` / `resume_version` / `resume_name`、`sessions.jd_id` / `jd_version` / `jd_name` 快照列，并为旧 `resumes` 表补 `kind` 列（默认 `resume`），旧库升级无需手工改表。
- **简历 / JD 文件隔离**：简历与 JD 共用 `resumes` / `resume_versions` 表，以 `kind` 区分（`resume` / `jd`）；`GET /api/resumes?kind=` 与数量上限按类型分别计算，会话引用时校验类型（跨类型引用按不存在返回 404）。记录按 `user_id` 过滤（越权统一 404），源文件落在 `RESUME_DIR/<user_id>/...`；注销账号时 `delete_account` 同步清理 `resume_versions` / `resumes` 记录与源文件目录，删除单份文档时先删库记录再删文件。

## 4. 一次回答的处理流程

```
候选人提交回答（携带登录 Cookie）
   │
   ├─ 鉴权：解析当前用户 user_id
   ├─ 校验：会话属于当前用户、状态为 ongoing、回答非空
   ├─ 保存 answer 消息（question_index = 当前题号）
   ├─ 取当前题完整片段（题干 + 已追问 + 本轮回答）
   ├─ 生成评估（真实模型 / Mock 规则；LLM 由当前用户配置或请求头 Key 构造）
   │     ├─ 解析失败或调用失败：删除刚保存的 answer 消息并返回 502（前端保留输入可重试）
   │     └─ 归一化：分数裁剪到 0~100，缺失维度用总分兜底，verdict 仅取 followup / pass
   ├─ 追问资格校验：次数已满（MAX_FOLLOWUPS=2）或无追问文本 → 强制 pass
   ├─ 保存评估（按 session_id + question_index upsert，补充回答会覆盖本题上次评估）
   ├─ 分支：
   │     ├─ followup：追加 interviewer/followup 消息，followup_count + 1
   │     ├─ pass 且未到题量上限：生成下一题，题号 + 1，追问次数清零
   │     └─ pass 且已达题量上限：生成复盘报告，状态置为 finished
   └─ 返回 { evaluation, action, detail }
```

**状态机**

```
created ──create_session──▶ ongoing ──(答完/跳过最后一题 或 finish)──▶ finished
```

- `current_index`：当前题号（1 起）；`followup_count`：当前题已追问次数（换题清零）
- 会话结束后再提交回答返回 400；重复调用 `finish` 幂等返回已有报告

## 5. 数据模型（MySQL 8）

所有表使用 InnoDB、`utf8mb4`、`utf8mb4_unicode_ci`，由 `Base.metadata.create_all` 在应用启动（`lifespan`）或 `scripts/init_db.py` 中幂等创建；旧库缺少 `sessions.user_id`、简历 / JD 快照列或 `resumes.kind` 时自动补列。

| 表 | 主键 / 唯一 | 关键列 | 说明 |
|---|---|---|---|
| `users` | PK `id VARCHAR(32)`；UNIQUE `username` | username(VARCHAR(64)), password_hash(VARCHAR(255)), created_at | 用户账号；密码仅存 scrypt 哈希 |
| `auth_tokens` | PK `token_hash VARCHAR(64)` | user_id(FK→users.id CASCADE, 索引), expires_at, created_at | 登录令牌；只存令牌 SHA-256，支持过期与登出撤销 |
| `resumes` | PK `id VARCHAR(32)`；索引 `user_id` | user_id(FK→users.id CASCADE), kind(VARCHAR(16), 默认 `resume`，取值 `resume` / `jd`), name(VARCHAR(120)), current_version(INT), created_at/updated_at(DATETIME) | 用户上传的文档（简历或岗位 JD），可含多个源文件版本；数量上限按 kind 分别计数 |
| `resume_versions` | PK `id BIGINT AUTO_INCREMENT`；UNIQUE `(resume_id, version)` | resume_id(FK→resumes.id CASCADE, 索引), version(INT), filename(VARCHAR(255)), ext(VARCHAR(16)), mime_type(VARCHAR(100)), size_bytes(INT), sha256(VARCHAR(64)), stored_path(VARCHAR(255)), text_content(LONGTEXT / MySQL), text_chars(INT), truncated(BOOL), created_at | 简历 / JD 的每个版本：原始源文件留存路径 + 提取文本 + 去重摘要 |
| `sessions` | PK `id VARCHAR(32)` | user_id(FK→users.id CASCADE, 索引), title, job_role, level, interview_type, difficulty, max_questions, resume_text(TEXT), jd_text(TEXT), `resume_id` / `resume_version` / `resume_name` 与 `jd_id` / `jd_version` / `jd_name`（来源快照，可空）, status, current_index, followup_count, created_at/updated_at(DATETIME) | 面试会话与进度，归属用户；引用简历 / JD 时记录来源与文本快照 |
| `messages` | PK `id BIGINT AUTO_INCREMENT` | session_id(FK→sessions.id CASCADE, 索引), role, msg_type, content(TEXT), question_index, created_at | 对话流水；`role` ∈ interviewer/candidate/system，`msg_type` ∈ opening/question/followup/answer/hint/skip |
| `evaluations` | PK `id BIGINT AUTO_INCREMENT`；UNIQUE `(session_id, question_index)` | session_id(FK CASCADE), message_id, question, answer, score(DOUBLE), dimensions(JSON), strengths(JSON), weaknesses(JSON), reference_answer, verdict, created_at | 每题一条最终评估；同一题追答后通过 `INSERT ... ON DUPLICATE KEY UPDATE` 覆盖 |
| `reports` | PK `session_id`（FK CASCADE） | overall_score, summary, dimensions(JSON), strengths(JSON), weaknesses(JSON), suggestions(JSON), question_summaries(JSON), created_at | 每个会话一条复盘报告；`session.merge` 实现存在即更新 |

设计说明：

- **JSON 列**：维度、亮点、不足、建议等结构化字段使用 MySQL 原生 `JSON` 类型，SQLAlchemy 自动完成 dict/list 与 JSON 的序列化
- **外键级联**：删除会话清理消息/评估/报告；删除用户级联清理令牌、简历 / JD 及其版本与会话；`sessions` / `auth_tokens` / `resumes` / `resume_versions` 的外键均索引；简历 / JD 源文件由应用层 `resumes.remove_*` 同步删除
- **简历 / JD 源文件**：不存数据库 blob，以文件形式落在 `RESUME_DIR`（默认 `data/resumes`，Docker 中 `/app/data/resumes` 位于持久化卷），表里只存相对路径 `stored_path`、sha256 与提取文本，下载/预览时按归属校验后再读文件
- **归属过滤**：会话查询与写入都带 `user_id` 条件，越权访问返回 404，不泄露资源是否存在
- **时间字段**：`DATETIME` 存储本地时间（秒级），`store.py` 统一格式化为 `YYYY-MM-DD HH:MM:SS`
- **连接池**：`create_engine(..., pool_pre_ping=True, pool_recycle=1800)`；引擎按 URL 缓存，测试切库自动重建

## 6. 大模型配置优先级与 Mock 降级

配置来源优先级：`request`（请求头临时指定）> `runtime`（当前登录用户自定义）> `env`（环境变量 / `.env`）> 代码默认值；未配置有效 Key 时进入 Mock。

```
【推荐：登录用户自定义 Key（页面「我的 Key」）】
POST /api/llm/config（需登录）──▶ 校验 Key/BaseURL → 写内存缓存 + 原子写 data/users/<uid>.json（0600）
GET  /api/health（带 Cookie）──▶ config.llm_settings(user_id) 得到 source=runtime
业务请求 ──▶ get_request_agent(user_id)：若存在用户自定义或请求头 Key，
             浅拷贝全局 Agent 模板并绑定 build_llm(user_id) 专属客户端
DELETE /api/llm/config ──▶ 删除当前用户文件并清缓存，回退 env / mock，其他用户不受影响

【可选：请求头临时指定（API 客户端）】
X-LLM-API-Key / X-LLM-Base-URL / X-LLM-Model
  └─ 中间件写入 ContextVar（finally 重置），优先级最高，不落盘、不写日志
```

- `config.llm_settings(user_id)` 统一输出 `mock/api_key/base_url/model/source`；`build_llm(user_id)` 只读它；`agent.py` 无感知。
- 全局 `_agent` 始终使用 env/默认配置初始化（初始化时临时清空请求上下文，避免被首个用户 Key 污染）。
- `config.llm_public_settings(user_id)` 只返回脱敏字段（`has_api_key`、`api_key_masked`、`persisted`），永不返回明文 Key。
- 每用户持久化：原子写临时文件后 `os.replace`，POSIX `chmod 0600`；`LLM_CONFIG_DIR=` 空串关闭持久化仅内存；文件损坏/Key 无效时告警忽略、不打印内容。
- 安全：Key 不落库、不落日志明文（访问日志不记录请求头，日志只记录 `api_key_masked` 与 `user_id`）；`data/` 在 `.gitignore` / `.dockerignore` 中，Docker 通过 `app-data` 卷持久化。
- Mock 行为：按岗位技能包匹配 `backend/skill_packs/question_bank.json` 出题（`prompts.mock_questions_for`）；评估按回答长度、数字/层次词规则打分后按岗位维度权重加权；报告由逐题评估聚合；真实模型失败时开场删会话、评估回滚回答、下一题返回 502、报告本地兜底。

### 6.1 岗位技能包与 MCP 工具调用

**岗位技能包（`skills.py` + `skill_packs/`）**

- 数据文件：`roles.json`（岗位别名、focus、出题角度、5 维权重合计 100、面试官提示）、`strategies.json`（4 种面试类型策略与追问风格 + 3 个级别预期）、`question_bank.json`（64 道带 `type` / `tags` 的岗位题）。
- 匹配顺序：岗位精确 → 别名包含（忽略大小写）→ `通用岗位`；面试类型 / 级别未知时回退 `综合面` / `中级`；权重合计不为 100 时按比例归一化。
- `prompts.build_system_prompt()` 把 `skills.build_prompt_block(...)` 拼入 system prompt，开场 / 出题 / 评估 / 提示 / 报告五个阶段共用；评估提示词额外强调按岗位权重打分；`agent._normalize_evaluation` 在模型未给总分时用岗位权重加权，Mock 评估同样按权重计算综合分。
- 启动校验 `skills.validate()`：缺文件 / 格式错误会阻止启动；缺岗位、权重不为 100 等问题记 WARNING。

**工具调用（真实模型，`tools.py` + `mcp_client.py` + `mcp_server.py`）**

```
create_session / _generate_question（真实模型）
  └─ tools.chat_json_with_tools(llm, messages, ...)
       ├─ openai_tools()：懒启动 MCP → list_tools() → OpenAI tools schema（缓存；失败退避 60s）
       ├─ 第 1..N 轮：LLMClient.complete(..., tools=tools)
       │    ├─ 模型返回 tool_calls → assistant(tool_calls) 入消息 → run_tool_call 经 MCP 执行 → 追加 role=tool 消息
       │    └─ 模型返回文本 JSON → parse_json 返回
       └─ 第 N+1 轮：强制不带 tools，要求输出最终 JSON
```

- `AGENT_TOOLS_ENABLED=0` 或 `AGENT_TOOL_MAX_ROUNDS=0`、MCP 启动失败、工具列表为空时返回空工具列表，退化为普通 `chat_json` 行为；Mock 模式不启用工具。
- MCP 服务由 `mcp_client.py` 以 `sys.executable -m backend.mcp_server` 子进程运行（每个 uvicorn worker 懒启动 1 个子进程），不监听端口；`MCP_TIMEOUT_SECONDS` 限制启动与单次调用；`lifespan` 关闭时 `mcp_client.shutdown()` 回收子进程。
- 工具错误回填：`run_tool_call` 捕获异常并返回 `{"error": "..."}` 文本给模型，模型可继续作答；结果超过 4000 字截断。
- 日志：`backend.tools` 记录「模型请求调用工具」（`tools/round/user_id/session_id/stage`）与「工具调用完成 / 失败」（`tool/result_chars`）；`backend.llm` 记录 `tool_calls/tool_names`；不记录题库/技能返回正文。

## 7. 测试策略

| 层次 | 位置 | 内容 |
|---|---|---|
| 单元测试 | `tests/test_llm.py`、`tests/test_store.py`、`tests/test_logging.py`、`tests/test_skills.py` | JSON 解析、Mock 判定、配置解析、CRUD、评估 upsert、级联删除、按用户会话隔离、日志格式化与脱敏；技能包校验、岗位/别名匹配、提示词注入、岗位权重计分、Mock 出题 |
| 认证测试 | `tests/test_auth.py` | 未登录 401、注册/登录/登出、Cookie 属性、Bearer、过期令牌、密码哈希、多用户会话隔离 |
| 流程测试 | `tests/test_agent.py` | Mock 模式完整面试流、追问上限、提示/跳过/提前结束、异常分支、越权 404 |
| 工具与 MCP 测试 | `tests/test_mcp.py` | 题库检索排序与兜底、MCP 客户端 list_tools / call_tool 往返、OpenAI tools 转换与提示、tool-calling 循环与最后一轮强制无工具、关闭开关 / 工具报错 / MCP 不可用时的降级与退避、真实模型开场走工具调用 |
| 接口测试 | `tests/test_api.py`、`tests/test_llm_config.py`、`tests/test_resumes.py`、`tests/test_jd_upload.py` | TestClient（已登录）覆盖健康检查、预设（含技能包 focus / 面试类型与级别说明 / tools 状态）、创建/作答/提示/跳过/删除、参数校验、每用户 Key 隔离与持久化、请求头 Key 优先级；简历上传/提取/多版本/下载/会话引用/隔离与上限；JD 上传与按类型列表隔离、会话引用 JD 版本（6000 字截断）、跨类型引用 404、按类型计数上限 |
| 端到端 | `scripts/smoke_test.py` | 真实启动 Uvicorn，先注册登录再通过 HTTP 走完整流程（CI 中运行） |
| 前端构建 | `frontend` | `npm run build` 校验 Vue 模板与打包 |

测试数据库：`tests/conftest.py` 通过 `TEST_DATABASE_URL`（默认 `interview_coach_test` 库）连接 MySQL，每个用例 `drop_all + create_all` 隔离数据；默认关闭文件日志与 Key 文件持久化（`LOG_FILE=`、`LLM_CONFIG_DIR=`）。

## 8. 可观测性（日志与请求追踪）

**日志链路**

```
请求进入
  └─ access_log_middleware：沿用/生成 X-Request-ID → 写入 ContextVar → 解析 X-LLM-* → 计时
       ├─ 鉴权依赖解析当前用户（user_id 写入业务日志 extra）
       ├─ 业务日志（main / agent / llm / db）由 RequestIdFilter 自动带上 request_id
       ├─ 访问日志：method / path / status / duration_ms / client / session_id
       ├─ 未捕获异常：logger.exception 记录堆栈 → 统一返回 500 JSON
       └─ 响应头回传 X-Request-ID
```

**日志配置（`backend/logging_config.py`）**

- `setup_logging()`：在 `lifespan` 启动、`python -m backend.main`、脚本中调用；按配置签名幂等，配置变化自动重建处理器。
- 输出：`StreamHandler(stdout)` + 可选 `RotatingFileHandler`（默认 `logs/app.log`，10MB × 5 份，UTF-8）；`LOG_FILE=` 空串关闭文件输出；文件不可写时降级为仅控制台。
- 格式：`text` 单行（`时间 级别 [request_id] logger: 消息 | key=value`）；`json` 单行 JSON（`time/level/logger/request_id/message` + 业务字段 + `exception`）。
- 降噪与脱敏：`httpx/httpx2/httpcore/httpcore2/openai` 固定 WARNING；不记录提示词、回答正文与 API Key；连接串隐藏密码；自定义 Key 仅以 `api_key_masked` 出现。

**日志覆盖点**

| 位置 | 事件 | 级别与字段 |
|---|---|---|
| `main.py` 中间件 | 每个请求完成 | 2xx INFO、4xx WARNING、5xx ERROR；`/api/health` 2xx 降为 DEBUG；`method/path/status/duration_ms/client/session_id` |
| `main.py` 认证路由 | 注册、登录成功/失败 | INFO（`user_id/username`）；失败 WARNING |
| `main.py` `_run()` | 业务拒绝/失败（`AgentError`） | 4xx WARNING、5xx ERROR + 堆栈；`operation/status/error/session_id/user_id` |
| `main.py` `/api/llm/config` | 保存/清除用户 Key、校验失败 | INFO；`user_id/llm_mode/model/base_url/source/api_key_masked`；校验失败 WARNING |
| `main.py` `/api/resumes*` | 上传简历 / JD / 新版本、删除、会话引用简历或 JD | INFO（`user_id/resume_id/kind/resume_version/jd_id/jd_version/ext/size_bytes/text_chars/truncated`）；校验失败 WARNING（不记录正文） |
| `agent.py` | 创建会话、回答处理、追问强制降级、提示、跳过、提前结束、报告生成 | INFO；`user_id/session_id/question_index/score/verdict/action/source` 等 |
| `agent.py` | 开场失败/评估失败回滚、报告兜底 | ERROR / WARNING + 堆栈（`source=fallback`） |
| `llm.py` | 模型调用成功 / 失败 / 空响应 / JSON 解析降级 | INFO 记录 `model/latency_ms/prompt_chars/response_chars/tool_calls/tool_names/finish_reason/tokens`；失败 ERROR、空响应与解析降级 WARNING |
| `tools.py` / `mcp_client.py` | 模型请求工具、工具调用完成 / 失败、MCP 不可用退化 | INFO（`tool/round/user_id/session_id/stage/result_chars`）；失败或退避 WARNING（不记录题目 / 技能正文） |
| `db.py` | 引擎创建/重建、连接失败、事务回滚、兼容迁移、自动建库失败 | INFO/ERROR/WARNING/DEBUG |

**排查约定**

- 前端报错展示后端 `detail`；按响应头 `X-Request-ID` 串联「访问日志 → 业务日志 → 模型调用日志」。
- 报告兜底（`source=fallback`）在日志中可见；模型 JSON 解析失败 WARNING 带截断 `preview`（120 字符）。

## 9. 扩展点

- **流式输出**：在 `agent.py` 中将 LLM 调用替换为流式 generator，路由改用 `StreamingResponse`（SSE）
- **RAG 题库**：已内置 MCP 题库检索工具（`search_questions`，按岗位 + 关键词匹配）；进一步可接入向量检索或远程 MCP 服务（如行业知识 / 企业 JD 库），在 `mcp_client.py` 支持多服务配置
- **密码重置 / 邮箱验证**：在 `users` 与 `auth_tokens` 基础上增加一次性令牌（`purpose` 字段）与邮件服务
- **数据库迁移工具**：当前 `create_all` + 轻量旧库兼容迁移，结构复杂后引入 Alembic 版本化迁移
- **密钥加密存储**：当前每用户 Key 文件为 0600 明文 JSON，可接入 KMS 或应用级信封加密
- **集中日志采集**：`LOG_FORMAT=json` 对接 ELK / Loki；如需 OpenTelemetry 可追加 `trace_id`
