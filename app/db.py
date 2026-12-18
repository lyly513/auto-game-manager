from __future__ import annotations

import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LOG_DIR = DATA_DIR / "logs"
DB_PATH = DATA_DIR / "automation.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    game TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    cron TEXT NOT NULL DEFAULT '0 9 * * *',
    command TEXT NOT NULL DEFAULT '',
    args TEXT NOT NULL DEFAULT '',
    workdir TEXT NOT NULL DEFAULT '',
    pre_command TEXT NOT NULL DEFAULT '',
    pre_args TEXT NOT NULL DEFAULT '',
    pre_wait_sec INTEGER NOT NULL DEFAULT 0,
    post_command TEXT NOT NULL DEFAULT '',
    post_args TEXT NOT NULL DEFAULT '',
    timeout_sec INTEGER NOT NULL DEFAULT 1800,
    sort_order INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    done_mode TEXT NOT NULL DEFAULT 'exit',
    done_value TEXT NOT NULL DEFAULT '',
    done_grace_sec INTEGER NOT NULL DEFAULT 180,
    kill_before TEXT NOT NULL DEFAULT '',
    success_path TEXT NOT NULL DEFAULT '',
    random_min INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    task_name TEXT NOT NULL,
    date TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    exit_code INTEGER,
    duration_sec REAL,
    log_file TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    trigger TEXT NOT NULL DEFAULT 'manual'
);

CREATE INDEX IF NOT EXISTS idx_runs_date ON runs(date);
CREATE INDEX IF NOT EXISTS idx_runs_task ON runs(task_id, date);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEMO_PY = str(Path(sys.executable).resolve())


def _demo_args(name: str, seconds: int) -> str:
    body = (
        f"import time; print('[{name}] demo start', flush=True); "
        f"time.sleep({seconds}); print('[{name}] demo done', flush=True)"
    )
    return f'-c "{body}"'


DEFAULT_TASKS = [
    {
        "id": "bettergi",
        "name": "BetterGI 原神一条龙",
        "game": "原神",
        "enabled": 1,
        "cron": "0 9 * * *",
        "command": DEMO_PY,
        "args": _demo_args("BetterGI", 4),
        "workdir": "",
        "pre_command": "",
        "pre_args": "",
        "pre_wait_sec": 0,
        "post_command": "",
        "post_args": "",
        "timeout_sec": 1800,
        "sort_order": 1,
        "note": "演示命令，请在设置里替换为 BetterGI.exe 与真实启动参数",
        "done_mode": "process_gone",
        "done_value": "YuanShen.exe",
        "done_grace_sec": 180,
        "kill_before": "BetterGI.exe",
        "success_path": r"D:\game\betterGI\log\ExecutionRecords",
        "random_min": 30,
    },
    {
        "id": "maa",
        "name": "MAA 明日方舟日常",
        "game": "明日方舟",
        "enabled": 1,
        "cron": "20 9 * * *",
        "command": DEMO_PY,
        "args": _demo_args("MAA", 5),
        "workdir": "",
        "pre_command": "",
        "pre_args": "",
        "pre_wait_sec": 0,
        "post_command": "",
        "post_args": "",
        "timeout_sec": 1800,
        "sort_order": 2,
        "note": "演示命令，请在设置里替换为 maa.exe 与真实启动参数",
        "done_mode": "exit",
        "done_value": "",
        "done_grace_sec": 0,
        "kill_before": "",
        "success_path": "",
        "random_min": 30,
    },
    {
        "id": "onedragon",
        "name": "OneDragon 绝区零一条龙",
        "game": "绝区零",
        "enabled": 1,
        "cron": "40 9 * * *",
        "command": DEMO_PY,
        "args": _demo_args("OneDragon", 6),
        "workdir": "",
        "pre_command": "",
        "pre_args": "",
        "pre_wait_sec": 0,
        "post_command": "",
        "post_args": "",
        "timeout_sec": 1800,
        "sort_order": 3,
        "note": "演示命令，请在设置里替换为 OneDragon-Launcher.exe 与真实启动参数",
        "done_mode": "process_gone",
        "done_value": "ZenlessZoneZero.exe",
        "done_grace_sec": 180,
        "kill_before": "OneDragon-Launcher.exe",
        "success_path": "",
        "random_min": 30,
    },
]


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        _local.conn = conn
    return conn


