# 需求清单与状态追踪

> 本文档记录项目的功能需求列表、实现状态与对应提交，作为开发与验收的对照依据。
> 状态标记：✅ 已完成　🚧 进行中　⏳ 待办（列入后续规划）

## 状态总览

| 版本 | 主题 | 需求数 | 状态 |
|---|---|---|---|
| 0.5.0 | 企业级日志与可观测性 | 1 | ✅ 已完成 |
| 0.6.0 | 多用户账号与登录隔离 | 6 | ✅ 已完成 |
| 0.7.0 | 基础功能补全（账号安全 / 会话管理 / 报告导出 / 流式输出） | 6 | ✅ 已完成 |
| 未发布（简历 / JD） | 简历与岗位 JD 文件上传、文本提取、多版本源文件留存 | 4 | ✅ 已完成 |
| 未发布（岗位技能包 / MCP） | 岗位技能包（Skill）+ Agent 工具调用与题库 MCP 服务 | 4 | ✅ 已完成 |
| P1 | 后续规划（语音 / PDF / 多面试官） | 3 | ⏳ 待办 |

## 0.6.0 多用户账号与登录隔离（✅）

| 编号 | 需求 | 状态 | 实现要点 |
|---|---|---|---|
| U1 | 用户注册 | ✅ | `POST /api/auth/register`，用户名 2~32 位、密码 6~72 位、不可重复 |
| U2 | 用户登录 / 登出 | ✅ | `POST /api/auth/login` / `POST /api/auth/logout`，写入 / 撤销 HttpOnly Cookie |
| U3 | 凭证与令牌安全 | ✅ | 密码 `scrypt` 加盐哈希；令牌服务端只存 `SHA-256` 哈希，有效期 7 天 |
| U4 | 会话 / 消息持久化 | ✅ | MySQL `sessions` / `messages` / `evaluations` / `reports` 表 |
| U5 | 多用户数据隔离 | ✅ | 会话、评估、自定义 Key 均按 `user_id` 隔离，越权访问统一返回 404 |
| U6 | 单用户多会话上下文隔离 | ✅ | 每会话独立消息 / 评估 / 状态机，互不串扰 |

## 0.7.0 基础功能补全（✅）

| 编号 | 需求 | 状态 | 接口 / 改动 | Commit |
|---|---|---|---|---|
| A1 | 修改密码 | ✅ | `POST /api/auth/change-password`（验证旧密码、更新 scrypt 哈希、踢出其他设备） | `439adc4` |
| A2 | 账号注销 | ✅ | `DELETE /api/auth/account`（级联清理会话/消息/评估/报告/令牌与本地 Key） | `bc71ddd` |
| S1 | 会话重命名 | ✅ | `PATCH /api/sessions/{id}`（仅本人会话） | `0821607` |
| S2 | 会话历史分页 + 搜索 | ✅ | `GET /api/sessions` 支持 `limit` / `offset` / `q`，返回 `total` | `47b7098` |
| S3 | 报告导出 Markdown | ✅ | `GET /api/sessions/{id}/report/export`（附件下载） | `2d4c9d3` |
| S4 | 流式输出（SSE 打字机） | ✅ | `POST /api/sessions/{id}/answer/stream`（`evaluation` → `delta` → `done`） | `8f40543` |

> 另有 `0.5.0` 企业级日志（`702ffc0`）与 `0.6.0` 认证（`bad56a9`）两项基线提交，均已合入。

## 简历文件上传与版本管理（✅，未发布）

