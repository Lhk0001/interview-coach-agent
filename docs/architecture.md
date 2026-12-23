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
 ├─ config.py    集中配置（路径、端口、LLM 参数，环境变量 > .env > 默认值）
 └─ store.py     SQLite 持久化（sessions / messages / evaluations / reports）
        │
        ▼
   data/interview.db
```

## 2. 后端模块职责

| 模块 | 职责 | 不负责 |
|---|---|---|
| `config.py` | 解析项目路径、数据目录、服务端口、大模型配置与 Mock 判定 | 业务逻辑 |
| `schemas.py` | HTTP 请求体定义与基础长度/范围校验 | 业务校验（如空岗位在路由层拦截） |
| `llm.py` | 调用 OpenAI 兼容 Chat Completions；容错解析 JSON；无 Key 时表示 Mock | 提示词内容、状态流转 |
| `prompts.py` | 系统人设、各环节提示词模板、岗位预设、Mock 题库与模板文案 | 调用模型、读写数据库 |
| `store.py` | SQLite 建表与 CRUD；评估按题号 upsert；报告保存；级联删除 | 业务判断 |
| `agent.py` | 编排一次面试的生命周期；追问次数控制；评估归一化；报告汇总与兜底 | HTTP 协议细节 |
| `main.py` | 暴露 REST 接口；`AgentError` → HTTP 状态码；托管前端构建产物 | 业务逻辑 |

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

## 4. 数据模型（SQLite）

| 表 | 关键字段 | 说明 |
|---|---|---|
| `sessions` | id, title, job_role, level, interview_type, difficulty, max_questions, resume_text, jd_text, status, current_index, followup_count | 面试会话与进度 |
| `messages` | id, session_id, role, msg_type, content, question_index | `role` ∈ interviewer / candidate / system；`msg_type` ∈ opening / question / followup / answer / hint / skip |
| `evaluations` | session_id + question_index（唯一）, message_id, question, answer, score, dimensions, strengths, weaknesses, reference_answer, verdict | 每题一条最终评估 |
| `reports` | session_id（主键）, overall_score, summary, dimensions, strengths, weaknesses, suggestions, question_summaries | 面试复盘报告 |

列表/字典字段以 JSON 文本存储，读写时在 `store.py` 统一编解码。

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
| 单元测试 | `tests/test_llm.py`、`tests/test_store.py` | JSON 解析、配置/Mock 判定、SQLite CRUD、评估 upsert、级联删除 |
| 流程测试 | `tests/test_agent.py` | Mock 模式完整面试流、追问上限、提示/跳过/提前结束、异常分支、评估归一化 |
| 接口测试 | `tests/test_api.py` | TestClient 覆盖健康检查、预设、创建/作答/提示/跳过/删除、参数校验 |
| 端到端 | `scripts/smoke_test.py` | 真实启动 Uvicorn，通过 HTTP 走完整流程（CI 中运行） |
| 前端构建 | `frontend` | `npm run build` 校验 Vue 模板与打包 |

测试通过 `DATA_DIR` 指向临时目录隔离数据，不污染本地 `data/`。

## 8. 扩展点

- **流式输出**：在 `agent.py` 中将 LLM 调用替换为流式 generator，路由改用 `StreamingResponse`（SSE）
- **RAG 题库 / 简历文件解析**：新增独立服务模块，在 `agent._generate_question` 前注入检索与解析结果
- **多模型切换**：全部收敛在 `config.llm_settings` + `llm.py`，按需扩展供应商参数
- **账号与多用户**：在 `sessions` 增加 `user_id`，路由层加鉴权依赖
