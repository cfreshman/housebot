@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: Check agent guides ^<operator-guide-list.json^>
  goto finish
)
node.exe server.mjs --start
if errorlevel 1 goto finish
node.exe agent-guides.mjs --config "%~1"
:finish
pause
