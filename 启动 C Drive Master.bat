@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if exist "%~dp0CDriveMaster.exe" (
  start "" "%~dp0CDriveMaster.exe"
  exit /b 0
)
where py >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 CDriveMaster.exe 或 Python Launcher。请运行安装包或按源码方式安装。
  pause
  exit /b 1
)
py -3.11 -m cdrivemaster --gui
if errorlevel 1 pause
endlocal
