@echo off
setlocal
net session >nul 2>&1
if %errorlevel% neq 0 (
  echo Requesting administrator rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

netsh advfirewall firewall delete rule name="Nora Avatar HTTP" >nul 2>&1
netsh advfirewall firewall delete rule name="Nora Avatar HTTPS" >nul 2>&1
netsh advfirewall firewall add rule name="Nora Avatar HTTP" dir=in action=allow protocol=TCP localport=8765 profile=any
netsh advfirewall firewall add rule name="Nora Avatar HTTPS" dir=in action=allow protocol=TCP localport=8443 profile=any

echo.
netsh advfirewall firewall show rule name="Nora Avatar HTTP"
netsh advfirewall firewall show rule name="Nora Avatar HTTPS"
echo.
echo Done. The server is now reachable on the local network.
pause
