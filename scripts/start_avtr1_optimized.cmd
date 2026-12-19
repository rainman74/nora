@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_avtr1_optimized.ps1" %*
exit /b %errorlevel%
