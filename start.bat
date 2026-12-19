@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo   RootTrace v1.0.1 - Desktop Window
echo ========================================

set "PY_CMD="
py -3 --version >nul 2>nul && set "PY_CMD=py -3"
if not defined PY_CMD (
    python --version >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD (
    echo [ERROR] Python 3 not found in PATH.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment .venv...
    %PY_CMD% -m venv .venv
    if errorlevel 1 ( pause & exit /b 1 )
)
echo Checking dependencies (including pywebview)...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 ( pause & exit /b 1 )

echo Launching RootTrace window...
".venv\Scripts\python.exe" desktop.py
if errorlevel 1 (
    echo [ERROR] RootTrace exited with an error.
    pause
)
