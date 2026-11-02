@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3 is not installed or the py launcher is not available.
  echo Install Python 3.11 or newer from python.org first.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt
rem v0.17: --onedir instead of --onefile. It starts faster (no unpacking to a
rem temp folder on every launch) and is flagged by antivirus software less often.
pyinstaller --noconfirm --clean --windowed --onedir --name PeripheralBatteryBar app.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Done: dist\PeripheralBatteryBar\PeripheralBatteryBar.exe
echo Distribute the whole dist\PeripheralBatteryBar folder.
pause
