@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not defined AGM_PORT set "AGM_PORT=8765"
set "URL=http://127.0.0.1:%AGM_PORT%"
set "PY=%~dp0.venv\Scripts\python.exe"
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
set "SERVE=%~dp0app\serve.py"
set "PREFLIGHT=%~dp0scripts\preflight.py"

echo.
echo  auto-game-manager 源码版
echo  ----------------------------------------
echo  目录: %~dp0
echo  界面地址: %URL%

if not exist "%PY%" (
  echo  [错误] 缺少 .venv\Scripts\python.exe
  echo  请先在项目目录运行: uv sync
  goto fail_pause
)
if not exist "%PYW%" (
  echo  [错误] 缺少 .venv\Scripts\pythonw.exe，请重新运行: uv sync
  goto fail_pause
)
if not exist "%SERVE%" (
  echo  [错误] 缺少 app\serve.py，请确认在完整仓库目录中运行。
  goto fail_pause
)
if not exist "%PREFLIGHT%" (
  echo  [错误] 缺少 scripts\preflight.py，请确认在完整仓库目录中运行。
  goto fail_pause
)

echo [1/4] 环境自检与依赖检查...
"%PY%" "%PREFLIGHT%"
set "RC=%ERRORLEVEL%"
if "%RC%"=="3" (
  echo        服务已在运行，直接打开界面
  goto open
)
if "%RC%"=="10" (
  echo  [错误] 环境自检未通过，请根据上面的提示处理后重新运行。
  goto fail_pause
)
if not "%RC%"=="0" (
  echo  [错误] Python 无法正常运行（退出码 %RC%）
  echo  请确认 .venv 完整，必要时删除 .venv 后重新执行: uv sync
  goto fail_pause
)

echo [2/4] 后台启动调度服务...
start "" "%PYW%" "%SERVE%"

echo [3/4] 等待服务就绪...
set /a n=0
:wait
set /a n+=1
if %n% GTR 30 goto start_fail
"%PY%" "%PREFLIGHT%" --probe
if not errorlevel 1 (
  echo        服务已就绪
  goto open
)
"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
goto wait

:start_fail
echo  [错误] 服务启动超时（30 秒）
"%PY%" "%PREFLIGHT%" --report
goto fail_pause

:open
echo [4/4] 界面地址 %URL%
if not defined AGM_NO_BROWSER start "" "%URL%"
echo.
echo  关闭服务请双击 停止.bat
"%SystemRoot%\System32\ping.exe" -n 3 127.0.0.1 >nul
exit /b 0

:fail_pause
echo.
pause
exit /b 1
