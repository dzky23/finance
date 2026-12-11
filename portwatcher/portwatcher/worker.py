"""Hintergrund-Worker: Prüflauf alle N Minuten (nur bei offener Börse) + Tagesreport."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .app import App

log = logging.getLogger(__name__)


def run_worker() -> None:
    app = App()
    s = app.settings
    sched_cfg = s.cfg["schedule"]
    scheduler = BlockingScheduler(timezone=s.tz)

    def cycle() -> None:
        try:
            app.run_cycle(only_open=True, send=True)
        except Exception:
            log.exception("Prüflauf fehlgeschlagen")

    def report() -> None:
        if not app.settings.cfg["telegram"].get("daily_report", True):
            return
        try:
            app.daily_report(send=True)
        except Exception:
            log.exception("Tagesreport fehlgeschlagen")

    hh, mm = (int(x) for x in sched_cfg["daily_report_time"].split(":"))
    days = ",".join(sched_cfg["daily_report_weekdays"])
    scheduler.add_job(cycle, IntervalTrigger(minutes=int(sched_cfg["check_interval_minutes"])),
                      id="cycle", max_instances=1, coalesce=True, misfire_grace_time=300)
    scheduler.add_job(report, CronTrigger(day_of_week=days, hour=hh, minute=mm),
                      id="daily_report", max_instances=1, coalesce=True, misfire_grace_time=1800)

    from .banner import banner
    log.info("\n%s", banner(lang=s.lang))
    log.info("Worker gestartet – Datenquelle %s, Intervall %s Min., Report %s (%s)",
             s.data_source, sched_cfg["check_interval_minutes"], sched_cfg["daily_report_time"], days)
    # Beim Start: volle Historie laden und analysieren, ohne Alerts für geschlossene Börsen zu senden
    try:
        app.run_cycle(only_open=False, send=False)
        log.info("Initialer Abgleich abgeschlossen")
    except Exception:
        log.exception("Initialer Abgleich fehlgeschlagen")
    scheduler.start()
