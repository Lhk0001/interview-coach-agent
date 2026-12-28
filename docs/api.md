# API 文档

- 基础地址（开发）：`http://127.0.0.1:8100`（Vite 开发服务器通过 `/api` 代理转发）
- 交互式文档：`http://127.0.0.1:8100/docs`
- 请求/响应均为 `application/json; charset=utf-8`

## 请求追踪

- 每个响应都带 `X-Request-ID` 头；请求未带或格式非法时由服务端生成 16 位十六进制 ID，格式合法（`[A-Za-z0-9._-]{1,64}`）时沿用客户端传入值。
- 该 ID 会写入服务端每条日志，排查问题时可对照响应头在 `logs/app.log` 中检索。

## 认证与多用户隔离

除 `GET /api/health` 以及 `/api/auth/register`、`/api/auth/login` 外，所有接口都需要登录：

- 浏览器端通过登录响应写入的 `HttpOnly` Cookie `ic_session` 自动携带（`SameSite=Lax`，有效期 7 天，登出即撤销）。
- API 客户端可携带 `Authorization: Bearer <token>`；令牌可从登录/注册响应的 `Set-Cookie` 中获取。
- 未登录或令牌失效返回 `401 {"detail": "请先登录"}`。
- 所有会话接口按当前用户隔离：列表只返回自己的会话，访问 / 操作他人会话统一返回 `404`（不泄露是否存在）。

## 错误约定

| 状态码 | 含义 |
|---|---|
| 400 | 业务/状态错误（岗位为空、回答为空、面试已结束、用户名/密码不合法、自定义 Key/Base URL 非法、上传文件类型/大小超限、内容重复或数量/版本超限、资料类型 `kind` 非法等） |
| 401 | 未登录、令牌过期/失效、登录用户名或密码错误 |
| 404 | 会话 / 简历 / JD / 版本不存在、无权访问或已删除（含简历与 JD 类型不匹配） |
| 409 | 新版本号冲突（并发上传同一版本） |
| 422 | 请求体校验失败（如 `max_questions` 超出 3~10、`content` 为空） |
| 500 | 服务内部未捕获异常（已记录堆栈日志） |
| 502 | 大模型调用失败 |

错误响应体：`{"detail": "错误说明"}`

## 接口列表

