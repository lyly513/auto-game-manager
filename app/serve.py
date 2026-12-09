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

HOST = "127.0.0.1"
PORT = 8765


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


def main() -> int:
    _rotate()
    log = open(LOG, "a", encoding="utf-8", buffering=1)
    sys.stdout = log
    sys.stderr = log

    if _port_busy():
        print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 端口 {PORT} 已被占用，本实例退出")
        return 0

    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 启动调度服务 http://{HOST}:{PORT}")
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="info", access_log=False)
    print(f"[serve] {datetime.now():%Y-%m-%d %H:%M:%S} 服务退出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
