# 面试陪练 Agent

> 一个可以随时陪你练面试的 AI 面试官：按岗位与级别出题、根据回答追问、逐题打分点评、结束后生成复盘报告。

后端 **Python + FastAPI**，前端 **Vue 3 + Vite**，数据落盘 **SQLite**。不填 API Key 也能以 **Mock 模式**完整跑通全流程（适合演示和本地体验）。

---

## 功能特性（简单版）

- **面试配置**：岗位预设（8 个）+ 自定义岗位、级别、面试类型（技术面 / 行为面 / 综合面 / 压力面）、难度、题目数量（3~10），可选填简历与岗位 JD
- **追问式面试**：每道题允许最多 2 次针对性追问，答得好直接换题
- **逐题评估**：0~100 分 + 五维度评分（专业准确性、逻辑结构、实践深度、表达沟通、岗位匹配）+ 亮点 / 不足 / 参考回答要点
- **面试报告**：综合得分、维度均分、核心优势、主要短板、改进建议、逐题回顾
- **辅助能力**：答题提示、跳过本题、提前结束、历史会话查看与删除
- **双模式**：配置 Key 走真实大模型（OpenAI 兼容接口）；无 Key 自动降级 Mock 模式
- **容错**：模型输出 JSON 解析兜底、追问次数二次校验、报告生成失败时本地规则兜底、评估失败自动回滚消息

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.11 · FastAPI · Uvicorn |
| 大模型 | OpenAI 兼容接口（DeepSeek / 通义千问 / OpenAI 等可切换） |
| 存储 | SQLite（Python 标准库 `sqlite3`，零额外依赖） |
| 前端 | Vue 3（`<script setup>`）· Vite 5 · 原生 CSS |
| 测试 | 自研端到端冒烟脚本（真实 HTTP 接口） |

## 架构

```
Vue3 (frontend, 5173)  ──/api 代理──▶  FastAPI (backend, 8100)
                                        ├─ main.py    路由 / 校验 / 错误映射
                                        ├─ agent.py   InterviewAgent 状态机编排
                                        ├─ prompts.py 人设 + 出题/评估/报告提示词
                                        ├─ llm.py     OpenAI 兼容封装 + JSON 解析
                                        └─ store.py   SQLite 持久化
                                                   │
                                        data/interview.db
```

**一次回答的处理流程**

```
候选人提交回答
   │
   ├─ 保存 answer 消息
   ├─ 评估：打分 + 五维度 + 亮点/不足/参考要点 + 是否追问
   │      ├─ verdict = followup 且追问次数未用尽 → 输出追问（题号不变，followup_count + 1）
   │      └─ verdict = pass 或追问次数用尽
   │             ├─ 未达题量上限 → 生成下一题（题号 + 1，追问次数清零）
   │             └─ 已达题量上限 → 生成复盘报告，状态置为 finished
   └─ 返回 { evaluation, action, detail } 给前端
```

**状态机**：`created → ongoing → finished`（会话 `current_index` 记录当前题号，`followup_count` 记录本题已追问次数）

## 目录结构

```
interview-coach-agent/
├── backend/
│   ├── llm.py            # 大模型封装：chat / chat_json / Mock 降级
│   ├── prompts.py        # 面试预设、Mock 题库、提示词模板
│   ├── store.py          # SQLite 持久化
│   ├── agent.py          # 面试 Agent 核心编排
│   └── main.py           # FastAPI 路由与静态托管
├── frontend/
│   ├── src/
│   │   ├── App.vue                     # 页面布局与状态
│   │   ├── api.js                      # 接口封装
│   │   ├── style.css                   # 全局样式
│   │   └── components/
│   │       ├── SessionForm.vue         # 新建面试表单
│   │       ├── SessionList.vue         # 历史面试列表
│   │       ├── ChatPanel.vue           # 对话流 + 输入区
│   │       ├── EvalCard.vue            # 逐题评估卡
│   │       └── ReportDrawer.vue        # 复盘报告抽屉
│   ├── vite.config.js
│   └── package.json
├── scripts/
│   └── smoke_test.py     # 端到端冒烟测试
├── data/                 # 运行后自动生成（interview.db，已 gitignore）
├── .env.example          # 大模型配置样例
├── requirements.txt
├── run.bat               # Windows 一键启动
└── README.md
```

## 快速开始

### 环境要求

- Python 3.10+（推荐 3.11）
- Node.js 18+
- 可选：`uv`（有则用于更快创建虚拟环境，没有自动回退 `python -m venv`）

### 一键启动（Windows）

双击根目录的 `run.bat`，脚本会自动：创建 `.venv` → 安装后端依赖 → 安装前端依赖（首次）→ 启动后端（8100）与前端（5173）→ 打开浏览器。

### 手动启动