| 方法 | 路径 | 说明 | 需登录 |
|---|---|---|---|
| GET | `/api/health` | 健康检查与运行模式（登录后反映当前用户配置） | 否 |
| POST | `/api/auth/register` | 注册并自动登录（写入 HttpOnly Cookie） | 否 |
| POST | `/api/auth/login` | 登录（写入 HttpOnly Cookie） | 否 |
| POST | `/api/auth/logout` | 登出（撤销当前令牌并清除 Cookie） | 否 |
| GET | `/api/auth/me` | 当前登录用户信息 | 是 |
| POST | `/api/auth/change-password` | 修改当前用户密码（验证旧密码，踢出其他设备） | 是 |
| DELETE | `/api/auth/account` | 注销账号（级联删除本人全部数据、Key 配置与简历源文件） | 是 |
| GET | `/api/resumes` | 当前用户的简历列表（`?kind=jd` 时为岗位 JD 列表），含各版本、当前版本与上传限制 | 是 |
| POST | `/api/resumes` | 上传简历或 JD（`multipart/form-data`：`file` 必填、`name` 可选、`kind` 可选 `resume`/`jd`），提取文本并留存源文件 | 是 |
| GET | `/api/resumes/{id}` | 简历 / JD 详情（版本列表 + 当前版本提取文本，含 `kind`） | 是 |
| PATCH | `/api/resumes/{id}` | 重命名简历 / JD | 是 |
| DELETE | `/api/resumes/{id}` | 删除简历 / JD 及其全部版本与源文件 | 是 |
| POST | `/api/resumes/{id}/versions` | 为已有简历 / JD 上传新版本（`file` 必填），保留历史版本 | 是 |
| GET | `/api/resumes/{id}/versions/{version}` | 指定版本详情（含提取文本，不含存储路径） | 是 |
| POST | `/api/resumes/{id}/versions/{version}/current` | 将指定版本设为当前版本 | 是 |
| GET | `/api/resumes/{id}/versions/{version}/download` | 下载该版本源文件原件（附件） | 是 |
| GET | `/api/presets` | 面试配置预设、岗位技能包摘要（考察重点 / 面试类型与级别说明）与工具状态 | 是 |
| GET | `/api/llm/config` | 查看当前用户的模型配置（Key 脱敏） | 是 |
| POST | `/api/llm/config` | 保存当前用户的自定义 API Key / Base URL / 模型（立即生效） | 是 |
| DELETE | `/api/llm/config` | 清除当前用户的自定义配置，恢复默认配置 | 是 |
| POST | `/api/sessions` | 创建面试并生成开场白与第一题 | 是 |
| GET | `/api/sessions` | 当前用户的历史会话列表（支持分页 `limit` / `offset` 与关键词 `q`） | 是 |
| GET | `/api/sessions/{id}` | 会话详情（仅本人会话） | 是 |
| PATCH | `/api/sessions/{id}` | 重命名会话标题（仅本人会话） | 是 |
| DELETE | `/api/sessions/{id}` | 删除会话（级联删除消息/评估/报告，仅本人会话） | 是 |
| POST | `/api/sessions/{id}/answer` | 提交回答，返回评估与下一步动作（仅本人会话） | 是 |
| POST | `/api/sessions/{id}/answer/stream` | 流式回答（SSE 打字机，返回评估 + 文本分片 + 详情） | 是 |
| GET | `/api/sessions/{id}/report/export` | 导出复盘报告为 Markdown 附件（仅本人会话） | 是 |
| POST | `/api/sessions/{id}/hint` | 获取当前题答题提示（仅本人会话） | 是 |
| POST | `/api/sessions/{id}/skip` | 跳过当前题（仅本人会话） | 是 |
| POST | `/api/sessions/{id}/finish` | 提前结束并生成复盘报告（仅本人会话） | 是 |

## 示例

### GET /api/health

```json
{
  "status": "ok",
  "mode": "mock",
  "model": "mock-interviewer",
  "source": "mock",
  "version": "0.7.0"
}
```

`mode` 为 `mock`（未配置 Key 或 `LLM_MODE=mock`）或 `api`（已接入真实模型）；`source` 为配置来源：`request`（请求头临时指定）/ `runtime`（当前登录用户自定义）/ `env`（环境变量或 `.env`）/ `mock`。未登录调用时为服务器默认配置；登录后（Cookie 或 Bearer）返回当前用户生效配置。

### 请求级自定义模型配置（API 客户端临时指定）

每次请求可自带以下请求头，后端按请求（ContextVar）隔离使用，不落盘、不写日志、不影响其他请求，优先级最高：

| 请求头 | 必填 | 说明 |
|---|---|---|
| `X-LLM-API-Key` | 是 | 用户的 API Key；为空/占位符/长度不足 8 时忽略并回退 |
| `X-LLM-Base-URL` | 否 | OpenAI 兼容接口地址；非法或缺失时使用环境变量 / 默认地址 |
| `X-LLM-Model` | 否 | 模型名称；缺失时使用环境变量 / 默认模型 |

- 优先级：请求头（`request`）> 当前登录用户自定义（`runtime`）> 环境变量 / `.env`（`env`）> Mock（`mock`）。
- 携带请求头的响应示例（`GET /api/health`）：`{"status":"ok","mode":"api","model":"my-model","source":"request","version":"0.7.0"}`。
- `GET /api/llm/config` 带请求头时返回该请求的生效配置（Key 仍只返回脱敏值，`persisted=false`）。

### 登录用户自定义模型配置（推荐）

每个登录用户在页面「我的 Key」保存自己的配置，按账号隔离保存到 `data/users/<user_id>.json`（权限 `0600`，目录可用 `LLM_CONFIG_DIR` 修改，空串则仅内存），重启后自动恢复。

#### GET `/api/llm/config`

返回当前登录用户生效的配置（如带请求头则以请求头为准），Key 永远不返回明文：

