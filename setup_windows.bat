@echo off
REM FindIT one-time setup for Windows. Double-click or run from Command Prompt in the project folder.
cd /d "%~dp0"
echo [1/5] Checking Python...
python --version || (echo Python not found. Install Python 3.10-3.13 from python.org and tick "Add to PATH". & pause & exit /b 1)
if not exist venv (
  echo [2/5] Creating virtual environment...
  python -m venv venv || (pause & exit /b 1)
) else (echo [2/5] Virtual environment already exists.)
call venv\Scripts\activate.bat
echo [3/5] Installing packages (PyTorch is large: this can take 10+ minutes)...
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo Package installation failed. & pause & exit /b 1)
if not exist .env (copy .env.example .env >nul & echo Created .env from .env.example)
echo [4/5] Creating the database...
flask init-db || (pause & exit /b 1)
echo [5/5] Downloading AI models (about 700 MB, needs internet once)...
flask download-models
echo.
echo Setup finished. Next steps:
echo   flask create-admin      (create your admin account)
echo   flask seed-demo         (optional demo data)
echo   run_windows.bat         (start FindIT)
pause
