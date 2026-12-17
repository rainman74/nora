@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_models.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [Nora] Model installation failed (Exit %RC%).
endlocal & exit /b %RC%