```json
{
  "mode": "mock",
  "model": "mock-interviewer",
  "base_url": "https://api.deepseek.com/v1",
  "source": "mock",
  "has_api_key": false,
  "api_key_masked": "",
  "persisted": false
}
```

`persisted` 表示当前配置是否会在重启后保留：`source=runtime` 且本地用户配置文件存在时为 `true`；`source=env` 时为 `true`；`request` / `mock` 时为 `false`。

#### POST `/api/llm/config`

请求体（`base_url` / `model` 可省略，默认沿用当前值或默认值；当前用户已有配置时 `api_key` 可留空表示沿用原 Key）：

```json
{
  "api_key": "sk-YourRealKey",
  "base_url": "https://api.deepseek.com/v1",
  "model": "deepseek-chat"
}
```

返回更新后的配置（同 GET），保存后立即生效、无需重启；`source` 变为 `runtime`，`health.mode` 变为 `api`。配置会原子写入 `data/users/<user_id>.json`，若写入失败仍本次运行生效，但返回 `persisted=false`。

校验规则（失败返回 `400`）：
- 当前用户未配置运行时 Key 且 `api_key` 为空；
- `api_key` 为占位符（`sk-xxx…` / `your-…`）或长度不足 8；
- `base_url` 不以 `http://` / `https://` 开头。

安全说明：自定义 Key 按用户隔离，不写入数据库、不返回明文、不写入日志明文（日志只记录 `api_key_masked` 与 `user_id`）；用户配置文件目录在 `.gitignore` / `.dockerignore` 中，Docker 部署通过 `app-data` 卷持久化。

#### DELETE `/api/llm/config`

清除当前登录用户的自定义配置并恢复默认设置（其他用户不受影响），返回恢复后的配置（同 GET）。

### 认证接口

#### POST `/api/auth/register`

```json
{
  "username": "alice",
  "password": "alice-pass-123"
}
```

返回 `201`，设置 `HttpOnly` Cookie，响应体：

```json
{"user": {"id": "…", "username": "alice", "created_at": "2026-12-23 20:00:00"}}
```

校验（失败 `400`）：用户名 2~32 位（中文、字母、数字或 `_ . -`）、密码 6~72 位、用户名不可重复。

#### POST `/api/auth/login`

请求体同注册；成功返回 `200` + `{"user": {...}}` 并写入 Cookie；用户名或密码错误返回 `401 {"detail": "用户名或密码错误"}`。

#### POST `/api/auth/logout`

撤销当前令牌并清除 Cookie，返回 `{"ok": true}`。

#### GET `/api/auth/me`

返回当前登录用户 `{"user": {...}}`；未登录返回 `401`。

#### POST `/api/auth/change-password`

请求体：

```json
{ "old_password": "旧密码", "new_password": "新密码" }
```

校验旧密码正确后更新 `scrypt` 哈希，并撤销该用户其他设备的登录令牌（当前令牌保留）。失败返回 `400`（旧密码错误 / 新密码过短 / 新旧相同），成功返回 `{"ok": true}`。

#### DELETE `/api/auth/account`

注销当前账号：级联删除本人的会话 / 消息 / 评估 / 报告 / 登录令牌，并清除本地 Key 配置文件与登录 Cookie，返回 `{"ok": true}`。操作不可恢复。

### GET /api/presets

```json
{
  "roles": [
    {
      "role": "AI应用开发工程师",
      "desc": "RAG / Agent / 大模型应用落地",
      "focus": ["RAG 检索与生成链路设计", "Agent 编排、工具调用与稳定性", "大模型效果评估与迭代闭环", "推理成本、延迟与线上稳定性"]
    }
  ],
  "levels": ["初级", "中级", "高级"],
  "interview_types": ["技术面", "行为面", "综合面", "压力面"],
  "difficulties": ["简单", "中等", "困难"],
  "dimensions": ["专业准确性", "逻辑结构", "实践深度", "表达沟通", "岗位匹配"],
  "max_followups": 2,
  "max_questions": { "min": 3, "max": 10, "default": 5 },
  "interview_type_guides": { "技术面": "重点考察专业基础、项目实现与问题排查，多问原理、取舍与边界条件。", "行为面": "…", "综合面": "…", "压力面": "…" },
  "level_guides": { "初级": "…", "中级": "…", "高级": "…" },
  "tools": { "enabled": true, "max_rounds": 2 }
}
```

