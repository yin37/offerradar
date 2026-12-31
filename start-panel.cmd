@echo off
set "OFFERRADAR_HOME=%~dp0"
set "OFFERRADAR_HOME=%OFFERRADAR_HOME:~0,-1%"
"%~dp0.venv\Scripts\offerradar.exe" web --port 8765 --open
pause
