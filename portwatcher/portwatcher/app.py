"""Orchestrierung: lädt Konfiguration, aktualisiert Kurse, analysiert, erzeugt Alerts."""
from __future__ import annotations

import html
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from .alerts.engine import Alert, AlertEngine
from .alerts.telegram import Notifier, make_notifier
from .analysis.analyze import Analysis, analyze
from .analysis.scoring import role_hint
from .config import Settings, load_settings
from .data.market import MarketData
from .data.providers import make_provider
from .data.sessions import is_open
from .fmt import eur, pct
from .portfolio.health import PortfolioView, build_portfolio
from .portfolio.model import Instrument, load_instruments
from .portfolio.resolver import IsinResolver
from .store import Store

log = logging.getLogger(__name__)
DISCLAIMER = "Technische Heuristik, keine Anlageberatung."


@dataclass
class CycleResult:
    analyses: dict[str, Analysis] = field(default_factory=dict)
    portfolio: PortfolioView | None = None
    alerts: list[Alert] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)
    skipped_closed: list[str] = field(default_factory=list)


class App:
    def __init__(self, settings: Settings | None = None, notifier: Notifier | None = None):
        self.settings = settings or load_settings()
        s = self.settings
        self.lock = threading.RLock()            # Worker-Zyklus und UI-Aktionen nicht parallel
        self.store = Store(s.db_path)
        self.provider = make_provider(s.data_source)
        self.market = MarketData(self.provider, self.store, s.cfg["general"]["history_period"],
                                 s.cfg["general"]["base_currency"], s.tz)
        ir = s.cfg["isin_resolution"]
        self.resolver = IsinResolver(self.provider, s.isin_cache_path, ir["fallback_exchanges"], ir["prefer_home_market"])
        self.engine = AlertEngine(s, self.store)
        self.notifier = notifier or make_notifier(s.telegram_token, s.telegram_chat_id, s.cfg["telegram"]["enabled"])

    # ------------------------------------------------------------------
    def reload(self) -> None:
        """Konfiguration neu einlesen (z.B. nach Änderung der YAML-Dateien)."""
        self.settings = load_settings(self.settings.config_dir, self.settings.data_dir)
        self.engine = AlertEngine(self.settings, self.store)

    @property
    def benchmark(self) -> str | None:
        return self.settings.cfg["benchmark"].get("ticker")

    def instruments(self) -> dict[str, Instrument]:
        inst = load_instruments(self.settings, self.resolver)
        for t, i in inst.items():               # Name/Sektor aus Yahoo-Metadaten ergänzen (gecacht)
            meta = self.market.meta(t)
            mname = meta.get("name")
            # flatex liefert Namen in Großbuchstaben ("APPLE INC.") – dann den Yahoo-Namen nehmen
            if mname and mname != t and (not i.name or i.name.isupper()):
                i.name = mname
            i.name = i.name or t
            i.sector = i.sector or meta.get("sector")
        return inst

    def all_tickers(self, instruments: dict[str, Instrument]) -> list[str]:
        tickers = list(instruments)
        if self.benchmark:
            tickers.append(self.benchmark)
        return sorted(set(tickers))

    def refresh_data(self, tickers: list[str], force_full: bool = False) -> None:
        with self.lock:
            self.market.refresh(tickers, force_full=force_full)
            for t in tickers:
                self.market.meta(t)                                   # cached nach erstem Abruf
            fx = self.market.fx_tickers_for(tickers)
            if fx:
                self.market.refresh(fx, force_full=force_full)

    def analyze_all(self, tickers: list[str]) -> dict[str, Analysis]:
        out = {}
        for t in tickers:
            a = analyze(t, self.market.ohlcv(t), self.settings.cfg)
            if a is None:
                log.warning("%s: zu wenig Historie für Analyse", t)
                continue
            out[t] = a
        return out

    def portfolio_view(self, instruments: dict[str, Instrument], analyses: dict[str, Analysis]) -> PortfolioView:
        return build_portfolio(instruments, analyses, self.market, self.settings.cfg, self.store, self.benchmark)

    # ------------------------------------------------------------------
    def run_cycle(self, only_open: bool = True, send: bool = True, force_full: bool = False) -> CycleResult:
        """Ein Prüflauf. only_open: nur Ticker aktualisieren, deren Börse gerade offen ist."""
        with self.lock:
            self.reload()
            res = CycleResult()
            instruments = self.instruments()
            tickers = self.all_tickers(instruments)
            grace = self.settings.cfg["schedule"]["post_close_grace_minutes"]
            to_refresh = [t for t in tickers if not only_open or is_open(t, grace_minutes=grace)]
            res.skipped_closed = [t for t in tickers if t not in to_refresh]
            if to_refresh:
                self.refresh_data(to_refresh, force_full=force_full)
            res.checked = to_refresh

            res.analyses = self.analyze_all(tickers)
            for t, a in res.analyses.items():
                self.store.save_score(t, a.date, a.score.score, a.score.raw, a.score.as_dict())
            res.portfolio = self.portfolio_view(instruments, res.analyses)

            alerts: list[Alert] = []
            for t in to_refresh:           # Alerts nur für frisch aktualisierte Werte
                if t in instruments and t in res.analyses:
                    cur = self.market.currency(t)
                    alerts += self.engine.evaluate_instrument(instruments[t], res.analyses[t], cur, res.portfolio)
            if to_refresh and res.portfolio and not res.portfolio.empty:
                today = datetime.now(ZoneInfo(self.settings.tz)).strftime("%Y-%m-%d")
                alerts += self.engine.evaluate_portfolio(res.portfolio, today)

            res.alerts = self.engine.persist(alerts)
            if send and res.alerts:
                self.dispatch(res.alerts)
            self.store.set_state("last_cycle", datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds"))
            log.info("Zyklus: %d geprüft, %d geschlossen, %d neue Alerts",
                     len(to_refresh), len(res.skipped_closed), len(res.alerts))
            return res

    def dispatch(self, alerts: list[Alert]) -> None:
        # Mehrere Alerts bündeln, damit das Handy nicht 10x vibriert
        order = {"high": 0, "warn": 1, "info": 2}
        alerts = sorted(alerts, key=lambda a: order.get(a.severity, 3))
        body = "\n\n".join(a.as_html() for a in alerts)
        if self.notifier.send(body) and self.notifier.configured:   # nur echte Zustellung zählt
            for a in alerts:
                if a.id:
                    self.store.mark_sent(a.id)

    # ------------------------------------------------------------------
    def daily_report(self, send: bool = True, refresh: bool = True) -> str:
        with self.lock:
            self.reload()
            instruments = self.instruments()
            tickers = self.all_tickers(instruments)
            if refresh:
                self.refresh_data(tickers)
            analyses = self.analyze_all(tickers)
            view = self.portfolio_view(instruments, analyses)
            text = format_report(self, instruments, analyses, view)
        if send:
            self.notifier.send(text)
        return text


def _e(x: str) -> str:
    return html.escape(str(x))


def format_report(app: App, instruments: dict[str, Instrument], analyses: dict[str, Analysis],
                  view: PortfolioView) -> str:
    tz = ZoneInfo(app.settings.tz)
    now = datetime.now(tz)
    lines = [f"<b>📊 PortWatcher Tagesreport – {now:%d.%m.%Y}</b>", ""]

    if not view.empty:
        lines.append("<b>Depot</b>")
        lines.append(f"Wert {eur(view.total_value)} · Heute {eur(view.day_change, sign=True)} ({pct(view.day_pct or 0, 2)})")
        if view.pnl is not None:
            lines.append(f"G/V seit Einstand {eur(view.pnl, sign=True)} ({pct(view.pnl_pct or 0)})")
        if view.drawdown_pct is not None:
            lines.append(f"Abstand zum 52W-Hoch {pct(view.drawdown_pct, 1, False)}")
        perf = [f"{k} {pct(p)}" + (f" (BM {pct(b)})" if b is not None else "")
                for k, (p, b) in view.perf.items() if p is not None]
        if perf:
            lines.append("Performance: " + " · ".join(perf))
        lines.append("")
        lines.append("<b>Positionen</b> (Tag · Score)")
        for _, r in view.positions.iterrows():
            day = pct(r["day_pct"]) if r["day_pct"] is not None else "–"
            stop = f" · Stop {pct(r['stop_dist_pct'], 0, False)} entfernt" if r["stop_dist_pct"] is not None else ""
            lines.append(f"• {_e(r['ticker'])}: {day} · {r['score']}/5{stop}")
        lines.append("")
        lines.append("<b>Hinweise</b>")
        icons = {"warn": "🟠", "info": "🔵", "ok": "🟢"}
        for h in view.hints:
            lines.append(f"{icons.get(h['level'], '•')} {_e(h.get('full') or h['text'])}")
        lines.append("")

    watch = [(t, analyses[t]) for t, i in instruments.items() if i.in_watchlist and t in analyses]
    if watch:
        lines.append("<b>Watchlist</b> (Score)")
        for t, a in sorted(watch, key=lambda x: -x[1].score.score):
            day = pct(a.day_pct) if a.day_pct is not None else "–"
            lines.append(f"• {_e(t)}: {a.score.score}/5 {_e(role_hint(a.score.score, 'watchlist'))} · {day}")
        lines.append("")

    since = now.replace(hour=0, minute=0, second=0).astimezone(ZoneInfo("UTC")).isoformat()
    lines.append(f"Alerts heute: {len(app.store.list_alerts(since_iso=since))}")
    lines.append(f"<i>{DISCLAIMER}</i>")
    return "\n".join(lines)
