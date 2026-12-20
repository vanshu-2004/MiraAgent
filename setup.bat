@echo off
setlocal
cd /d "%~dp0"
if not exist ".env" copy .env.example .env >nul
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>&1
if errorlevel 1 goto usepython
py -3 -m venv .venv
if not errorlevel 1 goto install
:usepython
python -m venv .venv
if errorlevel 1 goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import fastapi, dotenv, uvicorn; print('FastAPI', fastapi.__version__)"
if errorlevel 1 goto failed
echo Setup complete. Save your Groq key in .env and run run.bat
pause
exit /b 0
:failed
echo Setup failed. Check Python 3.10 or newer and your internet connection.
pause
exit /b 1
