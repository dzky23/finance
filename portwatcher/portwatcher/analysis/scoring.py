"""Score 1–5 aus Trend, Momentum, Volatilität und Unterstützung/Widerstand.

Jede Kategorie liefert einen Teilwert zwischen -1 und +1 samt Begründungen.
Der gewichtete Mittelwert (Rohwert) wird über Schwellen auf 1–5 abgebildet:
1 = deutlich negativ, 3 = neutral, 5 = deutlich positiv.

Das ist eine regelbasierte Heuristik der klassischen Chartanalyse – keine
Prognose und keine Anlageempfehlung.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .indicators import Level, nearest_levels
from .signals import Event

CATEGORIES = ("trend", "momentum", "volatility", "levels")


def advice_key(score: int, role: str) -> str:
    """Handlungshinweis je Score und Rolle (Depot oder Watchlist) als i18n-Schlüssel."""
    return f"advice.{'portfolio' if role in ('portfolio', 'both') else 'watchlist'}.{score}"


@dataclass
class ScoreResult:
    score: int
    raw: float
    components: dict[str, float]
    reasons: list[dict] = field(default_factory=list)   # {category, key, params, sign[, extra]}

    @property
    def label_key(self) -> str:
        return f"score.{self.score}"

    def as_dict(self) -> dict:
        return {"score": self.score, "raw": round(self.raw, 3),
                "components": {k: round(v, 3) for k, v in self.components.items()}, "reasons": self.reasons}


def reason_text(r: dict, t) -> str:
    """Einen Grund in der Sprache von t formulieren."""
    text = t(r["key"], **(r.get("params") or {}))
    return f"{text} ({t(r['extra'])})" if r.get("extra") else text


def _pct(a: float, b: float) -> float:
    return (a / b - 1) * 100


class _Reasons(list):
    def add(self, category: str, key: str, value: float, **params) -> float:
        params = {k: (round(float(v), 6) if isinstance(v, (int, float, np.floating)) else v) for k, v in params.items()}
        self.append({"category": category, "key": key, "params": params, "sign": int(np.sign(round(value, 3)))})
        return value


def _trend(row: pd.Series, ind: pd.DataFrame, r: _Reasons) -> float | None:
    c = row["close"]
    parts: list[tuple[float, float]] = []
    s50, s200 = row.get("sma_50"), row.get("sma_200")
    if pd.notna(s200):
        v = 1.0 if c > s200 else -1.0
        parts.append((0.35, r.add("trend", "r.trend.above_sma200" if v > 0 else "r.trend.below_sma200", v, d=_pct(c, s200))))
    if pd.notna(s50) and pd.notna(s200):
        v = 1.0 if s50 > s200 else -1.0
        parts.append((0.25, r.add("trend", "r.trend.sma50_over_sma200" if v > 0 else "r.trend.sma50_under_sma200", v)))
    if pd.notna(s50):
        v = 1.0 if c > s50 else -1.0
        parts.append((0.2, r.add("trend", "r.trend.above_sma50" if v > 0 else "r.trend.below_sma50", v, d=_pct(c, s50))))
        s50_series = ind["sma_50"].dropna()
        if len(s50_series) > 10:
            slope = _pct(s50_series.iloc[-1], s50_series.iloc[-11])
            v = float(np.clip(slope / 2.0, -1, 1))
            parts.append((0.2, r.add("trend", "r.trend.sma50_rising" if slope > 0 else "r.trend.sma50_falling", v, d=slope)))
    if not parts:
        return None
    return sum(w * v for w, v in parts) / sum(w for w, _ in parts)


def _momentum(row: pd.Series, ind: pd.DataFrame, icfg: dict, r: _Reasons) -> float | None:
    vals = []
    rv = row.get("rsi")
    ob, os_ = icfg.get("rsi_overbought", 70), icfg.get("rsi_oversold", 30)
    if pd.notna(rv):
        if rv >= ob:
            vals.append(r.add("momentum", "r.mom.rsi_overbought", -0.6, v=rv))
        elif rv <= os_:
            vals.append(r.add("momentum", "r.mom.rsi_oversold", 0.6, v=rv))
        elif rv >= 55:
            vals.append(r.add("momentum", "r.mom.rsi_strong", 0.5, v=rv))
        elif rv <= 45:
            vals.append(r.add("momentum", "r.mom.rsi_weak", -0.5, v=rv))
        else:
            vals.append(r.add("momentum", "r.mom.rsi_neutral", 0.0, v=rv))
    hist = ind["macd_hist"].dropna()
    if len(hist) > 4:
        h, h_prev = hist.iloc[-1], hist.iloc[-4]
        v = (0.5 if h > 0 else -0.5) + (0.5 if h > h_prev else -0.5)
        key = f"r.mom.macd_{'above' if h > 0 else 'below'}_{'growing' if h > h_prev else 'shrinking'}"
        vals.append(r.add("momentum", key, v))
    return float(np.mean(vals)) if vals else None


def _volatility(row: pd.Series, ind: pd.DataFrame, r: _Reasons) -> float | None:
    vals = 0.0
    seen = False
    pctb = row.get("bb_pctb")
    if pd.notna(pctb):
        seen = True
        v = float(np.clip(0.5 - pctb, -0.6, 0.6))
        if pctb > 1:
            r.add("volatility", "r.vol.above_upper", v)
        elif pctb < 0:
            r.add("volatility", "r.vol.below_lower", v)
        elif pctb > 0.8:
            r.add("volatility", "r.vol.near_upper", v)
        elif pctb < 0.2:
            r.add("volatility", "r.vol.near_lower", v)
        vals += v
    atrp = ind["atr_pct"].dropna()
    if len(atrp) > 60:
        rel = atrp.iloc[-1] / atrp.tail(250).median()
        seen = True
        if rel > 1.5:
            vals += r.add("volatility", "r.vol.high", -0.4, atr=atrp.iloc[-1], rel=rel)
        elif rel < 0.7:
            vals += r.add("volatility", "r.vol.low", 0.1, atr=atrp.iloc[-1])
    width = ind["bb_width"].dropna()
    if len(width) > 126 and width.iloc[-1] <= width.tail(126).quantile(0.1):
        r.add("volatility", "r.vol.squeeze", 0.0)
    return float(np.clip(vals, -1, 1)) if seen else None


def _levels(row: pd.Series, levels: list[Level], events: list[Event], r: _Reasons) -> float | None:
    c = row["close"]
    codes = {e.code for e in events}
    if "breakout_resistance" in codes:
        return r.add("levels", "r.lv.breakout", 1.0)
    if "breakdown_support" in codes:
        return r.add("levels", "r.lv.breakdown", -1.0)
    if not levels:
        return None
    sup, res = nearest_levels(levels, c)
    if res is None:
        return r.add("levels", "r.lv.no_resistance", 0.4)
    if sup is None:
        return r.add("levels", "r.lv.no_support", -0.4)
    v = 0.0
    ratio = (c - sup.price) / (res.price - sup.price)
    d_sup, d_res = _pct(c, sup.price), _pct(res.price, c)
    if ratio < 0.25:
        v += r.add("levels", "r.lv.near_support", 0.6, p=sup.price, d=d_sup)
    elif ratio > 0.75:
        v += r.add("levels", "r.lv.near_resistance", -0.5, p=res.price, d=d_res)
    else:
        r.add("levels", "r.lv.between", 0.0, s=sup.price, r=res.price)
    crv = d_res / d_sup if d_sup > 0 else 0
    if crv >= 2:
        v += r.add("levels", "r.lv.good_rr", 0.3, x=crv)
    elif 0 < crv < 0.5:
        v += r.add("levels", "r.lv.poor_rr", -0.3, x=crv)
    return float(np.clip(v, -1, 1))


def to_score(raw: float, thresholds: list[float]) -> int:
    for i, t in enumerate(thresholds):
        if raw < t:
            return i + 1
    return 5


def score(ind: pd.DataFrame, levels: list[Level], events: list[Event], cfg: dict) -> ScoreResult:
    """cfg: vollständige Konfiguration (nutzt 'indicators' und 'scoring')."""
    row = ind.iloc[-1]
    r = _Reasons()
    comps = {
        "trend": _trend(row, ind, r),
        "momentum": _momentum(row, ind, cfg["indicators"], r),
        "volatility": _volatility(row, ind, r),
        "levels": _levels(row, levels, events, r),
    }
    comps = {k: v for k, v in comps.items() if v is not None}
    weights = cfg["scoring"]["weights"]
    wsum = sum(weights[k] for k in comps)
    raw = sum(weights[k] * v for k, v in comps.items()) / wsum if wsum else 0.0
    for e in events:  # Ereignisse des Tages als Kontext anhängen
        r.append({"category": "events", "key": f"sig.{e.code}", "params": e.params, "sign": e.direction,
                  "extra": e.detail_key})
    return ScoreResult(score=to_score(raw, cfg["scoring"]["thresholds"]), raw=float(raw), components=comps, reasons=list(r))
