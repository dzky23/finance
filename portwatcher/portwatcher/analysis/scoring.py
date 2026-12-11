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

from ..fmt import num, pct
from .indicators import Level, nearest_levels
from .signals import Event

SCORE_LABELS = {1: "Deutlich negativ", 2: "Negativ", 3: "Neutral", 4: "Positiv", 5: "Deutlich positiv"}
CATEGORY_LABELS = {"trend": "Trend", "momentum": "Momentum", "volatility": "Volatilität", "levels": "Unterstützung/Widerstand"}


def role_hint(score: int, role: str) -> str:
    if role in ("portfolio", "both"):
        return {1: "Ausstieg/Absicherung prüfen", 2: "Stop prüfen, Position beobachten",
                3: "Halten", 4: "Halten", 5: "Halten, Aufstocken möglich"}[score]
    return {1: "Kein Einstieg", 2: "Kein Einstieg", 3: "Abwarten",
            4: "Einstieg prüfen", 5: "Einstieg prüfen (starkes Setup)"}[score]


@dataclass
class ScoreResult:
    score: int
    raw: float
    components: dict[str, float]
    reasons: list[dict] = field(default_factory=list)   # {category, text, sign}

    @property
    def label(self) -> str:
        return SCORE_LABELS[self.score]

    def as_dict(self) -> dict:
        return {"score": self.score, "raw": round(self.raw, 3), "label": self.label,
                "components": {k: round(v, 3) for k, v in self.components.items()}, "reasons": self.reasons}


def _pct(a: float, b: float) -> float:
    return (a / b - 1) * 100


class _Reasons(list):
    def add(self, category: str, text: str, value: float) -> float:
        self.append({"category": category, "text": text, "sign": int(np.sign(round(value, 3)))})
        return value


def _trend(row: pd.Series, ind: pd.DataFrame, r: _Reasons) -> float | None:
    c = row["close"]
    parts: list[tuple[float, float]] = []
    s50, s200 = row.get("sma_50"), row.get("sma_200")
    if pd.notna(s200):
        v = 1.0 if c > s200 else -1.0
        parts.append((0.35, r.add("trend", f"Kurs {'über' if v > 0 else 'unter'} der 200-Tage-Linie ({pct(_pct(c, s200))})", v)))
    if pd.notna(s50) and pd.notna(s200):
        v = 1.0 if s50 > s200 else -1.0
        parts.append((0.25, r.add("trend", "SMA 50 über SMA 200 (übergeordneter Aufwärtstrend)" if v > 0
                                  else "SMA 50 unter SMA 200 (übergeordneter Abwärtstrend)", v)))
    if pd.notna(s50):
        v = 1.0 if c > s50 else -1.0
        parts.append((0.2, r.add("trend", f"Kurs {'über' if v > 0 else 'unter'} der 50-Tage-Linie ({pct(_pct(c, s50))})", v)))
        s50_series = ind["sma_50"].dropna()
        if len(s50_series) > 10:
            slope = _pct(s50_series.iloc[-1], s50_series.iloc[-11])
            v = float(np.clip(slope / 2.0, -1, 1))
            parts.append((0.2, r.add("trend", f"50-Tage-Linie {'steigt' if slope > 0 else 'fällt'} ({pct(slope)} in 10 Tagen)", v)))
    if not parts:
        return None
    return sum(w * v for w, v in parts) / sum(w for w, _ in parts)


def _momentum(row: pd.Series, ind: pd.DataFrame, icfg: dict, r: _Reasons) -> float | None:
    vals = []
    rv = row.get("rsi")
    ob, os_ = icfg.get("rsi_overbought", 70), icfg.get("rsi_oversold", 30)
    if pd.notna(rv):
        if rv >= ob:
            vals.append(r.add("momentum", f"RSI {rv:.0f} – überkauft, Rücksetzergefahr", -0.6))
        elif rv <= os_:
            vals.append(r.add("momentum", f"RSI {rv:.0f} – überverkauft, Gegenbewegung möglich", 0.6))
        elif rv >= 55:
            vals.append(r.add("momentum", f"RSI {rv:.0f} – positives Momentum", 0.5))
        elif rv <= 45:
            vals.append(r.add("momentum", f"RSI {rv:.0f} – schwaches Momentum", -0.5))
        else:
            vals.append(r.add("momentum", f"RSI {rv:.0f} – neutral", 0.0))
    hist = ind["macd_hist"].dropna()
    if len(hist) > 4:
        h, h_prev = hist.iloc[-1], hist.iloc[-4]
        v = (0.5 if h > 0 else -0.5) + (0.5 if h > h_prev else -0.5)
        side = "über" if h > 0 else "unter"
        trend = "zunehmend" if h > h_prev else "abnehmend"
        vals.append(r.add("momentum", f"MACD {side} der Signallinie, Histogramm {trend}", v))
    return float(np.mean(vals)) if vals else None


