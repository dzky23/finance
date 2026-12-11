"""API-Tests der Web-Oberfläche im Demo-Modus (ohne Netz)."""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from portwatcher.alerts.telegram import LogNotifier
from portwatcher.app import App
from portwatcher.config import load_settings
from portwatcher.data.providers import DemoProvider
from portwatcher.web import create_app

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"


@pytest.fixture
def client(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.setenv("PORTWATCHER_DATA_SOURCE", "demo")
    core = App(load_settings(tmp_path / "config", tmp_path / "data"), notifier=LogNotifier())
    core.provider = core.market.provider = core.resolver.provider = DemoProvider(as_of=date(2026, 10, 16), live_jitter=False)
    api = create_app(core, warm=False)
    with TestClient(api) as c:
        yield c, core


def _import(c) -> None:
    with open(FIX / "flatex_depotbestand.csv", "rb") as fh:
        pv = c.post("/api/import/preview", files={"file": ("depot.csv", fh)})
    assert pv.status_code == 200
    data = pv.json()
    assert len(data["positions"]) == 7
    missing = [p["isin"] for p in data["positions"] if not p["ticker"]]
    assert missing == ["DE000UNKNWN1"]
    r = c.post("/api/import/commit", json={"upload_id": data["upload_id"], "tickers": {}})
    assert r.status_code == 200 and r.json()["count"] == 6


def test_state_without_depot(client):
    c, _ = client
    c.post("/api/refresh")
    st = c.get("/api/state").json()
    assert st["depot"] is None
    assert {i["ticker"] for i in st["instruments"]} >= {"NVDA", "ASML.AS"}
    assert all(i["has_data"] for i in st["instruments"])


def test_import_state_and_instrument(client):
    c, _ = client
    _import(c)
    st = c.get("/api/state").json()
    d = st["depot"]
    assert d and d["total_value"] > 0 and len(d["series"]) > 200
    assert [lamp["key"] for lamp in d["lamps"]] == ["drawdown", "concentration", "trend", "score", "stop"]
    assert {lamp["level"] for lamp in d["lamps"]} <= {"ok", "info", "warn"}
    aapl = next(i for i in st["instruments"] if i["ticker"] == "AAPL")
    assert aapl["name"] == "Apple Inc."                    # Yahoo-Name statt "APPLE INC."
    assert aapl["position"]["weight_pct"] > 0 and 1 <= aapl["score"] <= 5

    r = c.get("/api/instrument/AAPL").json()
    assert len(r["candles"]) > 400 and r["candles"][0].keys() == {"time", "open", "high", "low", "close"}
    assert r["position"]["stop_price"] and r["position"]["cost_trade"]
    assert set(r["score"]["components"]) <= {"trend", "momentum", "volatility", "levels"}
    assert r["nearest"]["support"] or r["nearest"]["resistance"]


def test_bad_ticker_and_watchlist_roundtrip(client):
    c, _ = client
    assert c.get("/api/instrument/bad ticker!").status_code == 400
    r = c.post("/api/watchlist", json={"ticker": "msft", "note": "Test"})
    assert r.status_code == 200 and r.json() == {"ticker": "MSFT", "added": True}
    assert any(i["ticker"] == "MSFT" for i in c.get("/api/state").json()["instruments"])
    assert c.delete("/api/watchlist/MSFT").status_code == 200
    assert c.delete("/api/watchlist/NVDA").status_code == 409     # hat eigene Levels -> von Hand


def test_check_creates_alerts_once(client):
    c, core = client
    _import(c)
    first = c.post("/api/check").json()
    second = c.post("/api/check").json()
    assert first["new"] > 0 and second["new"] == 0
    assert first["telegram"] is False
    alerts = c.get("/api/alerts?days=7").json()["alerts"]
    assert len(alerts) == first["new"]
    assert not any(a["sent"] for a in alerts)                    # ohne Telegram nicht als gesendet markiert


def test_upload_rejects_wrong_type(client):
    c, _ = client
    r = c.post("/api/import/preview", files={"file": ("bild.png", b"\x89PNG....")})
    assert r.status_code == 400


def test_ui_is_served(client):
    c, _ = client
    html = c.get("/").text
    assert "PortWatcher" in html and "/static/app.js" in html
    assert c.get("/static/vendor/lightweight-charts.standalone.production.js").status_code == 200
