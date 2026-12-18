@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_wsl.ps1"
exit /b %errorlevel%
