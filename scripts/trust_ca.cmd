@echo off
setlocal
echo Importing the certificate. Windows may ask for confirmation.
certutil -addstore -f -user root "%~dp0..\certs\ca.crt"
echo.
echo Check with:  certutil -store -user root | findstr /i Nora
pause
