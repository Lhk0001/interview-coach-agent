# Changelog

本项目遵循语义化版本（SemVer）与 Keep a Changelog 格式。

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
