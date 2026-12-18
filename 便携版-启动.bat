@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "URL=http://127.0.0.1:8765"
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
set "SERVE=%~dp0app\serve.py"
set "CURL=%SystemRoot%\System32\curl.exe"
set "WAIT=%SystemRoot%\System32\timeout.exe"

echo.
echo  auto-game-manager 便携版
echo  ----------------------------------------
echo  安装目录: %~dp0

if not exist "%PYW%" (
  echo  [错误] 缺少内置运行时 .venv\Scripts\pythonw.exe
  echo  请确认压缩包解压完整，不要只解压部分文件
  pause
  exit /b 1
)

echo [1/3] 检查调度服务...
"%CURL%" -s -m 2 -o nul "%URL%/api/health" 2>nul
if not errorlevel 1 (
  echo        服务已在运行
  goto open
)

echo        未运行，正在后台启动...
start "" "%PYW%" "%SERVE%"

set /a n=0
:wait
set /a n+=1
if %n% GTR 30 goto fail
"%WAIT%" /t 1 /nobreak >nul
"%CURL%" -s -m 1 -o nul "%URL%/api/health" 2>nul
if not errorlevel 1 (
  echo        服务已就绪
  goto open
)
goto wait

:fail
echo  [错误] 启动超时（30 秒）
echo  请查看 data\service.log
pause
exit /b 1

:open
echo [2/3] 打开界面 %URL%
start "" "%URL%"

echo [3/3] 完成
echo.
echo  关闭服务请双击 停止.bat
"%WAIT%" /t 2 /nobreak >nul
exit /b 0
