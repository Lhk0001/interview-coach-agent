# 代码讲解（Code Walkthrough）

> 对应版本：`0.6.0`（FastAPI + Vue 3 + MySQL 8 + uv）
>
> 本文档是项目的「逐模块代码导读」，面向第一次接手或想深入理解实现的人。
> 维护约定：改动 `backend/`、`frontend/`、测试、脚本或环境变量时，同步更新对应章节与 [CHANGELOG](../CHANGELOG.md)。
>
> 相关文档：[架构设计](architecture.md) · [API 文档](api.md) · [README](../README.md)
>
> 可观测性详解见 [架构设计 · 第 8 章 可观测性](architecture.md#8-可观测性日志与请求追踪)

---

## 目录

1. [一次请求的完整链路](#1-一次请求的完整链路)
2. [后端模块](#2-后端模块)
3. [数据层：db / models / store](#3-数据层db--models--store)
4. [前端模块](#4-前端模块)
5. [脚本、测试与 CI](#5-脚本测试与-ci)
6. [设计取舍](#6-设计取舍)
7. [常见二次开发指引](#7-常见二次开发指引)
8. [阅读顺序与调试方法](#8-阅读顺序与调试方法)

---

## 1. 一次请求的完整链路

以「候选人提交回答」为例：

```
浏览器（Vue 组件，App.vue 持有登录态与全部状态；Cookie 自动携带 ic_session）
   │  api.js: fetch('/api/sessions/{id}/answer', {content})
   ▼
Vite dev server (5173) ── /api 代理（vite.config.js） ──▶ FastAPI (8100)
                                                              │
                     main.py：认证依赖（CurrentUser）→ Pydantic 校验 → _run() 调 agent.answer()
                                                              ▼
                     agent.py：先用 user_id 校验会话归属，再做状态机编排（评估 → 追问/换题/结束）
                        ├─ store.py：写 messages / evaluations / reports / sessions（会话按 user_id 过滤）
                        │      └─ db.py：session_scope 事务 + SQLAlchemy 引擎
                        │             └─ models.py：ORM 映射 6 张 MySQL 表
                        ├─ prompts.py + skills.py：拼提示词（含【岗位技能包】段落），按岗位权重评分
                        ├─ tools.py + mcp_client.py：真实模型模式下按需调题库 / 技能包 MCP 工具（失败自动降级）
                        └─ llm.py：调大模型（或 Mock；build_llm(user_id) 使用当前用户/请求头配置）
                                                              │
                     返回 {evaluation, action, detail} ◄───────┘
   │
   ▼
App.vue: detail.value = res.detail（整体替换）→ 页面响应式重渲染
```

**核心约定**

- 除健康检查与登录/注册外，所有接口要求登录；数据按当前用户 `user_id` 隔离，访问他人会话统一返回 404。
- 所有写接口都返回**整个会话详情 `detail`**（`session` + `messages` + `evaluations` + `report` + `progress`），前端整体替换，不做增量合并。
- 业务异常统一为 `AgentError(message, status_code)`，由 `main._run()` 映射成 HTTP 状态码；模型/数据库等基础设施异常在各自边界转成 `AgentError` / `RuntimeError`。
- 每个请求经过访问日志中间件：`X-Request-ID` 贯穿访问日志、业务日志与模型调用日志，响应头回传；2xx INFO、4xx WARNING、5xx ERROR，未捕获异常统一返回 500 JSON。
- 请求头 `X-LLM-API-Key` / `X-LLM-Base-URL` / `X-LLM-Model` 可临时覆盖模型配置，中间件写入请求级 `ContextVar`，路由通过 `get_request_agent(user_id)` 使用该请求专属的 LLM 客户端。

---

## 2. 后端模块

| 文件 | 职责 | 依赖 |
|---|---|---|
| `main.py` | 路由、认证/业务鉴权依赖、参数校验、错误映射、请求级 Key 中间件、静态资源托管、启动入口 | `auth` `security` `agent` `store` `schemas` `llm` `prompts` `skills` `tools` `mcp_client` `config` |
| `auth.py` | 登录令牌签发与撤销、Cookie/Bearer 读取、`get_current_user` / `get_optional_user` 依赖 | `config` `security` `store` |
| `security.py` | scrypt 密码哈希与校验、随机令牌、令牌 SHA-256、用户名/密码格式校验 | — |
| `schemas.py` | 请求体 Pydantic 模型（`SessionCreate`、`AnswerIn`、`AuthIn`、`LlmConfigIn`） | — |
| `config.py` | 集中配置：路径、端口、`DATABASE_URL`、LLM 参数、每用户自定义 Key、上传限制、日志参数、工具 / MCP 开关与超时、`COOKIE_SECURE` 与 Mock 判定 | — |
| `logging_config.py` | 日志系统：根日志器、JSON/文本格式、请求 ID 上下文、uvicorn 日志接入 | `config` |
| `db.py` | SQLAlchemy 引擎单例、事务上下文、建库建表、旧库兼容迁移、连接错误提示 | `config` `models` |
| `models.py` | 8 张表的 ORM 定义（InnoDB / utf8mb4 / JSON / 外键级联） | — |
| `resumes.py` | 简历 / JD 文件解析（PDF/DOCX/TXT/MD 提取文本）、类型校验（`kind`）、源文件按版本原子留存 / 路径越界校验 / 清理 | `config` |
| `skills.py` | 岗位技能包加载、岗位 / 别名匹配、面试类型与级别策略、维度权重归一化与加权计分、提示词段落拼装、题库读取、启动校验 | — |
| `skill_packs/` | JSON 数据：`roles.json`（岗位技能包）、`strategies.json`（面试类型 / 级别）、`question_bank.json`（64 题题库） | — |
| `tools.py` | MCP 工具转 OpenAI function-calling schema（缓存 + 失败退避）、`chat_json_with_tools` 工具循环、工具调用与错误回填 | `config` `mcp_client` `llm` |
| `mcp_server.py` | 题库 MCP stdio 服务（`search_questions` / `get_role_skill`），独立子进程运行 | `mcp` SDK `skills` |
| `mcp_client.py` | MCP stdio 客户端：后台线程事件循环 + 持久会话，同步 `list_tools` / `call_tool`、超时与 `shutdown()` | `mcp` SDK `config` |
| `store.py` | 面向业务的字典结构 CRUD：用户 / 登录令牌 / 简历与 JD 及版本（按 `user_id` 隔离、按 `kind` 分类计数）/ 会话 / 消息 / 评估 / 报告 | `db` `models` |
| `llm.py` | OpenAI 兼容 Chat Completions 封装（`complete()` 支持 `tools` / `tool_calls`）、JSON 稳健解析、Mock 降级 | `config` |
| `prompts.py` | 人设提示词、各环节模板、岗位预设、Mock 题库（由技能包题库派生，system prompt 注入【岗位技能包】） | `skills` |
| `agent.py` | **核心**：面试状态机、追问策略、评估归一化（岗位权重加权）、报告生成与兜底、开场 / 下一题（真实模型）走工具循环（全部方法按 `user_id` 校验归属） | `store` `prompts` `skills` `tools` `llm` |

### 2.1 `config.py`

配置优先级：**请求级自定义配置（请求头，按请求隔离）> 登录用户自定义配置（`data/users/<用户ID>.json`）> 环境变量 > 项目根目录 `.env` > 代码默认值**。

- `load_env()`：`python-dotenv` 读取 `.env`，`override=False`（真实环境变量优先，测试可覆盖）。
- `database_url()`：返回 `DATABASE_URL`；未配置时用 `DEFAULT_DATABASE_URL`（compose 起的 MySQL：`127.0.0.1:3307/interview_coach`）。
- `app_host()` / `app_port()`：`APP_HOST`（默认 `127.0.0.1`）/ `APP_PORT`（默认 `8100`）；`cookie_secure()` 读取 `COOKIE_SECURE`。
- `llm_settings(user_id=None)`：集中判定是否 Mock——`LLM_MODE=mock`、无 Key、或 Key 还是占位符（`sk-xxx` / `your-`）时返回 `mock=True`，否则返回真实配置；额外带 `source`（`request` / `runtime` / `env` / `mock`）。
- `set_request_llm_override()` / `reset_request_llm_override()` / `has_request_llm_override()`：请求级 Key（`X-LLM-API-Key` / `X-LLM-Base-URL` / `X-LLM-Model` 请求头），存入 `ContextVar`，仅当前请求生效；Key 为空/占位符/长度不足 8 时忽略，Base URL 非法时回退环境变量或默认值。
- `set_runtime_llm_config(user_id, ...)` / `clear_runtime_llm_config(user_id)` / `has_runtime_llm_config(user_id)` / `load_runtime_llm_config(user_id)`：**按登录用户**保存自定义 Key / Base URL / 模型；内存缓存 `_user_llm_cache`（`threading.Lock` 保护）+ 每用户文件 `data/users/<user_id>.json`（原子写入、POSIX `0600`）；读取时懒加载，文件损坏/Key 无效告警忽略。
- `llm_config_dir()`：用户配置目录，`LLM_CONFIG_DIR` 缺失用 `data/users`，显式空串则关闭持久化（仅内存）；`reset_runtime_llm_cache()` 清空内存缓存但不动文件（测试模拟重启用）。
- `llm_public_settings(user_id=None)`：对外返回安全字段 `{mode, model, base_url, source, has_api_key, api_key_masked, persisted}`，永不返回明文 Key；`mask_api_key()` 仅保留首 3 位与末 4 位；`is_placeholder_key()` 统一占位符判定。
- `log_level()` / `log_format()` / `log_file()` / `log_max_bytes()` / `log_backup_count()`：日志参数，非法值回退默认；`LOG_FILE` 缺失用 `logs/app.log`，显式设为空串则关闭文件输出。
- 上传配置：`resume_dir()`（`RESUME_DIR`，默认 `data/resumes`，显式空串关闭上传功能）、`max_resume_bytes()`（默认 5MB，最小 1024）、`max_resumes_per_user()`（默认 10，简历与 JD 按类型分别计数）、`max_resume_versions()`（默认 10）。
- 工具配置：`agent_tools_enabled()`（`AGENT_TOOLS_ENABLED`，默认开启）、`agent_tool_max_rounds()`（`AGENT_TOOL_MAX_ROUNDS`，默认 2，`0` 关闭工具，最大 5）、`mcp_timeout_seconds()`（`MCP_TIMEOUT_SECONDS`，默认 15 秒）。

### 2.2 `schemas.py`

- `SessionCreate`：`job_role`(≤50)、`level`、`interview_type`、`difficulty`、`max_questions`(3~10)、`resume_text`(≤8000)、`jd_text`(≤6000)、`resume_id`(≤32，默认空)、`resume_version`(可空，1~1000)、`jd_id`(≤32，默认空)、`jd_version`(可空，1~1000)，全部有默认值。
- `AnswerIn`：`content`(1~8000)。
- `AuthIn`：`username`(≤64)、`password`(≤128)，格式规则在路由层用 `security.validate_*` 校验（中文 400）。
- `LlmConfigIn`：`api_key`、`base_url`、`model`（均可留空，路由层按场景校验）。
- `ResumeRenameIn`：`name`(1~120)，路由层再校验去空白非空。

长度/范围由 Pydantic 校验，失败 422；业务规则（如岗位不能为空白、弱密码、占位符 Key）放在路由层返回 400。

### 2.3 `llm.py`

```python
class LLMClient:
    def __init__(self, api_key="", base_url=..., model=..., timeout=60.0):
        self._client = None
        if self.api_key:                       # 只有传了 Key 才构造 OpenAI 客户端
            self._client = OpenAI(api_key=..., base_url=..., timeout=..., max_retries=1)

    @property
    def mock(self) -> bool:
        return self._client is None             # 没有 client 即 Mock 模式

    def complete(self, messages, temperature=0.7, max_tokens=1200, tools=None) -> dict:
        # 返回 {"content": str, "tool_calls": [{"id","name","arguments"}]}；传 tools 时启用 function calling
    def chat(self, messages, temperature=0.7, max_tokens=1200) -> str: ...
    def chat_json(self, messages, temperature=0.3, max_tokens=1600) -> Dict[str, Any]:
        return parse_json(self.chat(...))
```

- `complete()`：统一捕获 openai 异常 → `LLMError`；空内容且无 `tool_calls` 也算异常；日志多记 `tool_calls` / `tool_names`。
- `chat()`：基于 `complete()` 的文本快捷方法。
- `parse_json()`：容忍 ```json 代码块、前后解释文字（截取第一个 `{` 到最后一个 `}`）、要求结果必须是 `dict`。
- `build_llm(user_id=None)`：读 `config.llm_settings(user_id)` 构造客户端。**全项目只有这里决定真实模型还是 Mock**。

### 2.4 `prompts.py`

三块内容：

1. **业务常量**：`MAX_FOLLOWUPS = 2`、`DIMENSIONS`（取自 `skills.DIMENSIONS`）、`PRESETS`（8 个岗位）、`LEVELS` / `INTERVIEW_TYPES` / `DIFFICULTIES`。
2. **Mock 素材**：`MOCK_HINT`、`MOCK_REFERENCE`、`MOCK_FOLLOWUPS`、`MOCK_GENERIC`；`MOCK_QUESTIONS` 由 `backend/skill_packs/question_bank.json` 按岗位派生，`mock_questions_for(job_role)` 支持别名匹配并兜底通用岗位。
3. **提示词构造器**（全部返回 `messages` 列表：system + user）：
   - `_profile_block()`：拼面试信息（岗位/级别/类型/难度/题量/简历节选 1500 字/JD 节选 1200 字）。
   - `build_system_prompt()`：面试官人设 + 七条准则 + `skills.build_prompt_block()` 生成的【岗位技能包】段落（核心考察能力、出题角度、维度权重、面试类型策略、级别预期、面试官提示）。
   - `build_start_messages(session, tool_hint="")`：生成 `{opening, first_question}`；有可用 MCP 工具时在 user 消息末尾附带工具提示。
   - `build_next_question_messages(..., tool_hint="")`：带对话记录、已问题目、上一题不足 → `{question}`。
   - `build_eval_messages()`：评分锚点、岗位评分侧重（按权重打分）、剩余追问次数、判定规则 → `{score, dimensions, strengths, weaknesses, reference_answer, verdict, followup_question}`。
   - `build_hint_messages()`：2~3 条思路提示（不给答案）→ `{hint}`。
   - `build_report_messages()`：带完整对话与逐题评估汇总 → `{summary, strengths, weaknesses, suggestions, question_summaries}`。

> JSON 结构单独抽成 `_EVAL_SCHEMA` 等常量与指令拼接，避免 f-string 花括号转义问题。

### 2.5 `agent.py`（核心）

`InterviewAgent` 不依赖 HTTP，构造时接收 `LLMClient`（默认 `build_llm()`）。

**状态与字段**

- `session.status`：`created → ongoing → finished`
- `current_index`：当前题号（1 起）
- `followup_count`：当前题已追问次数（换题清零）

**`create_session(payload)`**

1. 先建会话（`created`）；
2. Mock → `_mock_start()`；真实模型 → `tools.chat_json_with_tools(self.llm, build_start_messages(session, tool_hint=tools.prompt_hint()), ...)` 取 `opening`、`first_question`（模型可先调用题库 / 技能 MCP 工具，再输出 JSON）；
3. 失败回滚：`LLMError` → `store.delete_session(sid)` 后抛 502，不留空会话；
4. 写 `opening`（question_index=0）与 `question`（question_index=1）消息，更新 `status="ongoing"`、`current_index=1`，返回 detail。

**`answer(session_id, content)` 八步**

```python
# 1. 前置校验：会话存在、ongoing、回答非空
# 2. 取当前题上下文
q_index = int(session["current_index"])
followups_used = int(session["followup_count"])
answer_msg = store.add_message(session_id, "candidate", content, "answer", q_index)
block = self._question_block(session_id, q_index)      # 题干 + 追问 + 各次回答
# 3. 生成评估（真实模型 / Mock 规则）；失败则删除刚写回答并抛 502
# 4. 追问资格二次校验：次数用尽或无追问文本 → 强制 pass
# 5. upsert 评估（按 session_id + question_index）
record = store.save_evaluation(session_id, q_index, answer_msg["id"],
                               question_text, content, evaluation)
# 6. 三分支
if evaluation["verdict"] == "followup":
    store.add_message(session_id, "interviewer", evaluation["followup_question"], "followup", q_index)
    store.update_session(session_id, followup_count=followups_used + 1)
    action = "followup"
elif q_index >= int(session["max_questions"]):
    self._finish(session_id)
    action = "finished"
else:
    next_index = q_index + 1
    question = self._generate_question(session_id, next_index)
    store.add_message(session_id, "interviewer", question, "question", next_index)
    store.update_session(session_id, current_index=next_index, followup_count=0)
    action = "next"
# 7. 返回 {evaluation, action, detail}
```

关键内部函数：

- `_question_block()`：用 `question_index == 当前题号` 且类型为 `question/followup/answer` 圈出「一道题的完整上下文」；`_qa_text()` 再拼成「面试官：… / 候选人：…」。
- `_normalize_evaluation(data, weights=None)`：分数裁剪 0~100、缺失维度用总分补（模型未给 `score` 且传入岗位权重时按权重加权）、列表字段容错、`verdict` 只认 `followup`。
- `_mock_evaluation()`：纯规则评分——长度 <12 字给 35 分；否则 `55 + min(24, 长度/6) + 数字(+5) + 层次词(+4)`，有追问 +3，上限 95；五个维度加固定偏移后按岗位技能包权重计算加权综合分；短答或「长但无数据」且还有追问额度时触发 followup。
- `_generate_question()`：Mock 用 `prompts.mock_questions_for(job_role)` 按岗位技能包别名匹配题库；真实模型取最近 6000 字对话 + 已问题目 + 上一题不足，经 `tools.chat_json_with_tools`（带工具提示与题库检索）生成下一题。
- `hint()`：仅 `ongoing` 可用，提示以 `system/hint` 消息入库（挂当前题号）。
- `skip_question()`：写 `system/skip` 消息（不产生评估），后续逻辑同 `answer` 的换题/结束分支。
- `finish()`：幂等——已结束且已有报告直接返回。
- `_finish()`：
  - 服务端聚合：`overall = 逐题得分均值`，`dimensions = 各维度均值`；
  - Mock 或没有评估 → `_mock_report()`；
  - 真实模型成功 → `_normalize_report()` 把文字点评按题号对齐，缺失用评估兜底；
  - 模型失败 → `_mock_report()` 兜底并在 `summary` 末尾注明，同时 `logger.warning(..., exc_info=True)` 记录 `source=fallback`；
  - `store.save_report()` + `store.update_session(status="finished")`。

### 2.6 日志系统 `logging_config.py`

**一句话**：`main.py` 的中间件负责「每个请求一个 ID + 一行访问日志 + 异常兜底」，`logging_config.py` 负责「日志往哪里写、长什么样、每条都带什么字段」，其他模块在关键动作处 `extra` 附带业务字段。

| 组件 | 作用 |
|---|---|
| `setup_logging(force=False)` | 初始化根日志器；按 `(LOG_LEVEL, LOG_FORMAT, LOG_FILE, LOG_MAX_BYTES, LOG_BACKUP_COUNT)` 签名判断是否已配置，配置变化自动重建；在 `lifespan`、`python -m backend.main`、`scripts/init_db.py` 调用 |
| `JsonFormatter` / `TextFormatter` | 统一输出格式；标准字段 `time/level/logger/request_id/message`，`extra` 传入的字段在 JSON 中展开、在文本中追加为 `key=value`；异常输出 `exception` |
| `RequestIdFilter` | 给每条 `LogRecord` 补 `request_id`（取 `ContextVar` 当前值，无请求时为 `-`） |
| `set_request_id` / `get_request_id` / `reset_request_id` | 请求 ID 上下文管理；中间件进入时 `set`，`finally` 中 `reset` |
| `normalize_request_id` | 校验客户端传入的 `X-Request-ID`（`[A-Za-z0-9._-]{1,64}`），非法或缺失时生成 16 位十六进制 ID |
| `REQUEST_ID_HEADER` | 响应头名称常量 `X-Request-ID`；CORS 的 `expose_headers` 同步放行，浏览器可读取 |

**输出与落盘**

- 控制台 `StreamHandler(stdout)` 始终启用；`LOG_FILE` 非空时追加 `RotatingFileHandler`（默认 `logs/app.log`，10MB × 5 份，UTF-8，`delay=True` 避免空文件）。
- 日志文件不可写时捕获 `OSError` 降级为仅控制台，不影响服务启动；`logs/` 已在 `.gitignore` 中。
- `uvicorn` / `uvicorn.error` 清空自有 handler 后向根日志器传播；`uvicorn.access` 直接禁用——访问日志统一由本系统的中间件输出，避免重复。
- `httpx` / `httpcore` / `openai` 固定 `WARNING`：即使 `LOG_LEVEL=DEBUG` 也不会把带 `Authorization` 的请求头写进日志。

**在 `main.py` 中的接入**

```python
@app.middleware("http")
async def access_log_middleware(request, call_next):
    request_id = normalize_request_id(request.headers.get(REQUEST_ID_HEADER))
    token = set_request_id(request_id)
    start = time.perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("请求处理出现未捕获异常", extra={...})
            response = JSONResponse(500, {"detail": "服务器内部错误，请稍后重试"})
        response.headers[REQUEST_ID_HEADER] = request_id
        _log_access(request, response.status_code, start)   # 2xx INFO / 4xx WARNING / 5xx ERROR
        return response
    finally:
        reset_request_id(token)
```

- 同步路由在线程池中执行时 `ContextVar` 会被复制，因此 `agent.py`、`llm.py` 里打的日志同样带同一个 `request_id`（`tests/test_logging.py::test_agent_logs_carry_request_id_from_request` 覆盖）。
- `_run()` 捕获 `AgentError` 时记录 `operation/status/error/session_id`：4xx 为 WARNING、5xx 为 ERROR 并带堆栈；未捕获异常由中间件统一记堆栈并返回 500 JSON（不向前端泄露内部细节）。

**覆盖点速查**（详见 [架构设计 · 可观测性](architecture.md#8-可观测性日志与请求追踪)）

| 模块 | 记录内容 |
|---|---|
| `main.py` | 应用启动/关闭、Agent 初始化（模式/模型/脱敏连接串）、访问日志、业务拒绝与 5xx、未捕获异常 |
| `agent.py` | 创建会话、开场失败回滚、回答处理（分数/判定/分支）、追问强制降级、提示/跳过/提前结束、报告生成（`source=llm/mock/local/fallback`） |
| `llm.py` | 调用成功（`latency_ms/prompt_chars/response_chars/finish_reason/tokens`）、失败、空响应、JSON 解析降级（带截断 preview）；不打印正文与 API Key |
| `db.py` | 引擎创建/重建、自动建库失败（DEBUG）、连接失败（ERROR）、事务回滚（WARNING）；连接串统一隐藏密码 |

### 2.7 自定义 API Key 链路（登录用户隔离）

当前有三层配置，优先级：**请求头（API 客户端）> 登录用户自定义配置 > 环境变量 / `.env`**。

**登录用户自定义 Key（页面「我的 Key」走这条）**

- 接口 `GET/POST/DELETE /api/llm/config` 都声明 `CurrentUser` 依赖，只读写当前登录用户自己的配置。
- `config.set_runtime_llm_config(user_id, ...)` 写内存缓存 + 原子写 `data/users/<user_id>.json`（临时文件 + `os.replace`，`chmod 0600`）；`clear_runtime_llm_config(user_id)` 删除当前用户文件；`_load_user_llm` 首次读取时从文件懒加载，损坏文件只告警忽略。
- `GET /api/health` 通过可选认证依赖 `OptionalUser` 获取当前用户，调用 `config.llm_public_settings(user_id)` 返回当前用户生效模式（`source=runtime`）；未登录只反映 env/默认配置。
- 路由使用 `get_request_agent(user_id)`：当请求头 Key 或当前用户自定义 Key 生效时，浅拷贝全局 Agent 模板并替换 `.llm = build_llm(user_id)`，每个用户一个专属 LLM 客户端；全局模板初始化时临时清空请求上下文，永远保持 env/默认配置，不会被某个用户的 Key 污染。

**请求级 Key（API 客户端临时指定）**

- 中间件解析 `X-LLM-API-Key` / `X-LLM-Base-URL` / `X-LLM-Model`，调用 `config.set_request_llm_override(...)` 写入 `ContextVar`（`finally` 中 reset）；同步路由在线程池中执行时上下文自动复制，请求间互不影响。
- Key 无效（空/占位符/长度 <8）自动忽略；非法 Base URL 回退环境变量或默认值；请求头配置 `persisted=false`。

**安全边界**

- 明文 Key 不落库、不返回接口、不进日志（访问日志不记录请求头）；接口只返回 `api_key_masked`；用户配置目录在 `.gitignore` / `.dockerignore` 中，Docker 通过 `app-data` 卷持久化。
- 每用户配置文件按 `user_id` 隔离，A 用户无法读取或覆盖 B 用户配置；清除只影响自己。
- 生产 HTTPS 部署设置 `COOKIE_SECURE=true`。

**前端**

- `App.vue`：`showLlmSettings` / `llmConfig` / `llmBusy`；`modeText` 根据 `health.source` 显示「· 我的 Key」或「· 请求级 Key」；打开弹窗先 `GET /api/llm/config`，保存/清除后调用后端接口并同步 `health`，`persisted=false` 时提示重启后会失效。
- `LlmSettingsModal.vue`：服务商预设（DeepSeek / 通义千问 / OpenAI / 本地 Ollama / 自定义）联动 Base URL 与模型；Key 输入支持显示/隐藏；已有 Key 时提示可留空保持不变；展示当前模式、来源（账号隔离已保存 / 仅本次运行 / 请求级 / 环境变量 / Mock）与脱敏 Key；`source=runtime` 时提供「清除我的 Key」。
- `api.js`：封装认证与 LLM 配置接口，401 统一 dispatch `auth:unauthorized` 事件，兼容 FastAPI 422 数组型 `detail`。

### 2.8 `auth.py` 与 `security.py`（登录隔离）

**`security.py`（纯标准库）**

- `hash_password`：`scrypt(n=2^14, r=8, p=1)` + 16 字节随机盐，格式 `scrypt$n$r$p$salt$hash`；`verify_password` 用 `hmac.compare_digest` 常量时间比较，格式错误返回 `False`。
- `generate_token()`：`secrets.token_urlsafe(32)`；`hash_token()`：`SHA-256`，数据库只存哈希。
- `validate_username`（2~32 位中文/字母/数字/`_.-`）、`validate_password`（6~72 位）。

**`auth.py`**

- `extract_token`：优先 Cookie `ic_session`，其次 `Authorization: Bearer`。
- `resolve_user`：按令牌哈希查询 `store.get_user_by_token`（联表校验 `expires_at > now`）。
- `get_current_user`：无效/缺失抛 401（`WWW-Authenticate: Bearer`）；`get_optional_user`：用于健康检查按登录态返回个性化配置。
- `issue_token`：生成令牌、写 `auth_tokens`（存哈希 + 过期时间，TTL 7 天）并返回明文仅用于写 Cookie；`set_auth_cookie`：`HttpOnly`、`SameSite=Lax`、`Secure=config.cookie_secure()`；登出按哈希删除记录并清 Cookie。

**认证路由（`main.py`）**

| 路由 | 行为 |
|---|---|
| `POST /api/auth/register` | 校验用户名/密码 → 查重 → 写入 `users` → 签发令牌写 Cookie → 201 `{user}` |
| `POST /api/auth/login` | 查用户 + 校验密码，失败统一 401「用户名或密码错误」→ 签发令牌写 Cookie |
| `POST /api/auth/logout` | 删除当前令牌并清 Cookie |
| `GET /api/auth/me` | `CurrentUser` 依赖，返回当前用户 |

**鉴权与越权处理**

- 会话接口、预设、LLM 配置全部声明 `CurrentUser = Annotated[dict, Depends(auth.get_current_user)]`；健康检查用 `OptionalUser`。
- `agent.py` 的所有对外方法都要求 `user_id`：`_require_session` 通过 `store.get_session(session_id, user_id)` 校验归属，他人会话与不存在统一返回 404「会话不存在或无权访问」。
- `store.list_sessions(user_id)`、`update_session(..., user_id)`、`delete_session(..., user_id)` 全部带用户条件；`sessions.user_id` 为外键并建索引。
- 旧库兼容：`db._migrate_schema()` 在 `create_all` 后检测旧 `sessions` 缺少 `user_id` 时自动补列 / 索引 / 外键（历史会话 `user_id` 为 NULL，对所有用户不可见）；同一流程用 `_add_column` 补齐 `resume_id` / `resume_version` / `resume_name`、`jd_id` / `jd_version` / `jd_name` 快照列，并为旧 `resumes` 表补 `kind` 列（默认 `resume`）。

### 2.9 `resumes.py`（简历 / JD 文件解析与留存）

| 函数 | 作用 |
|---|---|
| `normalize_filename` / `resolve_ext` | 只取 basename 并清理控制字符；允许 `pdf/docx/txt/md`，旧的 `.doc` 明确抛出 `ResumeError` 提示不支持 |
| `extract_text(filename, data)` | 按扩展名分派：`_extract_pdf`（`pypdf.PdfReader`，加密或无文字扫描件给明确提示）、`_extract_docx`（标准库 `zipfile` + `ElementTree` 解析 `word/document.xml` 的段落 / 表格 / 内容控件，不引 python-docx）、`_extract_plain`（`utf-8-sig → utf-8 → gb18030` 回退）→ `normalize_text`（统一换行、去控制字符、压缩空行）→ 截断到 `MAX_TEXT_CHARS=20000` |
| `build_stored_path` / `write_original` | 生成 `f"{user_id}/{resume_id}/v{version}-{sha256[:12]}.{ext}"`；先写同目录临时文件再 `os.replace` 原子落盘，权限 `0600` |
| `_resolve_stored` / `original_file` / `read_original` | 相对路径 `resolve()` 后校验仍在 `RESUME_DIR` 内（防目录穿越），再读取源文件 |
| `remove_stored_file` / `remove_resume_files` / `remove_user_files` | 删除单个源文件 / 某份简历目录 / 整个用户目录（忽略不存在） |

- 路由层 `_prepare_resume_upload(file, label)` 负责：后缀校验 → 分块读取并限制 `MAX_RESUME_BYTES`（超限即中止，避免大文件占内存）→ 提取文本 → 计算 sha256；`label` 用于拼提示文案（「简历」/「JD」）。
- 类型区分：`resumes.validate_kind(kind)` 校验 `resume` / `jd`（非法抛 `ResumeError`，路由转 400），`kind_label(kind)` 给出中文称呼；存储目录与表结构不变，仍按 `resume_id` 组织。
- 失败清理策略：数据库写入失败或超过数量/版本上限时删除刚写入的孤儿文件；文档删除先删数据库记录（级联版本），再按 `resume_id` 删目录；账号注销在 `store.delete_user` 后调用 `remove_user_files`。
- 会话引用：`POST /api/sessions` 若带 `resume_id` / `jd_id`，分别用 `store.get_resume_version` 校验归属、类型（与所选类型不符按不存在返回 404）与版本后取文本：简历取 `text_content[:8000]` 覆盖 `resume_text` 并写 `resume_id` / `resume_version` / `resume_name` 快照；JD 取 `text_content[:6000]` 覆盖 `jd_text` 并写 `jd_id` / `jd_version` / `jd_name` 快照；之后删除简历 / JD 不影响历史会话。

### 2.10 `skills.py` + `skill_packs/`（岗位技能包）

纯 JSON 数据驱动，不依赖数据库与第三方包；三个数据文件都放在 `backend/skill_packs/`（随 `backend` 目录一起打包进镜像）：

| 文件 | 内容 |
|---|---|
| `roles.json` | `roles` 列表：8 个预设岗位 + `通用岗位`；每项含 `name`、`aliases`、`focus`（核心考察能力）、`question_angles`（建议出题角度）、`weights`（5 维权重，合计 100）、`tips`（面试官提示） |
| `strategies.json` | `interview_types`（技术面 / 行为面 / 综合面 / 压力面，各含 `guidance` 与 `followup_style`）与 `levels`（初级 / 中级 / 高级预期） |
| `question_bank.json` | `questions` 列表（64 题）：`{id, role, type, tags, question}`，Mock 题库与 MCP `search_questions` 共用同一份数据 |

模块内部：

- `SkillConfigError(RuntimeError)`：数据文件缺失 / 格式错误 / 权重非法时抛出，`main.lifespan` 捕获后退出发起失败。
- `_load_json(name)`：线程安全（`threading.Lock`）读取 + 模块级缓存；`reset_cache()` 供测试与重载使用。
- `roles()` / `strategies()` / `question_bank()`：返回缓存后的原始数据。
- `match_role(job_role) -> (name, pack)`：**精确名称 → 别名包含（忽略大小写）→ `通用岗位`**；`match_interview_type` / `match_level` 在未知时回退 `综合面` / `中级`。
- `dimension_weights(job_role)`：取岗位 `weights` 并按 `DIMENSIONS` 顺序输出；权重合计不为 100 时按比例归一化；`weighted_score(dims, weights)`：按权重加权求和（缺维度按 0 计，全部缺失返回 `None`）。
- `resolve(job_role, interview_type, level)`：一次性解析出 `{role_name, role_matched, focus, question_angles, tips, weights, interview_type, type_guidance, followup_style, level, level_expectation}`。
- `build_prompt_block(...)`：拼成 system prompt 里的【岗位技能包】段落（匹配岗位方向、核心考察能力、建议出题角度、评分维度权重、面试类型策略、追问风格、候选人级别预期、面试官提示）。
- `mock_questions(job_role)`：按岗位（别名匹配、兜底通用岗位）返回题干列表，`prompts` 的 Mock 题库与 `mock_questions_for()` 基于它。
- `validate() -> List[str]`：启动校验（数据文件可解析、5 维权重齐全且合计为正、岗位 `focus` 非空等），返回问题列表；`main.lifespan` 中问题记为 WARNING，`SkillConfigError` 记 critical 并抛出。

### 2.11 `tools.py`（MCP 工具循环）

| 函数 | 作用 |
|---|---|
| `openai_tools()` | 把 `mcp_client.get_client().list_tools()` 转成 OpenAI `tools` schema（结果缓存；启动失败 / 列表为空时返回 `[]`，并进入 `MCP_BACKOFF_SECONDS=60` 秒退避，期间不再重试拉起子进程）；`reset_cache()` 清空缓存 |
| `prompt_hint()` | 有可用工具时生成一段提示词（告诉模型可以先用题库 / 技能包工具再出题），无工具返回空串；`prompts` 会把它附在 user 消息末尾 |
| `run_tool_call(name, arguments, log_extra)` | 执行单个工具调用，成功返回文本结果；异常捕获后返回 `{"error": ...}` JSON 文本回填给模型（不中断流程）；结果超过 `MAX_TOOL_RESULT_CHARS=4000` 截断；日志记 `工具调用完成` / `工具调用失败，已回填错误给模型` |
| `chat_json_with_tools(llm, messages, *, temperature, max_tokens, log_extra)` | 工具循环：最多 `max_rounds + 1` 轮，前 `max_rounds` 轮传 `tools`，最后一轮强制不传；模型返回 `tool_calls` 时按 `assistant`（带 `tool_calls`）+ 每个 `role=tool`（`tool_call_id`）追加消息继续；返回最终文本 `parse_json`；轮次耗尽抛 `LLMError`。`AGENT_TOOLS_ENABLED=0`、`max_rounds=0`、工具不可用、或 `llm` 没有 `complete()` 方法时回退到 `llm.chat_json(...)` |

### 2.12 `mcp_client.py` / `mcp_server.py`（MCP 服务与客户端）

**`mcp_server.py`（独立子进程，stdio 传输，不监听端口）**

- `mcp = FastMCP("interview-question-bank")`（官方 `mcp` SDK 1.x）。
- `@mcp.tool() search_questions(job_role, query="", limit=3)`：先取该岗位题库池，再按关键词命中数 + 完整匹配加分排序，`limit` 夹在 1~8；返回 JSON `{"job_role","query","total","questions":[{id,role,type,tags,question}]}`；无关键词按题库顺序返回。
- `@mcp.tool() get_role_skill(job_role)`：返回 `{"job_role","role_name","role_matched","focus","question_angles","weights","tips"}`。
- `__main__` 中 `mcp.run(transport="stdio")`，由客户端以 `python -m backend.mcp_server`（`sys.executable`、`cwd=ROOT_DIR`）拉起。

**`mcp_client.py`（同步封装）**

- `McpError`；`McpToolClient` 懒启动：`_ensure_started()` 起后台线程并在 `_ready` 上等待 `MCP_TIMEOUT_SECONDS`。
- `_thread_main()` 新建独立 `asyncio` 事件循环执行 `_serve()`：`StdioServerParameters` → `stdio_client(params, errlog=devnull)` → `ClientSession(..., read_timeout_seconds=timedelta(seconds=timeout))` → `session.initialize()`；随后循环消费请求队列（`_LIST_TOOLS` 或工具调用），结果写回 `concurrent.futures.Future`；失败时 `_fail_pending()` 让所有等待方立即报错。
- `list_tools()` 统一返回 `{name, description, input_schema}`（兼容 `inputSchema`）；`call_tool(name, arguments)` 拼接文本内容，工具标记 `is_error` 时抛 `McpError`；同步调用方用 `loop.call_soon_threadsafe` 投递请求，再 `Future.result(timeout)` 等待。
- `shutdown()` 投递 `_SENTINEL`、`join` 线程回收子进程；全局 `get_client()` 单例与 `shutdown()` 由 `main.lifespan` 的 `finally` 调用。

> 降级链路：`AGENT_TOOLS_ENABLED=0` / `AGENT_TOOL_MAX_ROUNDS=0` → 不启动子进程、直接 `chat_json`；真实模型路径下 MCP 启动失败或超时 → WARNING「MCP 工具不可用，暂时退化为无工具模式」并退避 60 秒；Mock 模式不拉起 MCP。日志速查：`模型请求调用工具`（`round/tools`）、`工具调用完成`（`tool/result_chars`）、`工具调用失败，已回填错误给模型`。

---

## 3. 数据层：db / models / store

数据库固定为 **MySQL 8.0**（InnoDB / utf8mb4）。这一层关注三件事：**连接怎么建、事务怎么管、SQL 怎么写**。

### 3.1 `models.py` —— 八张表

| 表 | 主键 / 唯一约束 | 关键列 |
|---|---|---|
| `users` | PK `id VARCHAR(32)`；UNIQUE `username` | `username VARCHAR(64)`、`password_hash VARCHAR(255)`（scrypt）、`created_at DATETIME` |
| `auth_tokens` | PK `token_hash VARCHAR(64)` | `user_id`（FK→`users.id` ON DELETE CASCADE，索引）、`expires_at DATETIME`、`created_at DATETIME` |
| `resumes` | PK `id VARCHAR(32)`；索引 `user_id` | `user_id`（FK→`users.id` CASCADE）、`kind VARCHAR(16)`（默认 `resume`，`resume` / `jd`）、`name VARCHAR(120)`、`current_version INT`、`created_at/updated_at DATETIME` |
| `resume_versions` | PK `id BIGINT AUTO_INCREMENT`；UNIQUE `(resume_id, version)` | `resume_id`（FK→`resumes.id` CASCADE，索引）、`version INT`、`filename VARCHAR(255)`、`ext VARCHAR(16)`、`mime_type VARCHAR(100)`、`size_bytes INT`、`sha256 VARCHAR(64)`、`stored_path VARCHAR(255)`、`text_content LONGTEXT`（MySQL 变体）、`text_chars INT`、`truncated BOOL`、`created_at DATETIME` |
| `sessions` | PK `id VARCHAR(32)` | `user_id`（FK→`users.id` CASCADE，索引）、`title/job_role/level/interview_type/difficulty`、`max_questions`、`resume_text TEXT`、`jd_text TEXT`、`resume_id VARCHAR(32)`、`resume_version INT`、`resume_name VARCHAR(200)`、`jd_id VARCHAR(32)`、`jd_version INT`、`jd_name VARCHAR(200)`（来源快照，可空）、`status VARCHAR(16)`、`current_index`、`followup_count`、`created_at/updated_at DATETIME` |
| `messages` | PK `id BIGINT AUTO_INCREMENT` | `session_id`（FK→`sessions.id` ON DELETE CASCADE，索引）、`role`、`msg_type`、`content TEXT`、`question_index`、`created_at` |
| `evaluations` | PK `id BIGINT AUTO_INCREMENT`；UNIQUE `(session_id, question_index)`（`uq_evaluations_session_question`） | `session_id`（FK CASCADE）、`message_id`、`question/answer TEXT`、`score DOUBLE`、`dimensions/strengths/weaknesses JSON`、`reference_answer TEXT`、`verdict`、`created_at` |
| `reports` | PK `session_id`（FK CASCADE） | `overall_score`、`summary TEXT`、`dimensions/strengths/weaknesses/suggestions/question_summaries JSON`、`created_at` |

每张表统一带 MySQL 建表参数：

```python
MYSQL_TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}
```

- JSON 列用 SQLAlchemy `JSON` 类型，dict/list 自动序列化（`store.py` 不再手工 `json.dumps/loads`）。
- 外键全部 `ondelete="CASCADE"`：删除会话时由 MySQL 原子级联删除子表；删除用户时级联清除令牌、简历 / JD 与版本、会话（源文件由 `resumes.remove_user_files` 同步清理）。
- 模型只做结构定义，不定义 `relationship`（本项目查询简单，`store.py` 用显式查询，避免懒加载陷阱）。

### 3.2 `db.py` —— 引擎与事务

```python
def get_engine() -> Engine:
    """按当前 DATABASE_URL 返回引擎；URL 变化时自动重建（便于测试隔离）。"""
    global _engine, _engine_url, _session_factory
    url = config.database_url()
    if _engine is None or _engine_url != url:
        if _engine is not None:
            _engine.dispose()
        _engine = create_engine(url, pool_pre_ping=True, pool_recycle=1800, future=True)
        _engine_url = url
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine

@contextmanager
def session_scope() -> Iterator[Session]:
    """事务上下文：正常提交、异常回滚、最终关闭连接。"""
    get_engine()
    session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
```

- `pool_pre_ping=True` + `pool_recycle=1800`：防止 MySQL 8 小时空闲断连和陈旧连接。
- `expire_on_commit=False`：commit 后仍可读取 ORM 对象属性（`store.py` 在事务内构造返回字典）。
- `reset_engine()`：释放引擎，测试和切换配置用。
- `ensure_database()`：把 URL 的 database 去掉后连服务器执行 `CREATE DATABASE IF NOT EXISTS ... utf8mb4`；账号无 CREATE 权限时静默返回 `False`（由后续 `create_all` 给出错误或用户预先建库）。
- `init_db(drop_all=False)`：`drop_all`（测试用）+ `create_all` + `_migrate_schema()`；捕获 `OperationalError` 转成带当前（隐藏密码的）连接串和操作提示的 `RuntimeError`。
- `_migrate_schema()`：旧版 `sessions` 缺少 `user_id` 时自动执行 `ALTER TABLE` 补列、索引、外键（历史会话 `user_id` 为 NULL，对所有用户不可见），日志记录迁移告警；统一用 `_add_column()` 补齐 `resume_id` / `resume_version` / `resume_name`、`jd_id` / `jd_version` / `jd_name` 快照列，以及旧 `resumes` 表缺失的 `kind` 列（`NOT NULL DEFAULT 'resume'`）；列已存在或并发添加的 MySQL 1060 错误会被忽略。
- `safe_database_url()`：`make_url(...).render_as_string(hide_password=True)`，日志/报错不泄露密码。

### 3.3 `store.py` —— 业务 CRUD

内部用 ORM 实现；**所有会话函数都接收 `user_id` 并做归属过滤**：

| 函数 | 实现要点 |
|---|---|
| `create_user` / `get_user` / `get_user_by_username` | 用户 CRUD；`get_user_by_username` 返回含 `password_hash` 的认证内部结构，接口不直接暴露 |
| `create_auth_token` / `delete_auth_token` / `delete_expired_tokens` / `get_user_by_token` | 令牌表操作；`get_user_by_token` 联表校验 `expires_at > now()` |
| `create_session(data, user_id)` | 生成 `uuid4().hex[:12]` id 并写入 `user_id`；构造 `SessionModel` 后 `add + flush`，**在事务内**直接 `_session_dict(row)` 返回 |
| `get_session(session_id, user_id)` / `list_sessions(user_id)` | 按 id + `user_id` 过滤（他人会话返回 `None`）/ `select().where(user_id==).order_by(updated_at.desc()).limit(limit)` |
| `update_session(session_id, user_id, **fields)` | 白名单字段（`_SESSION_FIELDS`）过滤后 `setattr`；有更新时刷新 `updated_at`；不属于当前用户或不存在返回 `None` |
| `delete_session(session_id, user_id)` | 归属校验后 `session.delete(row)`，子表靠数据库 `ON DELETE CASCADE` 清理 |
| `add_message` | 插入消息并 `UPDATE sessions SET updated_at=?`，保证侧栏按最近活动排序 |
| `delete_message` | 评估失败时回滚刚写入的回答消息 |
| `save_evaluation` | MySQL 方言 `INSERT ... ON DUPLICATE KEY UPDATE`（`sqlalchemy.dialects.mysql.insert`），同题多轮追问覆盖为最新评估 |
| `save_report` | `session.merge(ReportModel(...))`（按主键存在即更新） |
| `get_session_detail(session_id, user_id)` | 先按 `user_id` 校验归属，再聚合 session + messages + evaluations + report + progress 成接口结构 |
| `list_resumes(user_id, kind="resume")` / `get_resume(resume_id, user_id)` / `get_resume_version(resume_id, user_id, version)` | 按类型（简历 / JD）列出文档（每项带 `kind`、`versions` 与 `is_current`）/ 详情（当前版本 `text_content`）/ 指定版本（含 `stored_path` 供下载，接口层剔除） |
| `create_resume(user_id, name, *, kind="resume", resume_id, ...)` / `add_resume_version(...)` | 新建简历或 JD（该类型数量上限 `MAX_RESUMES_PER_USER`，按 `kind` 分别计数）与新增版本（内容 sha256 重复、版本上限、`expected` 版本号冲突均抛 `ValueError`，路由转 400/409；提示文案带类型称呼） |
| `set_resume_current_version` / `rename_resume` / `delete_resume` | 切换当前版本 / 重命名 / 删除（先删 `resume_versions` 再删 `resumes`，路由再删源文件目录） |

**评估 upsert**（同题追答覆盖）：

```python
stmt = mysql_insert(EvaluationModel).values(**values)
stmt = stmt.on_duplicate_key_update(
    message_id=stmt.inserted.message_id,
    question=stmt.inserted.question,
    answer=stmt.inserted.answer,
    score=stmt.inserted.score,
    dimensions=stmt.inserted.dimensions,
    strengths=stmt.inserted.strengths,
    weaknesses=stmt.inserted.weaknesses,
    reference_answer=stmt.inserted.reference_answer,
    verdict=stmt.inserted.verdict,
    created_at=stmt.inserted.created_at,
)
with _scope() as session:
    session.execute(stmt)
```

- `_evaluation_dict()` 中 `message_id` 指向**触发本次评估的候选人回答**，前端据此把评估卡挂到对应气泡下。
- 时间统一 `datetime.now().replace(microsecond=0)` 存 `DATETIME`，序列化时 `strftime("%Y-%m-%d %H:%M:%S")`，与 API 文档一致。
- `init_db()` 只是转调 `db.init_db()`（兼容旧调用方）。

---

## 4. 前端模块

### 4.1 工程入口

- `frontend/vite.config.js`：`server.proxy['/api']` → `process.env.VITE_API_TARGET || 'http://127.0.0.1:8100'`（同源代理使 HttpOnly Cookie 正常携带）。
- `frontend/src/api.js`：`request(url, options)` 统一 `fetch`（`FormData` 时不手动设置 `Content-Type`），非 2xx 抛带 `status` 的 `Error`；401 时 dispatch `auth:unauthorized` 事件；`api` 对象封装认证、LLM 配置、简历 / JD（`listResumes(kind)`、`uploadResume(file, name, kind)`、含上传 / 下载地址）与会话全部接口。
- `frontend/src/main.js`：`createApp(App)` 挂载，依次引入 `ui/tokens.css`（设计变量）与 `style.css`（页面与布局样式）。
- `frontend/src/ui/`：内部组件库（`AppButton` / `AppSelect` / `AppSegmented` / `AppChipGroup` + `feedback.js` 对话框与 Toast 服务 + `tokens.css` 设计变量），详见 `docs/ui-kit.md`。
- `frontend/index.html`：挂载点 `#app` + 内联 SVG favicon（无外部资源）。

### 4.2 `App.vue` —— 状态中心

| 状态 | 说明 |
|---|---|
| `authReady` / `user` | 是否完成登录态检查、当前登录用户（未登录渲染 `LoginView`） |
| `health` / `presets` | 后端模式与配置预设（登录后加载） |
| `detail` | 当前会话完整详情，**唯一业务数据源** |
| `sessions` | 当前登录用户的历史会话列表 |
| `draft` | 输入框草稿（在 App 层，发送成功才清空，失败保留） |
| `busy` | `create / answer / hint / skip / finish / loading`，控制禁用与等待文案 |
| `error` | 顶部错误条，6 秒自动消失 |
| `showReport` | 报告抽屉开关 |
| `showLlmSettings` / `llmConfig` / `llmBusy` | 「我的 Key」弹窗开关、当前生效脱敏配置、保存/清除中状态 |

计算属性（`currentSession`、`report`、`status`、`progressPercent`、`busyText`、`modeText`）全部由 `detail` / `health` 派生，没有冗余状态。

登录态流程：`onMounted` 调用 `GET /api/auth/me` 恢复登录态，成功则加载 `health` + `presets` + 会话列表；任何业务请求返回 401 时 `api.js` 派发 `auth:unauthorized`，App 清空状态并回到登录页；`onLogout` 调 `POST /api/auth/logout` 后清空状态。

操作函数统一套路（`onCreate`、`onAnswer`、`onHint`、`onSkip`、`onFinish` 相同）：

```js
async function onAnswer(text) {
  if (busy.value || !currentSession.value) return
  busy.value = 'answer'
  error.value = ''
  try {
    const res = await api.answer(currentSession.value.id, text)
    detail.value = res.detail        // 整体替换
    draft.value = ''                 // 成功后清草稿
    refreshSessions()
    if (res.action === 'finished') showReport.value = true
  } catch (e) {
    showError(e.message)             // 失败保留草稿，可重试
  } finally {
    busy.value = ''
  }
}
```

- `onSkip` / `onFinish` / `onDelete` 带 `window.confirm`。
- `onRestart`：关闭报告、清空 `detail` 回到欢迎页。
- `loadWorkspace`：并发加载 `health` + `presets` + 会话列表；失败提示后端未启动；401 交给全局事件处理。

### 4.3 组件

| 组件 | 职责与关键实现 |
|---|---|
| `LoginView.vue` | 登录/注册卡片：切换 tab、基础校验（用户名 ≥2、密码 ≥6）、调用 `api.login` / `api.register`，成功后 `emit('authed', user)` |
| `SessionForm.vue` | 本地表单：岗位预设或自定义、级别、难度、类型 chips、题量步进器（夹在 min/max）、**简历选择行与「岗位 JD」行（同一 `ResumePicker` 传 `kind="jd"` 复用）**、可折叠「补充材料」（手贴简历 / JD 文本；选中对应已上传文件时隐藏相应文本框）；校验非空岗位后 `emit('create', payload)`（带 `resume_id` / `resume_version` / `jd_id` / `jd_version`） |
| `ResumePicker.vue` | 新建面试的上传文件选择器（`kind`: `resume` 简历 / `jd` 岗位 JD，文案随类型切换）：下拉选择已上传文档与版本（`AppSelect`）、上传新文件 / 用当前文档上传新版本、按版本查看提取文本、打开对应类型的库弹窗；`v-model` 为 `{ id, version }` |
| `ResumeLibraryModal.vue` | 简历 / JD 库弹窗（按 `kind` 切换文案与列表）：每份文档的版本列表（当前版本高亮）、下载源文件、设为当前版本、上传新版本、重命名、删除 |
| `SessionList.vue` | 渲染历史；点击 `open`；删除按钮 `@click.stop` 后 `delete`；`statusText()` 映射状态文案 |
| `ChatPanel.vue` | 对话流 + 输入区。`v-model:draft` 透传草稿；`evalByMessage` 以 `message_id` 为键把评估卡挂到回答气泡下；`skip` 居中灰条、`hint` 黄色提示卡；`isInjecting` 时显示三点动画；`watch` 消息数 / busy / 状态 / 会话 id 自动滚底；`Ctrl/Cmd+Enter` 发送；结束态替换输入区为「查看复盘报告」 |
| `EvalCard.vue` | 分数徽标（≥80 high / ≥60 mid / 其余 low）、verdict 标签、五维度进度条、亮点/不足两栏、`<details>` 参考要点 |
| `ReportDrawer.vue` | 右侧滑出：圆环总分、等级、标签、维度条、优势/短板、建议列表、逐题回顾（按题号取评估里的参考要点）、关闭/再来一场 |
| `LlmSettingsModal.vue` | 「我的 Key」弹窗：服务商预设、模型、Base URL、Key 输入（可显示/隐藏）、当前生效配置与脱敏 Key 展示、保存并启用 / 清除我的 Key / 取消；说明 Key 按账号隔离保存 |

### 4.4 数据流要点

- 评估卡之所以能「旧回答上的卡消失、新回答上出现新卡」，是因为后端 upsert 后 `message_id` 换成了最新回答的 id，前端只做 Map 查找，无需清理逻辑。
- 等待态的「面试官正在输入」气泡只由 `busy` 驱动，不写入数据库。
- 历史记录点击打开时直接 `GET /api/sessions/{id}` 拿完整 detail，因此已结束的会话也能复看评估与报告。

---

## 5. 脚本、测试与 CI

### 5.1 脚本

- `scripts/init_db.py`：先 `setup_logging()`，再 `db.ensure_database()` + `db.init_db()`，幂等；成功/失败通过日志输出（被 `run.bat` 和手动流程调用）。
- `scripts/smoke_test.py`：以 `LLM_MODE=mock`、`LOG_LEVEL=WARNING`、`LOG_FILE=`（不落文件）子进程启动 uvicorn（端口 8010，使用业务库 `interview_coach`），用带 CookieJar 的 `urllib` 走真实 HTTP：健康检查 → 注册并登录 → 预设 → 创建 → 短答追问 → 补答换题 → 提示 → 换题/跳过 → 结束报告 → 列表/详情/删除。
- `scripts/mysql/init/01-init.sql`：compose 首次建数据卷时执行，创建 `interview_coach_test` 并给 `interview` 用户授予两个库的权限。

### 5.2 pytest

`tests/conftest.py` 的 `isolated_env` 是 `autouse` fixture：

1. `DATABASE_URL` 指向 `TEST_DATABASE_URL`（默认 `interview_coach_test`）；
2. `LLM_MODE=mock`、清空 `LLM_API_KEY`；`AGENT_TOOLS_ENABLED=0` 关闭 MCP 工具循环（需要真实工具循环的 `tests/test_mcp.py` 用自带的 `mcp_env` fixture 单独打开）；
3. 日志固定 `LOG_LEVEL=INFO`、`LOG_FORMAT=text`、`LOG_FILE=`（不写文件，测试日志由 pytest caplog 捕获）；`LLM_CONFIG_DIR=` 关闭用户 Key 文件持久化；`RESUME_DIR` 指向 `tmp_path` 隔离上传源文件；
4. `config.reset_runtime_llm_cache()` → `skills.reset_cache()` → `tools.reset_cache()` → `db.reset_engine()` → `db.ensure_database()` → `db.init_db(drop_all=True)`（每用例清表重建，隔离数据）；用例结束后 `tools.reset_cache()` → `mcp_client.shutdown()` → `skills.reset_cache()`，确保工具子进程与缓存不串用例；
5. 提供 `default_user`（直接写库的测试账号）与 `auth_client`（登录后的 TestClient）fixture 供接口测试复用。

| 文件 | 覆盖 |
|---|---|
| `tests/test_llm.py` | `parse_json` 容错、Mock 判定、有 Key 走 api 配置、`DATABASE_URL` 默认值与环境覆盖 |
| `tests/test_store.py` | 用户创建、会话 CRUD、**按用户隔离**、评估 upsert（id 不变、内容覆盖）、级联删除清空子表 |
| `tests/test_agent.py` | 追问→补答→换题、答满自动出报告、追问上限 2 次、提示/跳过/提前结束/幂等 finish、异常分支、评估归一化、他人会话越权 404 |
| `tests/test_api.py` | 已登录 TestClient：健康检查/预设、完整接口流、400/404/422 校验 |
| `tests/test_auth.py` | 未登录 401、注册/登录/登出、Cookie 属性、Bearer、过期令牌、密码哈希、重复注册、多用户会话隔离 |
| `tests/test_logging.py` | 日志配置解析与非法值回退、JSON/文本格式与异常输出、请求 ID 校验与上下文、幂等初始化、文件日志写入、模型调用指标/失败/脱敏、访问日志、业务日志请求 ID 透传、未捕获异常 500、报告兜底日志 |
| `tests/test_llm_config.py` | 请求级 Key 优先级/隔离/非法值忽略、请求专属 Agent、全局 Agent 不被污染、每用户自定义 Key 隔离与持久化、留空沿用旧 Key、脱敏与占位符、环境变量 Key 不泄露、日志不含明文 Key、参数校验 400 |
| `tests/test_resumes.py` | 上传 TXT / PDF / DOCX 提取文本、多版本保留与切换当前、下载源文件、会话引用所选版本（覆盖手贴文本、截断 8000、删除简历后快照保留、版本不存在 404）、用户隔离 404、重命名 / 删除清理文件、校验错误（.doc / 无扩展 / 空文件 / 坏文件 / 超大小）、简历数与版本上限无孤儿文件、未登录 401、注销账号清理简历目录 |
| `tests/test_jd_upload.py` | JD 上传与按 `kind` 列表隔离、下载/重命名、会话引用所选 JD 版本（覆盖手贴文本、截断 6000、删除 JD 后快照保留、版本不存在 404）、手贴 JD 兼容、非法 `kind` 400、跨类型引用 404、简历与 JD 数量上限按类型分别计数且无孤儿文件、用户隔离 404、未登录 401 |
| `tests/test_skills.py` | 技能包校验通过、岗位精确 / 别名 / 兜底匹配、面试类型与级别回退、system prompt 注入【岗位技能包】与类型策略、维度权重加权计分、Mock 题库按岗位别名取题、`GET /api/presets` 暴露岗位 `focus` / 策略 / `tools` 开关 |
| `tests/test_mcp.py` | `mcp_server._search` / `_role_skill` 排序与字段、真实 stdio 子进程 `list_tools` + `call_tool` 往返、`openai_tools()` / `prompt_hint()`、工具循环（第 1 轮带 `tools`、工具消息 `tool_call_id` 回填、末轮强制无工具）、关闭开关时降级、工具报错回填、MCP 不可用退化为无工具且只尝试 1 次（退避）、`agent.create_session` 真实模型路径走工具调用 |

### 5.3 CI（`.github/workflows/ci.yml`）

- `backend` job：MySQL 8.0 service 容器（`3307:3306`）→ `astral-sh/setup-uv` → `uv sync --frozen` → `uv run ruff check .` → `uv run pytest` → `uv run python scripts/smoke_test.py`。
- `frontend` job：Node 20 → `npm ci` → `npm run build`。
- 环境变量：`DATABASE_URL` 用 `interview` 账号的业务库；`TEST_DATABASE_URL` 用 root 账号（测试自动建 `interview_coach_test`）。

### 5.4 Docker 与 compose

- `Dockerfile` 两阶段：`node:20-alpine` 构建前端 → `python:3.11-slim` 内 `pip install uv` + `uv sync --frozen --no-dev`（把 `.venv/bin` 加入 PATH），创建 `/app/logs`、`/app/data/users`、`/app/data/resumes`，默认 `LOG_LEVEL=INFO`、`LOG_FORMAT=json`、`LOG_FILE=/app/logs/app.log`、`LLM_CONFIG_DIR=/app/data/users`、`RESUME_DIR=/app/data/resumes`、`COOKIE_SECURE=false`、`AGENT_TOOLS_ENABLED=1`、`AGENT_TOOL_MAX_ROUNDS=2`、`MCP_TIMEOUT_SECONDS=15`，复制 `backend/`（含 `backend/skill_packs/*.json`）与 `frontend/dist`，健康检查打 `/api/health`。
- `docker-compose.yml`：`mysql`（8.0，utf8mb4，健康检查，挂载 `mysql-data` 与初始化 SQL，映射 `127.0.0.1:3307:3306`）+ `app`（`depends_on: mysql condition: service_healthy`，`DATABASE_URL` 指向容器内 `mysql:3306`，`LOG_*` / `LLM_CONFIG_DIR` / `COOKIE_SECURE` 可透传环境变量，日志卷 `app-logs:/app/logs`、每用户 Key 配置卷 `app-data:/app/data` 持久化）。

---

## 6. 设计取舍

1. **整包 detail 返回**：前端不做乐观更新与增量合并，状态永远以服务端为准；代价是每轮多传一点历史消息，简单版可接受。
2. **评估按题号 upsert**：每题只保留最新一份评估，报告、总分、逐题回顾口径统一；前端靠 `message_id` 自然处理评估卡位置。
3. **服务端兜底而非只靠提示词**：追问次数、分数范围、报告数字都在代码里复算/校验，模型输出异常时行为仍可预期。
4. **可回滚的写操作**：开场失败删会话、评估失败删回答消息、报告失败本地兜底，避免失败后的脏状态。
5. **Mock 是规则引擎而不是假数据**：共用同一套状态机与接口，测试、演示、CI 测的是真实业务流程。
6. **存储层函数签名不变**：从 SQLite 迁到 MySQL 时只重写 `store.py` 内部，`agent.py`、`main.py`、测试零改动，体现分层价值。
7. **UV 管理依赖**：`pyproject.toml` 声明 + `uv.lock` 锁定 + `.python-version` 固定版本；`[tool.uv] package = false` 表明这是应用而非库。
8. **同步栈**：接口全部同步函数，FastAPI 放进线程池执行；SQLAlchemy 同步引擎配合线程池足够单机使用，后续要做 SSE 流式再局部改成异步/生成器。
9. **可观测性内建而非外挂**：请求 ID、访问日志、异常兜底、模型指标、数据库回滚都落在现有模块边界上，不引入额外依赖；结构化字段用 `extra` 约定而非字符串拼接，开发期 `text` 可读、容器内 `json` 可采集。
10. **多用户登录隔离**：密码只存 scrypt 哈希，登录令牌库内只存 SHA-256；浏览器用 HttpOnly Cookie，API 客户端可用 Bearer；会话与每用户 Key 都按 `user_id` 隔离，越权统一 404；旧库 `sessions` 自动补 `user_id` 列（历史数据不可见）。
11. **每用户 Key 服务端隔离**：Key 存 `data/users/<user_id>.json`（0600）而非浏览器/数据库，避免共享电脑互相窃取；请求头 Key 仍保留给 API 客户端临时覆盖，ContextVar + 浅拷贝 Agent 保证并发安全，全局模板始终使用 env/默认配置。
12. **鉴权放在依赖而非中间件**：`CurrentUser = Annotated[dict, Depends(auth.get_current_user)]` 按路由声明，健康检查/登录/注册保持公开；FastAPI 自动生成文档，也避免 B008 lint 问题。

---

## 7. 常见二次开发指引

### 7.1 新增配置项

1. `backend/config.py` 增加读取函数（记得 `load_env()`）；日志相关参数放这里并由 `logging_config.setup_logging()` 读取；
2. `.env.example` 与 README 环境变量表同步；
3. Docker compose 的 `environment` 按需透传（日志参数已透传 `LOG_LEVEL` / `LOG_FORMAT` / `LOG_FILE`）。

### 7.2 新增/修改数据表字段

1. 改 `backend/models.py`；
2. 如果是新字段，`store.py` 对应的 `_xxx_dict()` 与写入函数补上（涉及会话时记得带 `user_id` 过滤）；
3. 本地执行 `uv run python scripts/init_db.py`（仅 `create_all` + 已知旧库 `user_id` 迁移，不会给已有表加其它列；字段变更开发期可直接删库/删表重建，长期建议引入 Alembic）；
4. 更新 `docs/architecture.md` 数据模型与 `tests/test_store.py`。

### 7.3 新增接口

1. `schemas.py` 定义请求体；
2. `agent.py` 写业务方法（抛 `AgentError` 带状态码；涉及会话必须校验 `user_id` 归属）；
3. `main.py` 加路由（默认声明 `user: CurrentUser` 依赖，除公开接口外）+ `_run(...)` 包装，并把 `user_id=user["id"]` 传给 `_run` 以便日志记录；
4. `tests/test_api.py` / `tests/test_auth.py` 补接口与鉴权测试，`frontend/src/api.js` 补方法；
5. 更新 `docs/api.md`。

### 7.4 改提示词 / 评分规则 / 岗位与题库

- 提示词模板都在 `prompts.py`：人设与准则在 `build_system_prompt()`，各环节模板对应 `build_*_messages()`；`DIMENSIONS` 取自 `skills.DIMENSIONS`，同时驱动前端维度条与报告聚合，增删维度需同步 `skill_packs/roles.json` 的权重并注意旧数据。
- **岗位技能包**：改岗位考察重点、出题角度、维度权重、面试类型 / 级别策略 → 编辑 `backend/skill_packs/roles.json`、`strategies.json`（JSON 无热加载，改完重启进程；启动时 `skills.validate()` 会校验并告警，权重不为 100 时自动按比例归一化）。
- **题库**：`backend/skill_packs/question_bank.json` 是唯一题库（Mock 按岗位取题、MCP `search_questions` 检索都读它）；新增岗位时在 `roles.json` 加一项并在题库补题，`PRESETS` 未覆盖的岗位会按别名匹配或落到 `通用岗位`。
- **工具能力**：新增 MCP 工具只需在 `mcp_server.py` 上加 `@mcp.tool()`，`tools.openai_tools()` 自动把它转为 function calling schema（无需改 `tools.py`）；新增工具时确认 `prompt_hint()` 的描述仍准确，并补 `tests/test_mcp.py`。
- 调整 Mock 行为改 `agent.py` 的 `_mock_*` 方法（Mock 评分也按岗位权重加权），并补 `tests/test_agent.py` / `tests/test_skills.py` 断言。

### 7.5 新增登录认证方式 / 权限控制

- 认证方式集中在 `auth.py`（Cookie/Bearer 提取、令牌解析）；新增认证头或第三方登录只需扩展 `extract_token` / `resolve_user`。
- 路由鉴权用 `CurrentUser` 依赖；新增需登录接口直接声明该类型即可，未登录自动 401。
- 资源归属校验放在 `agent._require_session` 与 `store` 的 `user_id` 条件上，不要只在路由层做判断。

### 7.6 改造成流式输出（SSE）

1. `llm.py` 增加 `stream_chat()` 生成器；
2. `agent.py` 拆分「评估完成」与「生成下一题」为可流式的步骤；
3. `main.py` 改用 `StreamingResponse`，事件类型如 `eval` / `delta` / `done`；
4. `api.js` 用 `fetch` + `ReadableStream` 读事件，`ChatPanel` 追加文本。

---

## 8. 阅读顺序与调试方法

**推荐阅读顺序**

1. `backend/agent.py` 的 `answer()`（全部业务流，注意每个方法都带 `user_id` 归属校验）
2. `backend/main.py` + `auth.py` + `security.py`（登录态、鉴权依赖、路由如何暴露）
3. `backend/models.py` → `db.py` → `store.py`（数据怎么落 MySQL、按用户隔离）
4. `backend/prompts.py` → `skills.py` + `skill_packs/` → `tools.py` / `mcp_client.py` / `mcp_server.py` → `llm.py`、`config.py`（模型怎么问、岗位与题库怎么注入、工具怎么调、Key 怎么隔离）
5. `frontend/src/App.vue` → `LoginView.vue` → `ChatPanel.vue` → 其他组件
6. `backend/logging_config.py` 与 `main.py` 的访问日志中间件（排查链路怎么串起来）
7. `tests/` 与 `scripts/smoke_test.py`，对照跑一遍

**调试方法**

```powershell
# 1) MySQL 容器
docker compose up -d mysql
docker compose ps

# 2) 直接看库里的数据
docker exec -it interview-coach-mysql mysql -uinterview -pinterview interview_coach \
  -e "SELECT id,title,status,current_index,followup_count FROM sessions ORDER BY updated_at DESC LIMIT 5;"

# 3) 单测 / 冒烟
uv run pytest tests/test_agent.py -q
uv run python scripts/smoke_test.py

# 4) 接口调试
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8100 --reload
# 打开 http://127.0.0.1:8100/docs

# 5) 日志排查（默认输出控制台 + logs/app.log）
Get-Content .\logs\app.log -Wait -Tail 50
# 按请求 ID 串联一次请求的全部日志（PowerShell）
Select-String -Path .\logs\app.log -Pattern 'req-abc-1'
# 临时开 DEBUG + JSON
$env:LOG_LEVEL="DEBUG"; $env:LOG_FORMAT="json"; uv run uvicorn backend.main:app --port 8100
```

**常见问题**

| 现象 | 排查方向 |
|---|---|
| 启动报「无法连接 MySQL」 | 容器是否 healthy、`.env` 的 `DATABASE_URL` 端口/库名/账号是否正确、3307 是否被占用；日志「无法连接 MySQL」记录已脱敏的连接串与原始错误 |
| 页面提示无法连接后端 | 后端 8100 是否启动、Vite 代理目标 `VITE_API_TARGET` 是否指向正确端口 |
| 登录后刷新又回到登录页 | Cookie 是否被禁用/被代理丢弃（确保前后端同源或走 Vite 代理）；HTTPS 部署时 `COOKIE_SECURE` 是否为 `true`（HTTP 下为 `true` 会导致 Cookie 不发送） |
| 访问他人会话返回 404 | 设计如此：会话按 `user_id` 隔离，他人会话与不存在统一 404；用两个浏览器 / 无痕窗口分别登录两个账号验证 |
| 旧库升级后历史会话消失 | `sessions` 旧数据 `user_id` 为 NULL，迁移后不属于任何用户；日志会有「执行兼容迁移」告警，如需保留可手工 UPDATE 归属到指定用户 |
| 真实模型模式总是 502 | 先按前端响应头 `X-Request-ID` 查日志中的「大模型调用失败」（含 `model` / `latency_ms` / 错误原因）；再核对当前账号的「我的 Key」或 `.env` 的 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` 与网络余额 |
| 模型输出解析失败 | 查 WARNING「模型返回内容不是合法 JSON / JSON 无法解析」，`preview` 字段是模型输出的前 120 字符 |
| 「我的 Key」保存后仍显示 Mock 或其他账号的模型 | 确认弹窗保存成功且当前登录账号对应；`GET /api/llm/config` 查看 `source` 是否为 `runtime`、`persisted` 是否为 `true`；日志搜「已应用自定义模型配置」并核对 `user_id` |
| 清除「我的 Key」后回到 Mock / 环境变量模型 | 正常行为：清除当前账号配置后回退 `.env` / 环境变量默认配置；如需彻底 Mock，清空 `LLM_API_KEY` 并设 `LLM_MODE=mock` |
| 我的 Key 重启后失效 | 确认 `LLM_CONFIG_DIR` 是否为空串、`data/users/` 是否有写权限、启动日志是否有「用户模型配置文件无法读取」告警；容器部署检查 `app-data` 卷是否挂载到 `/app/data` |
| 提示需要登录（401） | 会话已过期（7 天）或已登出；重新登录即可；API 客户端可用 `Authorization: Bearer`，令牌从登录响应 `Set-Cookie` 获取 |
| 报告内容带有「本地规则兜底」说明 | 搜日志 WARNING「报告生成失败，已使用本地规则兜底」与对应 502/模型错误，确认是模型侧问题 |
| 没有生成 `logs/app.log` | 是否设置了 `LOG_FILE=`（空串关闭文件日志）、进程对 `logs/` 是否有写权限（无权限会降级为仅控制台并打 WARNING）；`delay=True` 下首次真正写日志才创建文件 |
| pytest 失败提示库不存在 | 先 `docker compose up -d mysql`；自备 MySQL 需按 README 建 `interview_coach_test` 并授权 |
| 改了 `.env` 不生效 | 重启 uvicorn；已有同名环境变量优先级高于 `.env`；`LOG_*` 改动需重启进程重新执行 `setup_logging()` |
| 真实模型模式下日志出现「MCP 工具不可用，暂时退化为无工具模式」 | 不影响主流程（退化为普通 JSON 调用，60 秒内不重试）；检查 `.venv` 是否装了 `mcp>=1.0,<2.0`、`backend/skill_packs/*.json` 是否完整、`MCP_TIMEOUT_SECONDS` 是否过小；手动验证：`.venv/Scripts/python.exe -m backend.mcp_server` 应无报错并等待 stdin，或运行 `uv run pytest tests/test_mcp.py -q` |
| 模型不调用题库工具 / 回答与岗位不匹配 | 确认 `AGENT_TOOLS_ENABLED=1`、`AGENT_TOOL_MAX_ROUNDS>0`，`GET /api/presets` 的 `tools.enabled` 为 `true`；岗位名是否命中 `roles.json` 的 `name` 或 `aliases`（未命中落 `通用岗位`）；日志搜「模型请求调用工具」看模型是否真的发起了 `tool_calls` |
| 改了 `skill_packs/*.json` 页面没变化 | 技能包与题库是启动加载并缓存的，需重启后端；启动日志若出现「岗位技能包配置存在问题」WARNING，按提示修正 JSON 或权重 |
