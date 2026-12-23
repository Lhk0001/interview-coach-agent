# 架构设计

## 1. 总览

```
Vue3 + Vite (frontend, 5173)
        │  /api 代理（开发模式）；生产模式由后端直接托管 frontend/dist
        ▼
FastAPI (backend, 8100)
 ├─ main.py      路由 / 参数校验 / 错误映射 / 静态托管
 ├─ schemas.py   请求体模型（Pydantic）
 ├─ agent.py     InterviewAgent：状态机编排、追问策略、评估与报告
 ├─ prompts.py   面试官人设、出题 / 评估 / 提示 / 报告提示词、Mock 题库
 ├─ llm.py       OpenAI 兼容接口封装、JSON 稳健解析、Mock 降级
 ├─ logging_config.py 集中日志：JSON/文本格式、请求 ID、访问日志中间件支撑、轮转文件
 ├─ config.py    集中配置（路径、端口、DATABASE_URL、LLM 参数、日志参数，环境变量 > .env > 默认值）
 ├─ store.py     数据读写：会话 / 消息 / 评估 / 报告（面向业务的字典结构）
 ├─ db.py        SQLAlchemy 引擎、事务上下文、建库建表、连接错误提示
 └─ models.py    ORM 模型（4 张 MySQL 表）
        │
        ▼
   MySQL 8.0（InnoDB / utf8mb4 / utf8mb4_unicode_ci）
```

## 2. 后端模块职责

| 模块 | 职责 | 不负责 |
|---|---|---|
| `config.py` | 解析项目路径、服务端口、`DATABASE_URL`、大模型配置与 Mock 判定 | 业务逻辑 |
| `schemas.py` | HTTP 请求体定义与基础长度/范围校验 | 业务校验（如空岗位在路由层拦截） |
| `llm.py` | 调用 OpenAI 兼容 Chat Completions；容错解析 JSON；无 Key 时表示 Mock | 提示词内容、状态流转 |
| `prompts.py` | 系统人设、各环节提示词模板、岗位预设、Mock 题库与模板文案 | 调用模型、读写数据库 |
| `models.py` | 四张表的 ORM 定义、索引、唯一约束、外键级联、JSON 列、MySQL 表参数 | 查询与业务判断 |
| `db.py` | 引擎单例（URL 变化自动重建）、`session_scope` 事务、`ensure_database`、`init_db`、错误提示 | 业务 CRUD |
| `store.py` | 提供与之前版本一致的函数 API，内部用 ORM 完成 CRUD、评估 upsert、报告保存、聚合查询 | HTTP、LLM 调用 |
| `agent.py` | 编排一次面试的生命周期；追问次数控制；评估归一化；报告汇总与兜底；关键业务动作日志 | HTTP 协议细节 |
| `logging_config.py` | 根日志器初始化、JSON/文本格式化、`request_id` 上下文与过滤器、uvicorn 日志接入 | 业务日志内容 |
| `main.py` | 暴露 REST 接口；`AgentError` → HTTP 状态码；访问日志与请求 ID 中间件；未捕获异常兜底；托管前端构建产物 | 业务逻辑 |

## 3. 一次回答的处理流程

```
候选人提交回答
   │
   ├─ 校验：会话存在、状态为 ongoing、回答非空
   ├─ 保存 answer 消息（question_index = 当前题号）
   ├─ 取当前题完整片段（题干 + 已追问 + 本轮回答）
   ├─ 生成评估（真实模型 / Mock 规则）
   │     ├─ 解析失败或调用失败：删除刚保存的 answer 消息并返回 502（前端保留输入可重试）
   │     └─ 归一化：分数裁剪到 0~100，缺失维度用总分兜底，verdict 仅取 followup / pass
   ├─ 追问资格校验：次数已满（MAX_FOLLOWUPS=2）或无追问文本 → 强制 pass
   ├─ 保存评估（按 session_id + question_index upsert，补充回答会覆盖本题上次评估）
   ├─ 分支：
   │     ├─ followup：追加 interviewer/followup 消息，followup_count + 1
   │     ├─ pass 且未到题量上限：生成下一题（携带对话记录、已问题目、上一题不足），题号 + 1，追问次数清零
   │     └─ pass 且已达题量上限：生成复盘报告，状态置为 finished
   └─ 返回 { evaluation, action, detail }
```

**状态机**

```
created ──create_session──▶ ongoing ──(答完/跳过最后一题 或 finish)──▶ finished
```

- `current_index`：当前题号（1 起）
- `followup_count`：当前题已追问次数（换题清零）
- 会话结束后再提交回答返回 400；重复调用 `finish` 幂等返回已有报告

## 4. 数据模型（MySQL 8）

所有表使用 InnoDB、`utf8mb4`、`utf8mb4_unicode_ci`，由 `Base.metadata.create_all` 在应用启动（`lifespan`）或 `scripts/init_db.py` 中幂等创建。