- `roles[].focus`：来自岗位技能包（`backend/skill_packs/roles.json`）的考察重点，用于新建面试表单提示；
- `interview_type_guides` / `level_guides`：面试类型策略与级别预期说明（未知类型 / 级别会回退默认值）；
- `tools.enabled`：是否启用题库 MCP 工具调用（受 `AGENT_TOOLS_ENABLED` 与 `AGENT_TOOL_MAX_ROUNDS` 控制）；`max_rounds` 为单次出题最多工具调用轮数。
- 岗位差异由技能包注入提示词，**创建会话与作答接口的请求/响应结构没有变化**；真实模型下开场与出题可能内部调用 MCP 题库工具，不影响接口契约。

### GET /api/sessions（分页与搜索）

查询参数（均可省略）：

| 参数 | 默认 | 说明 |
|---|---|---|
| `limit` | 20 | 每页条数（1~100） |
| `offset` | 0 | 偏移量（从 0 开始） |
| `q` | 空 | 关键词，对标题 / 岗位 / 面试类型做模糊匹配 |

响应：

```json
{ "sessions": [ { "…": "会话字段" } ], "total": 25, "limit": 20, "offset": 0 }
```

列表按 `updated_at` 倒序，`total` 为符合条件（不含分页）的总条数。

### PATCH /api/sessions/{id}

请求体 `{"title": "新标题"}`，仅本人会话可改；标题去空格后为空返回 `400`，会话不存在返回 `404`。成功返回 `{"session": {…}}`（重命名会刷新 `updated_at`）。

### GET /api/sessions/{id}/report/export

下载该会话的复盘报告为 Markdown 附件（`Content-Disposition: attachment`）。会话不存在或尚未生成报告时返回 `404`。

### POST /api/sessions

请求体（字段均可省略，以下为默认值）：

```json
{
  "job_role": "AI应用开发工程师",
  "level": "中级",
  "interview_type": "综合面",
  "difficulty": "中等",
  "max_questions": 5,
  "resume_text": "",
  "jd_text": "",
  "resume_id": "",
  "resume_version": null,
  "jd_id": "",
  "jd_version": null
}
```

- `resume_id` 非空时表示引用当前用户已上传的简历：服务端读取该简历指定版本（`resume_version` 为空则取当前版本，版本不存在返回 `404`）的提取文本，覆盖 `resume_text`（截断 8000 字）并记录 `resume_id` / `resume_version` / `resume_name` 快照；此时请求体里的 `resume_text` 会被忽略。
- `jd_id` 非空时表示引用当前用户已上传的岗位 JD：服务端读取该 JD 指定版本（`jd_version` 为空则取当前版本，版本不存在返回 `404`）的提取文本，覆盖 `jd_text`（截断 6000 字）并记录 `jd_id` / `jd_version` / `jd_name` 快照；此时请求体里的 `jd_text` 会被忽略。
- 类型不匹配（把 JD 的 id 传给 `resume_id`，或把简历的 id 传给 `jd_id`）按不存在处理，返回 `404`。
- 简历 / JD 被删除后，历史会话仍保留来源快照与对应文本，不受影响。

返回 `201`，即会话详情结构（见下文）。若真实模型生成开场失败，返回 `502` 且不留下空会话。

### 会话详情（detail）

`POST /api/sessions`、`GET /api/sessions/{id}`、`POST /api/sessions/{id}/finish` 的 `detail` 字段，以及 `answer`/`hint`/`skip` 响应中的 `detail`，结构一致：

