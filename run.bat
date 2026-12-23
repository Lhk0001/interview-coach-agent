@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==================================================
echo   面试陪练 Agent - 一键启动（后端 8100 + 前端 5173）
echo ==================================================
echo.

rem ---------- 1. Python 虚拟环境 ----------
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [1/4] 创建 Python 虚拟环境...
    where uv >nul 2>nul
    if not errorlevel 1 (
        uv venv --python 3.11 .venv
    ) else (
        python -m venv .venv
    )
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认已安装 Python 3.10+。
        pause
        exit /b 1
    )
) else (
    echo [1/4] Python 虚拟环境已就绪
)

rem ---------- 2. 后端依赖 ----------
echo [2/4] 安装 / 检查后端依赖...
where uv >nul 2>nul
if not errorlevel 1 (
    uv pip install -q -r requirements.txt --python "%PY%"
) else (
    "%PY%" -m pip install -q -r requirements.txt
)
if errorlevel 1 (
    echo [错误] 后端依赖安装失败，请检查网络或手动执行： .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

rem ---------- 3. 前端依赖 ----------
if not defined npm_config_cache set "npm_config_cache=%LOCALAPPDATA%\npm-cache"
if not exist "frontend\node_modules" (
    echo [3/4] 安装前端依赖（首次会慢一些）...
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
    echo [3/4] 前端依赖已就绪
)

rem ---------- 4. 启动前后端 ----------
echo [4/4] 启动服务...
start "面试陪练-后端" cmd /k ""%PY%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8100"
pushd frontend
start "面试陪练-前端" cmd /k "npm run dev"
popd

timeout /t 4 /nobreak >nul
start "" http://localhost:5173

echo.
echo 前端页面：http://localhost:5173
echo 接口文档：http://127.0.0.1:8100/docs
echo 停止服务：直接关闭弹出的两个命令行窗口即可
echo.
pause
endlocal
