@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if exist "%~dp0CleanupCenter\CDriveMaster-CleanupCenter.exe" (
  start "" "%~dp0CleanupCenter\CDriveMaster-CleanupCenter.exe"
  exit /b 0
)
if exist "%~dp0CDriveMaster-CleanupCenter.exe" (
  start "" "%~dp0CDriveMaster-CleanupCenter.exe"
  exit /b 0
)
where py >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到独立程序或 Python Launcher。
  pause
  exit /b 1
)
py -3 -m cdrivemaster.cleaner_center
if errorlevel 1 pause
endlocal
