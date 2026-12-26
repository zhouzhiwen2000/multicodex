@echo off
setlocal
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\Programs\MultiCodex\MultiCodex.exe" (
  start "" "%LOCALAPPDATA%\Programs\MultiCodex\MultiCodex.exe"
  exit /b 0
)
if not exist dist\index.html (
  if not exist node_modules call npm ci
  if errorlevel 1 goto fail
  call npm run build
  if errorlevel 1 goto fail
)
if not exist .build\venv\Scripts\pythonw.exe (
  py -3.13 -m venv .build\venv
  if errorlevel 1 goto fail
  .build\venv\Scripts\python.exe -m pip install -r desktop\requirements.txt
  if errorlevel 1 goto fail
)
start "" .build\venv\Scripts\pythonw.exe -B app.py
exit /b 0
:fail
echo MultiCodex build failed.
pause
exit /b 1
