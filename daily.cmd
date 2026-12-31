@echo off
setlocal
set "OFFERRADAR_HOME=%~dp0"
set "OFFERRADAR_HOME=%OFFERRADAR_HOME:~0,-1%"
set "LOGDIR=%~dp0logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd"') do set "TODAY=%%i"
set "LOG=%LOGDIR%\daily-%TODAY%.log"
echo [%DATE% %TIME%] scan >> "%LOG%"
"%~dp0.venv\Scripts\offerradar.exe" scan --fresh --limit 200 --show 0 >> "%LOG%" 2>&1
echo [%DATE% %TIME%] remind >> "%LOG%"
"%~dp0.venv\Scripts\offerradar.exe" remind --days 60 --ics "%~dp0deadlines.ics" >> "%LOG%" 2>&1
echo [%DATE% %TIME%] done >> "%LOG%"
