@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_env.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [Nora] Installation failed (Exit %RC%).
endlocal & exit /b %RC%
