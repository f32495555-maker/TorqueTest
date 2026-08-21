@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul

if exist ".venv\Scripts\python.exe" goto run
echo Python environment was not found. Please run start_windows.bat first.
pause
exit /b 1

:run
".venv\Scripts\python.exe" serial_diagnostic.py %*
echo.
pause
endlocal