```json
{
  "session": {
    "id": "237a869d8a06",
    "title": "AI应用开发工程师 · 综合面",
    "job_role": "AI应用开发工程师",
    "level": "中级",
    "interview_type": "综合面",
    "difficulty": "中等",
    "max_questions": 5,
    "resume_text": "",
    "resume_id": "",
    "resume_version": null,
    "resume_name": "",
    "jd_text": "",
    "jd_id": "",
    "jd_version": null,
    "jd_name": "",
    "status": "ongoing",
    "current_index": 1,
    "followup_count": 0,
    "created_at": "2026-12-23 10:00:00",
    "updated_at": "2026-12-23 10:00:00"
  },
  "messages": [
    { "id": 1, "session_id": "237a869d8a06", "role": "interviewer", "msg_type": "opening", "content": "开场白…", "question_index": 0, "created_at": "…" },
    { "id": 2, "session_id": "237a869d8a06", "role": "interviewer", "msg_type": "question", "content": "第一题…", "question_index": 1, "created_at": "…" }
  ],
  "evaluations": [],
  "report": null,
  "progress": { "current": 1, "total": 5, "followup_count": 0 }
}
```

- `session.status`：`ongoing` / `finished`
- `messages[].msg_type`：`opening` / `question` / `followup` / `answer` / `hint` / `skip`
- `evaluations[]` 按 `question_index` 唯一，`message_id` 指向触发该评估的候选人回答消息

### POST /api/sessions/{id}/answer

请求体：

```json
{ "content": "我的回答…" }
```

响应：

```json
{
  "evaluation": {
    "id": 1,
    "session_id": "237a869d8a06",
    "question_index": 1,
    "message_id": 3,
    "question": "第一题…",
    "answer": "我的回答…",
    "score": 87.7,
    "dimensions": {
      "专业准确性": 85.7,
      "逻辑结构": 89.7,
      "实践深度": 90.7,
      "表达沟通": 89.7,
      "岗位匹配": 87.7
    },
    "strengths": ["…"],
    "weaknesses": ["…"],
    "reference_answer": "…",
    "verdict": "pass",
    "created_at": "…"
  },
  "action": "next",
  "detail": { "…": "同会话详情" }
}
```

`action` 取值：

| 值 | 含义 |
|---|---|
| `followup` | 已追加追问，题号不变，`followup_count + 1` |
| `next` | 已生成下一题，题号 + 1，追问次数清零 |
| `finished` | 已达题量上限，已生成报告，`detail.report` 可用 |

### POST /api/sessions/{id}/answer/stream（流式）

请求体同 `/answer`，响应为 `text/event-stream`（SSE），依次返回以下事件（每个事件为 `event: <type>\ndata: <JSON>\n\n`）：

| 事件 | 说明 |
|---|---|
| `evaluation` | 评估结果（结构同 `/answer` 的 `evaluation`） |
| `delta` | 面试官回复的文本分片（`{"type":"delta","text":"…"}`，多次累积为完整回复） |
| `done` | 完成（`{"type":"done","action":"…","detail":{…}}`，`action` 语义同 `/answer`） |
| `error` | 业务错误（`{"type":"error","detail":"…"}`，SSE 下 HTTP 状态仍为 200） |

前端通过 `fetch` 读取 `ReadableStream` 逐事件解析，实现打字机效果。非流式 `/answer` 仍保留，返回结构不变。

### POST /api/sessions/{id}/hint

无请求体。响应 `{"hint": "提示内容", "detail": {…}}`，提示会以 `system/hint` 消息记入对话。

### POST /api/sessions/{id}/skip

无请求体。响应 `{"action": "next" | "finished", "detail": {…}}`。被跳过的题目不产生评估记录。

### POST /api/sessions/{id}/finish

无请求体。响应 `{"detail": {…}}`。已结束的会话重复调用直接返回已有报告。

### 报告结构（detail.report）

```json
{
  "session_id": "237a869d8a06",
  "overall_score": 85.5,
  "summary": "总体评价…",
  "dimensions": { "专业准确性": 83.5, "逻辑结构": 87.5, "实践深度": 88.5, "表达沟通": 87.5, "岗位匹配": 85.5 },
  "strengths": ["核心优势…"],
  "weaknesses": ["主要短板…"],
  "suggestions": ["改进建议…"],
  "question_summaries": [
    { "index": 1, "question": "题目…", "score": 87.7, "comment": "点评…" }
  ],
  "created_at": "…"
}
```

### DELETE /api/sessions/{id}

响应 `{"ok": true}`；不存在时返回 `404`。

