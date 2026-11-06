@echo off
setlocal
cd /d "%~dp0"
call _setup_env.bat
if errorlevel 1 (
  pause
  exit /b 1
)
".venv\Scripts\python.exe" diagnostic_probe.py
echo.
echo Diagnostic report created in:
echo %%LOCALAPPDATA%%\PeripheralBatteryBar\device_report.txt
echo Please upload BOTH device_report.txt and diagnostic.log to ChatGPT.
pause
