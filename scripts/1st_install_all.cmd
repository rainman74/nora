@echo off
setlocal EnableExtensions

for %%I in ("%~dp0..") do set "ROOT=%%~fI"
set "DRY_RUN=0"
set "INSTALL_AVTR=0"
set "INSTALL_AVTR_WIN=0"
if /I "%~1"=="--help" goto :usage
if /I "%~1"=="-h" goto :usage
if /I "%~2"=="--help" goto :usage
if /I "%~2"=="-h" goto :usage
if /I "%~1"=="--dry-run" set "DRY_RUN=1"
if /I "%~1"=="-n" set "DRY_RUN=1"
if /I "%~1"=="avtr1" set "INSTALL_AVTR=1"
if /I "%~1"=="avtr-1" set "INSTALL_AVTR=1"
if /I "%~2"=="avtr1" set "INSTALL_AVTR=1"
if /I "%~2"=="avtr-1" set "INSTALL_AVTR=1"
if /I "%~1"=="avtr1-win" set "INSTALL_AVTR_WIN=1"
if /I "%~1"=="avtr-1-win" set "INSTALL_AVTR_WIN=1"
if /I "%~2"=="avtr1-win" set "INSTALL_AVTR_WIN=1"
if /I "%~2"=="avtr-1-win" set "INSTALL_AVTR_WIN=1"
if /I "%~2"=="--dry-run" set "DRY_RUN=1"
if /I "%~2"=="-n" set "DRY_RUN=1"

if "%DRY_RUN%"=="1" (
  echo [Nora] DRY RUN - no installer, certificate import or firewall change will run.
) else (
  echo [Nora] First installation starts...
  echo [Nora] Keep the console open. Windows may ask for confirmation or administrator rights.
)

if "%DRY_RUN%"=="1" goto :dry_steps

if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"

if exist "%ROOT%\.git" (
  echo [Nora] 1/6 Git LFS install and pull...
  git -C "%ROOT%" lfs install
  if errorlevel 1 goto :fail
  git -C "%ROOT%" lfs pull
  if errorlevel 1 goto :fail
) else (
  echo [Nora] 1/6 No .git directory found - skipping Git LFS pull.
)

echo [Nora] 2/6 Runtime, CUDA DLLs and certificates: install_env.cmd...
call "%~dp0install_env.cmd"
if errorlevel 1 goto :fail

echo [Nora] 3/6 Models and TensorRT caches: install_models.cmd...
call "%~dp0install_models.cmd"
if errorlevel 1 goto :fail

echo [Nora] 4/6 Import local CA: trust_ca.cmd...
call "%~dp0trust_ca.cmd"
if errorlevel 1 goto :fail

echo [Nora] 5/6 Firewall rules: open_firewall.cmd...
call "%~dp0open_firewall.cmd"
if errorlevel 1 goto :fail

if "%INSTALL_AVTR%"=="1" (
  echo [Nora] Optional: AVTR-1 in WSL2 Ubuntu installieren...
  call "%~dp0install_avtr1_wsl.cmd"
  if errorlevel 1 goto :fail
)
if "%INSTALL_AVTR_WIN%"=="1" (
  echo [Nora] Optional: native AVTR-1 Windows runtime installieren...
  call "%~dp0install_avtr1_win.cmd"
  if errorlevel 1 goto :fail
)

goto :checks

:dry_steps
echo [dry-run] 1/6 Git LFS: git lfs install and git lfs pull
echo [dry-run] 2/6 Runtime, CUDA DLLs and certificates: scripts\install_env.cmd
echo [dry-run] 3/6 Models, source trees and TensorRT caches: scripts\install_models.cmd
echo [dry-run] 4/6 Import the local CA: scripts\trust_ca.cmd
echo [dry-run] 5/6 LAN firewall rules: scripts\open_firewall.cmd
if "%INSTALL_AVTR%"=="1" echo [dry-run] Optional: scripts\install_avtr1_wsl.cmd (WSL2/Ubuntu, AVTR-1)
if "%INSTALL_AVTR_WIN%"=="1" echo [dry-run] Optional: scripts\install_avtr1_win.cmd (native Windows, AVTR-1-win sm86)
echo [dry-run] 6/6 Read-only checks and the start command

:checks
if not exist "%ROOT%\certs\ca.crt" echo [Nora] WARNING: certs\ca.crt is missing - install_env.cmd must create the certificates.
if not exist "%ROOT%\certs\server.crt" echo [Nora] WARNING: certs\server.crt is missing - install_env.cmd must create the certificates.
where ffmpeg.exe >nul 2>nul
if errorlevel 1 echo [Nora] WARNING: ffmpeg.exe is not in PATH.
if not exist "%ROOT%\server\whisper\whisper-server.exe" echo [Nora] WARNING: server\whisper\whisper-server.exe is missing - run git lfs pull.
if not exist "%ROOT%\models\whisper\ggml-silero-v6.2.0.bin" echo [Nora] WARNING: models\whisper is incomplete; install_models.cmd must download it.

if "%DRY_RUN%"=="1" (
  echo [Nora] DRY RUN complete - nothing was installed or changed.
  exit /b 0
)

echo [Nora] First installation complete. Start with scripts\start_all.cmd.
exit /b 0

:fail
echo [Nora] First installation aborted with error %ERRORLEVEL%.
exit /b %ERRORLEVEL%

:usage
echo Usage: scripts\1st_install_all.cmd [options] [avtr1 ^| avtr1-win]
echo.
echo   (no argument)     normal local Nora first installation
echo   avtr1             additionally install the optional AVTR-1 WSL2 runtime
echo   avtr1-win         additionally prepare the native Windows AVTR-1 runtime (main engine)
echo   --dry-run, -n     print the steps and change nothing
echo   --help, -h        show this help
echo.
echo Optional AVTR-1 prerequisites:
echo   - WSL2 with Ubuntu 24.04.x LTS (validated: Ubuntu 24.04.3 LTS)
echo   - NVIDIA GPU passthrough into WSL
echo   - sources, models and engines come from the Nora repository via Git LFS
echo   - no HuggingFace token, HF access or GitHub clone is needed
echo   - see AVTR1_INSTALL.md for the complete validated guide
echo.
echo Native AVTR-1-win (main engine) prerequisites:
echo   - Windows x64 with NVIDIA GPU, Git LFS and the shared Nora venv
echo   - uses the sm86 engine bundle by default; AMPERE_PLUS is optional for RTX 40/50
echo   - see AVTR1_INSTALL.md for details
exit /b 0
