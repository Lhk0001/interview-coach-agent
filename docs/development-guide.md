# 开发规范（Development Guide）

> 本项目所有改动（无论人工还是 AI 辅助）在动手前先读本文，按本规范设计、实现、测试、写文档、提交。
> 如果本规范与实际代码冲突，以 `main` 上已合入的代码为准，并在同一次提交中修正本文档。
>
> 配套文档：
> - 架构与数据模型：[architecture.md](architecture.md)
> - 接口约定：[api.md](api.md)
> - 代码导读：[code-walkthrough.md](code-walkthrough.md)
> - 前端设计系统：[design-system.md](design-system.md)
> - 内部组件库：[ui-kit.md](ui-kit.md)
> - 需求与状态：[requirements.md](requirements.md)
> - 生产部署：[deployment.md](deployment.md)

---

## 1. 开发流程（每次开发都按这个顺序）

1. **先读**：本文 + 受影响区域的文档（改后端读 `architecture.md` / `api.md`，改前端读 `design-system.md` / `ui-kit.md`，改部署读 `deployment.md`）。
2. **看现状**：`git status`、最近提交、相关 `backend/` / `frontend/` / `tests/` 代码；不凭印象猜接口或字段。
3. **定方案**：
   - 先想清楚**数据模型**（新表/新列、约束、外键、归属与级联、旧数据兼容）；
   - 再定**接口契约**（路径、方法、请求/响应、错误码、是否需要登录与归属校验）；
   - 最后定**前端交互**与**是否需要新组件**；
   - 涉及新增依赖、数据库破坏性变更、部署方式变化时，先向用户说明并确认。
4. **实现**：遵守第 3～6 节的分层规范；路由要薄、逻辑归位、错误可读。
5. **补测试**：按第 7 节，至少覆盖正常流 + 校验失败 + 未登录 401 + 越权 404 + 边界/清理。
6. **跑检查**：`ruff`、`pytest`、`npm run build`（见第 9 节）；改前端时尽量用 mock 预览检查桌面/移动端。
7. **同步文档**：按第 8 节的「文档同步矩阵」逐项更新，不能只改代码。
8. **提交**：按第 10 节的提交规范；工作区保持干净，不含 `.env`、`data/`、`logs/`、`.workbuddy/`。

---

## 2. 通用约束

- **不随意引依赖**：后端依赖用 `uv add`（同步更新 `pyproject.toml` / `uv.lock`）；前端不引第三方 UI 组件库，组件统一在 `frontend/src/ui/` 维护。若确实需要复杂组件（日历、表格、虚拟列表），先单独评估并只引所需包。
- **多用户隔离是底线**：所有业务数据按 `user_id` 归属过滤；查询/操作他人资源统一返回 `404`（不泄露是否存在），不得只在前端隐藏。
- **不记录敏感信息**：日志、错误响应、文档、提交中不出现密码、API Key、完整令牌、简历/回答正文；密钥只以脱敏形式出现（如 `api_key_masked`）。
- **错误信息面向用户**：`HTTPException(detail=...)` 用清晰中文说明；前端直接展示后端 `detail`。
- **错误码约定**：400 业务/状态错误，401 未登录/凭证错误，404 不存在/越权，409 冲突（如并发版本号），422 请求体校验，429 限流，500 未捕获异常，502 大模型调用失败。
- **时间与 ID**：时间统一 `datetime.now().replace(microsecond=0)` 存 `DATETIME`，序列化 `%Y-%m-%d %H:%M:%S`；业务主键用 `uuid4().hex[:12]`（简历版本号等自增序号除外）。
- **代码风格**：Python 3.11、`from __future__ import annotations`、类型注解齐全、ruff 的 `E/F/I/B` 规则；前端 Vue 3 `<script setup>`、2 空格缩进；遵循仓库 `.editorconfig`（LF、UTF-8、去行尾空格）。
- **注释与日志**：模块/关键函数写清「为什么」；日志用 `logging.getLogger(__name__)` + `logger.info("动作", extra={...})`，不打印正文。

---

## 3. 数据库与数据模型规范

