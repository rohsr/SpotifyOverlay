@echo off
setlocal
cd /d "%~dp0"
title Spotify Overlay setup
echo.
echo   Spotify Overlay setup
echo   =====================
echo.

set "PY="
call :trycmd "py -3"
if not defined PY call :trycmd "python"
if not defined PY call :trypath "%USERPROFILE%\anaconda3\python.exe"
if not defined PY call :trypath "%USERPROFILE%\miniconda3\python.exe"
if not defined PY call :trypath "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :trypath "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY call :trypath "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY (
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
  echo then run install.bat again.
  echo.
  pause
  exit /b 1
)
echo Using Python: %PY%
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Creating a private Python environment in .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Could not create the environment.
    pause
    exit /b 1
  )
)

echo Installing packages, this takes a minute ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Installing packages failed. Check your internet connection and try again.
  pause
  exit /b 1
)

echo.
choice /c YN /m "Create a desktop shortcut"
if errorlevel 2 goto :noshortcut
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Spotify Overlay.lnk'); $s.TargetPath='%~dp0.venv\Scripts\pythonw.exe'; $s.Arguments='\"%~dp0run.pyw\"'; $s.WorkingDirectory='%~dp0'; $s.Description='Spotify Overlay'; $s.Save()"
:noshortcut

echo.
echo Done. Starting Spotify Overlay (look for the green icon near the clock) ...
start "" ".venv\Scripts\pythonw.exe" "%~dp0run.pyw"
timeout /t 3 >nul
exit /b 0

:trycmd
%~1 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=%~1"
exit /b 0

:trypath
if not exist "%~1" exit /b 0
"%~1" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set PY="%~1"
exit /b 0
