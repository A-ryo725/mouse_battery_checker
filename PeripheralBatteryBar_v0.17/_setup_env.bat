@echo off
rem Shared setup: %1 = requirements file (default requirements.txt), %2 = modules to verify (default "PySide6, hid")
rem Picks a Python with prebuilt wheels (3.15 has no hidapi wheel yet), installs 3.13 if none is found,
rem and rebuilds a stale/broken .venv. Does not trust py.exe exit codes; verifies by actually importing.
setlocal EnableExtensions
cd /d "%~dp0"
set "REQ=%~1"
if "%REQ%"=="" set "REQ=requirements.txt"
set "CHK=%~2"
if "%CHK%"=="" set "CHK=PySide6, hid"

where py >nul 2>nul
if errorlevel 1 goto nopy

set "PYEXE="
call :detect
if not defined PYEXE (
  echo Compatible Python not found. Trying to install Python 3.13 ...
  py install --yes 3.13
  call :detect
)
if not defined PYEXE goto nopy

rem Rebuild only when the venv's Python itself is broken (e.g. copied from
rem another PC). Missing packages - such as PyInstaller the first time
rem build_exe.bat runs - are installed into the existing venv instead; deleting
rem it fails anyway while the app is running from it.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo Existing .venv is unusable on this PC - rebuilding it...
    rmdir /s /q ".venv"
  )
)
if not exist ".venv\Scripts\python.exe" (
  "%PYEXE%" -m venv .venv
  if not exist ".venv\Scripts\python.exe" goto fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
)
".venv\Scripts\python.exe" -c "import %CHK%" >nul 2>nul
if errorlevel 1 (
  echo Installing required packages from %REQ% ...
  ".venv\Scripts\python.exe" -m pip install -r "%REQ%"
)
".venv\Scripts\python.exe" -c "import %CHK%"
if errorlevel 1 goto fail
exit /b 0

:detect
for %%V in (3.13 3.12 3.14 3.11) do (
  if not defined PYEXE call :probe %%V
)
exit /b 0

:probe
for /f "usebackq delims=" %%P in (`py -%1 -c "import sys;print(sys.executable)" 2^>nul ^<nul`) do (
  if exist "%%P" set "PYEXE=%%P"
)
exit /b 0

:nopy
echo.
echo Python 3.11 - 3.14 was not found.
echo Run this in a command prompt, then run this file again:
echo     py install 3.13
echo Or install Python 3.13 from python.org.
exit /b 1

:fail
echo.
echo Setup failed. See the messages above.
exit /b 1
