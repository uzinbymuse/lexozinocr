@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m tools.lexo_proofreader
) else (
    start "" pythonw -m tools.lexo_proofreader
)
