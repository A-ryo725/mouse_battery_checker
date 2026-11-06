@echo off
setlocal
cd /d "%~dp0"
call _setup_env.bat
if errorlevel 1 (
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m unittest discover -s tests -t . -v
pause
