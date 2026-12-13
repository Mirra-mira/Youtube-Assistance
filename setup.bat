@echo off
REM Tạo .venv và cài thư viện. Chạy 1 lần (hoặc khi requirements.txt đổi).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
pause
