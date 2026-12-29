@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 Python Launcher。请安装 Python 3.11 或更高版本，并启用 Python Launcher。
  pause
  exit /b 1
)

py -3.11 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [错误] 未检测到 Python 3.11。请先安装 Python 3.11 或更高版本。
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/4] 创建独立运行环境...
  py -3.11 -m venv .venv
  if errorlevel 1 (
    echo [错误] 创建虚拟环境失败。
    pause
    exit /b 1
  )
)

echo [2/4] 安装 C Drive Master...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -e .
if errorlevel 1 (
  echo [错误] 安装失败。请检查网络、Python 环境和项目文件。
  pause
  exit /b 1
)

echo [3/4] 执行只读环境预检...
".venv\Scripts\python.exe" -m cdrivemaster --self-check --root C:\ --output cdrive-self-check.json
if errorlevel 1 (
  echo [错误] 环境预检命令执行失败。
  pause
  exit /b 1
)

echo [4/4] 启动 C Drive Master...
".venv\Scripts\python.exe" -m cdrivemaster --gui
if errorlevel 1 (
  echo [错误] 程序退出异常。请保留 cdrive-self-check.json 以便排查。
  pause
  exit /b 1
)

endlocal
