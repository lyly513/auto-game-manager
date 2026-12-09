from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

from . import db


def split_args(text: str) -> list[str]:
    """Split a command-line argument string, keeping quoted segments together."""
    result: list[str] = []
    current: list[str] = []
    quote: str | None = None
    for ch in text or "":
        if quote:
            if ch == quote:
                quote = None
            else:
                current.append(ch)
        elif ch in ('"', "'"):
            quote = ch
        elif ch.isspace():
            if current:
                result.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        result.append("".join(current))
    return result


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


_ABORT = threading.Event()
_RUNNING: dict[str, subprocess.Popen | None] = {"proc": None}


def request_abort() -> bool:
    """Signal the current run to stop and kill its process tree. True if something was running."""
    _ABORT.set()
    proc = _RUNNING.get("proc")
    if proc is not None and proc.poll() is None:
        _kill_tree(proc)
        return True
    return False


class _LogSink:
    """Thread-safe UTF-8 log writer shared by our own lines and child output."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = path.open("a", encoding="utf-8", errors="replace")
        self._lock = threading.Lock()

    def write(self, text: str) -> None:
        with self._lock:
            self._f.write(text)
            self._f.flush()

    def flush(self) -> None:
        with self._lock:
            self._f.flush()

    def close(self) -> None:
        with self._lock:
            try:
                self._f.close()
            except Exception:
                pass


def _decode_line(raw: bytes) -> str:
    """Tools differ: BetterGI writes GBK, maa-cli writes UTF-8. Try UTF-8 then GBK."""
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _pump_output(pipe, sink: _LogSink) -> None:
    try:
        for raw in iter(pipe.readline, b""):
            if not raw:
                break
            sink.write(_decode_line(raw))
    except Exception:
        pass
    finally:
        try:
            pipe.close()
        except Exception:
            pass


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        parent = psutil.Process(proc.pid)
    except psutil.NoSuchProcess:
        return
    for child in parent.children(recursive=True):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    try:
        parent.kill()
    except psutil.NoSuchProcess:
        pass


def _any_running(names: list[str]) -> bool:
    try:
        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info.get("name") or "").lower() in names:
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception:
        return False
    return False


def _wait_process_gone(
    proc: subprocess.Popen,
    value: str,
    f,
    timeout_sec: int,
    grace_sec: int,
    label: str,
) -> int:
    """Wait until the tool's game process disappears, since these GUIs stay in the tray."""
    names = [v.strip().lower() for v in value.replace(";", ",").split(",") if v.strip()]
    f.write(f"[{_now()}] {label}: 完成判定=进程消失 {names}，启动宽限 {grace_sec}s\n")
    f.flush()
    start = time.monotonic()
    seen = False
    while True:
        elapsed = time.monotonic() - start
        if _ABORT.is_set():
            f.write(f"[{_now()}] {label}: 收到终止指令，结束进程树\n")
            f.flush()
            _kill_tree(proc)
            return -4
        if elapsed > max(1, int(timeout_sec)):
            f.write(f"[{_now()}] {label}: 超时 {timeout_sec}s，强制终止进程树\n")
            f.flush()
            _kill_tree(proc)
            return -2
        code = proc.poll()
        if code is not None:
            f.write(f"[{_now()}] {label}: 主进程已退出，退出码 {code}\n")
            f.flush()
            return code
        if _any_running(names):
            if not seen:
                f.write(f"[{_now()}] {label}: 目标进程已启动，等待其结束\n")
                f.flush()
            seen = True
        elif seen:
            f.write(f"[{_now()}] {label}: 目标进程已退出，判定完成\n")
            f.flush()
            time.sleep(5)
            return 0
        elif elapsed > max(1, int(grace_sec)):
            f.write(f"[{_now()}] {label}: 宽限期 {grace_sec}s 内未检测到目标进程，判定失败\n")
            f.flush()
            _kill_tree(proc)
            return -3
        time.sleep(2)