| 表 | 主键 / 唯一 | 关键列 | 说明 |
|---|---|---|---|
| `sessions` | PK `id VARCHAR(32)` | title, job_role, level, interview_type, difficulty, max_questions, resume_text(TEXT), jd_text(TEXT), status, current_index, followup_count, created_at/updated_at(DATETIME) | 面试会话与进度 |
| `messages` | PK `id BIGINT AUTO_INCREMENT` | session_id(FK→sessions.id, ON DELETE CASCADE, 索引), role, msg_type, content(TEXT), question_index, created_at | 对话流水；`role` ∈ interviewer/candidate/system，`msg_type` ∈ opening/question/followup/answer/hint/skip |
| `evaluations` | PK `id BIGINT AUTO_INCREMENT`；UNIQUE `(session_id, question_index)` | session_id(FK CASCADE), message_id, question, answer, score(DOUBLE), dimensions(JSON), strengths(JSON), weaknesses(JSON), reference_answer, verdict, created_at | 每题一条最终评估；同一题追答后通过 `INSERT ... ON DUPLICATE KEY UPDATE` 覆盖 |
| `reports` | PK `session_id`（FK CASCADE） | overall_score, summary, dimensions(JSON), strengths(JSON), weaknesses(JSON), suggestions(JSON), question_summaries(JSON), created_at | 每个会话一条复盘报告；`session.merge` 实现存在即更新 |

设计说明：

- **JSON 列**：维度、亮点、不足、建议等结构化字段使用 MySQL 原生 `JSON` 类型，SQLAlchemy 自动完成 dict/list 与 JSON 的序列化，不再手工 `json.dumps`
- **外键级联**：`messages` / `evaluations` / `reports` 的 `session_id` 均 `ON DELETE CASCADE`，删除会话时由 MySQL 原子级联清理子表
- **时间字段**：`DATETIME` 存储本地时间（秒级），`store.py` 统一格式化为 `YYYY-MM-DD HH:MM:SS` 返回，与接口文档保持一致
- **连接池**：`create_engine(..., pool_pre_ping=True, pool_recycle=1800)`，避免 MySQL 8 小时空闲断连与陈旧连接
- **引擎按 URL 缓存**：`db.get_engine()` 发现 `DATABASE_URL` 变化时自动 dispose 重建，便于测试在业务库/测试库间切换

## 5. 提示词与评分设计

- **面试官人设**（`prompts.build_system_prompt`）：资深面试官、每次只问一个问题、结合简历/JD、由浅入深、不替候选人回答、不暴露评分规则、结构化输出严格 JSON
- **评分维度**：专业准确性、逻辑结构、实践深度、表达沟通、岗位匹配
- **评分锚点**：90~100 卓越 / 75~89 良好 / 60~74 合格 / 40~59 偏弱 / 0~39 不合格，要求客观严格不虚高
- **追问规则**：回答空洞、回避、有明显错误或缺少关键细节且剩余追问次数 > 0 → `followup`；否则 `pass`。服务端执行二次校验，模型输出不可越权
- **报告总分**：由服务端按逐题评估计算（题均分、维度均分），模型只负责文字点评与建议，保证前后数据一致
- **稳健性**：`llm.parse_json` 容忍 ```json 代码块与前后多余文字；分数统一裁剪；报告生成失败时用本地规则兜底

## 6. Mock 模式与降级

- 触发条件：未配置 `LLM_API_KEY`、Key 为占位符、或显式设置 `LLM_MODE=mock`
- Mock 出题：按岗位取 `prompts.MOCK_QUESTIONS` 题库，超出部分使用 `MOCK_GENERIC`
- Mock 评估：基于回答长度、是否含数字/层次连接词的确定性规则评分；短回答触发追问
- Mock 报告：由逐题评估聚合生成，文案随分数段变化
- 真实模型失败：开场失败删除空会话；评估失败回滚回答消息；下一题失败返回 502；报告失败本地兜底

## 7. 测试策略

| 层次 | 位置 | 内容 |
|---|---|---|
| 单元测试 | `tests/test_llm.py`、`tests/test_store.py` | JSON 解析、配置/Mock 判定、`DATABASE_URL` 解析、CRUD、评估 upsert、级联删除 |
| 流程测试 | `tests/test_agent.py` | Mock 模式完整面试流、追问上限、提示/跳过/提前结束、异常分支、评估归一化 |
| 接口测试 | `tests/test_api.py` | TestClient 覆盖健康检查、预设、创建/作答/提示/跳过/删除、参数校验 |
| 端到端 | `scripts/smoke_test.py` | 真实启动 Uvicorn，通过 HTTP 走完整流程（CI 中运行） |
| 前端构建 | `frontend` | `npm run build` 校验 Vue 模板与打包 |

测试数据库：`tests/conftest.py` 通过 `TEST_DATABASE_URL`（默认 `interview_coach_test` 库）连接 MySQL，每个用例 `drop_all + create_all` 隔离数据，不污染业务库 `interview_coach`。CI 中使用 MySQL 8.0 service 容器并让后端 job 跑完全部测试与冒烟脚本。

## 8. 可观测性（日志与请求追踪）

**日志链路**

```
请求进入
  └─ access_log_middleware：沿用/生成 X-Request-ID → 写入 ContextVar → 计时
       ├─ 业务日志（main / agent / llm / db）由 RequestIdFilter 自动带上 request_id
       ├─ 访问日志：method / path / status / duration_ms / client / session_id
       ├─ 未捕获异常：logger.exception 记录堆栈 → 统一返回 500 JSON
       └─ 响应头回传 X-Request-ID
