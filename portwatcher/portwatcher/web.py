"""Web-Oberfläche: JSON-API über dem Kern und die statische Cockpit-UI.

Start:  python -m portwatcher web     (http://127.0.0.1:8501)
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .analysis.analyze import Analysis, analyze
from .analysis.scoring import CATEGORY_LABELS, role_hint
from .analysis.signals import SHORT_LABELS, event_history
from .app import DISCLAIMER, App
from .portfolio.flatex import parse_depotbestand
from .portfolio.health import PortfolioView
from .portfolio.model import Instrument, append_to_watchlist, remove_from_watchlist, write_import

log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-=^]{0,19}$")
MAX_UPLOAD = 5 * 1024 * 1024

# Kontrollleuchten des Depots: Schlüssel, Beschriftung, Hinweis-Arten
LAMPS = [
    ("drawdown", "Drawdown", ("drawdown", "performance")),
    ("concentration", "Klumpen", ("concentration",)),
    ("trend", "Trend", ("trend",)),
    ("score", "Score", ("score",)),
    ("stop", "Stops", ("stop",)),
]
LEVEL_RANK = {"ok": 0, "info": 1, "warn": 2}


class WatchIn(BaseModel):
    ticker: str
    note: str | None = None


class CommitIn(BaseModel):
    upload_id: str
    tickers: dict[str, str] = {}


# ---------------------------------------------------------------------------
# Hilfen für JSON
# ---------------------------------------------------------------------------
def fnum(x, nd: int | None = None) -> float | None:
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, nd) if nd is not None else x


def series_points(s: pd.Series, nd: int = 4) -> list[dict]:
    s = s.dropna()
    return [{"time": t.strftime("%Y-%m-%d"), "value": round(float(v), nd)} for t, v in s.items()]


def clean_ticker(raw: str) -> str:
    t = (raw or "").strip().upper()
    if not TICKER_RE.match(t):
        raise HTTPException(400, f"„{raw}“ ist kein gültiges Symbol. Beispiele: NVDA, SAP.DE, VER.VI.")
    return t


# ---------------------------------------------------------------------------
# Momentaufnahme (gecacht, bis sich Kurse oder Konfiguration ändern)
# ---------------------------------------------------------------------------
@dataclass
class Snapshot:
    key: tuple
    created: float
    instruments: dict[str, Instrument]
    analyses: dict[str, Analysis]
    view: PortfolioView


class Service:
    def __init__(self, core: App):
        self.core = core
        self._snap: Snapshot | None = None
        self._lock = threading.Lock()
        self.warming = False

    def _key(self) -> tuple:
        s = self.core.settings
        files = [s.config_dir / "config.yaml", s.config_dir / "watchlist.yaml", s.config_dir / "portfolio.yaml",
                 s.import_path]
        mtimes = tuple(f.stat().st_mtime if f.exists() else 0 for f in files)
        return (self.core.store.last_fetch(), self.core.store.get_state("last_cycle"), mtimes)

    def invalidate(self) -> None:
        self._snap = None

    def snapshot(self) -> Snapshot:
        key = self._key()
        with self._lock:
            snap = self._snap
            if snap and snap.key == key and time.time() - snap.created < 600:
                return snap
            core = self.core
            with core.lock:
                core.reload()
                inst = core.instruments()
                analyses = core.analyze_all(core.all_tickers(inst))
                view = core.portfolio_view(inst, analyses)
            self._snap = Snapshot(self._key(), time.time(), inst, analyses, view)
            return self._snap

    def warm_up(self) -> None:
        """Beim Start fehlende Kurse laden, damit die UI sofort etwas zeigt."""
        core = self.core
        try:
            inst = core.instruments()
            missing = [t for t in core.all_tickers(inst) if core.market.ohlcv(t).empty]
            if missing:
                self.warming = True
                log.info("Lade Kurse für %d Werte …", len(missing))
                core.refresh_data(missing)
        except Exception:
            log.exception("Erstes Laden der Kurse fehlgeschlagen")
        finally:
            self.warming = False
            self.invalidate()


# ---------------------------------------------------------------------------
# Aufbereitung
# ---------------------------------------------------------------------------
def lamps_from_hints(hints: list[dict]) -> list[dict]:
    out = []
    for key, label, kinds in LAMPS:
        hs = [h for h in hints if h.get("kind") in kinds]
        level = max((h["level"] for h in hs), key=LEVEL_RANK.get, default="ok")
        out.append({"key": key, "label": label, "level": level,
                    "hints": [{"level": h["level"], "text": h["text"], "tickers": h["tickers"]} for h in hs]})
    return out


def depot_payload(view: PortfolioView, cfg: dict) -> dict | None:
    if view.empty:
        return None
    pc = cfg["alerts"]["portfolio"]
    series = []
    if not view.series.empty:
        for t, row in view.series.iterrows():
            series.append({"time": t.strftime("%Y-%m-%d"), "value": fnum(row["value"], 2),
                           "benchmark": fnum(row.get("benchmark"), 2)})
    return {
        "total_value": fnum(view.total_value, 2),
        "total_cost": fnum(view.total_cost, 2),
        "day_change": fnum(view.day_change, 2),
        "day_pct": fnum(view.day_pct, 3),
        "pnl": fnum(view.pnl, 2),
        "pnl_pct": fnum(view.pnl_pct, 3),
        "drawdown_pct": fnum(view.drawdown_pct, 3),
        "max_drawdown_1y": fnum(view.max_drawdown_1y, 3),
        "total_risk": fnum(view.total_risk, 2),
        "risk_pct": fnum(view.total_risk / view.total_value * 100, 3) if view.total_risk and view.total_value else None,
        "perf": [{"label": k, "value": fnum(p, 3), "benchmark": fnum(b, 3)} for k, (p, b) in view.perf.items()],
        "sectors": [{"name": n, "pct": fnum(w, 3)} for n, w in view.sector_weights.items()],
        "hints": [{"level": h["level"], "text": h["text"], "tickers": h["tickers"], "kind": h["kind"]} for h in view.hints],
        "lamps": lamps_from_hints(view.hints),
        "limits": {"position": pc["max_position_weight_pct"], "sector": pc["max_sector_weight_pct"],
                   "drawdown": pc["max_drawdown_pct"], "etf_exempt": pc.get("position_limit_ignores_etfs", True)},
        "series": series,
    }


def position_payload(row: dict) -> dict:
    keys2 = ("value_eur", "cost_eur", "pnl_eur", "day_eur", "risk_eur")
    keys4 = ("price", "price_eur", "cost_trade", "stop_price")
    out = {k: fnum(row.get(k), 2) for k in keys2}
    out.update({k: fnum(row.get(k), 4) for k in keys4})
    out.update({
        "quantity": fnum(row.get("quantity"), 6), "pnl_pct": fnum(row.get("pnl_pct"), 3),
        "weight_pct": fnum(row.get("weight_pct"), 3), "stop_dist_pct": fnum(row.get("stop_dist_pct"), 3),
        "stop_desc": row.get("stop_desc"), "above_sma200": row.get("above_sma200"),
    })
    return out


def create_app(core: App | None = None, warm: bool = True) -> FastAPI:
    core = core or App()
    svc = Service(core)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if warm:
            threading.Thread(target=svc.warm_up, daemon=True).start()
        yield

    api = FastAPI(title="PortWatcher", lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    api.state.core = core
    api.state.svc = svc

    # ------------------------------------------------------------------ Lesen
    @api.get("/api/state")
    def state() -> dict:
        snap = svc.snapshot()
        s = core.settings
        pos = {r["ticker"]: r for r in snap.view.positions.to_dict("records")} if not snap.view.empty else {}
        items = []
        for t, inst in snap.instruments.items():
            a = snap.analyses.get(t)
            meta = core.market.meta(t)
            item = {
                "ticker": t, "name": inst.name or meta.get("name") or t, "role": inst.role,
                "in_portfolio": inst.in_portfolio, "in_watchlist": inst.in_watchlist,
                "currency": meta.get("currency"), "sector": inst.sector or meta.get("sector"),
                "has_data": a is not None, "position": position_payload(pos[t]) if t in pos else None,
            }
            if a is not None:
                closes = a.ind["close"].tail(90)
                item.update({
                    "last": fnum(a.last, 4), "day_pct": fnum(a.day_pct, 3),
                    "day_abs": fnum(a.last - a.prev_close, 4) if a.prev_close else None,
                    "date": a.date, "score": a.score.score, "score_label": a.score.label,
                    "hint": role_hint(a.score.score, inst.role),
                    "spark": [round(float(v), 4) for v in closes],
                    "events": [{"code": e.code, "short": SHORT_LABELS.get(e.code, e.code), "direction": e.direction}
                               for e in a.events],
                })
            items.append(item)
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        return {
            "meta": {
                "data_source": s.data_source, "telegram": bool(core.notifier.configured),
                "last_fetch": core.store.last_fetch(), "last_cycle": core.store.get_state("last_cycle"),
                "warming": svc.warming, "benchmark": s.cfg["benchmark"].get("name"),
                "benchmark_ticker": core.benchmark, "disclaimer": DISCLAIMER,
                "check_interval": s.cfg["schedule"]["check_interval_minutes"],
            },
            "depot": depot_payload(snap.view, s.cfg),
            "instruments": items,
            "alerts_24h": len(core.store.list_alerts(since_iso=since)),
        }

    @api.get("/api/instrument/{ticker}")
    def instrument(ticker: str) -> dict:
        t = clean_ticker(ticker)
        snap = svc.snapshot()
        a = snap.analyses.get(t)
        inst = snap.instruments.get(t)
        if a is None:
            df = core.market.ohlcv(t)
            if df.empty:
                try:
                    core.refresh_data([t])
                except Exception as exc:
                    log.warning("Abruf %s fehlgeschlagen: %s", t, exc)
                df = core.market.ohlcv(t)
            a = analyze(t, df, core.settings.cfg)
            if a is None:
                raise HTTPException(404, f"Für {t} gibt es keine oder zu wenige Kursdaten. Stimmt das Symbol? "
                                         "Europäische Börsen brauchen ein Suffix, z.B. SAP.DE oder VER.VI.")
        meta = core.market.meta(t)
        icfg = core.settings.cfg["indicators"]
        ind = a.ind
        days = ind.index.strftime("%Y-%m-%d")
        candles = [{"time": d, "open": round(float(o), 4), "high": round(float(h), 4), "low": round(float(lo), 4),
                    "close": round(float(c), 4)}
                   for d, o, h, lo, c in zip(days, ind["open"], ind["high"], ind["low"], ind["close"])]
        volume = [{"time": d, "value": float(v), "up": bool(c >= o)}
                  for d, v, o, c in zip(days, ind["volume"], ind["open"], ind["close"]) if pd.notna(v)]
        lines = {c: series_points(ind[c]) for c in ("sma_20", "sma_50", "sma_200", "ema_20", "bb_upper", "bb_lower")
                 if c in ind}
        ev = event_history(ind, icfg)
        events = [{"time": r["date"].strftime("%Y-%m-%d"), "code": r["code"], "label": r["label"],
                   "short": SHORT_LABELS.get(r["code"], r["code"]), "direction": int(r["direction"])}
                  for _, r in ev.iterrows()]
        sup, res = a.nearest()
        last = a.last
        tail = ind.tail(252)
        role = inst.role if inst else "watchlist"
        position = None
        if inst and inst.in_portfolio and not snap.view.empty:
            rows = snap.view.positions[snap.view.positions["ticker"] == t].to_dict("records")
            position = position_payload(rows[0]) if rows else None
        alerts = core.store.list_alerts(limit=12, ticker=t)
        return {
            "ticker": t, "name": (inst.name if inst else None) or meta.get("name") or t,
            "currency": meta.get("currency"), "exchange": meta.get("exchange"),
            "sector": (inst.sector if inst else None) or meta.get("sector"),
            "role": role, "tracked": inst is not None, "in_portfolio": bool(inst and inst.in_portfolio),
            "in_watchlist": bool(inst and inst.in_watchlist),
            "last": fnum(last, 4), "prev_close": fnum(a.prev_close, 4), "day_pct": fnum(a.day_pct, 3),
            "day_abs": fnum(last - a.prev_close, 4) if a.prev_close else None, "date": a.date,
            "candles": candles, "volume": volume, "lines": lines,
            "rsi": series_points(ind["rsi"], 2), "macd": series_points(ind["macd"]),
            "macd_signal": series_points(ind["macd_signal"]), "macd_hist": series_points(ind["macd_hist"]),
            "levels": [{**lv.as_dict(), "dist_pct": fnum((lv.price / last - 1) * 100, 3)} for lv in a.levels],
            "user_levels": [{"side": side, "price": float(lv[side]), "note": lv.get("note")}
                            for lv in (inst.levels if inst else []) for side in ("below", "above") if side in lv],
            "events": events,
            "today_events": [e.as_dict() for e in a.events],
            "score": {**a.score.as_dict(), "hint": role_hint(a.score.score, role),
                      "categories": CATEGORY_LABELS, "weights": core.settings.cfg["scoring"]["weights"]},
            "nearest": {
                "support": {"price": fnum(sup.price, 4), "dist_pct": fnum((sup.price / last - 1) * 100, 3),
                            "touches": sup.touches} if sup else None,
                "resistance": {"price": fnum(res.price, 4), "dist_pct": fnum((res.price / last - 1) * 100, 3),
                               "touches": res.touches} if res else None,
            },
            "stats": {
                "rsi": fnum(ind["rsi"].iloc[-1], 1), "atr_pct": fnum(ind["atr_pct"].iloc[-1], 2),
                "high_52w": fnum(tail["high"].max(), 4), "low_52w": fnum(tail["low"].min(), 4),
                "sma_200": fnum(ind["sma_200"].iloc[-1], 4) if "sma_200" in ind else None,
                "dist_sma200_pct": fnum((last / ind["sma_200"].iloc[-1] - 1) * 100, 3)
                if "sma_200" in ind and pd.notna(ind["sma_200"].iloc[-1]) else None,
            },
            "position": position,
            "alerts": [{"ts": r["ts"].isoformat(), "severity": r["severity"], "title": r["title"],
                        "message": r["message"]} for r in alerts.to_dict("records")] if not alerts.empty else [],
            "rsi_bounds": [icfg["rsi_oversold"], icfg["rsi_overbought"]],
        }

    @api.get("/api/alerts")
    def alerts(days: int = 7, ticker: str | None = None, limit: int = 300) -> dict:
        since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))).isoformat()
        df = core.store.list_alerts(limit=max(1, min(limit, 2000)), since_iso=since,
                                    ticker=clean_ticker(ticker) if ticker else None)
        rows = [] if df.empty else df.to_dict("records")
        return {"alerts": [{"id": int(r["id"]), "ts": r["ts"].isoformat(), "ticker": r["ticker"], "rule": r["rule"],
                            "severity": r["severity"], "title": r["title"], "message": r["message"],
                            "sent": bool(r["sent"])} for r in rows]}

    # ------------------------------------------------------------------ Aktionen
    @api.post("/api/refresh")
    def refresh() -> dict:
        inst = core.instruments()
        core.refresh_data(core.all_tickers(inst))
        svc.invalidate()
        return {"ok": True, "last_fetch": core.store.last_fetch()}

    @api.post("/api/check")
    def check() -> dict:
        res = core.run_cycle(only_open=False, send=True)
        svc.invalidate()
        return {"checked": len(res.checked), "new": len(res.alerts), "telegram": bool(core.notifier.configured),
                "alerts": [{"severity": a.severity, "title": a.title} for a in res.alerts]}

    @api.post("/api/report")
    def report() -> dict:
        text = core.daily_report(send=True)
        svc.invalidate()
        return {"telegram": bool(core.notifier.configured), "text": text}

    @api.post("/api/telegram/test")
    def telegram_test() -> dict:
        if not core.notifier.configured:
            return {"ok": False, "configured": False}
        return {"ok": core.notifier.send("✅ <b>PortWatcher</b> ist verbunden."), "configured": True}

    @api.post("/api/watchlist")
    def watch_add(body: WatchIn) -> dict:
        t = clean_ticker(body.ticker)
        if core.market.ohlcv(t).empty:
            data = core.provider.history([t], period="1y").get(t)
            if data is None or data.empty:
                raise HTTPException(404, f"Keine Kurse für {t} gefunden. Europäische Börsen brauchen ein Suffix, "
                                         "z.B. SAP.DE (Xetra) oder VER.VI (Wien).")
        added = append_to_watchlist(core.settings.config_dir, t, body.note)
        core.reload()
        core.refresh_data([t])
        svc.invalidate()
        return {"ticker": t, "added": added}

    @api.delete("/api/watchlist/{ticker}")
    def watch_remove(ticker: str) -> dict:
        t = clean_ticker(ticker)
        if not remove_from_watchlist(core.settings.config_dir, t):
            raise HTTPException(409, f"{t} hat in config/watchlist.yaml eigene Levels oder Regeln. "
                                     "Bitte dort von Hand entfernen.")
        svc.invalidate()
        return {"ticker": t, "removed": True}

    @api.post("/api/import/preview")
    async def import_preview(file: UploadFile = File(...)) -> dict:
        raw = await file.read()
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(413, "Die Datei ist größer als 5 MB. Ist es wirklich der Depotbestand?")
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".csv", ".txt", ".xls", ".xlsx", ".html", ".htm"):
            raise HTTPException(400, "Bitte eine CSV-, XLS- oder XLSX-Datei aus flatex hochladen.")
        uploads = core.settings.data_dir / "uploads"
        uploads.mkdir(parents=True, exist_ok=True)
        upload_id = uuid.uuid4().hex
        path = uploads / f"{upload_id}{suffix}"
        path.write_bytes(raw)
        try:
            result = parse_depotbestand(path)
        except Exception as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(422, f"Die Datei ließ sich nicht lesen: {exc}")
        positions = []
        for p in result.positions:
            cands = core.resolver.candidates(p["isin"])[:6]
            positions.append({**p, "ticker": core.resolver.resolve(p["isin"]) or "",
                              "candidates": [{"symbol": c["symbol"], "exchange": c.get("exchange"),
                                              "name": c.get("name")} for c in cands]})
        return {"upload_id": upload_id, "filename": file.filename, "mapping": result.column_mapping,
                "warnings": result.warnings, "skipped_rows": result.skipped_rows, "positions": positions}

    @api.post("/api/import/commit")
    def import_commit(body: CommitIn) -> dict:
        if not re.fullmatch(r"[0-9a-f]{32}", body.upload_id):
            raise HTTPException(400, "Ungültiger Upload.")
        files = list((core.settings.data_dir / "uploads").glob(f"{body.upload_id}.*"))
        if not files:
            raise HTTPException(404, "Der Upload ist nicht mehr vorhanden. Bitte die Datei noch einmal wählen.")
        result = parse_depotbestand(files[0])
        manual = {isin: clean_ticker(tk) for isin, tk in body.tickers.items() if tk and tk.strip()}
        positions, unresolved = write_import(core.settings, result, core.resolver, manual)
        core.reload()
        core.refresh_data([p["ticker"] for p in positions if p.get("ticker")])
        svc.invalidate()
        return {"count": len(positions) - len(unresolved), "unresolved": unresolved}

    # ------------------------------------------------------------------ UI
    api.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @api.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @api.get("/healthz", include_in_schema=False)
    def health() -> dict:
        return {"ok": True}

    return api


def __getattr__(name: str):
    # `uvicorn portwatcher.web:app` – App erst beim Zugriff bauen (Tests importieren das Modul ohne Seiteneffekte)
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
