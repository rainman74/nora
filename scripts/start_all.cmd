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
  start "Nora Server" /min cmd /c ""%NORA_ROOT%\venv\Scripts\python.exe" server\app.py >> logs\server.out 2>> logs\server.err"
)
echo [Nora] Starting server (8765/8443)...
set "BRIDGE_RC=0"
set "AVTR1_WIN_RC=0"
set "AVTR1_OPTIMIZED_RC=0"
for /f "delims=" %%P in ('powershell -NoProfile -Command "try { (Get-Content -Raw -Encoding UTF8 '%NORA_ROOT%\config\nora.json' | ConvertFrom-Json).video.engine.profile } catch { 'avtr1-win' }"') do set "AVTR_PROFILE=%%P"
if /i "%AVTR_PROFILE%"=="avtr1-optimized" goto :start_avtr1_optimized
if /i "%AVTR_PROFILE%"=="avtr1" goto :try_avtr1_wsl
if /i not "%AVTR_PROFILE%"=="avtr1-win" goto :no_avtr1
if not exist "%NORA_ROOT%\server\avtr-1-win\artifacts\main\renderer_runtime_artifacts_cc\decoder_b5_fp16_pinned.engine" goto :try_avtr1_wsl
goto :start_avtr1_win
:start_avtr1_optimized
if not exist "%NORA_ROOT%\server\avtr-1-win\artifacts\main\renderer_runtime_artifacts_cc\decoder_b5_fp16_pinned.engine" goto :try_avtr1_wsl
if not exist "%NORA_ROOT%\venv\Scripts\python.exe" goto :no_avtr1
if not exist "%NORA_ROOT%\server\avtr1_optimized_bridge\server.py" goto :no_avtr1
echo [Nora] Starting optimized AVTR-1 bridge (8800)...
call "%~dp0start_avtr1_optimized.cmd"
set "AVTR1_OPTIMIZED_RC=%ERRORLEVEL%"
if not "%AVTR1_OPTIMIZED_RC%"=="0" echo [Nora] WARNING: optimized AVTR-1 bridge did not start (exit %AVTR1_OPTIMIZED_RC%).
goto :after_avtr1
:start_avtr1_win
if not exist "%NORA_ROOT%\venv\Scripts\python.exe" goto :no_avtr1
if not exist "%NORA_ROOT%\server\avtr1_bridge\server.py" goto :no_avtr1
echo [Nora] Starting native AVTR-1 bridge (8799)...
call "%~dp0start_avtr1_win.cmd"
set "AVTR1_WIN_RC=%ERRORLEVEL%"
if not "%AVTR1_WIN_RC%"=="0" echo [Nora] WARNING: native AVTR-1 bridge did not start (exit %AVTR1_WIN_RC%).
goto :after_avtr1
:try_avtr1_wsl
if not exist "%NORA_ROOT%\server\avtr-1\.tools\bin\pixi" goto :no_avtr1
if not exist "%NORA_ROOT%\server\avtr1_bridge\server.py" goto :no_avtr1
echo [Nora] Starting AVTR-1 bridge in WSL2 (8798)...
call "%~dp0start_wsl.cmd"
set "BRIDGE_RC=%ERRORLEVEL%"
if not "%BRIDGE_RC%"=="0" echo [Nora] WARNING: AVTR-1 WSL bridge did not start (exit %BRIDGE_RC%).
goto :after_avtr1
:no_avtr1
echo [Nora] AVTR-1 not installed - skipping bridge.
:after_avtr1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0wait_ready.ps1"
if errorlevel 1 exit /b %ERRORLEVEL%
if not "%BRIDGE_RC%"=="0" exit /b %BRIDGE_RC%
if not "%AVTR1_WIN_RC%"=="0" exit /b %AVTR1_WIN_RC%
if not "%AVTR1_OPTIMIZED_RC%"=="0" exit /b %AVTR1_OPTIMIZED_RC%
endlocal