def _volatility(row: pd.Series, ind: pd.DataFrame, r: _Reasons) -> float | None:
    vals = 0.0
    seen = False
    pctb = row.get("bb_pctb")
    if pd.notna(pctb):
        seen = True
        v = float(np.clip(0.5 - pctb, -0.6, 0.6))
        if pctb > 1:
            r.add("volatility", "Kurs über dem oberen Bollinger-Band – kurzfristig überdehnt", v)
        elif pctb < 0:
            r.add("volatility", "Kurs unter dem unteren Bollinger-Band – kurzfristig überdehnt nach unten", v)
        elif pctb > 0.8:
            r.add("volatility", "Kurs nahe dem oberen Bollinger-Band", v)
        elif pctb < 0.2:
            r.add("volatility", "Kurs nahe dem unteren Bollinger-Band", v)
        vals += v
    atrp = ind["atr_pct"].dropna()
    if len(atrp) > 60:
        rel = atrp.iloc[-1] / atrp.tail(250).median()
        seen = True
        if rel > 1.5:
            vals += r.add("volatility", f"Volatilität erhöht (ATR {pct(atrp.iloc[-1], 1, False)} = {num(rel, 1)}x üblich)", -0.4)
        elif rel < 0.7:
            vals += r.add("volatility", f"Volatilität niedrig (ATR {pct(atrp.iloc[-1], 1, False)})", 0.1)
    width = ind["bb_width"].dropna()
    if len(width) > 126 and width.iloc[-1] <= width.tail(126).quantile(0.1):
        r.add("volatility", "Bollinger-Squeeze: Bänder sehr eng, größere Bewegung wahrscheinlich", 0.0)
    return float(np.clip(vals, -1, 1)) if seen else None


def _levels(row: pd.Series, levels: list[Level], events: list[Event], r: _Reasons) -> float | None:
    c = row["close"]
    codes = {e.code for e in events}
    if "breakout_resistance" in codes:
        return r.add("levels", "Ausbruch über Widerstand", 1.0)
    if "breakdown_support" in codes:
        return r.add("levels", "Unterstützung gebrochen", -1.0)
    if not levels:
        return None
    sup, res = nearest_levels(levels, c)
    if res is None:
        return r.add("levels", "Kein Widerstand im Rückblick – Kurs nahe Jahreshoch", 0.4)
    if sup is None:
        return r.add("levels", "Keine Unterstützung darunter – Kurs nahe Jahrestief", -0.4)
    v = 0.0
    ratio = (c - sup.price) / (res.price - sup.price)
    d_sup, d_res = _pct(c, sup.price), _pct(res.price, c)
    if ratio < 0.25:
        v += r.add("levels", f"Nahe Unterstützung {num(sup.price)} ({pct(d_sup, 1, False)} darüber)", 0.6)
    elif ratio > 0.75:
        v += r.add("levels", f"Nahe Widerstand {num(res.price)} ({pct(d_res, 1, False)} darunter)", -0.5)
    else:
        r.add("levels", f"Zwischen Unterstützung {num(sup.price)} und Widerstand {num(res.price)}", 0.0)
    crv = d_res / d_sup if d_sup > 0 else 0
    if crv >= 2:
        v += r.add("levels", f"Chance/Risiko bis Widerstand vs. Unterstützung ≈ {num(crv, 1)} : 1", 0.3)
    elif 0 < crv < 0.5:
        v += r.add("levels", f"Chance/Risiko ungünstig ≈ {num(crv, 1)} : 1", -0.3)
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
        r.append({"category": "events", "text": e.label + (f" ({e.detail})" if e.detail else ""), "sign": e.direction})
    return ScoreResult(score=to_score(raw, cfg["scoring"]["thresholds"]), raw=float(raw), components=comps, reasons=list(r))