```powershell
# 1) 后端（项目根目录）
uv venv --python 3.11 .venv
uv pip install -r requirements.txt --python .venv/Scripts/python.exe
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8100 --reload

# 2) 前端（另开一个终端）
cd frontend
npm install
npm run dev
```

访问 <http://localhost:5173>，接口文档在 <http://127.0.0.1:8100/docs>。

> 也可以 `cd frontend && npm run build`，构建产物由后端直接托管，只需访问 <http://127.0.0.1:8100>。

## 接入真实大模型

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

重启后端即可，页面左上角会从「Mock 演示模式」变为「已接入模型 · deepseek-chat」。

- 任何 OpenAI 兼容接口都可以：通义千问 `https://dashscope.aliyuncs.com/compatible-mode/v1`、OpenAI `https://api.openai.com/v1`、本地 Ollama 等
- `LLM_MODE=mock` 可强制 Mock 模式，不消耗额度
- `.env` 已在 `.gitignore` 中，**不要把 API Key 提交到 GitHub**

## 接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查，返回当前模式（`mock` / `api`）与模型名 |
| GET | `/api/presets` | 岗位预设、级别、面试类型、难度、维度、题量范围 |
| POST | `/api/sessions` | 创建面试并返回开场白 + 第一题 |
| GET | `/api/sessions` | 历史会话列表 |
| GET | `/api/sessions/{id}` | 会话详情（session / messages / evaluations / report / progress） |
| DELETE | `/api/sessions/{id}` | 删除会话 |
| POST | `/api/sessions/{id}/answer` | 提交回答 → `{ evaluation, action, detail }`，`action` ∈ `followup` / `next` / `finished` |
| POST | `/api/sessions/{id}/hint` | 获取当前题答题提示 |
| POST | `/api/sessions/{id}/skip` | 跳过当前题 |
| POST | `/api/sessions/{id}/finish` | 提前结束并生成复盘报告 |

## 数据模型（SQLite）

| 表 | 说明 |
|---|---|
| `sessions` | 面试会话：岗位、级别、类型、难度、题量、简历/JD、状态、当前题号、追问次数 |
| `messages` | 对话消息：`role`（interviewer / candidate / system）、`msg_type`（opening / question / followup / answer / hint / skip）、`question_index` |
| `evaluations` | 逐题评估（按 `session_id + question_index` 唯一）：得分、五维度 JSON、亮点、不足、参考要点、verdict |
| `reports` | 复盘报告：综合得分、维度均分、优势、短板、建议、逐题点评 |

## 提示词与评分设计

- **面试官人设**（`prompts.build_system_prompt`）：专业友善、每次只问一个问题、结合简历/JD 出题、不替候选人回答、不泄露评分规则、结构化输出严格 JSON
- **评分锚点**：90~100 卓越 / 75~89 良好 / 60~74 合格 / 40~59 偏弱 / 0~39 不合格，要求客观严格不虚高
- **追问规则**：回答空洞、回避、有明显错误或缺少关键细节，且追问次数未用尽 → 追问；次数用尽或回答充分 → 通过
- **稳健性**：`llm.parse_json` 容忍 ```json 代码块和前后多余文字；服务端对分数做 0~100 裁剪；报告总分与维度均分由服务端按逐题评估计算，保证前后一致

## 冒烟测试

```powershell
.\.venv\Scripts\python.exe scripts\smoke_test.py
```

脚本会以 Mock 模式在 8010 端口启动后端，通过真实 HTTP 接口走通：
健康检查 → 读取预设 → 创建会话 → 短回答触发追问 → 补充回答进入下一题 → 获取提示 → 跳过 → 自动生成报告 → 列表/详情/删除。

## 发布到 GitHub

项目已内置 `.gitignore`（忽略 `.venv`、`node_modules`、`dist`、`data`、`.env` 等）。在项目根目录执行：

```powershell
git init
git add .
git commit -m "feat: 面试陪练 Agent 简单版（FastAPI + Vue3）"

# 方式一：在 GitHub 新建空仓库后关联
git branch -M main
git remote add origin https://github.com/<你的用户名>/interview-coach-agent.git
git push -u origin main

# 方式二：已安装 gh CLI，可直接创建并推送
gh repo create interview-coach-agent --public --source=. --push
```

想保留「开发过程」的提交记录，可以按功能分多次提交，例如：`chore: 初始化后端骨架` → `feat: 面试编排与评估` → `feat: Vue3 前端界面` → `test: 冒烟测试与文档`。

## 后续可扩展（P1）

- 流式输出（SSE 打字机效果）
- 简历 / JD 文件上传解析（PDF、Word）
- 语音作答与朗读（Web Speech API）
- 报告导出 Markdown / PDF
- 多面试官人设、题库与 RAG 检索
