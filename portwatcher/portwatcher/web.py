"""Web-Oberfläche: JSON-API über dem Kern und die statische Cockpit-UI.

Start:  python -m portwatcher web     (http://127.0.0.1:8501)

Sprache: Jede Anfrage darf `?lang=de|en` oder den Header `X-Lang` mitgeben; alle
Texte der Antwort (Gründe, Hinweise, Fehler) kommen dann in dieser Sprache.
Ohne Angabe gilt `general.language` aus config.yaml.
"""
from __future__ import annotations

import json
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
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .analysis.analyze import Analysis, analyze
from .analysis.scoring import CATEGORIES, advice_key, reason_text
from .analysis.signals import event_history
from . import __version__, usersettings
from .app import App
from .benchmarks import current as current_benchmark, payload as benchmark_payload
from .i18n import T
from .portfolio.flatex import ImportProblem
from .portfolio.health import PortfolioView, hint_text
from .portfolio.imports import MAP_FIELDS, NeedsMapping, parse_file, save_profile
from .portfolio.model import (COCKPIT, Instrument, append_to_watchlist, data_files, delete_depot, depot_id,
                              list_depots, load_cockpit_positions, position_key, remove_from_watchlist,
                              save_cockpit_positions, write_import)

log = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"
TICKER_RE = re.compile(r"^\^?[A-Z0-9][A-Z0-9.\-=^]{0,19}$")
MAX_UPLOAD = 5 * 1024 * 1024

# Kontrollleuchten des Depots: Schlüssel und die Hinweis-Arten, die sie zusammenfassen
LAMPS = [
    ("drawdown", ("drawdown", "performance")),
    ("concentration", ("concentration",)),
    ("trend", ("trend",)),
    ("score", ("score",)),
    ("stop", ("stop",)),
]
LEVEL_RANK = {"ok": 0, "info": 1, "warn": 2}


class WatchIn(BaseModel):
    ticker: str
    note: str | None = None


class CommitIn(BaseModel):
    upload_id: str
    tickers: dict[str, str] = {}
    depot: str | None = Field(default=None, max_length=40)
    mapping: dict[str, str] | None = None


class MappingIn(BaseModel):
    upload_id: str
    mapping: dict[str, str]


class PositionIn(BaseModel):
    ticker: str
    quantity: float = Field(gt=0, lt=1e12)
    cost_price: float | None = Field(default=None, ge=0, lt=1e9)
    cost_currency: str | None = Field(default=None, max_length=3)
    name: str | None = Field(default=None, max_length=80)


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


def clean_ticker(raw: str, t: T) -> str:
    tk = (raw or "").strip().upper()
    if not TICKER_RE.match(tk):
        raise HTTPException(400, t("e.bad_ticker", raw=raw))
    return tk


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
                 s.import_path, usersettings.path(s.data_dir), *data_files(s)]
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
def alert_text(r: dict, lang: str) -> tuple[str, str, bool]:
    """Titel und Text eines gespeicherten Alerts in der gewünschten Sprache.

    Liefert zusätzlich, ob die Sprache vorhanden war (alte Alerts gibt es nur in einer).
    """
    raw = r.get("texts")
    if isinstance(raw, str) and raw:
        try:
            texts = json.loads(raw)
            if lang in texts:
                title, message = texts[lang]
                return title, message, True
        except (ValueError, TypeError):
            pass
    return r["title"], r["message"], False


def alert_payload(r: dict, t: T, full: bool = True) -> dict:
    title, message, ok = alert_text(r, t.lang)
    out = {"ts": r["ts"].isoformat(), "severity": r["severity"], "title": title, "message": message,
           "translated": ok}
    if full:
        out.update({"id": int(r["id"]), "ticker": r["ticker"], "rule": r["rule"], "sent": bool(r["sent"])})
    return out


def hint_payload(h: dict, t: T) -> dict:
    return {"level": h["level"], "kind": h["kind"], "tickers": h["tickers"], "text": hint_text(h, t)}