- **引擎与表参数**：MySQL 8 / InnoDB / `utf8mb4` / `utf8mb4_unicode_ci`；新模型必须带 `MYSQL_TABLE_ARGS`（`backend/models.py`）。
- **模型位置**：所有 ORM 模型集中在 `backend/models.py`，只做结构定义，不写 `relationship`（查询在 `store.py` 显式写）。
- **字段设计**：
  - 主键按现有风格：业务主键 `String(32)`，日志/子表 `BIGINT AUTO_INCREMENT`；
  - 归属字段 `user_id` 必须外键 + `ON DELETE CASCADE` + `index=True`；
  - 子表外键同样 `CASCADE`；文本列用 `Text`，MySQL 需要长文本时用 `Text().with_variant(LONGTEXT, "mysql")`；
  - 结构化数据用 `JSON` 列；布尔/枚举/状态用明确类型并写清取值范围；
  - 约束（`UniqueConstraint` 等）显式命名或保持风格一致。
- **旧库兼容（重要）**：新表由 `Base.metadata.create_all` 自动创建；**给已有表加列必须在 `backend/db.py` 的 `_migrate_schema()` 中用 `_add_column(engine, table, column, ddl)` 补上**，仅做加法，容忍列已存在/并发添加（MySQL 1060）。禁止在迁移中删列、改列类型或破坏历史数据。
- **数据访问分层**：路由不直接写 SQL / 操作 ORM；统一走 `backend/store.py`，事务用 `_scope()` / `session_scope()`，返回普通 dict（`_xxx_dict()` 序列化）。
- **历史快照**：允许后续被删除的引用数据（如会话引用的简历），要在主表存快照字段（如 `resume_id` / `resume_version` / `resume_name` + 文本），删除源对象不得破坏历史记录。
- **文件型数据**：大文件不入库，落盘到 `data/` 下独立目录（路径由 `config.py` 配置，支持环境变量覆盖与测试隔离）；`stored_path` 只存相对路径，读写必须做根目录越界校验（`resolve()` 后校验 `relative_to`），原子写入（临时文件 + `os.replace`，权限 `0600`），删除记录时同步清理文件，失败时清理孤儿文件。
- **上限与去重**：新增可增长数据（简历、版本等）必须定义上限（配置项可调）与重复检测（如 sha256），超限返回 400 并回滚/清理。
- **表结构文档**：改表后同步 `docs/architecture.md` 第 5 节数据模型表与 `docs/code-walkthrough.md` 3.1。

---

## 4. 后端代码规范（Python / FastAPI）

- **模块职责**（不要越界）：

  | 模块 | 职责 |
  |---|---|---|
  | `main.py` | 路由、鉴权依赖、请求级中间件、参数/业务校验、错误映射、静态托管 |
  | `schemas.py` | Pydantic 请求体与基础长度/范围校验 |
  | `store.py` | 业务 CRUD、归属过滤、事务、字典序列化 |
  | `agent.py` | 面试状态机、追问策略、评估归一化、报告生成 |
  | `llm.py` | 模型调用（含 `complete()` 返回 `tool_calls`）、JSON 稳健解析、Mock 降级 |
  | `prompts.py` | 提示词模板（注入岗位技能包段落）、岗位预设、Mock 题库（由技能包题库派生） |
  | `skills.py` | 岗位技能包加载与匹配、面试类型 / 级别策略、权重归一化与加权计分、提示词段落拼装、启动校验；数据在 `backend/skill_packs/*.json`（纯数据，随 `backend/` 打包，改数据不改代码） |
  | `tools.py` | MCP 工具转 function calling schema（缓存 + 失败退避）、`chat_json_with_tools` 工具循环、错误回填与降级 |
  | `mcp_client.py` | MCP stdio 客户端（后台事件循环 + 持久会话、超时、`shutdown` 回收子进程） |
  | `mcp_server.py` | 题库 MCP 子进程入口（`python -m backend.mcp_server`，stdio，不监听端口、不访问数据库；新增工具只需加 `@mcp.tool()`） |
  | `resumes.py` | 简历 / JD 文件解析、类型校验与源文件留存/清理 |
  | `config.py` | 集中配置（环境变量、默认值、业务上限、脱敏） |
  | `db.py` | 引擎、事务、建库建表、旧库迁移 |

