@echo off
chcp 65001 >nul
REM --- Quyidagi 2 qatorni toldiring ---
set BOT_TOKEN=BU_YERGA_TOKEN
set ADMIN_ID=BU_YERGA_ID
set PYTHONUTF8=1
cd /d "%~dp0"
python -m pip install openpyxl -q
python app.py
pause