@contextmanager
def transaction():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _ensure_columns(conn: sqlite3.Connection) -> None:
    existing = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    for name, ddl in (
        ("done_mode", "TEXT NOT NULL DEFAULT 'exit'"),
        ("done_value", "TEXT NOT NULL DEFAULT ''"),
        ("done_grace_sec", "INTEGER NOT NULL DEFAULT 180"),
        ("kill_before", "TEXT NOT NULL DEFAULT ''"),
        ("success_path", "TEXT NOT NULL DEFAULT ''"),
        ("random_min", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if name not in existing:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {ddl}")


def init_db() -> None:
    with transaction() as conn:
        conn.executescript(SCHEMA)
        _ensure_columns(conn)
        count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        if count == 0:
            for t in DEFAULT_TASKS:
                conn.execute(
                    """INSERT INTO tasks
                       (id, name, game, enabled, cron, command, args, workdir,
                        pre_command, pre_args, pre_wait_sec, post_command, post_args,
                        timeout_sec, sort_order, note, done_mode, done_value, done_grace_sec,
                        kill_before, success_path, random_min)
                       VALUES
                       (:id, :name, :game, :enabled, :cron, :command, :args, :workdir,
                        :pre_command, :pre_args, :pre_wait_sec, :post_command, :post_args,
                        :timeout_sec, :sort_order, :note, :done_mode, :done_value, :done_grace_sec,
                        :kill_before, :success_path, :random_min)""",
                    t,
                )


def _row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def list_tasks() -> list[dict]:
    rows = get_conn().execute("SELECT * FROM tasks ORDER BY sort_order, id").fetchall()
    return [dict(r) for r in rows]


def get_task(task_id: str) -> dict | None:
    return _row_dict(get_conn().execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone())


TASK_FIELDS = [
    "name", "game", "enabled", "cron", "command", "args", "workdir",
    "pre_command", "pre_args", "pre_wait_sec", "post_command", "post_args",
    "timeout_sec", "sort_order", "note",
    "done_mode", "done_value", "done_grace_sec", "kill_before", "success_path",
    "random_min",
]


def update_task(task_id: str, values: dict) -> dict | None:
    fields = [k for k in TASK_FIELDS if k in values]
    if not fields:
        return get_task(task_id)
    assignments = ", ".join(f"{k} = ?" for k in fields)
    params = [values[k] for k in fields] + [task_id]
    with transaction() as conn:
        conn.execute(f"UPDATE tasks SET {assignments} WHERE id = ?", params)
    return get_task(task_id)


def create_run(task_id: str, task_name: str, trigger: str) -> int:
    now = datetime.now()
    with transaction() as conn:
        cur = conn.execute(
            """INSERT INTO runs
               (task_id, task_name, date, started_at, status, trigger)
               VALUES (?, ?, ?, ?, 'pending', ?)""",
            (task_id, task_name, now.strftime("%Y-%m-%d"), now.isoformat(timespec="seconds"), trigger),
        )
        return int(cur.lastrowid)


def update_run(run_id: int, **fields) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{k} = ?" for k in fields)
    with transaction() as conn:
        conn.execute(f"UPDATE runs SET {assignments} WHERE id = ?", [*fields.values(), run_id])


def get_run(run_id: int) -> dict | None:
    return _row_dict(get_conn().execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone())


def list_runs(date: str | None = None, limit: int = 200) -> list[dict]:
    if date:
        rows = get_conn().execute(
            "SELECT * FROM runs WHERE date = ? ORDER BY id DESC LIMIT ?", (date, limit)
        ).fetchall()
    else:
        rows = get_conn().execute(
            "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def latest_run_for_task(task_id: str) -> dict | None:
    return _row_dict(
        get_conn().execute(
            "SELECT * FROM runs WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task_id,)
        ).fetchone()
    )


def recover_interrupted_runs() -> int:
    """Mark runs left in running/pending by a previous crash as interrupted."""
    now = datetime.now().isoformat(timespec="seconds")
    with transaction() as conn:
        cur = conn.execute(
            """UPDATE runs
               SET status = 'interrupted',
                   finished_at = ?,
                   note = CASE WHEN note = '' THEN '服务中断，任务未正常结束' ELSE note END
               WHERE status IN ('running', 'pending')""",
            (now,),
        )
        return cur.rowcount


def get_settings() -> dict:
    return {r["key"]: r["value"] for r in get_conn().execute("SELECT key, value FROM settings")}


def update_settings(values: dict) -> dict:
    with transaction() as conn:
        for key, value in values.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
    return get_settings()


init_db()
