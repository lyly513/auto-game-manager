"""雷电模拟器启停辅助：供调度器作为前置/收尾命令调用。

用法:
    python scripts/emulator.py start   # 若未运行则启动并等到 Android 完全开机
    python scripts/emulator.py stop    # 若本次是由 start 启动的，则关闭
    python scripts/emulator.py status

退出码: 0 成功（含"本来就在运行"）, 1 失败
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

LD_DIR = Path(os.environ.get("LDPLAYER_DIR") or r"D:\game\leidian\LDPlayer14")
ADB = LD_DIR / "adb.exe"
CONSOLE = LD_DIR / "ldconsole.exe"
INDEX = 0
BOOT_TIMEOUT = 240
MARKER = Path(__file__).resolve().parent.parent / "data" / ".emulator_started_by_us"


def log(msg: str) -> None:
    print(f"[emulator] {msg}", flush=True)


def _run(cmd: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def adb(*args: str, timeout: int = 20) -> subprocess.CompletedProcess:
    return _run([str(ADB), *args], timeout=timeout)


def device_serial() -> str | None:
    out = adb("devices").stdout or ""
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    return None


def boot_completed(serial: str) -> bool:
    try:
        r = adb("-s", serial, "shell", "getprop", "sys.boot_completed", timeout=10)
    except subprocess.TimeoutExpired:
        return False
    return (r.stdout or "").strip() == "1"


def wait_ready(timeout: int = BOOT_TIMEOUT) -> bool:
    deadline = time.monotonic() + timeout
    last_note = 0.0
    while time.monotonic() < deadline:
        serial = device_serial()
        if serial and boot_completed(serial):
            elapsed = int(timeout - (deadline - time.monotonic()))
            log(f"设备就绪: {serial}（{elapsed}s）")
            return True
        now = time.monotonic()
        if now - last_note >= 15:
            log("等待模拟器开机..." if not serial else "等待系统启动完成...")
            last_note = now
        time.sleep(3)
    return False


def cmd_start() -> int:
    if not ADB.exists() or not CONSOLE.exists():
        log(f"未找到雷电工具: {LD_DIR}")
        return 1

    serial = device_serial()
    if serial and boot_completed(serial):
        log(f"模拟器已在运行: {serial}，无需启动")
        if MARKER.exists():
            MARKER.unlink()
        return 0

    if not serial:
        log(f"启动实例 {INDEX}（ldconsole launch）")
        r = _run([str(CONSOLE), "launch", "--index", str(INDEX)], timeout=60)
        if r.returncode != 0:
            log(f"启动命令失败: {r.stdout} {r.stderr}")
            return 1
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_text(str(time.time()), encoding="utf-8")

    if wait_ready():
        return 0
    log(f"超时 {BOOT_TIMEOUT}s 仍未就绪")
    return 1


def cmd_stop() -> int:
    if not MARKER.exists():
        log("本次未由调度器启动模拟器，保持运行")
        return 0
    log(f"关闭实例 {INDEX}")
    r = _run([str(CONSOLE), "quit", "--index", str(INDEX)], timeout=60)
    if r.returncode != 0:
        log(f"关闭失败: {r.stdout} {r.stderr}")
        return 1
    MARKER.unlink(missing_ok=True)
    return 0


def cmd_status() -> int:
    serial = device_serial()
    if not serial:
        log("未连接")
        return 1
    log(f"已连接 {serial}，开机完成={boot_completed(serial)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "stop", "status"])
    parser.add_argument("--timeout", type=int, default=BOOT_TIMEOUT)
    args = parser.parse_args()

    if args.action == "start":
        return cmd_start()
    if args.action == "stop":
        return cmd_stop()
    return cmd_status()


if __name__ == "__main__":
    raise SystemExit(main())