```

**日志配置（`backend/logging_config.py`）**

- `setup_logging()`：在 `lifespan` 启动、`python -m backend.main`、脚本中调用；按 `(LOG_LEVEL, LOG_FORMAT, LOG_FILE, LOG_MAX_BYTES, LOG_BACKUP_COUNT)` 签名幂等，配置变化自动重建处理器。
- 输出：`StreamHandler(stdout)` + 可选的 `RotatingFileHandler`（默认 `logs/app.log`，10MB × 5 份，UTF-8，`delay=True` 不产生空文件）；`LOG_FILE=` 空串关闭文件输出；文件不可写时降级为仅控制台。
- 格式：`text` 单行（`时间 级别 [request_id] logger: 消息 | key=value`）；`json` 单行 JSON（`time/level/logger/request_id/message` + 业务字段 + `exception`）。
- 请求 ID：`contextvars.ContextVar` 保存，`RequestIdFilter` 注入每条 `LogRecord`；业务日志与访问日志共享同一个 ID，同步路由在线程池中执行时上下文会自动复制。
- uvicorn 接入：`uvicorn` / `uvicorn.error` 清空自有 handler 并向上传播到根日志器；`uvicorn.access` 禁用，避免与中间件访问日志重复。
- 降噪与脱敏：`httpx` / `httpcore` / `openai` 固定 WARNING（防止 DEBUG 下请求头里的 `Authorization` 落盘）；不记录提示词正文、候选人回答正文与 API Key；连接串统一经 `safe_database_url()` / `_masked_url()` 隐藏密码。

**日志覆盖点**

| 位置 | 事件 | 级别与字段 |
|---|---|---|
| `main.py` 中间件 | 每个请求完成 | 2xx INFO、4xx WARNING、5xx ERROR；`/api/health` 2xx 降为 DEBUG；`method/path/status/duration_ms/client/session_id` |
| `main.py` 中间件 | 未捕获异常 | ERROR + 堆栈；返回 `{"detail": "服务器内部错误，请稍后重试"}` |
| `main.py` `_run()` | 业务拒绝/失败（`AgentError`） | 4xx WARNING、5xx ERROR + 堆栈；`operation/status/error/session_id` |
| `agent.py` | 创建会话、会话开始、回答处理、追问强制降级、提示、跳过、提前结束、报告生成 | INFO；`session_id/question_index/score/verdict/action/source` 等 |
| `agent.py` | 开场失败/评估失败回滚、报告兜底 | ERROR（带回滚动作） / WARNING + 堆栈（`source=fallback`） |
| `llm.py` | 模型调用成功 / 失败 / 空响应 / JSON 解析降级 | INFO 记录 `model/latency_ms/prompt_chars/response_chars/finish_reason/prompt_tokens/completion_tokens`；失败 ERROR、空响应与解析降级 WARNING |
| `db.py` | 引擎创建/重建、连接失败、事务回滚、自动建库失败 | INFO（连接串脱敏）、ERROR、WARNING、DEBUG |

**排查约定**

- 前端报错时会展示后端 `detail`；按响应头 `X-Request-ID` 可在日志中串联「访问日志 → 业务日志 → 模型调用日志」。
- 模型返回不合法 JSON 时，`llm.py` 的 WARNING 会带 `preview`（截断后的模型输出前 120 字符），便于判断是格式漂移还是空返回。
- 报告兜底（`source=fallback`）在日志中可见，不会再像早期版本那样只能从报告 `summary` 里发现。

## 9. 扩展点

- **流式输出**：在 `agent.py` 中将 LLM 调用替换为流式 generator，路由改用 `StreamingResponse`（SSE）
- **RAG 题库 / 简历文件解析**：新增独立服务模块，在 `agent._generate_question` 前注入检索与解析结果
- **数据库迁移工具**：当前用 `create_all` 建表，表结构迭代时可引入 Alembic 管理版本化迁移
- **多模型切换**：全部收敛在 `config.llm_settings` + `llm.py`，按需扩展供应商参数
- **账号与多用户**：在 `sessions` 增加 `user_id`，路由层加鉴权依赖
- **集中日志采集**：`LOG_FORMAT=json` 对接 ELK / Loki / 云日志；如需 OpenTelemetry 可在中间件中追加 trace_id 字段
