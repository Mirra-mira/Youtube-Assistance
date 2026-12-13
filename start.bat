@echo off
REM Mở Youtube Assistance bằng pythonw.exe của .venv (không hiện console).
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" -m yt_assist
