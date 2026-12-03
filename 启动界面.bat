@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo .venv not found. See README.md.
  pause
  exit /b 1
)
.venv\Scripts\python.exe app.py --no-autostart
pause
