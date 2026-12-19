@echo off
setlocal
chcp 65001 >nul
"%~dp0backend\venv\Scripts\python.exe" "%~dp0backend\scripts\run_ngrok.py"
if errorlevel 1 (
    pause
    exit /b 1
)