- **配置**：所有环境变量只在 `backend/config.py` 里读取，提供 `DEFAULT_*` 与读取函数（便于测试 `monkeypatch`），不要在业务代码里散落 `os.environ`/`os.getenv`。新增配置项同步 `.env.example`、`.env.production.example`、`Dockerfile`、`docker-compose.prod.yml`（如适用）与 `README.md` 环境变量表。
- **路由**：
  - 除公开接口（健康检查、注册、登录）外一律声明 `user: CurrentUser`；
  - 请求体用 `schemas.py` 模型（`Field` 做长度/范围校验）；文件上传参数用 `Annotated[UploadFile, File()]` / `Annotated[str, Form()] = ""`（避免 ruff B008）；
  - 路由只做参数转换、调用 `store`/`resumes`/`agent`、记录日志、映射错误；业务规则失败抛 `HTTPException(400, detail="中文说明")`；
  - `except Exception` 中重新抛出 `HTTPException` 时要 `raise ... from None`（ruff B904），避免堆栈噪音；`Store` 返回 `None` 统一转 404。
- **异步**：`async def` 路由中禁止直接做同步阻塞 IO/CPU（数据库查询、文件读写、PDF/DOCX 解析、LLM 同步调用等），用 `await run_in_threadpool(...)`。
- **日志**：重要动作（创建、上传、删除、报告来源等）记 INFO 并带 `user_id`、资源 id、数量/大小等 `extra`；校验失败记 WARNING；未预期异常 `logger.exception` + 返回 500 统一 JSON；不记录正文、密码、Key。
- **异常与降级**：模型 JSON 解析失败、调用失败、报告生成失败都有兜底路径，不因单点失败留下不一致数据（先写后失败要回滚/补偿）。
- **静态资源**：后端托管 `frontend/dist`，`main.py` 中 MIME 注册（`.js/.mjs/.css/.svg/.json/.woff2`）不得删除（Windows 下必需）。
- **新增接口**：同步 `docs/api.md`（接口表 + 示例 + 错误码）和 `docs/architecture.md`（模块职责/数据流，如涉及）。

---

## 5. 前端代码规范（Vue 3）

- **入口与分工**：
  - `src/main.js`：`tokens.css` → `style.css` → 挂载 `App.vue`；
  - `src/App.vue`：登录态、全局布局、页面级状态与接口编排；
  - `src/components/`：业务组件；`src/ui/`：通用组件库；`src/api.js`：唯一接口出口。
- **接口调用**：所有请求走 `src/api.js`（`request` / `streamRequest`）。`FormData` 上传时不要手动设置 `Content-Type`；401 统一由 `api.js` 派发 `auth:unauthorized`；错误消息取后端 `detail` 并展示。
- **组件库优先**：按钮用 `AppButton`，下拉用 `AppSelect`（禁止新增原生 `<select>`），2~4 项单选分段用 `AppSegmented`，多标签单选 `AppChipGroup`；确认/输入/提示用 `ui/feedback.js` 的 `confirmAction` / `promptAction` / `notify`（禁止 `window.confirm/prompt/alert`）。新通用组件先查 `docs/ui-kit.md` §5「何时抽成组件」与 §6「新增步骤」。
- **样式与设计变量**：
  - 颜色、圆角、阴影、字体、缓动一律用 `ui/tokens.css` 的 `var(--*)`，**不允许硬编码色值**；确需新语义变量先补到 `tokens.css` 并更新 `docs/ui-kit.md`；
  - 通用控件样式放组件自身的 `<style scoped>`，不向全局泄漏；页面布局/一次性结构放 `src/style.css`；不要在外层覆盖组件内部颜色、圆角、字号；
  - 视觉遵循「暖色 · 朱砂/琥珀工作台」（`docs/design-system.md`），新增界面先对照其「AI 套路自检表」；
  - 动效尊重 `prefers-reduced-motion`，交互组件保证键盘可达（方向键/Esc/Tab）、`aria-*` 语义和可见焦点。
