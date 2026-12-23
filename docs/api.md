# API 文档

- 基础地址（开发）：`http://127.0.0.1:8100`（Vite 开发服务器通过 `/api` 代理转发）
- 交互式文档：`http://127.0.0.1:8100/docs`
- 请求/响应均为 `application/json; charset=utf-8`

## 请求追踪

- 每个响应都带 `X-Request-ID` 头；请求未带或格式非法时由服务端生成 16 位十六进制 ID，格式合法（`[A-Za-z0-9._-]{1,64}`）时沿用客户端传入值。
- 该 ID 会写入服务端每条日志，排查问题时可对照响应头在 `logs/app.log` 中检索。

## 错误约定

| 状态码 | 含义 |
|---|---|
| 400 | 业务/状态错误（岗位为空、回答为空、面试已结束等） |
| 404 | 会话不存在或已删除 |
| 422 | 请求体校验失败（如 `max_questions` 超出 3~10、`content` 为空） |
| 500 | 服务内部未捕获异常（已记录堆栈日志） |
| 502 | 大模型调用失败 |

错误响应体：`{"detail": "错误说明"}`

## 接口列表

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查与运行模式 |
| GET | `/api/presets` | 面试配置预设与评估维度 |
| POST | `/api/sessions` | 创建面试并生成开场白与第一题 |
| GET | `/api/sessions` | 历史会话列表（按更新时间倒序） |
| GET | `/api/sessions/{id}` | 会话详情 |
| DELETE | `/api/sessions/{id}` | 删除会话（级联删除消息/评估/报告） |
| POST | `/api/sessions/{id}/answer` | 提交回答，返回评估与下一步动作 |
| POST | `/api/sessions/{id}/hint` | 获取当前题答题提示 |
| POST | `/api/sessions/{id}/skip` | 跳过当前题 |
| POST | `/api/sessions/{id}/finish` | 提前结束并生成复盘报告 |

## 示例

### GET /api/health

```json
{
  "status": "ok",
  "mode": "mock",
  "model": "mock-interviewer",
  "version": "0.4.0"
}
```

`mode` 为 `mock`（未配置 Key 或 `LLM_MODE=mock`）或 `api`（已接入真实模型）。

### GET /api/presets

```json
{
  "roles": [{ "role": "AI应用开发工程师", "desc": "RAG / Agent / 大模型应用落地" }],
  "levels": ["初级", "中级", "高级"],
  "interview_types": ["技术面", "行为面", "综合面", "压力面"],
  "difficulties": ["简单", "中等", "困难"],
  "dimensions": ["专业准确性", "逻辑结构", "实践深度", "表达沟通", "岗位匹配"],
  "max_followups": 2,
  "max_questions": { "min": 3, "max": 10, "default": 5 }
}
```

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
  "jd_text": ""
}
```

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
    "jd_text": "",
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