def lamps_from_hints(hints: list[dict], t: T) -> list[dict]:
    out = []
    for key, kinds in LAMPS:
        hs = [h for h in hints if h.get("kind") in kinds]
        level = max((h["level"] for h in hs), key=LEVEL_RANK.get, default="ok")
        out.append({"key": key, "label": t(f"lamp.{key}"), "level": level, "hints": [hint_payload(h, t) for h in hs]})
    return out


def depot_payload(view: PortfolioView, cfg: dict, t: T) -> dict | None:
    if view.empty:
        return None
    pc = cfg["alerts"]["portfolio"]
    series = []
    if not view.series.empty:
        for d, row in view.series.iterrows():
            series.append({"time": d.strftime("%Y-%m-%d"), "value": fnum(row["value"], 2),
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
        "perf": [{"key": k, "label": t(f"perf.{k}"), "value": fnum(p, 3), "benchmark": fnum(b, 3)}
                 for k, (p, b) in view.perf.items()],
        "sectors": [{"key": n, "name": t.sector(n), "pct": fnum(w, 3)} for n, w in view.sector_weights.items()],
        "hints": [hint_payload(h, t) for h in view.hints],
        "lamps": lamps_from_hints(view.hints, t),
        "limits": {"position": pc["max_position_weight_pct"], "sector": pc["max_sector_weight_pct"],
                   "drawdown": pc["max_drawdown_pct"], "etf_exempt": pc.get("position_limit_ignores_etfs", True)},
        "series": series,
    }


def depot_label(source: str, t: T) -> str:
    """Anzeigename eines Depots; Positionen aus dem Cockpit und config/portfolio.yaml übersetzt."""
    if source == COCKPIT:
        return t("depot.cockpit")
    if source == "config":
        return t("depot.config")
    return source


def position_payload(row: dict, t: T) -> dict:
    keys2 = ("value_eur", "cost_eur", "pnl_eur", "day_eur", "risk_eur")
    keys4 = ("price", "price_eur", "cost_trade", "stop_price")
    out = {k: fnum(row.get(k), 2) for k in keys2}
    out.update({k: fnum(row.get(k), 4) for k in keys4})
    out.update({
        "quantity": fnum(row.get("quantity"), 6), "pnl_pct": fnum(row.get("pnl_pct"), 3),
        "weight_pct": fnum(row.get("weight_pct"), 3), "stop_dist_pct": fnum(row.get("stop_dist_pct"), 3),
        "stop_desc": t(row["stop_desc_key"], **(row.get("stop_desc_params") or {})) if row.get("stop_desc_key") else None,
        "above_sma200": row.get("above_sma200"),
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

    def tr(request: Request) -> T:
        return T(request.query_params.get("lang") or request.headers.get("x-lang") or core.settings.lang)

    # ------------------------------------------------------------------ Lesen
    @api.get("/api/state")
    def state(request: Request) -> dict:
        t = tr(request)
        snap = svc.snapshot()
        s = core.settings
        pos = {r["ticker"]: r for r in snap.view.positions.to_dict("records")} if not snap.view.empty else {}
        items = []
        for tk, inst in snap.instruments.items():
            a = snap.analyses.get(tk)
            meta = core.market.meta(tk)
            sector = inst.sector or meta.get("sector")
            item = {
                "ticker": tk, "name": inst.name or meta.get("name") or tk, "role": inst.role,
                "in_portfolio": inst.in_portfolio, "in_watchlist": inst.in_watchlist,
                "currency": meta.get("currency"), "sector": sector, "sector_name": t.sector(sector),
                "sources": [depot_label(x, t) for x in inst.sources],
                "has_data": a is not None, "position": position_payload(pos[tk], t) if tk in pos else None,
            }
            if a is not None:
                closes = a.ind["close"].tail(90)
                item.update({
                    "last": fnum(a.last, 4), "day_pct": fnum(a.day_pct, 3),
                    "day_abs": fnum(a.last - a.prev_close, 4) if a.prev_close else None,
                    "date": a.date, "score": a.score.score, "score_label": t(a.score.label_key),
                    "advice": t(advice_key(a.score.score, inst.role)),
                    "spark": [round(float(v), 4) for v in closes],
                    "events": [e.as_dict(t) for e in a.events],
                })
            items.append(item)
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        return {
            "meta": {
                "lang": t.lang, "alert_lang": s.lang,
                "data_source": s.data_source, "telegram": bool(core.notifier.configured),
                "last_fetch": core.store.last_fetch(), "last_cycle": core.store.get_state("last_cycle"),
                "warming": svc.warming, "benchmark": benchmark_payload(current_benchmark(s.cfg), t),
                "disclaimer": t("disclaimer"), "version": __version__,
                "desktop": getattr(api.state, "desktop", None) is not None,
                "check_interval": s.cfg["schedule"]["check_interval_minutes"],
            },
            "depot": depot_payload(snap.view, s.cfg, t),
            "instruments": items,
            "alerts_24h": len(core.store.list_alerts(since_iso=since)),
        }

    @api.get("/api/instrument/{ticker}")
    def instrument(ticker: str, request: Request) -> dict:
        t = tr(request)
        tk = clean_ticker(ticker, t)
        snap = svc.snapshot()
        a = snap.analyses.get(tk)
        inst = snap.instruments.get(tk)
        if a is None:
            df = core.market.ohlcv(tk)
            if df.empty:
                try:
                    core.refresh_data([tk])
                except Exception as exc:
                    log.warning("Abruf %s fehlgeschlagen: %s", tk, exc)
                df = core.market.ohlcv(tk)
            a = analyze(tk, df, core.settings.cfg)
            if a is None:
                raise HTTPException(404, t("e.no_data", t=tk))
        meta = core.market.meta(tk)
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
        events = [{"time": r["date"].strftime("%Y-%m-%d"), "code": r["code"],
                   "label": t(f"sig.{r['code']}", **r["params"]), "direction": int(r["direction"])}
                  for _, r in ev.iterrows()]
        sup, res = a.nearest()
        last = a.last
        tail = ind.tail(252)
        role = inst.role if inst else "watchlist"
        position = None
        if inst and inst.in_portfolio and not snap.view.empty:
            rows = snap.view.positions[snap.view.positions["ticker"] == tk].to_dict("records")
            position = position_payload(rows[0], t) if rows else None
        alerts = core.store.list_alerts(limit=12, ticker=tk)
        sector = (inst.sector if inst else None) or meta.get("sector")
        reasons = [{"category": r["category"], "sign": r["sign"], "text": reason_text(r, t)} for r in a.score.reasons]
        return {
            "ticker": tk, "name": (inst.name if inst else None) or meta.get("name") or tk,
            "currency": meta.get("currency"), "exchange": meta.get("exchange"),
            "sector": sector, "sector_name": t.sector(sector) if sector else None,
            "role": role, "tracked": inst is not None, "in_portfolio": bool(inst and inst.in_portfolio),
            "in_watchlist": bool(inst and inst.in_watchlist),
            "sources": [depot_label(x, t) for x in (inst.sources if inst else [])],
            "cockpit": bool(inst and COCKPIT in inst.sources),
            "last": fnum(last, 4), "prev_close": fnum(a.prev_close, 4), "day_pct": fnum(a.day_pct, 3),
            "day_abs": fnum(last - a.prev_close, 4) if a.prev_close else None, "date": a.date,
            "candles": candles, "volume": volume, "lines": lines,
            "rsi": series_points(ind["rsi"], 2), "macd": series_points(ind["macd"]),
            "macd_signal": series_points(ind["macd_signal"]), "macd_hist": series_points(ind["macd_hist"]),
            "levels": [{**lv.as_dict(), "dist_pct": fnum((lv.price / last - 1) * 100, 3)} for lv in a.levels],
            "user_levels": [{"side": side, "price": float(lv[side]), "note": lv.get("note")}
                            for lv in (inst.levels if inst else []) for side in ("below", "above") if side in lv],
            "events": events,
            "today_events": [e.as_dict(t) for e in a.events],
            "score": {
                "score": a.score.score, "raw": round(a.score.raw, 3), "label": t(a.score.label_key),
                "advice": t(advice_key(a.score.score, role)),
                "components": {k: round(v, 3) for k, v in a.score.components.items()},
                "reasons": reasons,
                "categories": {k: t(f"cat.{k}") for k in (*CATEGORIES, "events")},
                "weights": core.settings.cfg["scoring"]["weights"],
            },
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
            "alerts": [alert_payload(r, t, full=False) for r in alerts.to_dict("records")] if not alerts.empty else [],
            "rsi_bounds": [icfg["rsi_oversold"], icfg["rsi_overbought"]],
        }

    @api.get("/api/alerts")
    def alerts(request: Request, days: int = 7, ticker: str | None = None, limit: int = 300) -> dict:
        t = tr(request)
        since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))).isoformat()
        df = core.store.list_alerts(limit=max(1, min(limit, 2000)), since_iso=since,
                                    ticker=clean_ticker(ticker, t) if ticker else None)
        rows = [] if df.empty else df.to_dict("records")
        return {"alerts": [alert_payload(r, t) for r in rows]}

    # ------------------------------------------------------------------ Aktionen
    @api.post("/api/refresh")
    def refresh() -> dict:
        inst = core.instruments()
        core.refresh_data(core.all_tickers(inst))
        svc.invalidate()
        return {"ok": True, "last_fetch": core.store.last_fetch()}

    @api.post("/api/check")
    def check(request: Request) -> dict:
        t = tr(request)
        res = core.run_cycle(only_open=False, send=True)
        svc.invalidate()
        return {"checked": len(res.checked), "new": len(res.alerts), "telegram": bool(core.notifier.configured),
                "alerts": [{"severity": a.severity, "title": (a.texts.get(t.lang) or [a.title])[0]}
                           for a in res.alerts]}

    @api.post("/api/report")
    def report() -> dict:
        text = core.daily_report(send=True)
        svc.invalidate()
        return {"telegram": bool(core.notifier.configured), "text": text}

    @api.post("/api/telegram/test")
    def telegram_test() -> dict:
        if not core.notifier.configured:
            return {"ok": False, "configured": False}
        return {"ok": core.notifier.send(T(core.settings.lang)("a.telegram_test")), "configured": True}

    @api.post("/api/watchlist")
    def watch_add(body: WatchIn, request: Request) -> dict:
        t = tr(request)
        tk = clean_ticker(body.ticker, t)
        if core.market.ohlcv(tk).empty:
            data = core.provider.history([tk], period="1y").get(tk)
            if data is None or data.empty:
                raise HTTPException(404, t("e.watch_no_prices", t=tk))
        added = append_to_watchlist(core.settings.config_dir, tk, body.note)
        core.reload()
        core.refresh_data([tk])
        svc.invalidate()
        return {"ticker": tk, "added": added}

    @api.delete("/api/watchlist/{ticker}")
    def watch_remove(ticker: str, request: Request) -> dict:
        t = tr(request)
        tk = clean_ticker(ticker, t)
        if not remove_from_watchlist(core.settings.config_dir, tk):
            raise HTTPException(409, t("e.watch_manual", t=tk))
        svc.invalidate()
        return {"ticker": tk, "removed": True}

    uploads_dir = core.settings.data_dir / "uploads"
    profiles = core.settings.data_dir / "import_profiles.json"

    def upload_file(upload_id: str, t: T) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", upload_id or ""):
            raise HTTPException(400, t("e.upload_invalid"))
        files = list(uploads_dir.glob(f"{upload_id}.*"))
        if not files:
            raise HTTPException(404, t("e.upload_gone"))
        return files[0]

    def parse_upload(path: Path, t: T, mapping: dict[str, str] | None = None):
        try:
            return parse_file(path, mapping=mapping, profiles=profiles)
        except NeedsMapping:
            raise
        except ImportProblem as exc:
            raise HTTPException(422, t(exc.key, **exc.params))
        except Exception as exc:
            log.exception("Import fehlgeschlagen")
            raise HTTPException(422, t("e.upload_read", err=str(exc)[:200]))

    def preview_payload(upload_id: str, filename: str, path: Path, t: T, mapping: dict[str, str] | None = None) -> dict:
        try:
            result = parse_upload(path, t, mapping)
        except NeedsMapping as nm:
            return {"upload_id": upload_id, "filename": filename, "needs_mapping": True, "fields": list(MAP_FIELDS),
                    "columns": nm.columns, "sample": nm.sample, "mapping": nm.guess,
                    "message": t("imp.needs_mapping")}
        positions = []
        for p in result.positions:
            key = position_key(p)
            ticker = p.get("ticker") or (core.resolver.resolve(p["isin"]) if p.get("isin") else None)
            cands = core.resolver.candidates(p["isin"])[:6] if p.get("isin") else []
            positions.append({**p, "key": key, "ticker": ticker or "",
                              "candidates": [{"symbol": c["symbol"], "exchange": c.get("exchange"),
                                              "name": c.get("name")} for c in cands]})
        existing = {d["id"]: d["name"] for d in list_depots(core.settings)}
        suggest = result.broker or "Import"
        return {"upload_id": upload_id, "filename": filename, "needs_mapping": False, "kind": result.kind,
                "broker": result.broker, "depot": suggest, "replaces": existing.get(depot_id(suggest)),
                "depots": [{"id": k, "name": v} for k, v in existing.items() if k != COCKPIT],
                "mapping": result.mapping, "warnings": [t.item(w) for w in result.warnings],
                "skipped_rows": result.skipped_rows, "positions": positions}

    @api.post("/api/import/preview")
    async def import_preview(request: Request, file: UploadFile = File(...)) -> dict:
        t = tr(request)
        raw = await file.read()
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(413, t("e.upload_size"))
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in (".csv", ".txt", ".xls", ".xlsx", ".html", ".htm", ".xml", ".zip", ".portfolio"):
            raise HTTPException(400, t("e.upload_type"))
        uploads_dir.mkdir(parents=True, exist_ok=True)
        upload_id = uuid.uuid4().hex
        path = uploads_dir / f"{upload_id}{suffix}"
        path.write_bytes(raw)
        try:
            return preview_payload(upload_id, file.filename or path.name, path, t)
        except HTTPException:
            path.unlink(missing_ok=True)
            raise

    @api.post("/api/import/mapping")
    def import_mapping(body: MappingIn, request: Request) -> dict:
        t = tr(request)
        path = upload_file(body.upload_id, t)
        mapping = {k: v for k, v in body.mapping.items() if k in MAP_FIELDS and v}
        out = preview_payload(body.upload_id, path.name, path, t, mapping)
        if not out["needs_mapping"]:
            from .portfolio.flatex import read_table
            save_profile(profiles, [str(c).strip() for c in read_table(path).columns], mapping)
        return out

    @api.post("/api/import/commit")
    def import_commit(body: CommitIn, request: Request) -> dict:
        t = tr(request)
        path = upload_file(body.upload_id, t)
        try:
            result = parse_upload(path, t, body.mapping)
        except NeedsMapping:
            raise HTTPException(422, t("imp.needs_mapping"))
        manual = {key: clean_ticker(tk, t) for key, tk in body.tickers.items() if tk and tk.strip()}
        positions, unresolved = write_import(core.settings, result, core.resolver, manual,
                                             depot=body.depot, broker=result.broker)
        path.unlink(missing_ok=True)
        core.reload()
        core.refresh_data([p["ticker"] for p in positions if p.get("ticker")])
        svc.invalidate()
        return {"count": len(positions) - len(unresolved), "unresolved": unresolved,
                "depot": (body.depot or result.broker or "Import")}

    # ------------------------------------------------------------------ Depots und eigene Positionen
    @api.get("/api/depots")
    def depots(request: Request) -> dict:
        t = tr(request)
        return {"depots": [{**d, "name": depot_label(d["id"] if d["id"] == COCKPIT else d["name"], t)}
                           for d in list_depots(core.settings)]}

    @api.delete("/api/depots/{depot}")
    def depot_delete(depot: str, request: Request) -> dict:
        t = tr(request)
        if not delete_depot(core.settings, depot):
            raise HTTPException(404, t("e.depot_unknown"))
        core.reload()
        svc.invalidate()
        return depots(request)

    def position_from(body: PositionIn, t: T, old: dict | None = None) -> dict:
        tk = clean_ticker(body.ticker, t)
        if core.market.ohlcv(tk).empty:
            data = core.provider.history([tk], period="1y").get(tk)
            if data is None or data.empty:
                raise HTTPException(404, t("e.watch_no_prices", t=tk))
        ccy = (body.cost_currency or core.market.currency(tk) or "EUR").upper()
        if not re.fullmatch(r"[A-Z]{3}", ccy):
            raise HTTPException(422, t("e.pos_currency"))
        pos = {"id": (old or {}).get("id"), "ticker": tk, "quantity": float(body.quantity),
               "cost_price": float(body.cost_price) if body.cost_price is not None else None,
               "cost_currency": ccy}
        if body.name:
            pos["name"] = body.name.strip()
        return {k: v for k, v in pos.items() if v is not None}

    @api.get("/api/positions")
    def positions_list() -> dict:
        return {"positions": load_cockpit_positions(core.settings)}

    @api.post("/api/positions")
    def position_add(body: PositionIn, request: Request) -> dict:
        t = tr(request)
        pos = position_from(body, t)
        items = load_cockpit_positions(core.settings)
        if any(p["ticker"] == pos["ticker"] for p in items):
            raise HTTPException(409, t("e.pos_exists", t=pos["ticker"]))
        items.append(pos)
        save_cockpit_positions(core.settings, items)
        core.reload()
        core.refresh_data([pos["ticker"]])
        svc.invalidate()
        return {"positions": items, "position": pos}

    @api.put("/api/positions/{pid}")
    def position_edit(pid: str, body: PositionIn, request: Request) -> dict:
        t = tr(request)
        items = load_cockpit_positions(core.settings)
        idx = next((i for i, p in enumerate(items) if p.get("id") == pid), None)
        if idx is None:
            raise HTTPException(404, t("e.pos_unknown"))
        items[idx] = position_from(body, t, items[idx])
        save_cockpit_positions(core.settings, items)
        core.reload()
        svc.invalidate()
        return {"positions": items, "position": items[idx]}

    @api.delete("/api/positions/{pid}")
    def position_delete(pid: str, request: Request) -> dict:
        t = tr(request)
        items = load_cockpit_positions(core.settings)
        rest = [p for p in items if p.get("id") != pid]
        if len(rest) == len(items):
            raise HTTPException(404, t("e.pos_unknown"))
        save_cockpit_positions(core.settings, rest)
        core.reload()
        svc.invalidate()
        return {"positions": rest}

    from .web_settings import add_settings_routes
    add_settings_routes(api, core, svc, tr, clean_ticker)

    # ------------------------------------------------------------------ UI
    api.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @api.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @api.get("/healthz", include_in_schema=False)
    def health() -> dict:
        return {"ok": True, "app": "portwatcher", "version": __version__}

    @api.post("/api/app/quit", include_in_schema=False)
    def quit_app(request: Request) -> dict:
        desk = getattr(api.state, "desktop", None)
        if desk is None:
            raise HTTPException(404, tr(request)("e.not_desktop"))
        threading.Timer(0.3, desk.stop).start()
        return {"ok": True}

    return api


def __getattr__(name: str):
    # `uvicorn portwatcher.web:app` – App erst beim Zugriff bauen (Tests importieren das Modul ohne Seiteneffekte)
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
