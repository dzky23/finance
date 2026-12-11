"""Tests: Indikatoren, Scoring, flatex-Parser, Alert-Regeln, End-to-End im Demo-Modus."""
from __future__ import annotations

import shutil
import tempfile
import types
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from portwatcher.analysis import indicators as ti
from portwatcher.analysis.analyze import analyze
from portwatcher.analysis.scoring import reason_text, to_score
from portwatcher.analysis.signals import cross_series, detect_events
from portwatcher.config import DEFAULTS, deep_merge, load_settings
from portwatcher.data.providers import DemoProvider
from portwatcher.data.sessions import is_open, market_of
from portwatcher.i18n import T
from portwatcher.portfolio.flatex import map_columns, parse_depotbestand, parse_number

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"


def frame(close, volume=1e6):
    close = np.asarray(close, dtype=float)
    idx = pd.bdate_range("2025-01-01", periods=len(close))
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close,
                         "volume": volume}, index=idx)


# ------------------------------------------------------------------ Indikatoren
def test_rsi_bounds_and_extremes():
    up = frame(np.linspace(10, 50, 60))
    down = frame(np.linspace(50, 10, 60))
    assert ti.rsi(up["close"]).iloc[-1] == pytest.approx(100)
    assert ti.rsi(down["close"]).iloc[-1] == pytest.approx(0, abs=1e-9)
    noise = frame(100 + np.random.default_rng(1).normal(0, 1, 300).cumsum())
    r = ti.rsi(noise["close"]).dropna()
    assert r.between(0, 100).all()


def test_rsi_wilder_reference():
    # Lehrbuchbeispiel nach Wilder (u.a. StockCharts); Referenzwerte wie TA-Lib
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28,
              46.28, 46.00, 46.03, 46.41, 46.22, 45.64]
    r = ti.rsi(pd.Series(closes), 14)
    assert r.iloc[:14].isna().all()
    assert r.iloc[14:].round(2).tolist() == [70.46, 66.25, 66.48, 69.35, 66.29, 57.92]


def test_macd_and_bollinger_identities():
    df = frame(100 + np.random.default_rng(2).normal(0, 1, 200).cumsum())
    m = ti.macd(df["close"])
    assert np.allclose((m["macd"] - m["macd_signal"]).dropna(), m["macd_hist"].dropna())
    bb = ti.bollinger(df["close"]).dropna()
    assert (bb["bb_upper"] >= bb["bb_mid"]).all() and (bb["bb_lower"] <= bb["bb_mid"]).all()


def test_support_resistance_finds_range_levels():
    # Seitwärtsmarkt zwischen ~90 und ~110 -> Levels nahe beider Grenzen
    t = np.arange(300)
    close = 100 + 10 * np.sin(t / 8)
    df = frame(close)
    levels = ti.support_resistance(df, {"swing_window": 5, "lookback_days": 250, "cluster_pct": 1.5, "min_touches": 2})
    prices = [lv.price for lv in levels]
    assert any(abs(p - 111) < 2 for p in prices) and any(abs(p - 89) < 2 for p in prices)


def test_golden_cross_detected():
    close = np.r_[np.linspace(120, 80, 220), np.linspace(80, 140, 90)]
    ind = ti.compute(frame(close), DEFAULTS["indicators"])
    gc = cross_series(ind, DEFAULTS["indicators"])["golden_cross"]
    assert gc.sum() == 1


def test_breakout_event_on_last_bar():
    close = np.r_[100 + 5 * np.sin(np.arange(200) / 6), [104, 103, 112]]
    df = frame(close, volume=np.r_[np.full(202, 1e6), [3e6]])
    ind = ti.compute(df, DEFAULTS["indicators"])
    prev_levels = ti.support_resistance(ind.iloc[:-1], DEFAULTS["indicators"]["support_resistance"])
    codes = [e.code for e in detect_events(ind, prev_levels, DEFAULTS["indicators"])]
    assert "breakout_resistance" in codes


# ------------------------------------------------------------------ Scoring
def test_score_mapping_edges():
    th = DEFAULTS["scoring"]["thresholds"]
    assert to_score(-1.0, th) == 1 and to_score(0.0, th) == 3 and to_score(1.0, th) == 5


def test_score_uptrend_vs_downtrend():
    rng = np.random.default_rng(3)
    up = 100 * np.exp(np.cumsum(0.003 + rng.normal(0, 0.01, 400)))
    down = 100 * np.exp(np.cumsum(-0.003 + rng.normal(0, 0.01, 400)))
    s_up = analyze("UP", frame(up), DEFAULTS).score
    s_down = analyze("DOWN", frame(down), DEFAULTS).score
    assert s_up.components["trend"] > 0.5 and s_down.components["trend"] < -0.5
    assert s_up.raw > s_down.raw
    for lang in ("de", "en"):
        t = T(lang)
        assert all(reason_text(r, t) for r in s_up.reasons)


