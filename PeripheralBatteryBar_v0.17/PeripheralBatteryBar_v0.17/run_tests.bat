@echo off
setlocal
cd /d "%~dp0"
call .venv\Scripts\activate.bat 2>nul
python -m unittest discover -s tests -t . -v
pause