- **响应式**：断点沿用现有 `≤960px`（侧栏变抽屉）与 `≤720px`（表单纵向、内容全宽）；改动界面要检查桌面与 390px 移动端。
- **前端状态**：不引入 Pinia/Vuex 等，状态放在 `App.vue` 用 `ref`/`computed` + props/emit 传递；弹窗用 `Teleport` 挂到 `body`。
- **表单与交互**：提交中禁用控件，失败保留草稿可重试；危险操作必须二次确认；空状态/加载态/错误态都要有可读文案。

---

## 6. 安全与权限清单

- 登录/改密/注销等接口按需限流；Cookie `HttpOnly` + `SameSite=Lax`，`COOKIE_SECURE` 由环境变量控制。
- 对外接口不返回 `password_hash`、`stored_path`、完整令牌、明文 Key。
- 上传接口必须：扩展名白名单、分块读取限流、大小上限、内容非空、失败清理、按用户隔离目录、下载做归属校验并带 `Cache-Control: private, no-store`。
- 任何资源删除/修改接口先校验归属，越权一律 404。
- 提交前检查 `git diff`，确认无密钥、密码、内网敏感配置、`.workbuddy/`、`.preview-mock/` 等泄露。

---

## 7. 测试规范

- 测试放 `tests/test_<主题>.py`，命名 `test_<行为>`；共享 fixture 在 `tests/conftest.py`（`isolated_env` 已隔离数据库、日志、Key 目录、`RESUME_DIR`，并默认 `AGENT_TOOLS_ENABLED=0` 关闭 MCP 工具循环；用例结束调用 `tools.reset_cache()` / `mcp_client.shutdown()` / `skills.reset_cache()`）。
- 新增外部依赖或后台子进程（如 MCP）时：默认在测试中关闭，再为需要的用例单独写 fixture 打开（见 `tests/test_mcp.py` 的 `mcp_env`），保证测试可重复、不残留进程、不受本机环境影响。
- 新增持久化目录/外部依赖时，在 `isolated_env` 中指向 `tmp_path`，并关闭不必要的文件输出，保证测试可重复、不受本机环境影响。
- 每个功能至少覆盖：
  1. 正常流程（接口状态码、响应结构、落库/落盘结果）；
  2. 参数/业务校验失败（400/422）；
  3. 未登录 401；
  4. 跨用户越权或不存在 → 404；
  5. 边界与清理（数量/大小/版本上限、删除后的级联与孤儿文件、旧快照保留）。
- 使用 `TestClient`（`auth_client` / `client` fixture）；测试不得调用真实大模型（默认 `LLM_MODE=mock`）；不依赖外网。
- 改前端：至少跑 `npm run build`；复杂交互用 mock 服务 + headless Chrome 在桌面与移动端截图自查（临时脚本与截图放 `.preview-mock/`，不提交）。

---

## 8. 文档同步矩阵（改了什么 → 必须更新什么）

| 改动类型 | 必须更新的文件 |
|---|---|
| 新功能 / 行为变化 / 新依赖 | `CHANGELOG.md` 的 `[Unreleased]`、`README.md` 功能特性、`docs/requirements.md` 状态 |
| 新增/修改接口、字段、错误码 | `docs/api.md`（接口表 + 示例）、`docs/architecture.md`（如涉及数据流）、`tests/` |
| 新增/修改表或列 | `backend/models.py`、`backend/db.py` 迁移、`docs/architecture.md` 第 5 节、`docs/code-walkthrough.md` 3.1 |
| 新增环境变量 / 上限配置 | `backend/config.py`、`.env.example`、`.env.production.example`、`Dockerfile` / `docker-compose*.yml`（如部署需要）、`README.md` 环境变量表、`docs/deployment.md`（如生产需配置） |
| 后端模块 / 请求链路变化 | `docs/architecture.md`、`docs/code-walkthrough.md` 第 2/3 节、README 目录结构 |
| 前端组件 / 设计变量 / 交互规范变化 | `docs/ui-kit.md`、`docs/design-system.md`、`docs/code-walkthrough.md` 第 4 节、`CHANGELOG.md` |
| 部署脚本 / 容器 / 卷变化 | `docs/deployment.md`、`README.md`、`Dockerfile` / compose |
| 测试文件变化 | `docs/code-walkthrough.md` 5.2、`docs/architecture.md` 第 7 节、`docs/requirements.md` 验收数 |
| 本规范的任何调整 | 在同一个提交里更新 `docs/development-guide.md` 与 `AGENTS.md`（如涉及入口说明） |

