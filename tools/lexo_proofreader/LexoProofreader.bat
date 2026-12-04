@echo off
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%~dp0run.py"
    exit /b 0
)

if exist "..\..\.venv\Scripts\pythonw.exe" (
    start "" "..\..\.venv\Scripts\pythonw.exe" "%~dp0run.py"
    exit /b 0
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0run.py"
    exit /b 0
)

echo Python not found. Please install Python 3.11+ and run setup_standalone.bat first.
pause
