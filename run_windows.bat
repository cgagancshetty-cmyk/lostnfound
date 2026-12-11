@echo off
REM Start FindIT on Windows: http://127.0.0.1:5000
cd /d "%~dp0"
if not exist venv (echo Run setup_windows.bat first. & pause & exit /b 1)
call venv\Scripts\activate.bat
echo Starting FindIT at http://127.0.0.1:5000  (press Ctrl+C to stop)
python run.py
pause
