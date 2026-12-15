@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if exist "%PYW%" goto :launch

where uv >nul 2>nul
if errorlevel 1 goto :no_uv

echo [InkPlayer] 首次运行，正在初始化虚拟环境与依赖...
uv sync --all-extras
if errorlevel 1 goto :sync_failed
if exist "%PYW%" goto :launch

:no_uv
echo [InkPlayer] 未找到 .venv\Scripts\pythonw.exe 且系统未安装 uv。
echo 请先安装 uv 并执行 uv sync --all-extras。
pause
exit /b 1

:sync_failed
echo [InkPlayer] 依赖安装失败，请检查网络连接后重试。
pause
exit /b 1

:launch
start "" "%PYW%" -m inkplayer %*
exit /b 0
