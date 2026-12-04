@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ==================================================
echo   Lexo Proofreader - Standalone Setup (Windows)
echo ==================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [Error] Python 3.11+ is not installed or not in PATH.
    echo Please install Python from https://www.python.org/downloads/
    echo and check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Creating virtual environment (.venv)...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [Error] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo [2/2] Installing required packages (PySide6, PyMuPDF, python-docx, platformdirs)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [Error] Package installation failed. Please check your internet connection.
    pause
    exit /b 1
)

echo.
echo ==================================================
echo   Setup complete!
echo   Double-click "LexoProofreader.bat" to launch.
echo ==================================================
echo.
pause
