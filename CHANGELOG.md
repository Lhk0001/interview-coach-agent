# Changelog

本项目遵循语义化版本（SemVer）与 Keep a Changelog 格式。

## [Unreleased]

### Added

- 新增开发规范 [`docs/development-guide.md`](docs/development-guide.md) 与根目录 [`AGENTS.md`](AGENTS.md)：约定每次开发先读规范，覆盖开发流程、数据库设计与旧库迁移、后端/前端/内部组件库规范、安全清单、测试要求、文档同步矩阵、检查命令、提交与发布流程、规范维护约定与自检清单
- **简历文件上传与版本管理**（`backend/resumes.py`）：
  - 支持上传 PDF / DOCX / TXT / MD 简历文件（后缀校验，`.doc` 明确提示不支持；TXT/MD 按 `utf-8-sig → utf-8 → gb18030` 解码回退）
  - 后台同步提取纯文本：PDF 用 `pypdf`（加密/无文字扫描件给出明确提示），DOCX 用标准库 `zipfile` + `xml.etree.ElementTree` 解析段落/表格/内容控件，提取文本规范化并截断到 20000 字，存入 `resume_versions.text_content`
  - **保留源文件版本**：原始文件按 `<RESUME_DIR>/<user_id>/<resume_id>/v<版本>-<sha256前12位>.<ext>` 原样留存（原子写入、权限 0600、路径越界校验），每份简历支持多个版本（默认上限 10 个版本、每用户 10 份简历，单文件默认 5MB），相同内容（sha256）拒绝重复上传
  - 新表 `resumes` / `resume_versions`（外键级联、`UNIQUE(resume_id, version)`），`sessions` 新增 `resume_id` / `resume_version` / `resume_name` 快照列
  - 新增接口：`GET /api/resumes`（含上限配置）、`POST /api/resumes`、`GET/PATCH/DELETE /api/resumes/{id}`、`POST /api/resumes/{id}/versions`、`GET /api/resumes/{id}/versions/{version}`、`POST /api/resumes/{id}/versions/{version}/current`、`GET /api/resumes/{id}/versions/{version}/download`（下载源文件）
  - 新建面试 `POST /api/sessions` 新增 `resume_id` / `resume_version` 字段：可选用已上传简历（默认当前版本），服务端用该版本文本覆盖 `resume_text`（截断 8000 字）并记录来源快照；简历删除后历史会话仍保留来源与文本
  - 注销账号时同步清理该用户的简历源文件目录；旧库启动时自动为 `sessions` 补齐新列
  - 前端：`ResumePicker.vue`（新建面试「简历」行：选择已上传简历与版本、上传新简历/新版本、查看提取文本、打开简历库）、`ResumeLibraryModal.vue`（简历库：版本列表、下载源文件、设为当前版本、重命名、删除、上传新版本）；`SessionForm.vue` 接入简历选择，选中简历时隐藏手贴简历文本框；会话头部显示「简历：文件名 · vN」来源标签；`api.js` 新增简历接口与上传（`FormData`）
  - 依赖新增 `pypdf>=5.0`、`python-multipart>=0.0.9`
  - 新增环境变量 `RESUME_DIR`（默认 `data/resumes`，空串关闭简历功能）、`MAX_RESUME_BYTES`（默认 5MB）、`MAX_RESUMES_PER_USER`（默认 10）、`MAX_RESUME_VERSIONS`（默认 10）；Docker / 生产编排默认 `/app/data/resumes` 落在 `app-data` 卷
  - 启动时为托管前端静态资源显式注册 `.js/.mjs/.css/.svg/.json/.woff2` MIME，避免 Windows 注册表把 `.js` 识别为 `text/plain` 导致 ES Module 加载失败
  - 测试：新增 `tests/test_resumes.py`（PDF/DOCX/TXT 提取、多版本留存与切换、下载源文件、会话引用所选版本、删除简历后快照保留、用户隔离 404、重命名/删除清理、校验错误、数量与版本上限无孤儿文件、未登录 401、注销清理目录）
