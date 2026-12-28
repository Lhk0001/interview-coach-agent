# ---------- 阶段一：构建 Vue3 前端 ----------
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 阶段二：后端运行（同时托管前端构建产物） ----------
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_HOST=0.0.0.0 \
    APP_PORT=8100 \
    APP_WORKERS=2 \
    LOG_LEVEL=INFO \
    LOG_FORMAT=json \
    LOG_FILE=/app/logs/app.log \
    LLM_CONFIG_DIR=/app/data/users \
    RESUME_DIR=/app/data/resumes \
    AGENT_TOOLS_ENABLED=1 \
    AGENT_TOOL_MAX_ROUNDS=2 \
    MCP_TIMEOUT_SECONDS=15 \
    COOKIE_SECURE=false \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN pip install --no-cache-dir uv && mkdir -p /app/logs /app/data/users /app/data/resumes
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend ./backend
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist
EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/api/health', timeout=3)" || exit 1
# 多 worker：1 个流式回答在进行 LLM 调用时，另一个 worker 仍可响应其他请求
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port 8100 --workers ${APP_WORKERS:-2}"]
