@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==========================================================
echo   面试陪练 Agent - 一键启动（MySQL + 后端 8100 + 前端 5173）
echo ==========================================================
echo.

set "PY=.venv\Scripts\python.exe"

rem ---------- 1. 检查 uv ----------
where uv >nul 2>nul
if not errorlevel 1 goto uv_ready
echo [1/5] 未检测到 uv，尝试通过 pip 安装...
python -m pip install -q uv
where uv >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 uv，请先安装 uv 后重试：https://docs.astral.sh/uv/
    pause
    exit /b 1
)

:uv_ready
echo [1/5] uv 已就绪

rem ---------- 2. Python 依赖（uv sync：创建 .venv + 按 uv.lock 安装） ----------
echo [2/5] 同步 Python 依赖（uv sync）...
uv sync --no-progress
if errorlevel 1 (
    echo [错误] Python 依赖同步失败，请检查网络后重试
    pause
    exit /b 1
)

rem ---------- 3. MySQL：检查连接并建表 ----------
echo [3/5] 检查 MySQL 连接并初始化数据表...
"%PY%" scripts\init_db.py
if not errorlevel 1 goto db_ready

where docker >nul 2>nul
if errorlevel 1 goto db_fail
echo MySQL 未就绪，尝试通过 Docker 启动 mysql 服务...
docker compose up -d mysql
if errorlevel 1 goto db_fail
echo 等待 MySQL 就绪（首次启动约需 20~40 秒）...
for /l %%i in (1,1,30) do (
    timeout /t 2 /nobreak >nul
    "%PY%" scripts\init_db.py >nul 2>nul
    if not errorlevel 1 goto db_ready
)
goto db_fail

:db_ready
echo MySQL 已就绪。

rem ---------- 4. 前端依赖 ----------
if not defined npm_config_cache set "npm_config_cache=%LOCALAPPDATA%\npm-cache"
if not exist "frontend\node_modules" (
    echo [4/5] 安装前端依赖（首次会慢一些）...
    pushd frontend
    call npm install --no-audit --no-fund
    if errorlevel 1 (
        popd
        echo [错误] 前端依赖安装失败，请确认已安装 Node.js 18+。
        pause
        exit /b 1
    )
    popd
) else (
    echo [4/5] 前端依赖已就绪
)

rem ---------- 5. 启动前后端 ----------
echo [5/5] 启动服务...
start "面试陪练-后端" cmd /k ""%PY%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8100"
pushd frontend
start "面试陪练-前端" cmd /k "npm run dev"
popd

timeout /t 4 /nobreak >nul
start "" http://localhost:5173

echo.
echo 前端页面：http://localhost:5173
echo 接口文档：http://127.0.0.1:8100/docs
echo MySQL：127.0.0.1:3307（docker compose 的 mysql 服务，库 interview_coach）
echo 停止服务：直接关闭弹出的两个命令行窗口即可
echo.
pause
endlocal
exit /b 0

:db_fail
echo.
echo [错误] 无法连接 MySQL 数据库。
echo   1^) 推荐：在项目目录执行  docker compose up -d mysql  启动内置 MySQL（端口 3307）
echo   2^) 或在 .env 中配置 DATABASE_URL 指向你自己的 MySQL 8 实例后重试
echo   3^) 手动建库 SQL 见 scripts\mysql\init\01-init.sql
echo.
pause
exit /b 1