- **岗位 JD 文件上传与版本管理**（复用 `backend/resumes.py`，补完 P1-1）：
  - 上传接口支持区分类型：`POST /api/resumes` 新增表单字段 `kind`（`resume` 默认 / `jd`），`GET /api/resumes?kind=jd` 按类型列出，非法 `kind` 返回 `400`
  - `resumes` 表新增 `kind` 列（旧库启动时自动 `ADD COLUMN` 补列并默认 `resume`，历史简历不受影响）；简历与 JD 的数量上限按类型分别计数（共用 `MAX_RESUMES_PER_USER` / `MAX_RESUME_VERSIONS`）
  - `sessions` 新增 `jd_id` / `jd_version` / `jd_name` 快照列；`POST /api/sessions` 新增 `jd_id` / `jd_version`：服务端取所选 JD 版本提取文本覆盖 `jd_text`（截断 6000 字）并记录来源快照，JD 删除后历史会话仍保留快照与文本；简历 / JD 类型不匹配（拿 JD 当简历用）统一返回 `404`
  - 前端：`ResumePicker.vue` / `ResumeLibraryModal.vue` 增加 `kind` 属性复用于简历与 JD（上传、多版本、查看提取文本、重命名、删除、下载）；新建面试新增「岗位 JD」行，选中 JD 时隐藏手贴 JD 文本框；会话头部显示「JD：文件名 · vN」来源标签；`api.js` 的 `listResumes(kind)` / `uploadResume(file, name, kind)` 支持类型
  - 测试：新增 `tests/test_jd_upload.py`（JD 上传与按类型列表隔离、会话引用所选 JD 版本与 6000 字截断、删除 JD 后快照保留、跨类型引用 404、非法 kind 400、按类型计数上限不产生孤儿文件、用户隔离 404、未登录 401）
- 登录 / 注册按 IP 限流（默认 10 次/分钟，`AUTH_RATE_LIMIT_PER_MINUTE=0` 关闭；超限返回 429），防止 scrypt 被暴力请求打满 CPU
- **岗位技能包（Skill）体系**（`backend/skills.py` + `backend/skill_packs/*.json`）：
  - 岗位差异从「一句话变量」升级为结构化技能包：`roles.json` 为 8 个预设岗位 + 通用岗位定义别名、核心考察能力（focus）、建议出题角度、5 个评分维度权重（合计 100）与面试官提示；`strategies.json` 定义 4 种面试类型策略（含追问风格）与 3 个级别预期；`question_bank.json` 提供 64 道带类型 / 标签的岗位题库
  - `prompts.py` 在 system prompt 统一拼入【岗位技能包】段落（开场 / 出题 / 评估 / 提示 / 报告共用），评估提示要求按岗位权重打分；`agent.py` 的 Mock 评估与缺失分数兜底按岗位权重加权；Mock 出题按岗位技能包别名匹配题库（如「后端开发工程师」命中 Java 后端题库），自定义岗位兜底通用岗位
  - `GET /api/presets` 返回每个预设岗位的 `focus`、`interview_type_guides`、`level_guides` 与 `tools` 状态；新建面试表单展示所选岗位的考察重点、级别预期与面试类型策略
  - 启动时校验技能包（缺岗位 / 权重不为 100 等问题记 WARNING；文件无法读取则拒绝启动）；无数据库变更
  - 测试：新增 `tests/test_skills.py`（技能包校验、岗位/别名匹配、提示词注入、岗位权重计分、Mock 出题、`/api/presets`）
