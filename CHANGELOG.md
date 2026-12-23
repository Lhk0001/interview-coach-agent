# Changelog

本项目遵循语义化版本（SemVer）与 Keep a Changelog 格式。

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
