@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0\.."

where py >nul 2>nul
if errorlevel 1 (
  echo 请先安装64位Python 3.12。
  pause
  exit /b 1
)

if not exist wheels mkdir wheels
del /q wheels\READY >nul 2>nul
py -3.12 -m pip download --only-binary=:all: --dest wheels -r requirements.txt
if errorlevel 1 (
  echo 下载失败，wheels目录尚未准备完成。
  pause
  exit /b 1
)
echo ready>wheels\READY
echo 离线依赖已经保存到wheels目录。复制整个项目后可在无网络电脑安装。
pause
endlocal
