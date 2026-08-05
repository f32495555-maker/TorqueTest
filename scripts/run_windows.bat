@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0\.."

echo [1/4] 检查Python虚拟环境...
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul
  if errorlevel 1 (
    echo.
    echo 错误：没有找到Python启动器。
    echo 请先安装64位Python 3.12，并在安装时勾选“Add Python to PATH”。
    echo 下载地址：https://www.python.org/downloads/windows/
    pause
    exit /b 1
  )

  py -3.12 -c "import sys" >nul 2>nul
  if errorlevel 1 (
    echo 未检测到Python 3.12，尝试使用电脑上的其他Python 3版本...
    py -3 -m venv .venv
  ) else (
    py -3.12 -m venv .venv
  )
  if errorlevel 1 (
    echo 错误：创建虚拟环境失败。
    pause
    exit /b 1
  )
)

echo [2/4] 检查PySide6和项目依赖...
.venv\Scripts\python.exe -c "import PySide6, serial, sqlalchemy, pymysql, docx, openpyxl" >nul 2>nul
if errorlevel 1 (
  echo 首次运行需要安装依赖，请稍候...
  .venv\Scripts\python.exe -m pip install --upgrade pip
  if exist "wheels\READY" (
    echo 使用项目内的离线依赖包安装...
    .venv\Scripts\python.exe -m pip install --no-index --find-links wheels -r requirements.txt
  ) else (
    echo 从互联网下载依赖包...
    .venv\Scripts\python.exe -m pip install -r requirements.txt
  )
  if errorlevel 1 (
    echo.
    echo 错误：依赖安装失败，请检查网络、代理或杀毒软件，然后重新运行本文件。
    pause
    exit /b 1
  )
)

echo [3/4] 检查配置文件...
if not exist "config.toml" copy "config.example.toml" "config.toml" >nul

echo [4/4] 启动扭力计测试工具...
.venv\Scripts\python.exe -m torque_test.main
if errorlevel 1 (
  echo.
  echo 程序异常退出，请把上面的完整错误信息发给开发人员。
  pause
  exit /b 1
)
endlocal