def _kill_by_name(value: str, f, label: str) -> None:
    """Terminate leftover processes so single-instance tools accept our CLI args."""
    names = [v.strip().lower() for v in value.replace(";", ",").split(",") if v.strip()]
    if not names:
        return
    killed: list[str] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if (proc.info.get("name") or "").lower() in names:
                proc.kill()
                killed.append(f"{proc.info['name']}({proc.info['pid']})")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if killed:
        f.write(f"[{_now()}] {label}: 结束残留进程 {', '.join(killed)}\n")
        f.flush()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and _any_running(names):
            time.sleep(0.5)
        if _any_running(names):
            f.write(f"[{_now()}] {label}: 警告 - 仍有进程未退出\n")
            f.flush()
    else:
        f.write(f"[{_now()}] {label}: 无残留进程 {names}\n")
        f.flush()


def _verify_success_path(path_text: str, started_ts: float) -> tuple[bool, str]:
    """Confirm the tool actually produced output since this run started.

    Guards against false positives: BetterGI closing the game after an error
    still makes the target process disappear, which would look like success.
    """
    path_text = (path_text or "").strip()
    if not path_text:
        return True, ""
    path = Path(path_text)
    if not path.exists():
        return False, f"未找到成功凭证路径: {path_text}"
    newest = 0.0
    if path.is_dir():
        # 只比较目录内容，目录自身的 mtime 会因创建/删除子项而变化，不可靠
        for child in path.rglob("*"):
            try:
                if child.is_file():
                    newest = max(newest, child.stat().st_mtime)
            except OSError:
                continue
        if newest == 0.0:
            return False, f"成功凭证目录为空: {path_text}"
    else:
        newest = path.stat().st_mtime
    if newest + 1 < started_ts:
        stamp = datetime.fromtimestamp(newest).strftime("%Y-%m-%d %H:%M:%S")
        return False, f"本次运行未产生新结果（最新记录 {stamp}）"
    return True, ""


