"""Regel-Engine für Alerts.

Jede Regel ist global in config.yaml konfiguriert und pro Aktie über
`alerts:` in watchlist.yaml/portfolio.yaml überschreibbar. Doppelte Meldungen
verhindern zwei Mechanismen:
  * Tagesschlüssel (z.B. "NVDA:sig:golden_cross:2026-10-19") – max. 1x pro Tag
  * Kreuzungszustand (Level, Stops, Depot-Grenzen) – Meldung nur beim Übertritt
"""
from __future__ import annotations

import html
from dataclasses import dataclass

from ..analysis.analyze import Analysis
from ..analysis.scoring import role_hint
from ..config import Settings
from ..data.sessions import is_open
from ..fmt import eur, num, pct
from ..portfolio.health import PortfolioView, over_weight
from ..portfolio.model import Instrument
from ..store import Store


@dataclass
class Alert:
    ticker: str | None
    rule: str
    severity: str        # high | warn | info
    title: str
    message: str
    dedupe_key: str
    id: int | None = None

    def as_html(self) -> str:
        icon = {"high": "🔴", "warn": "🟠", "info": "🔵"}.get(self.severity, "•")
        return f"{icon} <b>{html.escape(self.title)}</b>\n{html.escape(self.message)}"


class AlertEngine:
    def __init__(self, settings: Settings, store: Store):
        self.s = settings
        self.store = store

    # -------------------------------------------------------------- helpers
    def _crossed(self, key: str, condition: bool) -> bool:
        """True genau dann, wenn condition von False auf True wechselt."""
        prev = self.store.get_state(f"cross:{key}", False)
        if prev != condition:
            self.store.set_state(f"cross:{key}", condition)
        return condition and not prev

    @staticmethod
    def _head(inst: Instrument, a: Analysis) -> str:
        name = inst.name or a.ticker
        return f"{name} ({a.ticker})"

    def _ctx(self, inst: Instrument, a: Analysis, currency: str) -> str:
        parts = [f"Kurs {num(a.last)} {currency}"]
        if a.day_pct is not None:
            parts.append(f"Tag {pct(a.day_pct)}")
        parts.append(f"Score {a.score.score}/5 – {role_hint(a.score.score, inst.role)}")
        return " · ".join(parts)

    # -------------------------------------------------------------- Regeln je Instrument
    def evaluate_instrument(self, inst: Instrument, a: Analysis, currency: str,
                            portfolio: PortfolioView | None) -> list[Alert]:
        acfg = self.s.alert_cfg(inst.alerts)
        t, d = a.ticker, a.date
        out: list[Alert] = []
        head, ctx = self._head(inst, a), self._ctx(inst, a, currency)
        intraday = is_open(t)
        note = " (Intraday – bestätigt sich erst mit dem Schlusskurs)" if intraday else ""

        # 1) Tagesbewegung
        dm = acfg["daily_move"]
        if dm.get("enabled") and a.day_pct is not None:
            th = float(dm["threshold_pct"])
            m = abs(a.day_pct)
            if th > 0 and m >= th:
                bucket = int(m // th)
                up = a.day_pct > 0
                out.append(Alert(
                    t, "daily_move", "warn" if bucket >= 2 else "info",
                    f"{'📈' if up else '📉'} {head} {pct(a.day_pct)}",
                    f"Bewegung ggü. Vortagesschluss {num(a.prev_close)} über Schwelle {th:g} %.\n{ctx}",
                    f"{t}:move:{d}:{'up' if up else 'down'}:{bucket}",
                ))

        # 2) Preis-Level
        if acfg["price_levels"].get("enabled"):
            for lv in inst.levels:
                for side in ("below", "above"):
                    if side not in lv:
                        continue
                    level = float(lv[side])
                    cond = a.last <= level if side == "below" else a.last >= level
                    if self._crossed(f"{t}:level:{side}:{level}", cond):
                        txt = "unter" if side == "below" else "über"
                        out.append(Alert(
                            t, "price_level", "warn",
                            f"🎯 {head} {txt} {num(level)} {currency}",
                            (f"{lv.get('note')}\n" if lv.get("note") else "") + ctx,
                            f"{t}:level:{side}:{level}:{d}",
                        ))

        # 3) Technische Signale
        ts = acfg["technical_signals"]
        only_for = ts.get("only_for", "all")
        role_ok = only_for == "all" or (only_for == "portfolio" and inst.in_portfolio) or \
            (only_for == "watchlist" and inst.in_watchlist)
        if ts.get("enabled") and role_ok:
            wanted = set(ts.get("signals") or [])
            for e in a.events:
                if e.code in wanted:
                    icon = {1: "↗️", -1: "↘️", 0: "↔️"}[e.direction]
                    out.append(Alert(
                        t, f"signal:{e.code}", "info",
                        f"{icon} {head}: {e.label}",
                        (f"{e.detail}. " if e.detail else "") + ctx + note,
                        f"{t}:sig:{e.code}:{d}",
                    ))

        # 4) Score-Wechsel
        sc = acfg["score_change"]
        prev = self.store.get_state(f"score:{t}")
        cur = a.score.score
        if sc.get("enabled") and prev is not None:
            reasons = "; ".join(r["text"] for r in a.score.reasons if r["sign"] != 0 and r["category"] != "events")[:400]
            if inst.in_watchlist and cur >= sc["watchlist_entry_min"] > prev:
                out.append(Alert(t, "score_entry", "warn", f"✅ {head}: Score {prev} → {cur} – Einstieg prüfen",
                                 f"{ctx}\nGründe: {reasons}", f"{t}:score:entry:{d}"))
            if inst.in_portfolio and cur <= sc["portfolio_exit_max"] < prev:
                out.append(Alert(t, "score_exit", "warn", f"⚠️ {head}: Score {prev} → {cur} – Ausstieg/Stop prüfen",
                                 f"{ctx}\nGründe: {reasons}", f"{t}:score:exit:{d}"))
        self.store.set_state(f"score:{t}", cur)

        # 5) Stops
        st = acfg["stops"]
        if st.get("enabled") and inst.in_portfolio and portfolio is not None and t in portfolio.stops:
            stop = portfolio.stops[t]
            if stop.price:
                hit = a.last <= stop.price
                near = a.last <= stop.price * (1 + float(st.get("warn_distance_pct", 2.0)) / 100)
                if self._crossed(f"{t}:stop_hit", hit):
                    out.append(Alert(t, "stop_hit", "high", f"🛑 {head} unter Stop {num(stop.price)} {currency}",
                                     f"{stop.description}.\n{ctx}{note}", f"{t}:stop:hit:{d}"))
                elif self._crossed(f"{t}:stop_near", near and not hit):
                    dist = (a.last / stop.price - 1) * 100
                    out.append(Alert(t, "stop_near", "warn", f"⚠️ {head} nur {pct(dist, 1, False)} über dem Stop",
                                     f"Stop {num(stop.price)} {currency} ({stop.description}).\n{ctx}",
                                     f"{t}:stop:near:{d}"))
        return out

    # -------------------------------------------------------------- Depot-Regeln
    def evaluate_portfolio(self, view: PortfolioView, date: str) -> list[Alert]:
        pc = self.s.cfg["alerts"]["portfolio"]
        dm = self.s.cfg["alerts"]["daily_move"]
        out: list[Alert] = []
        if view.empty or not pc.get("enabled", True):
            return out

        if dm.get("enabled") and view.day_pct is not None:
            th = float(dm.get("portfolio_threshold_pct", 1.5))
            m = abs(view.day_pct)
            if th > 0 and m >= th:
                bucket = int(m // th)
                up = view.day_pct > 0
                out.append(Alert(None, "portfolio_move", "warn" if bucket >= 2 else "info",
                                 f"{'📈' if up else '📉'} Depot {pct(view.day_pct)} heute",
                                 f"{eur(view.day_change, sign=True)} · Depotwert {eur(view.total_value)}",
                                 f"PORTFOLIO:move:{date}:{'up' if up else 'down'}:{bucket}"))

        if view.drawdown_pct is not None:
            if self._crossed("portfolio:drawdown", view.drawdown_pct <= -float(pc["max_drawdown_pct"])):
                out.append(Alert(None, "portfolio_drawdown", "warn",
                                 f"📉 Depot {pct(abs(view.drawdown_pct), 1, False)} unter 52-Wochen-Hoch",
                                 f"Grenze {pc['max_drawdown_pct']} % überschritten. Größte Verlierer prüfen.",
                                 f"PORTFOLIO:drawdown:{date}"))

        heavy = set(over_weight(view.positions, pc)["ticker"])
        for _, r in view.positions.iterrows():
            if self._crossed(f"portfolio:weight:{r['ticker']}", r["ticker"] in heavy):
                out.append(Alert(r["ticker"], "concentration", "warn",
                                 f"⚖️ Klumpenrisiko: {r['name']} {pct(r['weight_pct'], 0, False)} des Depots",
                                 f"Grenze {pc['max_position_weight_pct']} %.", f"PORTFOLIO:weight:{r['ticker']}:{date}"))
        for sector, w in view.sector_weights.items():
            if sector == "ETF":
                continue
            if self._crossed(f"portfolio:sector:{sector}", w > float(pc["max_sector_weight_pct"])):
                out.append(Alert(None, "concentration_sector", "warn",
                                 f"⚖️ Klumpenrisiko: Sektor {sector} {pct(w, 0, False)}",
                                 f"Grenze {pc['max_sector_weight_pct']} %.", f"PORTFOLIO:sector:{sector}:{date}"))
        return out

    # -------------------------------------------------------------- persistieren
    def persist(self, alerts: list[Alert]) -> list[Alert]:
        """Speichert neue Alerts, verwirft Duplikate. Liefert die neuen."""
        fresh = []
        for al in alerts:
            al.id = self.store.add_alert(al.ticker, al.rule, al.severity, al.title, al.message, al.dedupe_key)
            if al.id is not None:
                fresh.append(al)
        return fresh