- **Agent 工具调用（tool calling）+ 题库 MCP 服务**（`backend/tools.py`、`backend/mcp_client.py`、`backend/mcp_server.py`）：
  - 新增 stdio MCP 服务 `python -m backend.mcp_server`（官方 MCP Python SDK `mcp>=1.0,<2.0`），提供 `search_questions`（按岗位 + 关键词检索题库）与 `get_role_skill`（查询岗位技能包）两个只读工具；独立子进程运行，不监听端口、不依赖数据库
  - `mcp_client.py` 在后台线程维护每进程一条持久 stdio 会话，向同步 Agent 暴露 `list_tools` / `call_tool`（超时受 `MCP_TIMEOUT_SECONDS` 控制，应用关闭时回收子进程）
  - `llm.py` 新增 `LLMClient.complete()` 支持 `tools` 与 `tool_calls`；`tools.chat_json_with_tools()` 实现 tool-calling 循环：开场与下一题可先调用 MCP 工具再输出 JSON，最多 `AGENT_TOOL_MAX_ROUNDS`（默认 2）轮，最后一轮强制不带工具
  - 降级：`AGENT_TOOLS_ENABLED=0` / MCP 启动失败 / 工具调用报错时自动退化为原普通 JSON 调用（工具错误回填给模型，MCP 故障后 60 秒退避）；Mock 模式不拉起 MCP
  - 新增环境变量 `AGENT_TOOLS_ENABLED`（默认 1）、`AGENT_TOOL_MAX_ROUNDS`（默认 2，0 关闭）、`MCP_TIMEOUT_SECONDS`（默认 15）；Docker / 生产编排已加默认值与说明
  - 依赖新增 `mcp>=1.0,<2.0`
  - 测试：新增 `tests/test_mcp.py`（题库检索、MCP 客户端往返、OpenAI tools 转换、tool 循环与降级、工具失败回填、MCP 不可用退避、真实模型开场走工具调用）
- 新增 `scripts/loadtest.py` 压测脚本（`health` / `api` / `stream` 三种模式）
- 生产编排默认 2 个 uvicorn worker（`APP_WORKERS` 可调）；`.env.production.example` 增加并发与性能可选项
- `tests/test_ratelimit.py` 及多 worker 配置缓存刷新用例

### Fixed

- **流式回答不再阻塞事件循环**：`answer_stream` 改为在线程池中逐事件迭代同步生成器，大模型评估 / 出题期间其他请求可正常响应
- 数据库连接池调大（SQLAlchemy 默认 5+10 → 10+20，可用 `DATABASE_POOL_SIZE` / `DATABASE_MAX_OVERFLOW` 调整）
- 多 worker 共享 `data/users/*.json` 时按文件 (mtime, size) 指纹失效缓存，用户自定义 Key 改动跨 worker 即时生效
- 多 worker 首次启动并发建表（MySQL 1050 / 1061）不再导致启动失败

### Changed

- **前端界面与交互全面改版**（设计方向「暖色 · 朱砂/琥珀工作台」：暖杏桌面 + 暖白记录纸 + 深棕墨 + 朱砂橙主色 + 等宽数字 + 印章，详见 `docs/design-system.md`）：
  - 登录页：桌面上居中一张记录纸——左封面（标题、三条能力项、印章「模拟面试」），右侧登录/注册表单
  - 侧栏改为浅色目录栏：品牌 → 模式徽标 + 我的 Key → 新建面试按钮 → 历史面试索引（状态点、独立标签、搜索、分页）→ 用户栏
  - 新建面试表单从侧栏移到主区域，改为「记录表」式行布局（字段名 + 控件 + 表格线）
  - 对话页：记录纸表头（标题 / 标签 / 操作）+ 进度尺 + 问答记录（面试官左、我右，带角色标签）+ 评分栏 + 作答区
  - 评分卡：等宽大分数 + 判定标签 + 五维细条 + 亮点 / 不足双栏 + 参考要点折叠
  - 复盘报告抽屉：分数方框、右上角「已完成」印章（落章动画）、能力维度、优势 / 短板、编号建议、逐题回顾
  - 移动端：≤960px 目录栏变抽屉、登录上下两段；≤720px 表单行纵向排列、报告全宽、对话头部换行
