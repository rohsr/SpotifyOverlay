@echo off
rem Runs with a console window and a detailed log, for troubleshooting.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "%~dp0run.pyw" --debug %*
pause
