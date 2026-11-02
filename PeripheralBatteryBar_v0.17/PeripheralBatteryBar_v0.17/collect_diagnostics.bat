@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3 is not installed or the py launcher is not available.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt >nul
python diagnostic_probe.py
echo.
echo Diagnostic report created in:
echo %%LOCALAPPDATA%%\PeripheralBatteryBar\device_report.txt
echo Please upload BOTH device_report.txt and diagnostic.log to ChatGPT.
pause
