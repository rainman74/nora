@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_avtr1_wsl.ps1" %*
exit /b %errorlevel%
