# 注册「游戏自动化调度器」计划任务：开机登录即启动、以最高权限运行、无窗口
# 需要以管理员身份执行，由 install_task.bat 自动提权调用
param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$taskName = 'AutoGameScheduler'
$logFile = Join-Path $root 'install_task.log'
try { Start-Transcript -Path $logFile -Append -Force | Out-Null } catch { }

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin -and -not $Remove) {
    Write-Host ''
    Write-Host '需要管理员权限。请关闭本窗口，右键 install_task.bat 选择「以管理员身份运行」。' -ForegroundColor Red
    try { Stop-Transcript | Out-Null } catch { }
    exit 1
}

if ($Remove) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "已删除计划任务: $taskName" -ForegroundColor Yellow
    return
}

$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
$serve = Join-Path $root 'app\serve.py'
if (-not (Test-Path $pythonw)) { throw "未找到 $pythonw，请先在项目根目录执行 uv sync" }
if (-not (Test-Path $serve)) { throw "未找到 $serve" }

# 已存在同名任务时先停掉，避免旧实例占端口
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
}

# 清理可能残留的旧实例（手动 run.bat 或上次测试起的服务），避免占端口
Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and ($_.CommandLine -like '*app\serve.py*' -or $_.CommandLine -like '*app.main:app*') } |
    ForEach-Object {
        Write-Host ("停止旧实例 PID " + $_.ProcessId) -ForegroundColor DarkYellow
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
Start-Sleep -Seconds 1

$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('"' + $serve + '"') -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest

Register-ScheduledTask -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description '游戏自动化调度器：登录后自动启动，以最高权限运行，供 BetterGI / MAA / OneDragon 定时执行' `
    -Force -ErrorAction Stop | Out-Null

$info = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if (-not $info) {
    Write-Host '注册失败：系统未找到刚创建的任务，请确认以管理员身份运行。' -ForegroundColor Red
    try { Stop-Transcript | Out-Null } catch { }
    exit 1
}

Start-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3

$info = Get-ScheduledTask -TaskName $taskName
$run = Get-ScheduledTaskInfo -TaskName $taskName
Write-Host ''
Write-Host "任务已注册: $taskName" -ForegroundColor Green
Write-Host ("  状态: " + $info.State + " | 上次结果: " + $run.LastTaskResult + " | 运行级别: " + $info.Principal.RunLevel)
Write-Host ("  命令: " + $pythonw + " `"$serve`"")
Write-Host ''
Write-Host '完成。重启或重新登录后会自动启动；也可随时在任务计划程序中手动运行本任务。' -ForegroundColor Green
try { Stop-Transcript | Out-Null } catch { }
