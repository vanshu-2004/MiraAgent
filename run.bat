@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Please run setup.bat first.
    pause
    exit /b 1
)
echo Open http://127.0.0.1:8000 in Chrome when the server starts.
".venv\Scripts\python.exe" app.py
pause