写作要求：文档面向后来者，写清「是什么、为什么、怎么用、边界在哪」；命令可直接复制执行；不写空话和过时细节。

---

## 9. 本地检查命令（提交前必跑）

```powershell
# 后端代码检查 + 测试（测试需要 MySQL，compose 起的 3307 端口）
uv run ruff check backend tests
uv run pytest -q

# 前端构建
cd frontend
npm run build
cd ..

# 可选：端到端冒烟（Mock 模式，真实 HTTP，使用业务库，注意会写入数据）
uv run python scripts/smoke_test.py

# 查看本次改动
git status --short
git diff --stat
```

- `ruff` 零告警、`pytest` 全部通过、`npm run build` 通过才可提交。
- 改了后端要重启本地后端进程再手工验证（非 `--reload` 启动时旧进程不会加载新路由）。

---

## 10. 提交与发布规范

- **提交信息**：`type(scope): 中文摘要`，常用 `feat` / `fix` / `docs` / `chore` / `perf` / `refactor` / `test` / `deploy`；摘要说明「做了什么」而非「改了哪些文件」，一次提交聚焦一件事。
- **不要提交**：`.env*` 真实配置、`data/`、`logs/`、`frontend/dist/`、`.workbuddy/`（含部署记忆与密码）、`.preview-mock/`、临时脚本/截图。
- **推送**：`git push origin main`（需要本地代理 `127.0.0.1:7890`）。
- **发布生产**（必须得到用户明确确认后才执行）：
  1. 确保工作区干净、检查通过，且改动已提交并推送；
  2. 执行 `bash scripts/deploy-prod.sh`（默认 `ubuntu@101.33.116.96`，无 docker 权限时脚本自动 `sudo -n`；保留 `.env` 与数据卷）；
  3. 发布后验证：`curl http://101.33.116.96/api/health`、新接口返回预期状态码、前端资源哈希已更新；涉及新表/新列时用 `docker exec mysql` 确认已自动建表/补列；
  4. 若脚本因服务器权限/路径失败，不要强推数据卷，先检查 `/tmp` 残留目录与 `/opt/interview-coach/.env`。

---

## 11. 规范维护约定

- 本文档是**活文档**：每次开发发现新的约定、踩坑或更优做法，在完成该次功能时**顺手更新**对应章节，不攒到最后。
- 每季度或大版本发布前复查一次：章节是否与代码一致、命令是否还能直接运行、示例是否过期。
- 新增约定若带有强制性（如「禁止 X」「必须 Y」），要同时检查：`AGENTS.md` 摘要、CI/检查脚本、测试是否已覆盖。
- 有规范但代码没遵守时：小改动随手下一次提交修掉；大改动单列重构任务，不混进功能提交。

---

## 12. 每次开发自检清单

- [ ] 读过 `docs/development-guide.md` 与相关专项文档
- [ ] 数据模型定好：归属、外键级联、约束、旧库迁移（`_migrate_schema`）
- [ ] 接口契约定好：登录、归属 404、错误码、`schemas.py` 校验
- [ ] 阻塞操作放线程池，路由薄、逻辑归位
- [ ] 前端用组件库与设计变量，无硬编码颜色，无原生 `select` / `alert` / `confirm`
- [ ] 测试覆盖正常 + 校验 + 401 + 越权 404 + 边界/清理
- [ ] `ruff` / `pytest` / `npm run build` 通过
- [ ] 文档同步矩阵逐项核对（含 `CHANGELOG.md` 与 `requirements.md`）
- [ ] 提交信息规范、工作区无敏感文件
- [ ] 发布需用户确认，发布后完成线上验证
