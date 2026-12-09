from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import db
from .executor import runner

scheduler = BackgroundScheduler()


def _fire(task_id: str) -> None:
    runner.submit(task_id, "cron")


def reload_jobs() -> int:
    scheduler.remove_all_jobs()
    count = 0
    for task in db.list_tasks():
        if not task.get("enabled"):
            continue
        try:
            trigger = CronTrigger.from_crontab(task["cron"])
        except (ValueError, TypeError):
            continue
        scheduler.add_job(_fire, trigger, args=[task["id"]], id=task["id"], replace_existing=True)
        count += 1
    return count


def start() -> int:
    count = reload_jobs()
    if not scheduler.running:
        scheduler.start()
    return count


def stop() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
