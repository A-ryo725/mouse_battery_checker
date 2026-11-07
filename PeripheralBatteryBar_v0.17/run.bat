@echo off
setlocal
cd /d "%~dp0"
call "%~dp0_setup_env.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
rem v0.17: start without a console window so closing this window does not stop the app.
start "" ".venv\Scripts\pythonw.exe" app.py
exit /b 0
