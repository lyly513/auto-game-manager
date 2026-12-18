@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo  正在停止 auto-game-manager 调度服务...

powershell -NoProfile -ExecutionPolicy Bypass -Command "$root = '%~dp0'; $killed = @(); $pidFile = Join-Path $root 'data\service.pid'; if (Test-Path -LiteralPath $pidFile) { $raw = (Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1); $procId = 0; if ([int]::TryParse((($raw + '') -replace '\s', ''), [ref]$procId)) { $p = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $procId) -ErrorAction SilentlyContinue; if ($p -and $p.CommandLine -like ('*' + $root + '*') -and $p.CommandLine -like '*app\serve.py*') { Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue; $killed += $procId } } }; Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*.exe' -and $_.CommandLine -like '*app\serve.py*' -and (($_.CommandLine -like ('*' + $root + '*')) -or ($_.ExecutablePath -like ($root + '*'))) } | ForEach-Object { if ($killed -notcontains $_.ProcessId) { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $killed += $_.ProcessId } }; if ($killed.Count -gt 0) { Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue; Write-Output ('  已停止 PID: ' + ($killed -join ', ')) } else { Write-Output '  未发现正在运行的服务（可能已停止）' }"
if errorlevel 1 (
  echo  [提示] 停止命令执行异常，可在任务管理器中结束 pythonw.exe 后重试。
)

"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" (
  if exist "%~dp0scripts\preflight.py" (
    "%PY%" "%~dp0scripts\preflight.py" --probe >nul 2>nul
    if not errorlevel 1 echo  [提示] 服务仍在运行或仍在退出中，请稍等几秒后再试一次 停止.bat。
  )
)
"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
exit /b 0
