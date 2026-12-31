@echo off
set "JOBRADAR_HOME=%~dp0data"
"%~dp0.venv\Scripts\jobradar.exe" update --no-index %*
pause