## 简历 / JD 文件接口

所有文件接口均需登录，且按当前用户隔离：访问他人文档 / 版本统一返回 `404`。
简历与 JD 共用同一套接口与数据表，用 `kind` 区分：`resume`（默认，简历）或 `jd`（岗位 JD）；其他取值返回 `400`。

### 上传格式与限制

- 支持扩展名：`.pdf`、`.docx`、`.txt`、`.md`（旧版 `.doc` 明确返回 `400` 提示不支持）
- 文本提取：PDF 用 `pypdf`（加密或无文字扫描件返回 `400` 并提示）；DOCX 解析段落 / 表格 / 内容控件；TXT/MD 按 `utf-8-sig → utf-8 → gb18030` 解码
- 提取文本经换行统一与规范化后截断至 `20000` 字（`truncated=true` 表示已截断）
- 限制（`GET /api/resumes` 的 `limits` 字段返回当前生效值）：单文件字节上限 `MAX_RESUME_BYTES`（默认 5MB）、每用户简历数 / JD 数 `MAX_RESUMES_PER_USER`（默认各 10，按类型分别计数）、每份文档版本数 `MAX_RESUME_VERSIONS`（默认 10）
- 源文件按版本原样保留在 `RESUME_DIR/<user_id>/<resume_id>/v<版本>-<sha256前12位>.<ext>`；同内容（sha256 相同）重复上传返回 `400`

### GET /api/resumes

查询参数 `kind`：`resume`（默认）或 `jd`。

```json
{
  "kind": "resume",
  "resumes": [
    {
      "id": "a1b2c3d4e5f6",
      "kind": "resume",
      "name": "后端简历",
      "current_version": 2,
      "created_at": "2026-12-23 10:00:00",
      "updated_at": "2026-12-23 10:05:00",
      "versions": [
        { "version": 1, "filename": "简历.pdf", "ext": "pdf", "size_bytes": 12345, "text_chars": 800, "truncated": false, "is_current": false, "created_at": "…" },
        { "version": 2, "filename": "简历-2026.docx", "ext": "docx", "size_bytes": 15000, "text_chars": 1200, "truncated": false, "is_current": true, "created_at": "…" }
      ]
    }
  ],
  "limits": {
    "max_bytes": 5242880,
    "max_resumes": 10,
    "max_versions": 10,
    "max_text_chars": 20000,
    "extensions": ["pdf", "docx", "txt", "md"]
  }
}
```

### POST /api/resumes

`multipart/form-data`：`file`（必填，文件）、`name`（可选，名称，默认取文件名）、`kind`（可选，`resume` 默认 / `jd`）。成功返回 `201 {"resume": <详情>}`，详情含 `kind`、`versions` 与当前版本的 `text_content`。

### GET /api/resumes/{id}

返回 `{"resume": <详情>}`；版本列表之外附带 `kind`、`text_content`（当前版本提取文本）、`current_version`、`versions[].is_current`。

### PATCH /api/resumes/{id}

请求体 `{"name": "新名称"}`（1~120 字）；返回 `{"resume": <详情>}`。

### DELETE /api/resumes/{id}

删除该简历 / JD 及其所有版本记录与源文件；返回 `{"ok": true}`。历史会话中记录的来源快照与文本保留。

### POST /api/resumes/{id}/versions

`multipart/form-data`：`file`（必填）。为已有文档新增一个版本（版本号递增并自动设为当前版本）；成功返回 `201 {"resume": <详情>}`。内容与最新版本相同、超过版本上限返回 `400`，版本号并发冲突返回 `409`。

### GET /api/resumes/{id}/versions/{version}

返回 `{"version": {...}}`：版本元数据 + `text_content`（不含服务端存储路径）。

### POST /api/resumes/{id}/versions/{version}/current

将该版本设为当前版本（更新 `resumes.current_version`）；返回 `{"resume": <详情>}`。

### GET /api/resumes/{id}/versions/{version}/download

以附件形式下载该版本源文件原件（`Content-Disposition: attachment`，`Cache-Control: private, no-store`，`X-Content-Type-Options: nosniff`）。
