@echo off
chcp 65001 >nul
schtasks /End /TN "AutoGameScheduler" >nul 2>&1
echo 已停止调度服务
timeout /t 2 >nul
