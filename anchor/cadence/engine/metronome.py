"""The metronome: one APScheduler instance everything schedules through.

At 05:55 (and on startup) it pulls today's blocks from the calendar provider,
stores them, and hands each future block to the transition + texture engines.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

log = logging.getLogger("cadence.metronome")


class Metronome:
    def __init__(self, bus, store, cfg, calendar) -> None:
        self.bus, self.store, self.cfg, self.calendar = bus, store, cfg, calendar
        self.scheduler = BackgroundScheduler(timezone=cfg.get("timezone", "UTC"))
        self.transitions = None  # wired by main
        self.texture = None

    # -- scheduling primitives ------------------------------------------------
    def at(self, when: datetime, fn: Callable, *args, job_id: str | None = None) -> None:
        if when <= datetime.now(tz=when.tzinfo):
            return
        self.scheduler.add_job(fn, DateTrigger(run_date=when), args=args,
                               id=job_id or uuid.uuid4().hex, replace_existing=True,
                               misfire_grace_time=120)

    def after(self, seconds: float, fn: Callable, *args, job_id: str | None = None) -> None:
        self.at(datetime.now().astimezone() + timedelta(seconds=seconds), fn, *args, job_id=job_id)

    def cron(self, expr: str, fn: Callable, job_id: str) -> None:
        self.scheduler.add_job(fn, CronTrigger.from_crontab(expr,
                               timezone=self.cfg.get("timezone", "UTC")),
                               id=job_id, replace_existing=True, misfire_grace_time=300)

    def cancel(self, job_id: str) -> None:
        try:
            self.scheduler.remove_job(job_id)
        except Exception:  # noqa: BLE001 - already ran or never existed
            pass

    # -- lifecycle --------------------------------------------------------------
    def start(self) -> None:
        self.scheduler.start()
        self.cron("55 5 * * *", self.refresh_today, "refresh-today")
        self.refresh_today()

    def refresh_today(self) -> None:
        try:
            blocks = self.calendar.today_blocks()
        except Exception:  # noqa: BLE001
            log.exception("calendar pull failed; keeping stored blocks")
            blocks = []
        for b in blocks:
            self.store.upsert_block(b)

        now = datetime.now().astimezone()
        day_end = now.replace(hour=23, minute=59, second=0)
        armed = 0
        for b in self.store.blocks_between(now.isoformat(), day_end.isoformat()):
            if self.transitions:
                self.transitions.arm_block(b)
            if self.texture:
                self.texture.arm_block(b)
            armed += 1
        log.info("metronome: %d block(s) armed for the rest of today", armed)