- **交互升级**：
  - 新增全局确认/输入对话框（`ui/feedback.js` + `DialogHost.vue`），替换浏览器原生 `confirm` / `prompt` / `alert`：跳过、结束面试、删除、注销、清除 Key、重命名、修改密码均为统一风格弹窗，支持 Esc 关闭与表单校验
  - 新增轻提示 Toast（`ToastHost.vue`）：操作成功/失败以顶部浮层提示，替换原顶部错误横幅
  - 输入框随内容自动增高（最高 220px）；保留消息入场、抽屉滑入、印章落下、弹窗淡入四类动效，支持 `prefers-reduced-motion`
  - 原生 `<select>` 全部替换为自绘下拉组件 `AppSelect.vue`（岗位、服务商预设）：弹出层与纸面风格统一，选项可带一行说明（岗位方向 / 服务商域名），支持方向键、Home/End、Enter/Esc、首字母跳转、点击外部关闭与 ARIA combobox 语义；弹层挂到 body，空间不足自动上翻，移动端不溢出屏幕
  - 级别、难度由下拉改为分段选择（Segmented），3 个短选项一眼可见、一点即选；选择「自定义岗位」后自动聚焦输入框
- **前端内部组件库 `frontend/src/ui/`**（零第三方依赖，详见 `docs/ui-kit.md`）：
  - 设计变量抽到 `ui/tokens.css`（新增 `--tray`、`--focus-ring`、`--shadow-menu`、`--shadow-raised` 等语义 token），`style.css` 只留页面与布局样式
  - 通用控件组件化：`AppButton`（`variant` / `size` / `block` / `tag`，统一 18 处按钮写法）、`AppSelect`、`AppSegmented`、`AppChipGroup`（键盘方向键切换 + `radiogroup` 语义），样式随组件 `<style scoped>` 封装
  - `ui.js` 移入 `ui/feedback.js`（对话框与 Toast 的命令式服务），`ui/index.js` 统一导出组件
  - 新增 `docs/ui-kit.md`：目录与样式归属、token 表、组件 API、何时抽组件、新增组件步骤与候选清单
- 配色沿用第二版结构、改为暖色系：`--desk #efe6d8` / `--sheet #fffdf8` / `--ink #2a1c11` / `--pen #c2410c`（朱砂橙），同步更新所有硬编码色值、`theme-color` 与 favicon
- 新增 `docs/design-system.md`：设计方向、token 系统、组件规范与「AI 套路」自检表
- 更新 favicon / `theme-color` / 页面描述；`index.html` 标题保持「面试陪练 Agent」

## [0.7.0] - 2026-12-23

### Added

- **账号安全增强**：
  - 修改密码：`POST /api/auth/change-password`，验证旧密码后更新 scrypt 哈希，并撤销其他设备登录令牌（保留当前令牌）
  - 账号注销：`DELETE /api/auth/account`，显式级联清理会话 / 消息 / 评估 / 报告 / 登录令牌与本地 Key 配置
- **会话管理增强**：
  - 会话重命名：`PATCH /api/sessions/{id}`（仅本人会话可改）
  - 会话历史分页 + 关键词搜索：`GET /api/sessions` 支持 `limit` / `offset` / `q`（标题 / 岗位 / 面试类型模糊匹配），返回 `total`
- **报告导出**：`GET /api/sessions/{id}/report/export` 下载 Markdown 格式复盘报告（附件）
- **流式回答（SSE 打字机）**：`POST /api/sessions/{id}/answer/stream` 以 `text/event-stream` 依次返回 `evaluation` → 若干 `delta`（打字机分片）→ `done`，前端 fetch 流式读取并逐字渲染面试官回复
- 前端：用户栏新增「改密 / 注销」入口；历史列表新增搜索框与分页控件；报告抽屉新增「导出 Markdown」；ChatPanel 支持流式打字机气泡
- 测试：新增改密 / 注销 / 重命名 / 分页搜索 / 报告导出 / 流式回答用例

