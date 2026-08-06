@echo off
setlocal
cd /d "%~dp0\.."

echo [1/4] Checking Python virtual environment...
if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo Existing .venv is invalid and will be recreated...
    rmdir /s /q ".venv"
  )
)
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul
  if errorlevel 1 goto :python_missing

  py -3.12 -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo Python 3.12 was not found. Trying another Python 3 version...
    py -3 -m venv .venv
  ) else (
    py -3.12 -m venv .venv
  )
  if errorlevel 1 goto :venv_failed
)

echo [2/4] Checking application dependencies...
.venv\Scripts\python.exe -c "import PySide6, serial, sqlalchemy, pymysql, docx, openpyxl" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies. Please wait...
  .venv\Scripts\python.exe -m pip install --upgrade pip
  if errorlevel 1 goto :dependency_failed

  if exist "wheels\READY" (
    echo Installing from the local wheels directory...
    .venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt
  ) else (
    echo Downloading dependencies from the Internet...
    .venv\Scripts\python.exe -m pip install -r requirements.txt
  )
  if errorlevel 1 goto :dependency_failed
)

echo [3/4] Checking configuration...
if not exist "config.toml" copy "config.example.toml" "config.toml" >nul
if not exist "config.toml" goto :config_failed

echo [4/4] Starting TorqueTest...
.venv\Scripts\python.exe -m torque_test.main
if errorlevel 1 goto :application_failed
goto :success

:python_missing
echo.
echo ERROR: Python Launcher was not found.
echo Install 64-bit Python 3.12 and enable Add Python to PATH.
echo https://www.python.org/downloads/windows/
pause
exit /b 1

:venv_failed
echo.
echo ERROR: Failed to create the .venv directory.
pause
exit /b 1

:dependency_failed
echo.
echo ERROR: Failed to install dependencies.
echo Check the Internet connection, proxy, antivirus, and pip error above.
pause
exit /b 1

:config_failed
echo.
echo ERROR: Failed to create config.toml.
pause
exit /b 1

:application_failed
echo.
echo ERROR: TorqueTest stopped unexpectedly.
echo Send the complete error output above to the developer.
pause
exit /b 1

:success
endlocal
exit /b 0
