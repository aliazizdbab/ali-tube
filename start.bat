@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".env" (
    echo [!] ملف .env غير موجود!
    echo [!] انسخ .env.example الى .env ثم ضع BOT_TOKEN و API_ID و API_HASH.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [*] جاري انشاء البيئة الافتراضية وتثبيت المتطلبات...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

echo [*] تشغيل بوت Ali Tube...
.venv\Scripts\python.exe run.py
pause
