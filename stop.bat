@echo off
title ZhiSaoTong Stop
echo ============================================================
echo        ZhiSaoTong AI Customer Service - One-Click Stop
echo ============================================================
echo.

REM Stop backend on port 8000
echo Stopping backend on port 8000...
set "backend_killed=0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%p >nul 2>&1
    set "backend_killed=1"
)
if "%backend_killed%"=="1" (echo       [OK] Backend stopped) else (echo       [SKIP] No process on port 8000)

REM Stop frontend on port 5173
echo Stopping frontend on port 5173...
set "frontend_killed=0"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5173" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%p >nul 2>&1
    set "frontend_killed=1"
)
if "%frontend_killed%"=="1" (echo       [OK] Frontend stopped) else (echo       [SKIP] No process on port 5173)

echo.
echo ============================================================
echo   Done. MySQL is a system service and is left running.
echo ============================================================
echo.
pause
