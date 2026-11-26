@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/2] 创建 Python 虚拟环境...
python -m venv .venv
if errorlevel 1 (
  echo.
  echo 找不到 Python。请先从 https://www.python.org/downloads/ 安装 Python 3.11 或更新版本，
  echo 安装时勾选 "Add python.exe to PATH"，然后重新运行 setup.bat。
  pause
  exit /b 1
)
echo [2/2] 安装依赖...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo 安装失败，请检查网络后重试。
  pause
  exit /b 1
)
echo.
echo 安装完成！下一步：双击 login.bat 扫码登录小红书小号。
pause
