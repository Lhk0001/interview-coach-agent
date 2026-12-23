"""初始化 MySQL 数据库与数据表（幂等，可重复执行）。

用法（项目根目录）：
    uv run python scripts/init_db.py

读取环境变量或项目根目录 .env 中的 DATABASE_URL，例如：
    mysql+pymysql://interview:interview@127.0.0.1:3307/interview_coach?charset=utf8mb4
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import db  # noqa: E402
from backend.logging_config import setup_logging  # noqa: E402

logger = logging.getLogger("scripts.init_db")


def main() -> int:
    setup_logging()
    url = db.safe_database_url()
    try:
        created = db.ensure_database()
        db.init_db()
    except Exception as exc:  # 连接失败、库不存在、账号无权限等
        logger.error("数据库初始化失败：%s", exc, extra={"database_url": url})
        logger.error("提示：先启动 MySQL（docker compose up -d mysql），或在 .env 中配置 DATABASE_URL。")
        return 1
    note = "已确保数据库存在" if created else "使用已有数据库"
    logger.info("[OK] %s，数据表已就绪：%s", note, url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
