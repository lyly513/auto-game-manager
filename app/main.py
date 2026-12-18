from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, scheduler
from .executor import runner

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    interrupted = db.recover_interrupted_runs()
    if interrupted:
        print(f"[startup] 已将 {interrupted} 条中断的运行记录标记为 interrupted")
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="auto-game-scheduler", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store, must-revalidate"},
    )


@app.get("/api/health")
def health():
    return {"ok": True, "jobs": len(scheduler.scheduler.get_jobs())}


@app.get("/api/tasks")
def api_tasks():
    today = date.today().isoformat()
    tasks = db.list_tasks()
    planned = scheduler.planned_times()
    payload = []
    for task in tasks:
        latest = db.latest_run_for_task(task["id"])
        today_runs = [r for r in db.list_runs(date=today, limit=500) if r["task_id"] == task["id"]]
        payload.append({
            **task,
            "latest_run": latest,
            "today_runs": today_runs,
            "next_run": planned.get(task["id"]),
        })
    return {"tasks": payload, "runner": runner.status(), "today": today}


@app.post("/api/tasks/{task_id}/run")
def api_run(task_id: str):
    run_id, error = runner.submit(task_id, "manual")
    if error:
        return JSONResponse(status_code=404, content={"ok": False, "error": error})
    return {"ok": True, "run_id": run_id, "runner": runner.status()}


@app.post("/api/tasks/abort")
def api_abort():
    return {"ok": True, **runner.abort()}


@app.put("/api/tasks/{task_id}")
def api_update_task(task_id: str, body: dict[str, Any]):
    task = db.update_task(task_id, body)
    if not task:
        return JSONResponse(status_code=404, content={"ok": False, "error": "任务不存在"})
    scheduler.reload_jobs()
    return {"ok": True, "task": task, "jobs": len(scheduler.scheduler.get_jobs())}


@app.get("/api/runs")
def api_runs(date_filter: str | None = None, limit: int = 200):
    return {"runs": db.list_runs(date_filter, limit)}


@app.get("/api/runs/{run_id}/log")
def api_run_log(run_id: int):
    run = db.get_run(run_id)
    if not run:
        return JSONResponse(status_code=404, content={"error": "记录不存在"})
    path = Path(run["log_file"] or "")
    if not path.exists():
        return {"run": run, "text": "（暂无日志）"}
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) > 200_000:
        text = "（日志过长，仅显示最后 200KB）\n" + text[-200_000:]
    return {"run": run, "text": text}


@app.get("/api/settings")
def api_settings():
    return {"settings": db.get_settings()}


@app.put("/api/settings")
def api_update_settings(body: dict[str, Any]):
    return {"ok": True, "settings": db.update_settings(body)}
