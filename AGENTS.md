# AGENTS.md

本仓库的开发约定入口。**任何人工或 AI 辅助开发，动手前先读 [`docs/development-guide.md`](docs/development-guide.md) 并按其流程执行。**

## 必读文档

- 开发规范（总入口，优先级最高）：[`docs/development-guide.md`](docs/development-guide.md)
- 架构与数据模型：[`docs/architecture.md`](docs/architecture.md)
- 接口约定：[`docs/api.md`](docs/api.md)
- 代码导读：[`docs/code-walkthrough.md`](docs/code-walkthrough.md)
- 前端设计系统 / 内部组件库：[`docs/design-system.md`](docs/design-system.md) · [`docs/ui-kit.md`](docs/ui-kit.md)
- 需求与状态：[`docs/requirements.md`](docs/requirements.md)
- 部署指南：[`docs/deployment.md`](docs/deployment.md)

## 硬性规则（摘要，完整说明见开发规范）

1. **先读规范、看现状、定数据模型与接口，再写代码**；涉及新依赖、破坏性数据变更、发布上线先与用户确认。
2. **数据库**：ORM 模型集中在 `backend/models.py`（`MYSQL_TABLE_ARGS`、外键 CASCADE、`user_id` 索引）；已有表新增列必须写进 `backend/db.py` 的 `_migrate_schema()`（`_add_column`，仅加法、可容忍并发/列已存在）；业务读写统一走 `backend/store.py`。
3. **多用户隔离**：所有业务查询/操作按 `user_id` 过滤，越权或不存在统一返回 404；日志与响应不泄露密码、Key、令牌、正文。
4. **后端**：配置只写在 `backend/config.py`；路由薄，阻塞操作 `run_in_threadpool`；错误用中文 `HTTPException(detail=...)` 并遵守 400/401/404/409/422/429/500/502 约定。
5. **前端**：不引第三方 UI 库；通用控件优先用 `frontend/src/ui/`（`AppButton` / `AppSelect` / `AppSegmented` / `AppChipGroup` 与 `feedback.js`）；颜色/圆角/阴影只用 `ui/tokens.css` 变量，禁止硬编码色值；接口统一走 `src/api.js`；禁止原生 `select` 与 `window.confirm/prompt/alert`。
6. **测试**：新增功能必须补 `tests/test_*.py`，覆盖正常流、校验失败、401、越权 404、边界与清理；提交前跑通 `uv run ruff check backend tests`、`uv run pytest -q`、`cd frontend && npm run build`。
7. **文档同步**：按 `docs/development-guide.md` 第 8 节「文档同步矩阵」更新对应文档；功能变化必须写 `CHANGELOG.md` 的 `[Unreleased]` 与 `docs/requirements.md`。
8. **禁止提交**：`.env*` 真实配置、`data/`、`logs/`、`.workbuddy/`（含部署记忆与密码）、`.preview-mock/`、`frontend/dist/`。
9. **发布**：生产发布使用 `bash scripts/deploy-prod.sh`（`ubuntu@101.33.116.96`），必须先提交、工作区干净、经用户确认，发布后验证健康检查、新接口与表结构。
10. **维护规范**：本规范是活文档，发现新约定或踩坑时在当次提交中同步更新 `docs/development-guide.md`（必要时更新本文件）。