### Changed

- 版本号提升至 `0.7.0`
- `store.list_sessions` 增加 `limit` / `offset` / `q` 参数并返回 `(列表, 总数)`
- 前端「发送回答」改为走流式接口 `/answer/stream`（非流式 `/answer` 仍保留用于兼容与测试）

## [0.6.0] - 2026-12-23

### Added

- **多用户账号与登录体系**：新增 `users`、`auth_tokens` 两张表；`POST /api/auth/register`、`POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me`
- 密码使用 `scrypt` 加盐哈希（`backend/security.py`，仅标准库）；登录令牌 `secrets.token_urlsafe(32)`，数据库只存 `SHA-256` 哈希，7 天过期、登出即撤销
- 浏览器使用 `HttpOnly` + `SameSite=Lax` Cookie（`ic_session`，`COOKIE_SECURE` 可开启 Secure）；API 客户端支持 `Authorization: Bearer`
- **数据按用户隔离**：`sessions` 增加 `user_id`（外键 + 索引）；会话列表/详情/回答/提示/跳过/结束/删除全部按当前登录用户过滤，越权统一返回 404；`presets` 与 `/api/llm/config` 均需登录
- **自定义 Key 按账号隔离**：`/api/llm/config` 读写当前登录用户自己的配置，保存到 `data/users/<user_id>.json`（原子写入、权限 0600、启动/首次读取懒加载、重启保留）；`LLM_CONFIG_FILE` 调整为目录配置 `LLM_CONFIG_DIR`
- 新增前端 `LoginView.vue`（登录/注册切换）与侧栏用户栏（头像、用户名、退出）；`App.vue` 启动检查登录态、401 统一清理状态回登录页；`api.js` 增加认证接口与 401 事件
- 全局 Agent 模板始终使用 env/默认配置初始化；业务请求按 `get_request_agent(user_id)` 浅拷贝并绑定当前用户/请求头的专属 LLM 客户端，避免跨用户 Key 污染
- **旧库兼容迁移**：`db._migrate_schema()` 在启动时检测旧版 `sessions` 缺少 `user_id` 并自动补列/索引/外键（历史会话对所有用户不可见）
- 测试：新增 `tests/test_auth.py`（未登录 401、注册/登录/登出、Cookie 属性、Bearer、过期令牌、密码哈希、重复注册、多用户会话隔离）；更新全部既有测试适配登录态与 `user_id`；`tests/test_llm_config.py` 增加每用户 Key 隔离与持久化测试
- 文档：README 新增「账号与登录隔离」与三种模型配置方式；`docs/api.md` 新增认证接口、错误码 401、按用户隔离说明；`docs/architecture.md` 重写认证隔离与数据模型章节；`docs/code-walkthrough.md` 新增 2.8 认证模块与越权排查

### Changed

- `agent.py` 所有对外方法增加 `user_id` 参数并校验会话归属；业务日志增加 `user_id` 字段
- `store.py` 会话 CRUD 全部接收 `user_id` 过滤；新增用户与登录令牌 CRUD
- `scripts/smoke_test.py` 改为先注册登录（CookieJar 保持会话）再走完整面试流程
- Docker 镜像与 compose 默认 `LLM_CONFIG_DIR=/app/data/users`、`COOKIE_SECURE=false`，`app-data` 卷持久化每用户配置
- 移除浏览器 `localStorage` 保存 Key 的前端实现（`llmConfig.js`），统一改为登录账号隔离的服务端保存

## [0.5.0] - 2026-12-23

### Added

