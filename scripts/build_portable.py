#!/usr/bin/env python
"""构建解压即用的便携版压缩包。

用法（在仓库根目录执行）：
  .venv/Scripts/python.exe scripts/build_portable.py --version 0.1.2 ^
      --runtime "C:\\Users\\<你>\\AppData\\Roaming\\uv\\python\\cpython-3.12.13-windows-x86_64-none"

参数：
  --version   版本号，输出 releases/auto-game-manager-portable-v<version>.zip
  --runtime   独立的 Python 3.12 运行时目录（需含 python.exe / pythonw.exe / Lib）
  --staging   构建临时目录（默认 %TEMP%/agm-build）
  --out       输出 zip 路径（默认按 version 命名）
  --skip-wheels  不打包 wheels/ 离线补齐目录

脚本会：
  1. 复制独立 Python 运行时 + 合并 .venv 中的第三方依赖（剔除 __pycache__ 和 _virtualenv）
  2. 复制源码（app/static/scripts：emulator.py + preflight.py）、文档、wheels、requirements.txt
  3. 生成 CRLF 的 启动.bat / 停止.bat，清空 data 目录
  4. 校验依赖 wheel 齐全（缺失时用运行时的 pip 自动下载）
  5. 扫描本机绝对路径残留，打包 zip 并做结构校验
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STAGING = Path(os.environ.get("TEMP", r"C:\Temp")) / "agm-build"
SKIP_SITE_NAMES = {"_virtualenv.pth", "_virtualenv.py"}
REQUIRED_WHEEL_PLATFORM = "win_amd64"


def _ignore_pycache(_dir: str, names: list[str]) -> list[str]:
    return [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo"))]


def _copy_runtime(runtime: Path, dst: Path) -> None:
    for required in ("python.exe", "pythonw.exe", "python312.dll", "Lib"):
        if not (runtime / required).exists():
            raise SystemExit(f"运行时目录缺少 {required}: {runtime}")
    shutil.copytree(runtime, dst, ignore=_ignore_pycache)
    print(f"[runtime] copied {runtime} -> {dst}")


def _merge_site_packages(venv_sp: Path, runtime_sp: Path) -> None:
    if not venv_sp.is_dir():
        raise SystemExit(f"找不到 .venv 的 site-packages: {venv_sp}，请先执行 uv sync")
    runtime_sp.mkdir(parents=True, exist_ok=True)
    for stale in list(runtime_sp.glob("_virtualenv*")):
        stale.unlink(missing_ok=True)
    count = 0
    for item in venv_sp.iterdir():
        name = item.name
        if name in SKIP_SITE_NAMES or name == "__pycache__" or name.endswith((".pyc", ".pyo")):
            continue
        if name.lower() == "pip" or name.lower().startswith("pip-"):
            continue  # 保留运行时自带的 pip
        target = runtime_sp / name
        if item.is_dir():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(item, target, ignore=_ignore_pycache)
        else:
            shutil.copy2(item, target)
        count += 1
    print(f"[deps] merged {count} site-packages entries from .venv")


def _parse_requirements(path: Path) -> list[tuple[str, str]]:
    pins = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]+\])?==([A-Za-z0-9_.\-+]+)$", line)
        if not m:
            raise SystemExit(f"requirements.txt 存在非锁定写法，无法匹配 wheel: {line}")
        pins.append((m.group(1), m.group(2)))
    return pins


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _missing_wheels(wheels_dir: Path, pins: list[tuple[str, str]]) -> list[str]:
    existing = [p.name.lower() for p in wheels_dir.glob("*.whl")] if wheels_dir.is_dir() else []
    missing = []
    for name, version in pins:
        prefix = f"{re.sub(r'[-_.]+', '_', name).lower()}-{version.lower()}-"
        prefix_dash = f"{name.lower()}-{version.lower()}-"
        if not any(fn.startswith(prefix) or fn.startswith(prefix_dash) for fn in existing):
            missing.append(f"{name}=={version}")
    return missing


def _ensure_wheels(runtime_python: Path, requirements: Path, wheels_dir: Path) -> None:
    pins = _parse_requirements(requirements)
    missing = _missing_wheels(wheels_dir, pins)
    if not missing:
        print(f"[wheels] 离线 wheel 齐全: {len(pins)} 个依赖")
        return
    print(f"[wheels] 缺少 {len(missing)} 个 wheel，尝试用内置 pip 下载: {', '.join(missing[:5])}")
    wheels_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(runtime_python), "-m", "pip", "download",
        "-r", str(requirements), "-d", str(wheels_dir),
        "--only-binary=:all:", "--platform", REQUIRED_WHEEL_PLATFORM,
        "--python-version", "3.12", "--implementation", "cp", "--abi", "cp312",
        "--disable-pip-version-check",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        print(result.stdout[-1500:])
        print(result.stderr[-1500:])
        raise SystemExit("下载 wheel 失败；请检查网络后重试，或传入 --skip-wheels")
    still = _missing_wheels(wheels_dir, pins)
    if still:
        raise SystemExit(f"下载后仍缺少 wheel: {still}")
    print(f"[wheels] 下载完成，共 {len(list(wheels_dir.glob('*.whl')))} 个 wheel")


def _copy_sources(stage: Path) -> None:
    shutil.copytree(ROOT / "app", stage / "app", ignore=_ignore_pycache)
    shutil.copytree(ROOT / "static", stage / "static", ignore=_ignore_pycache)
    (stage / "scripts").mkdir(parents=True, exist_ok=True)
    for name in ("emulator.py", "preflight.py"):
        shutil.copy2(ROOT / "scripts" / name, stage / "scripts" / name)
    for name in ("README.md", "功能介绍与使用说明.html", "安装使用说明.html", "requirements.txt"):
        shutil.copy2(ROOT / name, stage / name)
    print("[sources] copied app/ static/ scripts/ docs")


def _copy_bats(stage: Path) -> None:
    for src_name, dst_name in (("便携版-启动.bat", "启动.bat"), ("便携版-停止.bat", "停止.bat")):
        text = (ROOT / src_name).read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
        (stage / dst_name).write_bytes(text.encode("utf-8"))
    print("[bats] generated 启动.bat / 停止.bat (CRLF)")


def _clean_stage(stage: Path) -> None:
    # uv 管理的 Python 带 PEP 668 标记，会阻止 pip 在自检补齐依赖时写入 site-packages
    marker = stage / "python" / "Lib" / "EXTERNALLY-MANAGED"
    marker.unlink(missing_ok=True)
    for d in list(stage.rglob("__pycache__")):
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
    for pattern in ("*.pyc", "*.pyo"):
        for f in stage.rglob(pattern):
            f.unlink(missing_ok=True)
    data = stage / "data"
    if data.exists():
        shutil.rmtree(data)
    (data / "logs").mkdir(parents=True, exist_ok=True)


def _scan_machine_paths(stage: Path) -> list[str]:
    bs = bytes([92])
    user = Path.home().name
    needles = [
        b"E:" + bs + b"projects",
        b"E:/projects",
        b"/e/projects",
        b"C:" + bs + b"Users" + bs + user.encode("utf-8", "ignore"),
        b"C:/Users/" + user.encode("utf-8", "ignore"),
        b"C:" + bs + b"Users" + bs + b"123",
    ]
    hits = []
    for path in stage.rglob("*"):
        if not path.is_file():
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if any(n in data for n in needles):
            hits.append(str(path.relative_to(stage)))
    return hits


def _make_zip(stage: Path, out: Path) -> None:
    files = [p for p in sorted(stage.rglob("*")) if p.is_file()]
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in files:
            zf.write(path, path.relative_to(stage.parent).as_posix())
    print(f"[zip] {out}  files={len(files)}  size={out.stat().st_size / 1024 / 1024:.1f} MB")


def _verify_zip(out: Path) -> None:
    zf = zipfile.ZipFile(out)
    names = zf.namelist()
    required = [
        "启动.bat", "停止.bat", "app/serve.py", "static/index.html",
        "scripts/preflight.py", "scripts/emulator.py", "python/python.exe",
        "python/pythonw.exe", "python/Lib/site-packages/fastapi/__init__.py",
        "requirements.txt", "安装使用说明.html", "功能介绍与使用说明.html",
    ]
    missing = [suffix for suffix in required if not any(n.endswith(suffix) for n in names)]
    if missing:
        raise SystemExit(f"压缩包缺少关键文件: {missing}")
    if any("/.venv/" in n for n in names):
        raise SystemExit("压缩包不应包含 .venv")
    if any("__pycache__" in n for n in names):
        raise SystemExit("压缩包不应包含 __pycache__")
    data_files = [n for n in names if "/data/" in n and not n.endswith("/data/logs/") and "/data/logs/" not in n]
    if data_files:
        raise SystemExit(f"压缩包 data 目录存在非预期文件: {data_files[:5]}")
    for bat in ("启动.bat", "停止.bat"):
        entry = next(n for n in names if n.endswith("/" + bat))
        b = zf.read(entry)
        bare = b.count(b"\n") - b.count(b"\r\n")
        if bare:
            raise SystemExit(f"{bat} 存在裸 LF 换行")
    print(f"[verify] OK  entries={len(names)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="构建便携版压缩包")
    parser.add_argument("--version", required=True)
    parser.add_argument("--runtime", default=os.environ.get("AGM_RUNTIME", ""))
    parser.add_argument("--staging", default=str(DEFAULT_STAGING))
    parser.add_argument("--out", default="")
    parser.add_argument("--skip-wheels", action="store_true")
    args = parser.parse_args()

    if not args.runtime:
        raise SystemExit("必须用 --runtime 指定独立的 Python 3.12 运行时目录（或设置环境变量 AGM_RUNTIME）")
    runtime = Path(args.runtime)
    staging = Path(args.staging)
    if staging.exists():
        shutil.rmtree(staging)
    stage = staging / "auto-game-manager"
    stage.mkdir(parents=True, exist_ok=True)

    _copy_runtime(runtime, stage / "python")
    _merge_site_packages(ROOT / ".venv" / "Lib" / "site-packages", stage / "python" / "Lib" / "site-packages")
    _copy_sources(stage)

    if not args.skip_wheels:
        _ensure_wheels(runtime / "python.exe", ROOT / "requirements.txt", ROOT / "wheels")
        wheels_dst = stage / "wheels"
        wheels_dst.mkdir(parents=True, exist_ok=True)
        for whl in sorted((ROOT / "wheels").glob("*.whl")):
            shutil.copy2(whl, wheels_dst / whl.name)
        print(f"[wheels] copied {len(list(wheels_dst.glob('*.whl')))} wheels into package")

    _copy_bats(stage)
    _clean_stage(stage)

    hits = _scan_machine_paths(stage)
    if hits:
        print("[scan] 发现本机路径残留:")
        for h in hits[:30]:
            print("  -", h)
        raise SystemExit("构建中止：请清理上述文件中的本机绝对路径")
    print("[scan] 本机路径残留: 0")

    out = Path(args.out) if args.out else ROOT / "releases" / f"auto-game-manager-portable-v{args.version}.zip"
    _make_zip(stage, out)
    _verify_zip(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
