@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo [!] البيئة الافتراضية غير جاهزة. شغّل start.bat أولاً.
    pause
    exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" desktop_app.py
