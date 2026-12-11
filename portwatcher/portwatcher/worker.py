"""Hintergrund-Worker: Prüflauf alle N Minuten (nur bei offener Börse) + Tagesreport.

Intervall und Report-Uhrzeit lassen sich im Cockpit ändern; der Worker prüft jede Minute,
ob sich der Zeitplan geändert hat, und plant dann neu.
"""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.base import BaseScheduler
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .app import App

log = logging.getLogger(__name__)


def _plan(app: App) -> tuple[int, str, str]:
    c = app.settings.cfg["schedule"]
    return int(c["check_interval_minutes"]), str(c["daily_report_time"]), ",".join(c["daily_report_weekdays"])


def build_scheduler(app: App, background: bool = False) -> BaseScheduler:
    """Scheduler mit Prüflauf, Tagesreport und Wächter für Änderungen am Zeitplan."""
    scheduler = (BackgroundScheduler if background else BlockingScheduler)(timezone=app.settings.tz)
    current = {"plan": None}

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

    def apply_plan() -> None:
        plan = _plan(app)
        if plan == current["plan"]:
            return
        minutes, at, days = plan
        hh, mm = (int(x) for x in at.split(":"))
        scheduler.add_job(cycle, IntervalTrigger(minutes=minutes), id="cycle", replace_existing=True,
                          max_instances=1, coalesce=True, misfire_grace_time=300)
        scheduler.add_job(report, CronTrigger(day_of_week=days, hour=hh, minute=mm), id="daily_report",
                          replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=1800)
        if current["plan"] is not None:
            log.info("Zeitplan geändert: alle %s Min., Report %s (%s)", minutes, at, days)
        current["plan"] = plan

    def watch_settings() -> None:
        try:
            with app.lock:
                app.reload()
            apply_plan()
        except Exception:
            log.exception("Einstellungen konnten nicht neu geladen werden")

    apply_plan()
    scheduler.add_job(watch_settings, IntervalTrigger(seconds=60), id="settings", max_instances=1, coalesce=True)
    return scheduler


def initial_sync(app: App) -> None:
    """Beim Start: volle Historie laden und analysieren, ohne Alerts für geschlossene Börsen zu senden."""
    try:
        app.run_cycle(only_open=False, send=False)
        log.info("Initialer Abgleich abgeschlossen")
    except Exception:
        log.exception("Initialer Abgleich fehlgeschlagen")


def run_worker() -> None:
    app = App()
    s = app.settings
    scheduler = build_scheduler(app)
    minutes, at, days = _plan(app)

    from .banner import banner
    log.info("\n%s", banner(lang=s.lang))
    log.info("Worker gestartet – Datenquelle %s, Intervall %s Min., Report %s (%s)", s.data_source, minutes, at, days)
    initial_sync(app)
    scheduler.start()
