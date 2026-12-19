@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_avtr1_optimized.ps1" %*
exit /b %errorlevel%
