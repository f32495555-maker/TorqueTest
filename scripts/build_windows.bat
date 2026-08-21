@echo off
setlocal
cd /d "%~dp0\.."

if not exist ".venv\Scripts\python.exe" call scripts\run_windows.bat
if not exist ".venv\Scripts\python.exe" goto :failed

.venv\Scripts\python.exe -m pip install pyinstaller
if errorlevel 1 goto :failed

.venv\Scripts\pyinstaller.exe ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --name TorqueTest ^
  --icon "torque_test\assets\torque.ico" ^
  --hidden-import pymysql ^
  --hidden-import sqlalchemy.dialects.mysql.pymysql ^
  --add-data "templates;templates" ^
  --add-data "config.example.toml;." ^
  --add-data "torque_test\assets;torque_test\assets" ^
  launcher.py
if errorlevel 1 goto :failed

echo Build completed: dist\TorqueTest\TorqueTest.exe
pause
endlocal
exit /b 0

:failed
echo ERROR: Windows build failed. Review the output above.
pause
exit /b 1
