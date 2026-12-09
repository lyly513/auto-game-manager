@echo off
chcp 65001 >nul
setlocal
set "URL=http://127.0.0.1:8765"
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "CURL=%SystemRoot%\System32\curl.exe"
set "WAIT=%SystemRoot%\System32\timeout.exe"

echo.
echo  游戏自动化调度器
echo  ----------------------------------------
echo [1/3] 检查调度服务是否在运行...
"%CURL%" -s -m 2 -o nul "%URL%/api/health" 2>nul
if not errorlevel 1 (
  echo       服务正常
  goto open
)

echo       未运行，正在启动...
echo [2/3] 通过计划任务拉起服务...
schtasks /Query /TN "AutoGameScheduler" >nul 2>&1
if errorlevel 1 (
  echo.
  echo   [错误] 计划任务未安装
  echo   请右键以管理员身份运行 install_task.bat
  echo.
  pause
  exit /b 1
)

schtasks /Run /TN "AutoGameScheduler" >nul 2>&1

set /a n=0
:wait
set /a n+=1
if %n% GTR 30 goto fail
"%WAIT%" /t 1 /nobreak >nul
"%CURL%" -s -m 1 -o nul "%URL%/api/health" 2>nul
if not errorlevel 1 (
  echo       服务已就绪
  goto open
)
goto wait

:fail
echo.
echo   [错误] 启动超时（30 秒）
echo   请查看 E:\projects\app\auto-game\data\service.log
echo.
pause
exit /b 1

:open
echo [3/3] 打开界面 %URL%
if not exist "%CHROME%" goto open_default
echo       正在调用 Chrome...
"%CHROME%" "%URL%" >nul 2>&1
if not errorlevel 1 goto opened
echo       默认配置被占用，改用独立窗口打开...
start "" "%CHROME%" --user-data-dir="%LOCALAPPDATA%\AutoGameUI" --new-window "%URL%"
goto opened

:open_default
echo       正在调用默认浏览器...
explorer.exe "%URL%"

:opened
echo.
echo  已发送打开指令。若浏览器仍没有弹出，请手动打开 Chrome
echo  在地址栏输入：127.0.0.1:8765
echo.
"%WAIT%" /t 3 /nobreak >nul
exit /b 0
