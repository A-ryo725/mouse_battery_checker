@echo off
setlocal
cd /d "%~dp0"
call "%~dp0_setup_env.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
".venv\Scripts\python.exe" diagnostic_probe.py
echo.
echo Diagnostic files were created in:
echo %LOCALAPPDATA%\PeripheralBatteryBar\
echo When reporting a problem, attach BOTH device_report.txt and diagnostic.log.
explorer "%LOCALAPPDATA%\PeripheralBatteryBar"
pause
