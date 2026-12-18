"""Headless launcher: no console window, output redirected to data/service.log.

Used by the Windows scheduled task so the scheduler runs elevated at logon
without flashing a console window.
"""
from __future__ import annotations

import os
import socket
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(parents=True, exist_ok=True)
LOG = DATA / "service.log"
PID_FILE = DATA / "service.pid"

HOST = "127.0.0.1"


def _port() -> int:
    raw = os.environ.get("AGM_PORT", "8765").strip()
    try:
        port = int(raw)
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    return 8765


PORT = _port()


def _rotate() -> None:
    try:
        if LOG.exists() and LOG.stat().st_size > 2_000_000:
            backup = LOG.with_name("service.log.1")
            if backup.exists():
                backup.unlink()
            LOG.rename(backup)
    except OSError:
        pass


def _port_busy() -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((HOST, PORT)) == 0


def _write_pid() -> None:
    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def _clear_pid() -> None:
    try:
        if PID_FILE.exists() and PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
            PID_FILE.unlink()
    except OSError:
        pass


def main() -> int:
    _rotate()
    log = open(LOG, "a", encoding="utf-8", buffering=1)
    sys.stdout = log
    sys.stderr = log

    if _port_busy():
        print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 端口 {PORT} 已被占用，本实例退出")
        return 0

    _write_pid()
    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 启动调度服务 http://{HOST}:{PORT} "
          f"(PID {os.getpid()}, Python {sys.version.split()[0]}, {ROOT})")
    try:
        import uvicorn
    except Exception:  # noqa: BLE001
        print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 导入 uvicorn 失败，无法启动")
        import traceback
        traceback.print_exc()
        _clear_pid()
        return 1

    try:
        uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="info", access_log=False)
    finally:
        print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 服务退出")
        _clear_pid()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
