@echo off
setlocal
cd /d "%~dp0"

echo Stopping PrismBI...
docker compose stop
if errorlevel 1 (
    echo.
    echo Could not stop PrismBI. Is Docker Desktop running?
    pause
    exit /b 1
)

echo.
echo PrismBI is stopped. Your data is kept. Run start.bat to start it again.
pause
