@echo off
chcp 65001 >nul
setlocal
set "PS=%~dp0install_task.ps1"
if not exist "%PS%" (
  echo 找不到 install_task.ps1，请确认本文件与它放在同一目录
  pause
  exit /b 1
)
net session >nul 2>&1
if errorlevel 1 goto elevate

echo [1/2] 正在注册计划任务...
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS%"
set "RC=%errorlevel%"
echo.
if "%RC%"=="0" (
  echo [2/2] 完成。窗口会在按键后关闭
) else (
  echo [2/2] 执行失败，错误码 %RC%，请把上面的信息发给小柚
)
pause >nul
exit /b %RC%

:elevate
echo 需要管理员权限，正在请求提权，请在弹窗中点击"是"...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b 0
