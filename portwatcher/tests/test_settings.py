"""Tests: Einstellungen im Cockpit, Vergleichsindex, Telegram verbinden, Neuplanung des Workers."""
from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from portwatcher import usersettings
from portwatcher.app import App
from portwatcher.benchmarks import BY_KEY, PRESETS, current
from portwatcher.config import load_settings
from portwatcher.data.providers import DemoProvider
from portwatcher.web import create_app

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"


@pytest.fixture
def core(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.setenv("PORTWATCHER_DATA_SOURCE", "demo")
    monkeypatch.delenv("PORTWATCHER_LANG", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    app = App(load_settings(tmp_path / "config", tmp_path / "data"))
    app.provider = app.market.provider = app.resolver.provider = DemoProvider(as_of=date(2026, 10, 16), live_jitter=False)
    return app


@pytest.fixture
def client(core):
    with TestClient(create_app(core, warm=False)) as c:
        with open(FIX / "flatex_depotbestand.csv", "rb") as fh:
            pv = c.post("/api/import/preview", files={"file": ("d.csv", fh)}).json()
        c.post("/api/import/commit", json={"upload_id": pv["upload_id"], "tickers": {}})
        yield c


# ------------------------------------------------------------------ Vergleichsindex
def test_presets_are_complete_and_labelled():
    keys = {b.key for b in PRESETS}
    assert {"msci_world", "sp500", "nasdaq100", "dow", "dax", "atx", "eurostoxx50"} <= keys
    assert BY_KEY["dax"].kind == "total" and BY_KEY["sp500"].kind == "price" and BY_KEY["msci_world"].kind == "etf"
    assert all(b.currency for b in PRESETS)


def test_old_config_without_key_still_resolves():
    assert current({"benchmark": {"ticker": "EUNL.DE", "name": "MSCI World"}}).key == "msci_world"
    assert current({"benchmark": {"key": None, "ticker": "^GDAXI"}}).key == "dax"
    custom = current({"benchmark": {"ticker": "^FCHI", "name": "CAC 40"}})
    assert custom.key == "custom" and custom.name == "CAC 40"


def test_switch_benchmark_changes_state_and_report(client, core):
    c = client
    st = c.post("/api/settings", json={"benchmark": {"key": "sp500"}}).json()
    assert st["benchmark"]["ticker"] == "^GSPC" and st["benchmark"]["kind"] == "price"
    meta = c.get("/api/state", headers={"X-Lang": "en"}).json()["meta"]
    assert meta["benchmark"]["name"] == "S&P 500" and "no dividends" in meta["benchmark"]["label"]
    assert core.market.currency("^GSPC") == "USD"          # Index in USD, Vergleich in EUR umgerechnet
    report = core.daily_report(send=False, refresh=False)
    assert "S&amp;P 500" in report                          # Telegram-HTML
    # eigenes Symbol
    st = c.post("/api/settings", json={"benchmark": {"ticker": "^fchi", "name": "CAC 40"}}).json()
    assert st["benchmark"] == {**st["benchmark"], "key": "custom", "ticker": "^FCHI", "name": "CAC 40"}
    assert c.post("/api/settings", json={"benchmark": {"key": "nope"}}).status_code == 400
    saved = json.loads(usersettings.path(core.settings.data_dir).read_text())
    assert saved["config"]["benchmark"]["ticker"] == "^FCHI"


# ------------------------------------------------------------------ Einstellungen
def test_settings_validate_and_override_config(client, core):
    c = client
    assert c.post("/api/settings", json={"check_interval": 2}).status_code == 422
    assert c.post("/api/settings", json={"report_time": "25:00"}).status_code == 422
    assert c.post("/api/settings", json={"thresholds": {"daily_move": 99}}).status_code == 422
    assert c.post("/api/settings", json={"thresholds": {"bogus": 1}}).status_code == 422
    st = c.post("/api/settings", json={"check_interval": 30, "report_time": "21:45", "alert_lang": "en",
                                       "thresholds": {"daily_move": 4.5}}).json()
    assert st["check_interval"] == 30 and st["report_time"] == "21:45" and st["alert_lang"] == "en"
    assert st["thresholds"]["daily_move"] == 4.5 and core.settings.cfg["alerts"]["daily_move"]["threshold_pct"] == 4.5
    # Nur Geändertes steht in settings.json; der Rest kommt weiter aus config.yaml
    saved = json.loads(usersettings.path(core.settings.data_dir).read_text())
    assert "portfolio" not in saved["config"].get("alerts", {})
    assert core.settings.lang == "en"


def test_env_language_wins_and_is_reported(client, core, monkeypatch):
    monkeypatch.setenv("PORTWATCHER_LANG", "de")
    core.reload()
    st = client.post("/api/settings", json={"alert_lang": "en"}).json()
    assert st["alert_lang"] == "de" and st["alert_lang_locked"] is True


def test_telegram_token_and_chat(client, core, monkeypatch):
    from portwatcher import web_settings
    c = client
    assert c.post("/api/telegram/token", json={"token": "kein token"}).status_code == 422
    monkeypatch.setattr(web_settings, "get_me", lambda token: None)
    tok = "123456789:" + "A" * 35
    assert c.post("/api/telegram/token", json={"token": tok}).status_code == 422          # Telegram kennt es nicht
    monkeypatch.setattr(web_settings, "get_me", lambda token: "pw_test_bot")
    st = c.post("/api/telegram/token", json={"token": tok}).json()
    assert st["telegram"]["has_token"] and st["telegram"]["bot"] == "pw_test_bot" and not st["telegram"]["configured"]
    monkeypatch.setattr(web_settings, "get_chat_ids", lambda token: [("4242424242", "David")])
    r = c.post("/api/telegram/find-chat").json()
    assert r["settings"]["telegram"]["configured"] and r["settings"]["telegram"]["chat"] == "…4242"
    assert core.notifier.configured                                    # Notifier wurde neu gebaut
    data = usersettings.path(core.settings.data_dir)
    assert oct(data.stat().st_mode & 0o777) == "0o600"
    st = c.delete("/api/telegram").json()
    assert not st["telegram"]["configured"] and not core.notifier.configured


def test_worker_picks_up_new_schedule(core):
    from portwatcher.worker import build_scheduler
    sched = build_scheduler(core, background=True)
    jobs = {j.id: j for j in sched.get_jobs()}
    assert set(jobs) == {"cycle", "daily_report", "settings"}
    assert "15" in str(jobs["cycle"].trigger)
    usersettings.update(core.settings.data_dir, {"config": {"schedule": {"check_interval_minutes": 45,
                                                                         "daily_report_time": "21:05"}}})
    next(j for j in sched.get_jobs() if j.id == "settings").func()
    jobs = {j.id: j for j in sched.get_jobs()}
    assert "0:45:00" in str(jobs["cycle"].trigger) and "hour='21', minute='5'" in str(jobs["daily_report"].trigger)