# ------------------------------------------------------------------ flatex
@pytest.mark.parametrize("value,expected", [
    ("1.234,56 EUR", 1234.56), ("65,412", 65.412), ("-12,5 %", -12.5), ("1,234.56", 1234.56),
    ("1.234", 1234.0), ("12.5", 12.5), ("", None), ("--", None), (42, 42.0),
])
def test_parse_number(value, expected):
    assert parse_number(value) == expected


def test_column_mapping_synonyms():
    m = map_columns(["Bezeichnung", "ISIN", "Stück/Nominale", "Einstandskurs", "Kurs", "Kurswert in EUR", "Währung"])
    assert m["quantity"] == "Stück/Nominale" and m["cost_price"] == "Einstandskurs"
    assert m["price"] == "Kurs" and m["market_value"] == "Kurswert in EUR"


@pytest.mark.parametrize("name", ["flatex_depotbestand.csv", "flatex_depotbestand_html.xls"])
def test_flatex_depotbestand(name):
    res = parse_depotbestand(FIX / name)
    by_isin = {p["isin"]: p for p in res.positions}
    assert len(res.positions) == 7                       # Summenzeile übersprungen
    etf = by_isin["IE00B4L5Y983"]                         # zwei Zeilen zusammengefasst
    assert etf["quantity"] == pytest.approx(75.412)
    assert etf["cost_price"] == pytest.approx((65.412 * 82.15 + 10 * 95.0) / 75.412, rel=1e-6)
    assert by_isin["US0378331005"]["trade_currency"] == "USD"


def test_flatex_xlsx_cost_value():
    res = parse_depotbestand(FIX / "flatex_depot.xlsx")
    dte = {p["isin"]: p for p in res.positions}["DE0005557508"]
    assert dte["quantity"] == 200 and dte["cost_price"] == pytest.approx(22.0)


# ------------------------------------------------------------------ Börsenzeiten
def test_sessions():
    assert market_of("SAP.DE") == "EU" and market_of("AAPL") == "US" and market_of("VER.VI") == "EU"
    vie = ZoneInfo("Europe/Vienna")
    assert is_open("SAP.DE", datetime(2026, 10, 19, 10, 0, tzinfo=vie))
    assert not is_open("SAP.DE", datetime(2026, 10, 19, 18, 0, tzinfo=vie))
    assert is_open("SAP.DE", datetime(2026, 10, 19, 17, 45, tzinfo=vie), grace_minutes=20)
    assert is_open("AAPL", datetime(2026, 10, 19, 16, 0, tzinfo=vie))
    assert not is_open("AAPL", datetime(2026, 10, 18, 16, 0, tzinfo=vie))      # Sonntag


def test_deep_merge_override():
    merged = deep_merge(DEFAULTS["alerts"], {"daily_move": {"threshold_pct": 5}})
    assert merged["daily_move"]["threshold_pct"] == 5 and merged["daily_move"]["enabled"] is True


# ------------------------------------------------------------------ End-to-End (Demo)
@pytest.fixture
def demo_app(tmp_path, monkeypatch):
    cfg = tmp_path / "config"
    shutil.copytree(ROOT / "config", cfg)
    monkeypatch.setenv("PORTWATCHER_DATA_SOURCE", "demo")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    from portwatcher.alerts.telegram import LogNotifier
    from portwatcher.app import App
    notifier = LogNotifier()
    app = App(load_settings(cfg, tmp_path / "data"), notifier=notifier)
    app.provider = app.market.provider = app.resolver.provider = DemoProvider(as_of=date(2026, 10, 16), live_jitter=False)
    return app, notifier


def test_end_to_end_import_cycle_report(demo_app):
    app, notifier = demo_app
    from portwatcher.portfolio.model import write_import
    res = parse_depotbestand(FIX / "flatex_depotbestand.csv")
    positions, unresolved = write_import(app.settings, res, app.resolver)
    assert unresolved == ["DE000UNKNWN1"]
    tickers = {p["isin"]: p["ticker"] for p in positions}
    assert tickers["DE0007164600"] == "SAP.DE"            # Heimatbörse Xetra statt US-ADR
    assert tickers["IE00B4L5Y983"] == "EUNL.DE"           # UCITS-ETF auf Xetra
    assert tickers["US67066G1040"] == "NVDA"

    r1 = app.run_cycle(only_open=False, send=True)
    assert r1.portfolio is not None and len(r1.portfolio.positions) == 6
    assert r1.portfolio.total_value > 0 and r1.portfolio.hints
    assert set(r1.portfolio.positions["ticker"]) >= {"AAPL", "NVDA", "SAP.DE"}
    # USD-Werte werden in EUR umgerechnet (Demo-FX ~1,10)
    aapl = r1.portfolio.positions.set_index("ticker").loc["AAPL"]
    assert aapl["price_eur"] < aapl["price"]
    # Zweiter Lauf am selben Tag: keine Duplikate
    r2 = app.run_cycle(only_open=False, send=True)
    assert len(r2.alerts) == 0
    report = app.daily_report(send=True, refresh=False)
    assert "Tagesreport" in report and "Depot" in report and "Watchlist" in report
    assert notifier.sent                                   # Report ging an den Notifier