- **多用户自定义 API Key**：页面侧栏「我的 Key」弹窗填写 Key / Base URL / 模型（内置 DeepSeek / 通义千问 / OpenAI / 本地 Ollama 预设），每个用户配置仅保存在自己浏览器 `localStorage`，通过 `X-LLM-API-Key` / `X-LLM-Base-URL` / `X-LLM-Model` 请求头随每次请求发送，后端按请求隔离生效，多人互不影响
- 请求级 Key 隔离：`backend/config.py` 用 `ContextVar` 保存请求级配置（优先级：`request` > `runtime` > `env` > `mock`），中间件写入并在 `finally` 重置；路由通过 `get_request_agent()` 浅拷贝全局 Agent 并绑定请求专属 LLM 客户端；`/api/health` 返回请求生效模式（`source` 支持 `request` / `runtime` / `env` / `mock`）
- 服务端默认配置接口（管理员/单机）：`GET /api/llm/config`（当前请求脱敏配置）、`POST /api/llm/config`（校验后保存到内存 + 原子写入 `data/llm_config.json`，权限 0600）、`DELETE /api/llm/config`（删除本地文件并回退默认）；启动时 `load_runtime_llm_config()` 自动恢复，支持 `LLM_CONFIG_FILE` 环境变量（空串关闭持久化）；`data/` 加入 `.gitignore` / `.dockerignore`；Docker 默认 `/app/data/llm_config.json` 并新增 `app-data` 卷
- 前端新增 `llmConfig.js`（`localStorage` 读写 + 请求头构造 + Key 脱敏）与 `LlmSettingsModal.vue`（服务商预设联动、Key 显示/隐藏、当前来源与脱敏 Key 展示、清除我的 Key）；`api.js` 统一为每次请求附加 LLM 请求头并兼容 FastAPI 422 数组型错误详情
- 测试：新增 `tests/test_llm_config.py`（请求级 Key 优先级/隔离/非法值忽略、请求专属 Agent、服务端自定义配置、持久化与重新加载、损坏文件告警、脱敏、日志不含明文 Key、接口校验）
- 文档：README 更新多用户自定义 Key 与服务器默认 Key 配置方式；`docs/api.md` 新增请求级请求头与模型配置接口说明；`docs/architecture.md` 更新运行时配置流程；`docs/code-walkthrough.md` 更新 2.7 自定义 API Key 链路

### Changed

- 页面「我的 Key」不再写入服务器配置，避免多人共享互相覆盖；服务端默认 Key 仍支持持久化（重启保留）；所有渠道均不写数据库、不返回明文、不写入日志明文（仅记录 `api_key_masked`）
- `GET /api/health` 的 `mode` / `model` / `source` 改为反映当前请求生效配置（带请求头时体现用户自己的 Key）
- 日志降噪名单补充 `httpx2` / `httpcore2`（新版 openai 依赖），防止 DEBUG 级别泄露请求头

## [0.4.0] - 2026-12-23

### Added

- 完整日志系统（`backend/logging_config.py`）：集中初始化、`text` / `json` 双格式、请求 ID 上下文（`X-Request-ID` 响应头回传与校验）、`RotatingFileHandler` 轮转文件（默认 `logs/app.log`，10MB × 5 份）
- HTTP 访问日志中间件：记录 `method/path/status/duration_ms/client/session_id`，2xx INFO、4xx WARNING、5xx ERROR，`/api/health` 降为 DEBUG
- 未捕获异常兜底：记录堆栈日志并统一返回 500 JSON（`{"detail": "服务器内部错误，请稍后重试"}`）
- 业务与模型日志：会话创建/开始、回答处理（分数/判定/分支）、追问强制降级、提示/跳过/提前结束、报告生成来源（`llm/mock/local/fallback`）；模型调用记录 `latency_ms/prompt_chars/response_chars/finish_reason/tokens`；JSON 解析降级带截断 preview
- 数据库日志：引擎创建/重建、连接失败、事务回滚、自动建库失败（DEBUG）；连接串统一隐藏密码
- 新增日志配置项：`LOG_LEVEL`、`LOG_FORMAT`、`LOG_FILE`、`LOG_MAX_BYTES`、`LOG_BACKUP_COUNT`（README / `.env.example` / compose 同步）
- 测试：新增 `tests/test_logging.py`（格式化、请求 ID、配置回退、文件日志、模型指标与脱敏、访问/业务日志、500 兜底、报告兜底日志）
- 文档：`README.md` 增加「日志与可观测性」与环境变量说明；`docs/architecture.md` 新增「可观测性（日志与请求追踪）」章节；`docs/code-walkthrough.md` 新增 2.6 日志系统；`docs/api.md` 补充 `X-Request-ID` 与 500 约定

