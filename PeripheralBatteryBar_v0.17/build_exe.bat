@echo off
setlocal
cd /d "%~dp0"
call "%~dp0_setup_env.bat" requirements-build.txt "PyInstaller, PySide6, hid"
if errorlevel 1 (
  pause
  exit /b 1
)
rem v0.17: --onedir instead of --onefile. It starts faster (no unpacking to a
rem temp folder on every launch) and is flagged by antivirus software less often.
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --name PeripheralBatteryBar app.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo.
echo Done: dist\PeripheralBatteryBar\PeripheralBatteryBar.exe
echo Distribute the whole dist\PeripheralBatteryBar folder.
pause