| 编号 | 需求 | 状态 | 实现要点 |
|---|---|---|---|
| R1 | 上传简历文件并提取文本 | ✅ | `POST /api/resumes`；支持 PDF（`pypdf`）/ DOCX（标准库 zip+XML）/ TXT / MD，文本规范化后截断 20000 字 |
| R2 | 保留源文件与多个版本 | ✅ | 源文件按 `<RESUME_DIR>/<user_id>/<resume_id>/v<版本>-<sha256前12位>.<ext>` 原样留存；`resume_versions` 多版本，支持下载 / 设为当前 / 重命名 / 删除，默认每用户 10 份、每份 10 版、单文件 5MB |
| R3 | 新建面试选择已上传简历 | ✅ | `POST /api/sessions` 支持 `resume_id` / `resume_version`，服务端用该版本文本覆盖 `resume_text`（截断 8000）并记录来源快照；`ResumePicker` / `ResumeLibraryModal` 前端交互 |
| R4 | 上传岗位 JD 文件并在新建面试选择 | ✅ | 复用简历解析与留存：`POST /api/resumes` 传 `kind=jd`、`GET /api/resumes?kind=jd`（简历 / JD 按类型列表与计数隔离）；`POST /api/sessions` 支持 `jd_id` / `jd_version`，服务端用该版本文本覆盖 `jd_text`（截断 6000）并记录 `jd_id` / `jd_version` / `jd_name` 快照 |

## 岗位技能包（Skill）与工具调用（✅，未发布）

| 编号 | 需求 | 状态 | 实现要点 |
|---|---|---|---|
| K1 | 岗位技能包数据与匹配 | ✅ | `backend/skill_packs/`（`roles.json` 8 岗位 + 通用岗位、`strategies.json` 4 种面试类型与 3 个级别、`question_bank.json` 64 题）+ `backend/skills.py`：精确→别名→通用岗位匹配，权重归一化与加权计分，`validate()` 启动校验 |
| K2 | 提示词与 Mock 按岗位区分 | ✅ | `build_system_prompt()` 注入【岗位技能包】段落（考察重点、出题角度、维度权重、类型策略、级别预期）；评分按岗位权重加权（真实模型与 Mock 一致）；Mock 题库由 `question_bank.json` 按岗位派生 |
| K3 | 题库 MCP 服务 | ✅ | `backend/mcp_server.py`（官方 `mcp` SDK 1.x，stdio 传输，不监听端口）：`search_questions(job_role, query, limit)` 与 `get_role_skill(job_role)` 两个只读工具；`backend/mcp_client.py` 后台事件循环 + 持久会话管理子进程 |
| K4 | Agent 工具调用循环与降级 | ✅ | `backend/tools.py`：MCP 工具自动转 OpenAI function calling schema（缓存 + 60 秒失败退避），`chat_json_with_tools()` 最多 `AGENT_TOOL_MAX_ROUNDS` 轮，工具异常回填给模型；`AGENT_TOOLS_ENABLED=0` / 工具不可用 / Mock 模式 / 假 LLM 自动退化为普通 JSON 调用；`GET /api/presets` 暴露 `focus`、策略与 `tools` 开关 |

## 后续规划（P1，⏳）

| 编号 | 需求 | 状态 | 说明 |
|---|---|---|---|
| P1-1 | 简历 / JD 文件上传解析 | ✅ | 已完成：简历（R1~R3）与岗位 JD（R4）均支持 PDF / DOCX / TXT / MD 上传提取 + 多版本源文件留存，新建面试可直接选择已上传文件及版本 |
| P1-2 | 语音作答与朗读 | ⏳ | Web Speech API：语音输入转文字 + 题目朗读 |
| P1-3 | 报告导出 PDF | ⏳ | 在 Markdown 导出基础上增加 PDF 版本 |
| P1-4 | 多面试官人设与题库 / RAG | 🚧 | 题库检索增强已完成：岗位技能包（见 K1~K2）实现按岗位 / 类型 / 级别的差异化提示词与评分，MCP 题库工具（见 K3~K4）让模型出题前可检索岗位题库；可切换的多面试官人设风格仍待做 |

## 验收要点

- 每项功能均有对应 `pytest` 用例覆盖（当前全套 108 项通过：含 `tests/test_skills.py` 7 项、`tests/test_mcp.py` 8 项）。
- 后端 `ruff check` 零告警；前端 `npm run build` 构建通过。
- 接口行为与 `docs/api.md` 保持一致，安全相关接口（改密 / 注销）含权限与隔离校验。
