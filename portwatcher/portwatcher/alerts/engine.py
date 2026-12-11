"""Regel-Engine für Alerts.

Jede Regel ist global in config.yaml konfiguriert und pro Aktie über
`alerts:` in watchlist.yaml/portfolio.yaml überschreibbar. Doppelte Meldungen
verhindern zwei Mechanismen:
  * Tagesschlüssel (z.B. "NVDA:sig:golden_cross:2026-10-19") – max. 1x pro Tag
  * Kreuzungszustand (Level, Stops, Depot-Grenzen) – Meldung nur beim Übertritt

Jeder Alert wird beim Entstehen auf Deutsch und Englisch formuliert. Telegram
bekommt die Sprache aus `general.language`, die Oberfläche zeigt die gewählte.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Callable

from ..analysis.analyze import Analysis
from ..analysis.scoring import advice_key, reason_text
from ..config import Settings
from ..data.sessions import is_open
from ..i18n import LANGS, T
from ..portfolio.health import PortfolioView, over_weight
from ..portfolio.model import Instrument
from ..store import Store


def sentence(text: str) -> str:
    """Erster Buchstabe groß – Zusatztexte stehen sonst in Klammern mitten im Satz."""
    return text[:1].upper() + text[1:]


@dataclass
class Alert:
    ticker: str | None
    rule: str
    severity: str        # high | warn | info
    title: str
    message: str
    dedupe_key: str
    id: int | None = None
    texts: dict[str, list[str]] = field(default_factory=dict)   # {"de": [title, message], "en": [...]}

    def as_html(self) -> str:
        icon = {"high": "🔴", "warn": "🟠", "info": "🔵"}.get(self.severity, "•")
        return f"{icon} <b>{html.escape(self.title)}</b>\n{html.escape(self.message)}"


class AlertEngine:
    def __init__(self, settings: Settings, store: Store):
        self.s = settings
        self.store = store
        self.t = T(settings.lang)
        self.ts = {lang: T(lang) for lang in LANGS}

    def _mk(self, ticker: str | None, rule: str, severity: str, dedupe_key: str,
            render: Callable[[T], tuple[str, str]]) -> Alert:
        """Formuliert den Alert sofort in allen Sprachen; title/message in der Alert-Sprache."""
        texts = {lang: list(render(t)) for lang, t in self.ts.items()}
        title, message = texts.get(self.t.lang) or texts["de"]
        return Alert(ticker, rule, severity, title, message, dedupe_key, texts=texts)

    # -------------------------------------------------------------- helpers
    def _crossed(self, key: str, condition: bool) -> bool:
        """True genau dann, wenn condition von False auf True wechselt."""
        prev = self.store.get_state(f"cross:{key}", False)
        if prev != condition:
            self.store.set_state(f"cross:{key}", condition)
        return condition and not prev

    @staticmethod
    def _head(inst: Instrument, a: Analysis) -> str:
        return f"{inst.name or a.ticker} ({a.ticker})"

    @staticmethod
    def _ctx(t: T, inst: Instrument, a: Analysis, currency: str) -> str:
        return t("a.ctx", p=a.last, ccy=currency, d=a.day_pct, s=a.score.score,
                 advice=t(advice_key(a.score.score, inst.role)))

    # -------------------------------------------------------------- Regeln je Instrument
    def evaluate_instrument(self, inst: Instrument, a: Analysis, currency: str,
                            portfolio: PortfolioView | None) -> list[Alert]:
        acfg = self.s.alert_cfg(inst.alerts)
        tk, d = a.ticker, a.date
        out: list[Alert] = []
        head = self._head(inst, a)
        ctx = lambda t: self._ctx(t, inst, a, currency)  # noqa: E731
        live = is_open(tk)
        note = lambda t: f" ({t('a.intraday')})" if live else ""  # noqa: E731

        # 1) Tagesbewegung
        dm = acfg["daily_move"]
        if dm.get("enabled") and a.day_pct is not None:
            th = float(dm["threshold_pct"])
            m = abs(a.day_pct)
            if th > 0 and m >= th:
                bucket = int(m // th)
                up = a.day_pct > 0
                out.append(self._mk(
                    tk, "daily_move", "warn" if bucket >= 2 else "info",
                    f"{tk}:move:{d}:{'up' if up else 'down'}:{bucket}",
                    lambda t: (f"{'📈' if up else '📉'} " + t("a.move.title", head=head, d=a.day_pct),
                               t("a.move.msg", prev=a.prev_close, th=th) + "\n" + ctx(t)),
                ))

        # 2) Preis-Marken
        if acfg["price_levels"].get("enabled"):
            for lv in inst.levels:
                for side in ("below", "above"):
                    if side not in lv:
                        continue
                    level = float(lv[side])
                    cond = a.last <= level if side == "below" else a.last >= level
                    if self._crossed(f"{tk}:level:{side}:{level}", cond):
                        out.append(self._mk(
                            tk, "price_level", "warn", f"{tk}:level:{side}:{level}:{d}",
                            lambda t: ("🎯 " + t(f"a.level_{side}.title", head=head, p=level, ccy=currency),
                                       (f"{lv.get('note')}\n" if lv.get("note") else "") + ctx(t)),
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
                    out.append(self._mk(
                        tk, f"signal:{e.code}", "info", f"{tk}:sig:{e.code}:{d}",
                        lambda t: (f"{icon} " + t("a.signal.title", head=head, label=e.label(t)),
                                   (f"{sentence(t(e.detail_key))}. " if e.detail_key else "") + ctx(t) + note(t)),
                    ))

        # 4) Score-Wechsel
        sc = acfg["score_change"]
        prev = self.store.get_state(f"score:{tk}")
        cur = a.score.score
        if sc.get("enabled") and prev is not None:
            def reasons(t: T) -> str:
                return "; ".join(reason_text(r, t) for r in a.score.reasons
                                 if r["sign"] != 0 and r["category"] != "events")[:400]
            if inst.in_watchlist and cur >= sc["watchlist_entry_min"] > prev:
                out.append(self._mk(tk, "score_entry", "warn", f"{tk}:score:entry:{d}",
                                    lambda t: ("✅ " + t("a.score_entry.title", head=head, a=prev, b=cur),
                                               ctx(t) + "\n" + t("a.reasons", r=reasons(t)))))
            if inst.in_portfolio and cur <= sc["portfolio_exit_max"] < prev:
                out.append(self._mk(tk, "score_exit", "warn", f"{tk}:score:exit:{d}",
                                    lambda t: ("⚠️ " + t("a.score_exit.title", head=head, a=prev, b=cur),
                                               ctx(t) + "\n" + t("a.reasons", r=reasons(t)))))
        self.store.set_state(f"score:{tk}", cur)

        # 5) Stops
        st = acfg["stops"]
        if st.get("enabled") and inst.in_portfolio and portfolio is not None and tk in portfolio.stops:
            stop = portfolio.stops[tk]
            if stop.price:
                hit = a.last <= stop.price
                near = a.last <= stop.price * (1 + float(st.get("warn_distance_pct", 2.0)) / 100)
                if self._crossed(f"{tk}:stop_hit", hit):
                    out.append(self._mk(tk, "stop_hit", "high", f"{tk}:stop:hit:{d}",
                                        lambda t: ("🛑 " + t("a.stop_hit.title", head=head, p=stop.price, ccy=currency),
                                                   stop.description(t) + ".\n" + ctx(t) + note(t))))
                elif self._crossed(f"{tk}:stop_near", near and not hit):
                    dist = (a.last / stop.price - 1) * 100
                    out.append(self._mk(tk, "stop_near", "warn", f"{tk}:stop:near:{d}",
                                        lambda t: ("⚠️ " + t("a.stop_near.title", head=head, d=dist),
                                                   t("a.stop_near.msg", p=stop.price, ccy=currency,
                                                     desc=stop.description(t)) + "\n" + ctx(t))))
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
                out.append(self._mk(None, "portfolio_move", "warn" if bucket >= 2 else "info",
                                    f"PORTFOLIO:move:{date}:{'up' if up else 'down'}:{bucket}",
                                    lambda t: (f"{'📈' if up else '📉'} " + t("a.portfolio_move.title", d=view.day_pct),
                                               t("a.portfolio_move.msg", c=view.day_change, v=view.total_value))))

        if view.drawdown_pct is not None:
            if self._crossed("portfolio:drawdown", view.drawdown_pct <= -float(pc["max_drawdown_pct"])):
                out.append(self._mk(None, "portfolio_drawdown", "warn", f"PORTFOLIO:drawdown:{date}",
                                    lambda t: ("📉 " + t("a.drawdown.title", d=abs(view.drawdown_pct)),
                                               t("a.drawdown.msg", lim=pc["max_drawdown_pct"]))))

        heavy = set(over_weight(view.positions, pc)["ticker"])
        for _, r in view.positions.iterrows():
            if self._crossed(f"portfolio:weight:{r['ticker']}", r["ticker"] in heavy):
                out.append(self._mk(r["ticker"], "concentration", "warn", f"PORTFOLIO:weight:{r['ticker']}:{date}",
                                    lambda t: ("⚖️ " + t("a.concentration.title", name=r["name"], w=float(r["weight_pct"])),
                                               t("a.limit", lim=pc["max_position_weight_pct"]))))
        for sector, w in view.sector_weights.items():
            if sector == "ETF":
                continue
            if self._crossed(f"portfolio:sector:{sector}", w > float(pc["max_sector_weight_pct"])):
                out.append(self._mk(None, "concentration_sector", "warn", f"PORTFOLIO:sector:{sector}:{date}",
                                    lambda t: ("⚖️ " + t("a.concentration_sector.title", sector=sector, w=float(w)),
                                               t("a.limit", lim=pc["max_sector_weight_pct"]))))
        return out

    # -------------------------------------------------------------- persistieren
    def persist(self, alerts: list[Alert]) -> list[Alert]:
        """Speichert neue Alerts, verwirft Duplikate. Liefert die neuen."""
        fresh = []
        for al in alerts:
            al.id = self.store.add_alert(al.ticker, al.rule, al.severity, al.title, al.message, al.dedupe_key,
                                         texts=al.texts)
            if al.id is not None:
                fresh.append(al)
        return fresh
