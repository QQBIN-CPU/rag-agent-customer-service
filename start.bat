@echo off
title ZhiSaoTong Launcher
cd /d "%~dp0"

echo ============================================================
echo        ZhiSaoTong AI Customer Service - One-Click Start
echo ============================================================
echo.

REM ============================================================
REM [1/4] Check and start MySQL service
REM ============================================================
echo [1/4] Checking MySQL service...
sc query "MySQL" | find /i "RUNNING" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] MySQL is already running
) else (
    echo       MySQL not running, trying to start, needs admin...
    net start MySQL >nul 2>&1
    if errorlevel 1 (
        echo       [WARN] Failed to auto-start MySQL.
        echo              Please right-click this script and Run as administrator,
        echo              or start the MySQL service manually then retry.
        echo.
        pause
        exit /b 1
    )
    echo       [OK] MySQL started
)
echo.

REM ============================================================
REM [2/4] Check venv and frontend dependencies
REM ============================================================
echo [2/4] Checking environment...
if not exist ".venv\Scripts\python.exe" (
    echo       [ERROR] .venv not found. Create it and install requirements.txt first.
    echo.
    pause
    exit /b 1
)
echo       [OK] Python virtualenv found

if not exist "frontend\node_modules" (
    echo       Frontend deps missing, running npm install, first time may be slow...
    pushd frontend
    call npm install
    popd
    if not exist "frontend\node_modules" (
        echo       [ERROR] npm install failed, please check Node.js.
        echo.
        pause
        exit /b 1
    )
)
echo       [OK] Frontend deps ready
echo.

REM ============================================================
REM [3/4] Start backend FastAPI in a new window, port 8000
REM ============================================================
echo [3/4] Starting backend FastAPI on port 8000...
start "Backend FastAPI :8000" cmd /k ".venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000"

echo       Waiting for backend to be ready...
set /a tries=0
:wait_backend
set /a tries+=1
curl -s -f http://127.0.0.1:8000/health >nul 2>&1
if not errorlevel 1 goto backend_ready
if %tries% geq 20 goto backend_timeout
ping 127.0.0.1 -n 3 >nul
goto wait_backend

:backend_ready
echo       [OK] Backend is ready
echo.
goto start_frontend

:backend_timeout
echo       [WARN] Backend not ready within 40s, starting frontend anyway.
echo              Check the backend window for errors.
echo.

:start_frontend
REM ============================================================
REM [4/4] Start frontend Vite in a new window, port 5173
REM ============================================================
echo [4/4] Starting frontend Vite on port 5173...
start "Frontend Vite :5173" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo ============================================================
echo   Started. The browser will open the frontend automatically.
echo ------------------------------------------------------------
echo   Frontend : http://localhost:5173
echo   API docs : http://localhost:8000/docs
echo   Health   : http://localhost:8000/health
echo ------------------------------------------------------------
echo   To stop: close the two popup windows, or run stop.bat
echo ============================================================
echo.
pause
