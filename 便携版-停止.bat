@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo  正在停止 auto-game-manager 调度服务...

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*.exe' -and $_.CommandLine -like '*app\serve.py*' -and $_.CommandLine -like '%~dp0*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
if errorlevel 1 (
  echo  [提示] 停止失败或没有匹配的进程
) else (
  echo  完成
)

"%SystemRoot%\System32\timeout.exe" /t 2 /nobreak >nul
exit /b 0
