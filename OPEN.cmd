@echo off
setlocal
cd /d "%~dp0"
docker compose up --build
if errorlevel 1 pause