### Changed

- Docker 镜像与 compose 默认启用 JSON 日志（`LOG_FORMAT=json`、`LOG_FILE=/app/logs/app.log`），新增日志卷 `app-logs`
- `scripts/init_db.py` 改用统一日志输出；`scripts/smoke_test.py` 子进程关闭文件日志、降低控制台日志级别
- `httpx` / `httpcore` / `openai` 日志固定 WARNING，避免 DEBUG 级别泄露请求头中的密钥

## [0.3.0] - 2026-12-23

### Changed

- 依赖与虚拟环境改用 **uv** 管理：`pyproject.toml`（runtime 依赖 + `[dependency-groups] dev`）+ `uv.lock` + `.python-version`
- 移除 `requirements.txt` 与 `requirements-dev.txt`
- `run.bat`、`Dockerfile`、CI 全部改为 `uv sync` / `uv run` 流程（镜像中使用 `uv sync --frozen --no-dev`）

### Added

- 新增 [docs/code-walkthrough.md](docs/code-walkthrough.md)（代码讲解文档）：请求链路、后端 / 数据层 / 前端模块职责、脚本与测试说明、设计取舍、二次开发指引、调试与常见问题；在 `README.md` 的目录结构与「文档」章节补充入口

## [0.2.0] - 2026-12-23

### Changed

- **存储层迁移到 MySQL 8**：移除 SQLite，改用 SQLAlchemy 2.0 ORM + PyMySQL，数据表使用 InnoDB / utf8mb4
- 新增 `backend/models.py`（ORM 模型，JSON 列、外键级联、唯一约束）与 `backend/db.py`（引擎、事务、建库建表）
- 配置项 `DATA_DIR` 替换为 `DATABASE_URL`（默认指向 docker compose 的 MySQL：`127.0.0.1:3307/interview_coach`）
- `docker-compose.yml` 新增 `mysql:8.0` 服务（健康检查 + 初始化脚本），应用依赖其就绪后启动
- `run.bat` 新增 MySQL 检查与自动启动步骤；新增 `scripts/init_db.py`、`scripts/mysql/init/01-init.sql`
- pytest 改为连接独立 MySQL 测试库 `interview_coach_test`，CI 增加 MySQL service 容器

## [0.1.0] - 2026-12-23

### Added

- 后端（FastAPI）：面试会话状态机编排（出题 → 评估 → 追问 / 下一题 → 报告）
- 逐题评估：0~100 分 + 五维度评分 + 亮点 / 不足 / 参考要点，最多 2 次针对性追问
- 面试复盘报告：综合得分、维度均分、优势、短板、改进建议、逐题回顾
- 大模型封装：OpenAI 兼容接口（DeepSeek / 通义千问 / OpenAI 等），无 Key 自动 Mock 模式
- 辅助能力：答题提示、跳过题目、提前结束、历史会话查看与删除
- 前端（Vue 3 + Vite）：面试配置、对话流、评估卡、报告抽屉、历史列表
- 工程化：集中配置 `backend/config.py`、请求模型 `backend/schemas.py`、pytest 测试、ruff 检查、端到端冒烟脚本
- 部署与协作：`Dockerfile`、`docker-compose.yml`、GitHub Actions CI、`run.bat` 一键启动
- 文档：`README.md`、`docs/architecture.md`、`docs/api.md`、`.env.example`
