@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [INFO] Creating Python virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Python 3.11+ was not found in PATH.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, requests, dotenv, numpy, scipy, sklearn" >nul 2>&1
if errorlevel 1 (
  echo [INFO] Installing dependencies from requirements.txt...
  ".venv\Scripts\pip.exe" install -r requirements.txt
  if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
  )
)
if not exist ".env" (
  if exist ".env.example" copy /Y ".env.example" ".env" >nul
)
echo [INFO] Starting Dota 2 Meta ^& Team Tracker Web on http://127.0.0.1:8000 ...
".venv\Scripts\python.exe" run_web.py %*
endlocal
