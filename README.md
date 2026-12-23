# 面试陪练 Agent

[![CI](https://github.com/Lhk0001/interview-coach-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Lhk0001/interview-coach-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> 随时陪你练面试的 AI 面试官：按岗位与级别出题、根据回答追问、逐题打分点评、结束后生成复盘报告。

后端 **Python + FastAPI**，前端 **Vue 3 + Vite**，数据落盘 **SQLite**，大模型走 **OpenAI 兼容接口**。不填 API Key 也能以 **Mock 模式**完整跑通全流程（适合演示和本地体验）。

## 功能特性（简单版）

- **面试配置**：8 个岗位预设 + 自定义岗位、级别、面试类型（技术面 / 行为面 / 综合面 / 压力面）、难度、题目数量（3~10），可选填简历与 JD
- **追问式面试**：每题最多 2 次针对性追问，回答充分则进入下一题
- **逐题评估**：0~100 分 + 五维度评分 + 亮点 / 不足 / 参考回答要点
- **复盘报告**：综合得分、维度均分、核心优势、主要短板、改进建议、逐题回顾
- **辅助能力**：答题提示、跳过本题、提前结束、历史会话查看与删除
- **双模式**：配置 Key 走真实模型；无 Key 自动 Mock，不消耗额度
- **容错**：JSON 解析兜底、分数裁剪、追问次数二次校验、评估失败回滚消息、报告生成失败本地兜底

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.10+ · FastAPI · Uvicorn · Pydantic v2 |
| 大模型 | OpenAI 兼容接口（DeepSeek / 通义千问 / OpenAI / 本地 Ollama） |
| 存储 | SQLite（标准库 `sqlite3`，零额外依赖） |
| 前端 | Vue 3（`<script setup>`）· Vite 5 · 原生 CSS |
| 测试与质量 | pytest · ruff · 端到端冒烟脚本 · GitHub Actions |
| 部署 | `run.bat` 一键启动 · Docker 多阶段构建 · docker-compose |

## 目录结构

```
interview-coach-agent/
├── backend/                    # FastAPI 后端
│   ├── main.py                 # 路由 / 校验 / 错误映射 / 静态托管
│   ├── agent.py                # InterviewAgent 状态机编排
│   ├── prompts.py              # 人设、提示词模板、预设、Mock 题库
│   ├── llm.py                  # OpenAI 兼容封装 + JSON 解析
│   ├── store.py                # SQLite 持久化
│   ├── config.py               # 集中配置（路径/端口/LLM 参数）
│   └── schemas.py              # 请求体模型
├── frontend/                   # Vue 3 + Vite 前端
│   ├── src/
│   │   ├── App.vue             # 页面布局与状态
│   │   ├── api.js              # 接口封装
│   │   ├── style.css           # 全局样式
│   │   └── components/         # SessionForm / SessionList / ChatPanel / EvalCard / ReportDrawer
│   ├── vite.config.js
│   └── package.json
├── tests/                      # pytest：单元 / 流程 / 接口测试
├── scripts/
│   └── smoke_test.py           # 端到端冒烟测试（真实 HTTP）
├── docs/
│   ├── architecture.md         # 架构、状态机、数据模型、提示词设计
│   └── api.md                  # 接口文档与示例
├── .github/workflows/ci.yml    # CI：ruff + pytest + 冒烟 + 前端构建
├── .env.example                # 大模型配置样例
├── .editorconfig / .gitattributes / .gitignore / .dockerignore
├── Dockerfile / docker-compose.yml
├── pyproject.toml              # 项目元数据 + pytest / ruff 配置
├── requirements.txt / requirements-dev.txt
├── run.bat                     # Windows 一键启动
├── CHANGELOG.md
└── LICENSE
```

## 快速开始

### 环境要求

- Python 3.10+（推荐 3.11）
- Node.js 18+
- 可选：`uv`（有则更快创建虚拟环境，没有自动回退 `python -m venv`）

### 一键启动（Windows）

双击根目录 `run.bat`：自动创建 `.venv` → 安装后端依赖 → 安装前端依赖（首次）→ 启动后端（8100）与前端（5173）→ 打开浏览器。

### 手动启动

```powershell
# 1) 后端（项目根目录）
uv venv --python 3.11 .venv
uv pip install -r requirements.txt --python .venv/Scripts/python.exe
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8100 --reload

# 2) 前端（另开终端）
cd frontend
npm install
npm run dev
```

- 访问 <http://localhost:5173>，接口文档 <http://127.0.0.1:8100/docs>
- 后端端口可用环境变量 `APP_PORT` 覆盖；Vite 代理目标可用 `VITE_API_TARGET` 覆盖
- 也可以 `cd frontend && npm run build`，构建产物由后端直接托管，访问 <http://127.0.0.1:8100>

### Docker 启动

```powershell
# 可选：先在项目根目录建好 .env（不建则默认 Mock 模式）
docker compose up -d --build
# 访问 http://localhost:8100
```

镜像内为多阶段构建：Node 构建前端，Python 运行后端并托管前端产物；数据持久化在命名卷 `interview-data`。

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

- 任意 OpenAI 兼容接口均可：通义千问 `https://dashscope.aliyuncs.com/compatible-mode/v1`、OpenAI `https://api.openai.com/v1`、本地 Ollama 等
- `LLM_MODE=mock` 强制 Mock，不消耗额度
- `.env` 已在 `.gitignore` 中，**不要提交 API Key**

## 开发与测试

```powershell
# 安装开发依赖（含 pytest / httpx / ruff）
uv pip install -r requirements-dev.txt --python .venv/Scripts/python.exe

# 代码检查
.\.venv\Scripts\python.exe -m ruff check .

# 单元 + 流程 + 接口测试（使用临时数据目录，不影响 data/）
.\.venv\Scripts\python.exe -m pytest

# 端到端冒烟测试（Mock 模式，真实 HTTP）
.\.venv\Scripts\python.exe scripts\smoke_test.py

# 前端构建校验
cd frontend; npm run build
```

环境变量说明：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_MODE` | `auto` | `auto` 有 Key 用真实模型、无 Key 自动 Mock；`mock` 强制 Mock |
| `LLM_API_KEY` | 空 | 大模型 API Key |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容接口地址 |
| `LLM_MODEL` | `deepseek-chat` | 模型名 |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8100` | 后端监听地址与端口 |
| `DATA_DIR` | `./data` | SQLite 数据目录 |

## 文档

- [架构设计](docs/architecture.md)：模块职责、状态机、数据模型、提示词与评分设计、测试策略
- [API 文档](docs/api.md)：接口列表、请求/响应示例、错误约定
- [更新日志](CHANGELOG.md)

## 后续规划（P1）

- 流式输出（SSE 打字机效果）
- 简历 / JD 文件上传解析（PDF、Word）
- 语音作答与朗读（Web Speech API）
- 报告导出 Markdown / PDF
- 多面试官人设、题库与 RAG 检索

## 许可证

[MIT](LICENSE)
