@echo off
setlocal
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" call scripts\run_windows.bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\pyinstaller.exe ^
  --noconfirm ^
  --clean ^
  --windowed ^
  --name TorqueTest ^
  --add-data "templates;templates" ^
  --add-data "config.example.toml;." ^
  --add-data "torque_test\assets;torque_test\assets" ^
  launcher.py
echo.
echo 构建完成：dist\TorqueTest\TorqueTest.exe
endlocal