def _run_command(
    command: str,
    args: str,
    workdir: str,
    log_file: Path,
    timeout_sec: int,
    label: str,
    done_mode: str = "exit",
    done_value: str = "",
    done_grace: int = 180,
) -> int:
    argv = split_args(args)
    sink = _LogSink(log_file)
    try:
        sink.write(f"[{_now()}] {label}: {command} {' '.join(argv)}\n")
        if not command.strip():
            sink.write(f"[{_now()}] {label}: 未配置命令，跳过\n")
            return 0

        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        try:
            proc = subprocess.Popen(
                [command, *argv],
                cwd=workdir or None,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
        except Exception as exc:
            sink.write(f"[{_now()}] {label}: 启动失败: {exc}\n")
            return -1

        pump = threading.Thread(target=_pump_output, args=(proc.stdout, sink), daemon=True)
        pump.start()
        _RUNNING["proc"] = proc
        try:
            if done_mode == "process_gone" and done_value.strip():
                return _wait_process_gone(proc, done_value, sink, timeout_sec, done_grace, label)

            try:
                code = proc.wait(timeout=max(1, int(timeout_sec)))
                if _ABORT.is_set():
                    sink.write(f"[{_now()}] {label}: 已按终止指令结束\n")
                    return -4
                sink.write(f"[{_now()}] {label}: 退出码 {code}\n")
                return code
            except subprocess.TimeoutExpired:
                sink.write(f"[{_now()}] {label}: 超时 {timeout_sec}s，强制终止进程树\n")
                _kill_tree(proc)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
                return -2
        finally:
            _RUNNING["proc"] = None
            pump.join(timeout=5)
    finally:
        sink.close()


class TaskRunner:
    """Single-worker queue: guarantees automation tasks never run in parallel."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._current: dict | None = None
        self._thread = threading.Thread(target=self._loop, daemon=True, name="auto-game-runner")
        self._thread.start()

    def submit(self, task_id: str, trigger: str = "manual") -> tuple[int | None, str]:
        task = db.get_task(task_id)
        if not task:
            return None, f"任务不存在: {task_id}"
        run_id = db.create_run(task_id, task["name"], trigger)
        self._queue.put((run_id, task))
        return run_id, ""

    def status(self) -> dict:
        pending = self._queue.qsize()
        return {
            "busy": self._current is not None,
            "current": self._current,
            "pending": pending,
        }

    def abort(self) -> dict:
        """Stop the running task and drop anything still queued."""
        dropped = 0
        while True:
            try:
                run_id, _task = self._queue.get_nowait()
            except queue.Empty:
                break
            db.update_run(
                run_id,
                status="aborted",
                finished_at=datetime.now().isoformat(timespec="seconds"),
                note="已取消排队",
            )
            self._queue.task_done()
            dropped += 1

        was_running = self._current is not None
        killed = request_abort()
        return {"aborted": killed or dropped > 0, "was_running": was_running, "dropped": dropped}

    def _loop(self) -> None:
        while True:
            run_id, task = self._queue.get()
            self._current = {
                "run_id": run_id,
                "task_id": task["id"],
                "task_name": task["name"],
                "started_at": datetime.now().isoformat(timespec="seconds"),
            }
            try:
                self._execute(run_id, task)
            except Exception as exc:
                db.update_run(
                    run_id,
                    status="failed",
                    finished_at=datetime.now().isoformat(timespec="seconds"),
                    note=f"执行器异常: {exc}",
                )
            finally:
                self._current = None
                self._queue.task_done()

    def _execute(self, run_id: int, task: dict) -> None:
        started = time.monotonic()
        wall_start = time.time()
        _ABORT.clear()
        log_file = db.LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_{task['id']}_{run_id}.log"
        log_file.write_text(
            f"=== {task['name']} | run #{run_id} | {_now()} ===\n",
            encoding="utf-8",
        )
        db.update_run(run_id, status="running", log_file=str(log_file))

        timeout = int(task.get("timeout_sec") or 1800)
        code = 0
        note = ""

        kill_before = (task.get("kill_before") or "").strip()
        if kill_before:
            with log_file.open("a", encoding="utf-8", errors="replace") as f:
                _kill_by_name(kill_before, f, "清场")

        pre = (task.get("pre_command") or "").strip()
        if pre:
            code = _run_command(
                pre, task.get("pre_args") or "", task.get("workdir") or "",
                log_file, timeout, "前置",
            )
            if code != 0:
                note = "已手动终止" if code == -4 else "前置命令未成功"
            else:
                wait = int(task.get("pre_wait_sec") or 0)
                if wait > 0:
                    with log_file.open("a", encoding="utf-8") as f:
                        f.write(f"[{_now()}] 前置完成，等待 {wait}s\n")
                    time.sleep(wait)

        if code == 0:
            code = _run_command(
                task.get("command") or "", task.get("args") or "",
                task.get("workdir") or "", log_file, timeout, "主任务",
                done_mode=task.get("done_mode") or "exit",
                done_value=task.get("done_value") or "",
                done_grace=int(task.get("done_grace_sec") or 180),
            )

        # 已终止时不执行收尾命令，避免收尾动作覆盖用户意图
        if code == 0 and not _ABORT.is_set():
            post = (task.get("post_command") or "").strip()
            if post:
                code = _run_command(
                    post, task.get("post_args") or "", task.get("workdir") or "",
                    log_file, timeout, "收尾",
                )
                if code != 0:
                    note = "收尾命令未成功"

        if code == -4 or _ABORT.is_set():
            code = -4
            status = "aborted"
            note = note or "手动终止"
        elif code == 0:
            status = "success"
        elif code == -2:
            status = "timeout"
        else:
            status = "failed"
            if code == -3:
                note = note or "未检测到目标进程启动，请检查进程名是否正确"

        if status == "success":
            ok, why = _verify_success_path(task.get("success_path") or "", wall_start)
            if not ok:
                status = "failed"
                note = note or why

        duration = round(time.monotonic() - started, 2)
        with log_file.open("a", encoding="utf-8") as f:
            f.write(f"[{_now()}] 结果: {status} | 耗时 {duration}s\n")
            if note:
                f.write(f"[{_now()}] 说明: {note}\n")
        db.update_run(
            run_id,
            status=status,
            finished_at=datetime.now().isoformat(timespec="seconds"),
            exit_code=code,
            duration_sec=duration,
            note=note,
        )


runner = TaskRunner()