def test_level_alert_fires_once(demo_app):
    app, _ = demo_app
    from portwatcher.portfolio.model import Instrument
    app.refresh_data(["NVDA"])
    a = analyze("NVDA", app.market.ohlcv("NVDA"), app.settings.cfg)
    inst = Instrument(ticker="NVDA", name="NVIDIA", in_watchlist=True, levels=[{"below": a.last * 1.05, "note": "Test"}])
    first = app.engine.evaluate_instrument(inst, a, "USD", None)
    second = app.engine.evaluate_instrument(inst, a, "USD", None)
    assert any(x.rule == "price_level" for x in first)
    assert not any(x.rule == "price_level" for x in second)


def test_watchlist_add_and_remove(tmp_path):
    from portwatcher.portfolio.model import append_to_watchlist, remove_from_watchlist
    shutil.copytree(ROOT / "config", tmp_path / "config")
    cfg = tmp_path / "config"
    assert append_to_watchlist(cfg, "MSFT", "Test") is True
    assert append_to_watchlist(cfg, "MSFT") is False
    assert "MSFT" in [w["ticker"] for w in load_settings(cfg, tmp_path / "d").watchlist]
    assert remove_from_watchlist(cfg, "MSFT") is True
    assert remove_from_watchlist(cfg, "NVDA") is False       # hat Levels/Alerts -> nicht automatisch
    assert "MSFT" not in [w["ticker"] for w in load_settings(cfg, tmp_path / "d").watchlist]


# ------------------------------------------------------------------ yfinance-Adapter (ohne Netz, gemockt)
def test_yfinance_provider_normalizes():
    from portwatcher.data import providers
    from portwatcher.portfolio.resolver import IsinResolver

    idx = pd.DatetimeIndex(pd.bdate_range("2026-10-12", periods=5, tz="America/New_York"))
    cols = pd.MultiIndex.from_product([["AAPL", "SAP.DE"], ["Open", "High", "Low", "Close", "Adj Close", "Volume"]])
    raw = pd.DataFrame(np.arange(60, dtype=float).reshape(5, 12) + 1, index=idx, columns=cols)
    raw.loc[idx[2], ("SAP.DE", "Close")] = np.nan           # Feiertag an einer Börse

    class FakeSearch:
        def __init__(self, q, **kw):
            self.quotes = [{"symbol": "SAP", "exchange": "NYQ", "quoteType": "EQUITY", "shortname": "SAP ADR"},
                           {"symbol": "SAP.DE", "exchange": "GER", "quoteType": "EQUITY", "longname": "SAP SE"}]

    fake = types.SimpleNamespace(download=lambda *a, **k: raw, Search=FakeSearch, Ticker=None)
    p = providers.YFinanceProvider.__new__(providers.YFinanceProvider)
    p.yf, p.chunk_size, p.retries = fake, 25, 0
    out = p.history(["AAPL", "SAP.DE"], "2y")
    assert list(out["AAPL"].columns) == ["open", "high", "low", "close", "volume"]
    assert out["AAPL"].index.tz is None and len(out["AAPL"]) == 5
    assert len(out["SAP.DE"]) == 4
    r = IsinResolver(p, Path(tempfile.mkdtemp()) / "c.yaml", ["GER", "NMS"])
    assert r.resolve("DE0007164600") == "SAP.DE"


def test_worker_schedules_jobs(monkeypatch, demo_app):
    from apscheduler.schedulers.blocking import BlockingScheduler
    from portwatcher import worker
    app, _ = demo_app
    captured = {}
    monkeypatch.setattr(worker, "App", lambda: app)
    monkeypatch.setattr(BlockingScheduler, "start", lambda self: captured.setdefault("jobs", self.get_jobs()))
    worker.run_worker()
    assert {j.id for j in captured["jobs"]} == {"cycle", "daily_report", "settings"}


def test_banner_and_version():
    from portwatcher import __version__
    from portwatcher.__main__ import main
    from portwatcher.banner import LOGO, banner
    width = max(len(line) for line in LOGO.splitlines())
    for lang, lamp in (("de", "Klumpen"), ("en", "Concentration")):
        plain = banner(color=False, lang=lang)
        assert __version__ in plain and "quiet until it matters" in plain and lamp in plain
        assert all(len(line) <= width for line in plain.splitlines())
    assert "\033[" in banner(color=True) and main(["intro"]) == 0
