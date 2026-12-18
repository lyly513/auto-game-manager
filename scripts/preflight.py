#!/usr/bin/env python
"""启动前环境自检与依赖补齐。

只依赖标准库，因此即使第三方依赖缺失也能运行。

用法：
  python scripts/preflight.py            自检；便携版缺依赖时自动补齐
  python scripts/preflight.py --no-fix   只检查，不安装任何东西
  python scripts/preflight.py --probe    只探测服务是否就绪（0 就绪 / 1 未就绪）
  python scripts/preflight.py --report   启动超时后输出诊断信息

退出码：
  0   环境正常，可以启动
  3   调度服务已在运行
  10  环境不满足（原因已打印）
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORTABLE = (ROOT / "python").is_dir()
REQUIREMENTS = ROOT / "requirements.txt"
WHEELS_DIR = ROOT / "wheels"

# (import 模块名, pip 发行包名)
REQUIRED_MODULES = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("apscheduler", "APScheduler"),
    ("psutil", "psutil"),
    ("pydantic", "pydantic"),
    ("pydantic_core", "pydantic_core"),
    ("starlette", "starlette"),
    ("anyio", "anyio"),
    ("click", "click"),
    ("h11", "h11"),
    ("idna", "idna"),
    ("tzlocal", "tzlocal"),
    ("tzdata", "tzdata"),
    ("typing_extensions", "typing-extensions"),
    ("opentelemetry", "opentelemetry-api"),
]

REQUIRED_FILES = [
    "app/__init__.py",
    "app/main.py",
    "app/serve.py",
    "app/db.py",
    "app/scheduler.py",
    "app/executor.py",
    "static/index.html",
    "scripts/emulator.py",
]


def _port() -> int:
    raw = os.environ.get("AGM_PORT", "8765").strip()
    try:
        port = int(raw)
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    return 8765


def _health(port: int, timeout: float = 1.0) -> bool:
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", "replace"))
            return data.get("ok") is True and isinstance(data.get("jobs"), int)
    except Exception:
        return False


def _port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _missing_modules() -> list[tuple[str, str, str]]:
    missing = []
    for module, dist in REQUIRED_MODULES:
        try:
            importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001
            missing.append((module, dist, f"{type(exc).__name__}: {exc}"))
    return missing


def _run_pip(args: list[str], timeout: int = 240) -> tuple[bool, str]:
    cmd = [sys.executable, "-m", "pip", *args]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    output = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
    lines = [line for line in output.splitlines() if line.strip()]
    return result.returncode == 0, " | ".join(lines[-3:])


def _pip_ready() -> bool:
    ok, _ = _run_pip(["--version"], timeout=20)
    if ok:
        return True
    print("        pip 不可用，尝试用内置 ensurepip 恢复...")
    try:
        subprocess.run(
            [sys.executable, "-m", "ensurepip", "--default-pip"],
            capture_output=True, text=True, timeout=120,
            encoding="utf-8", errors="replace",
        )
    except Exception:  # noqa: BLE001
        pass
    ok, _ = _run_pip(["--version"], timeout=20)
    return ok


def _fix_dependencies(missing: list[tuple[str, str, str]]) -> bool:
    """尝试补齐缺失依赖，成功返回 True。"""
    if not PORTABLE:
        print("        [提示] 源码环境不会自动安装依赖，请先运行: uv sync")
        return False
    if not _pip_ready():
        print("        [错误] pip 不可用且无法用 ensurepip 恢复，请重新解压压缩包")
        return False

    wheels = [p for p in WHEELS_DIR.glob("*.whl")] if WHEELS_DIR.is_dir() else []
    if REQUIREMENTS.is_file():
        install_args = ["install", "-r", str(REQUIREMENTS), "--disable-pip-version-check",
                        "--no-warn-script-location", "--break-system-packages", "--quiet"]
    else:
        install_args = ["install", *[dist for _, dist, _ in missing], "--disable-pip-version-check",
                        "--no-warn-script-location", "--break-system-packages", "--quiet"]

    if wheels:
        print(f"        [补齐] 使用包内 wheels/（{len(wheels)} 个 wheel）离线安装缺失依赖...")
        ok, tail = _run_pip([*install_args, "--no-index", "--find-links", str(WHEELS_DIR)])
        if ok and not _missing_modules():
            print("        [补齐] 离线安装成功")
            return True
        print(f"        [警告] 离线补齐未完全成功：{tail[:200]}")
    else:
        print("        [提示] 未找到包内 wheels/ 目录，跳过离线补齐")

    print("        [补齐] 尝试联网从 PyPI 安装缺失依赖...")
    ok, tail = _run_pip([*install_args, "--timeout", "15", "--retries", "1"])
    if ok and not _missing_modules():
        print("        [补齐] 在线安装成功")
        return True
    print(f"        [错误] 联网补齐失败：{tail[:200]}")
    return False


def _print_report(port: int) -> None:
    print("\n--- 启动诊断 ---")
    log = ROOT / "data" / "service.log"
    if log.is_file():
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        show = lines[-25:]
        print(f"data/service.log 最后 {len(show)} 行：")
        for line in show:
            print("  " + line)
    else:
        print("未找到 data/service.log（服务可能尚未启动到写日志的阶段）")
    if _port_open(port):
        print(f"端口 {port} 有监听但 /api/health 未通过；可能被其他程序占用，或服务仍在初始化。")
    else:
        print(f"端口 {port} 没有监听；服务进程未启动或已退出。")


def main() -> int:
    parser = argparse.ArgumentParser(description="auto-game-manager 启动前环境自检")
    parser.add_argument("--no-fix", action="store_true", help="只检查，不自动补齐依赖")
    parser.add_argument("--probe", action="store_true", help="只探测服务是否就绪")
    parser.add_argument("--report", action="store_true", help="启动超时后输出诊断信息")
    args = parser.parse_args()
    port = _port()

    if args.probe:
        return 0 if _health(port, 1.0) else 1
    if args.report:
        _print_report(port)
        return 0

    print("=== auto-game-manager 启动前环境自检 ===")
    print(f"模式: {'便携版' if PORTABLE else '源码版'}")
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    print(f"目录: {ROOT}")
    print(f"端口: {port}")

    # 1) 服务状态与端口
    if _health(port):
        print(f"[1/5] 服务状态：调度服务已在运行 http://127.0.0.1:{port}")
        return 3
    if _port_open(port):
        # 可能是本服务刚被拉起、还在初始化：最多再等约 2 秒确认
        for _ in range(4):
            time.sleep(0.5)
            if _health(port):
                print(f"[1/5] 服务状态：调度服务已在运行 http://127.0.0.1:{port}")
                return 3
        print(f"[1/5] [错误] 端口 {port} 已被其他程序占用（有监听但不是本调度服务）")
        print("      请关闭占用该端口的程序；或设置环境变量 AGM_PORT 换一个端口后重新运行 启动.bat，")
        print("      例如：set AGM_PORT=8766 然后运行 启动.bat")
        return 10
    print("[1/5] 端口检查：空闲")

    failed = False

    # 2) 核心文件完整性
    missing_files = [rel for rel in REQUIRED_FILES if not (ROOT / rel).is_file()]
    if PORTABLE:
        for rel in ("python/python.exe", "python/pythonw.exe", "python/python312.dll",
                    "python/vcruntime140.dll"):
            if not (ROOT / rel).is_file():
                missing_files.append(rel)
    if missing_files:
        failed = True
        print("[2/5] [错误] 核心文件缺失：")
        for rel in missing_files:
            print(f"        - {rel}")
        print("      压缩包没有完整解压，或文件被安全软件隔离。请重新解压，并把该目录加入信任。")
    else:
        print("[2/5] 核心文件：完整")

    # 3) 数据目录可写
    data_dir = ROOT / "data"
    logs_dir = data_dir / "logs"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
        probe_file = data_dir / f".write_test_{os.getpid()}"
        probe_file.write_bytes(b"ok")
        probe_file.unlink()
        print("[3/5] 数据目录：可写")
    except OSError as exc:
        failed = True
        print(f"[3/5] [错误] data 目录不可写：{exc}")
        print("      请把程序解压到当前用户可写的普通目录（不要放 C:\\Program Files），")
        print("      或右键 启动.bat 选择「以管理员身份运行」。")

    # 4) 依赖模块
    missing = _missing_modules()
    if missing:
        print(f"[4/5] 依赖检查：缺少 {len(missing)} 个模块")
        for module, dist, err in missing[:8]:
            print(f"        - {module}（发行包 {dist}）: {err}")
        if args.no_fix:
            print("      [提示] 已指定 --no-fix，未自动补齐。")
            failed = True
        else:
            ok = _fix_dependencies(missing)
            after = _missing_modules()
            if after:
                failed = True
                print("      [错误] 补齐后仍缺少以下模块，无法启动：")
                for module, dist, err in after[:8]:
                    print(f"        - {module}（发行包 {dist}）: {err}")
            else:
                print("      [OK] 依赖补齐完成，全部模块可导入")
    else:
        print(f"[4/5] 依赖检查：{len(REQUIRED_MODULES)} 个核心模块全部可导入")

    # 5) 数据库与任务路径提示
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import app.db as db  # noqa: PLC0415

        tasks = db.list_tasks()
        integrity = db.get_conn().execute("PRAGMA quick_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"数据库完整性检查未通过：{integrity}")
        print(f"[5/5] 数据库：正常（{len(tasks)} 个任务）")
        limit = 0
        for task in tasks:
            if not task.get("enabled"):
                continue
            for field, label in (("command", "命令"), ("pre_command", "前置命令")):
                value = (task.get(field) or "").strip()
                if not value:
                    continue
                is_abs = (len(value) > 1 and value[1] == ":") or value.startswith("\\\\")
                if is_abs and not Path(value).exists():
                    if limit < 8:
                        print(f"      [提示] 任务「{task['name']}」的{label}不存在：{value}")
                    limit += 1
        if limit:
            print("      [提示] 首次在新电脑使用请到浏览器「设置」页改成这台电脑上的实际路径。")
    except Exception as exc:  # noqa: BLE001
        failed = True
        print(f"[5/5] [错误] 数据库检查失败：{type(exc).__name__}: {exc}")
        print("      请确认 data 目录可写；如果 data/automation.db 已损坏，可把它改名后重试（会丢失历史记录）。")

    if failed:
        print("\n[结果] 环境自检未通过，请按上面的提示处理后重试。")
        return 10
    print("\n[结果] 环境自检通过，可以启动服务。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
