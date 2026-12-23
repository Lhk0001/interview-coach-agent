# Changelog

本项目遵循语义化版本（SemVer）与 Keep a Changelog 格式。

## [0.3.0] - 2026-12-23

### Changed

- 依赖与虚拟环境改用 **uv** 管理：`pyproject.toml`（runtime 依赖 + `[dependency-groups] dev`）+ `uv.lock` + `.python-version`
- 移除 `requirements.txt` 与 `requirements-dev.txt`
- `run.bat`、`Dockerfile`、CI 全部改为 `uv sync` / `uv run` 流程（镜像中使用 `uv sync --frozen --no-dev`）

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
