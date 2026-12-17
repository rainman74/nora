@echo off
setlocal
for %%I in ("%~dp0..") do set "NORA_ROOT=%%~fI"
for %%I in ("%~dp0..\..") do set "APPPATH=%%~fI"
set "PYW=%NORA_ROOT%\venv\Scripts\pythonw.exe"
if exist "%NORA_ROOT%\logs" (
  for /f "delims=" %%F in ('dir /b /a-d "%NORA_ROOT%\logs" 2^>nul') do (
    if /i not "%%F"=="boxes.json" del /f /q "%NORA_ROOT%\logs\%%F" >nul 2>&1
  )
  for /d %%D in ("%NORA_ROOT%\logs\*") do rmdir /s /q "%%D" >nul 2>&1
) else mkdir "%NORA_ROOT%\logs"
cd /d "%NORA_ROOT%"
if exist "%PYW%" (
  start "" /b "%PYW%" scripts\launch_hidden.py all >nul 2>&1
) else (
  start "Nora Worker" /min cmd /c ""%NORA_ROOT%\venv\Scripts\python.exe" -u server\lipsync_worker.py >> logs\lipsync.out 2>> logs\lipsync.err"
  start "Nora Server" /min cmd /c ""%NORA_ROOT%\venv\Scripts\python.exe" server\app.py >> logs\server.out 2>> logs\server.err"
)
echo [Nora] Starting worker (8790) and server (8765/8443)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0wait_ready.ps1"
endlocal
