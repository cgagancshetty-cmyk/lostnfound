@echo off
REM Share FindIT on the internet through a free Cloudflare "quick tunnel".
REM FindIT keeps running on THIS laptop (full AI, data stays in the instance folder);
REM Cloudflare gives a temporary https link that forwards visitors here.
cd /d "%~dp0"
if not exist venv (echo Run setup_windows.bat first. & pause & exit /b 1)
call venv\Scripts\activate.bat
python -c "import waitress" 2>nul || (echo Installing the Waitress web server... & pip install "waitress>=3.0" || (pause & exit /b 1))
where cloudflared >nul 2>nul || (
  echo cloudflared is not installed. Open PowerShell and run:
  echo     winget install --id Cloudflare.cloudflared
  echo then close this window, open a new one and start run_windows_public.bat again.
  pause & exit /b 1
)
echo Checking accounts before going public...
flask security-check || (pause & exit /b 1)
set FLASK_DEBUG=0
start "FindIT public link" cloudflared tunnel --url http://127.0.0.1:5000
echo.
echo FindIT is starting with debug mode OFF.
echo Your public link appears in the other window "FindIT public link",
echo on a line ending in  .trycloudflare.com  (it is new every time).
echo To go offline: close BOTH windows.
echo.
waitress-serve --listen=127.0.0.1:5000 --threads=6 run:app
pause
