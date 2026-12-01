@echo off
setlocal
cd /d "%~dp0"
py -3 packaging\build_windows.py
if errorlevel 1 (
  echo.
  echo Build failed. Use the Visual Studio x64 Native Tools Command Prompt with Python 3.10+ and NSIS 3 installed.
  pause
  exit /b 1
)
echo.
echo Installer is ready in the dist folder.
pause
