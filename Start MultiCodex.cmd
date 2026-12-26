@echo off
setlocal
cd /d "%~dp0"
if not exist dist\index.html (
  if not exist node_modules call npm ci
  if errorlevel 1 goto fail
  call npm run build
  if errorlevel 1 goto fail
)
start "" pyw -3.13 -B server.py --open
exit /b 0
:fail
echo MultiCodex build failed.
pause
exit /b 1
