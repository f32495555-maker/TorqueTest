@echo off
setlocal
cd /d "%~dp0\.."

where py >nul 2>nul
if errorlevel 1 goto :python_missing

if not exist wheels mkdir wheels
del /q wheels\READY >nul 2>nul
py -3.12 -m pip download --only-binary=:all: --dest wheels -r requirements.txt
if errorlevel 1 goto :download_failed

echo ready>wheels\READY
echo Offline packages are ready in the wheels directory.
pause
endlocal
exit /b 0

:python_missing
echo ERROR: Install 64-bit Python 3.12 first.
pause
exit /b 1

:download_failed
echo ERROR: Failed to download one or more packages.
pause
exit /b 1
