from __future__ import annotations

import random
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from . import db
from .executor import runner

scheduler = BackgroundScheduler()

TASK_PREFIX = "task_"
PLANNER_ID = "daily_planner"


def next_fire_time(task: dict, now: datetime | None = None) -> datetime | None:
    """窗口起点（cron）+ 0~random_min 分钟随机偏移 = 本次计划执行时间。"""
    now = now or datetime.now()
    try:
        base_trigger = CronTrigger.from_crontab(task["cron"])
    except (ValueError, TypeError):
        return None
    base = base_trigger.get_next_fire_time(None, now)
    if base is None:
        return None
    span = max(0, int(task.get("random_min") or 0))
    if span == 0:
        return base
    return base + timedelta(minutes=random.randint(0, span))


def _fire(task_id: str) -> None:
    runner.submit(task_id, "cron")


def _schedule(task: dict, now: datetime | None = None) -> bool:
    when = next_fire_time(task, now)
    if when is None:
        return False
    scheduler.add_job(
        _fire,
        DateTrigger(run_date=when),
        args=[task["id"]],
        id=f"{TASK_PREFIX}{task['id']}",
        replace_existing=True,
        misfire_grace_time=600,
    )
    return True


def reload_jobs() -> int:
    """按最新配置重排所有任务的一次性执行点。"""
    for job in scheduler.get_jobs():
        if job.id.startswith(TASK_PREFIX):
            scheduler.remove_job(job.id)

    count = 0
    now = datetime.now()
    for task in db.list_tasks():
        if not task.get("enabled"):
            continue
        if _schedule(task, now):
            count += 1
    return count


def _refresh_daily() -> None:
    """每天凌晨重算一次，保证每个任务都有当天的随机执行点。"""
    reload_jobs()


def planned_times() -> dict[str, str]:
    """各任务下一次计划执行时间，用于界面展示。"""
    out: dict[str, str] = {}
    for job in scheduler.get_jobs():
        if not job.id.startswith(TASK_PREFIX):
            continue
        when = getattr(job, "next_run_time", None)
        if when is not None:
            out[job.id[len(TASK_PREFIX):]] = when.strftime("%Y-%m-%d %H:%M")
    return out


def start() -> int:
    if not scheduler.running:
        scheduler.start()
    scheduler.add_job(
        _refresh_daily,
        CronTrigger(hour=0, minute=5),
        id=PLANNER_ID,
        replace_existing=True,
    )
    return reload_jobs()


def stop() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
