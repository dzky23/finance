"""Signal-Ereignisse (Kreuzungen, Ausbrüche) auf Basis der Indikatoren."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..fmt import num
from .indicators import Level, nearest_levels

LABELS: dict[str, tuple[str, int]] = {
    # code: (Beschreibung, Richtung +1 bullish / -1 bearish / 0 neutral)
    "golden_cross": ("Golden Cross: SMA 50 kreuzt SMA 200 nach oben", 1),
    "death_cross": ("Death Cross: SMA 50 kreuzt SMA 200 nach unten", -1),
    "sma200_cross_up": ("Kurs steigt über die 200-Tage-Linie", 1),
    "sma200_cross_down": ("Kurs fällt unter die 200-Tage-Linie", -1),
    "rsi_overbought": ("RSI steigt über {ob} – überkauft", -1),
    "rsi_oversold": ("RSI fällt unter {os} – überverkauft", 1),
    "macd_cross_up": ("MACD kreuzt Signallinie nach oben", 1),
    "macd_cross_down": ("MACD kreuzt Signallinie nach unten", -1),
    "bollinger_upper": ("Schluss über dem oberen Bollinger-Band – überdehnt/Ausbruch", 0),
    "bollinger_lower": ("Schluss unter dem unteren Bollinger-Band – überdehnt/Abverkauf", 0),
    "breakout_resistance": ("Ausbruch über Widerstand {level}", 1),
    "breakdown_support": ("Bruch der Unterstützung {level}", -1),
}
SHORT_LABELS = {
    "golden_cross": "Golden Cross", "death_cross": "Death Cross", "sma200_cross_up": "über SMA 200",
    "sma200_cross_down": "unter SMA 200", "rsi_overbought": "RSI überkauft", "rsi_oversold": "RSI überverkauft",
    "macd_cross_up": "MACD ↑", "macd_cross_down": "MACD ↓", "bollinger_upper": "über BB", "bollinger_lower": "unter BB",
    "breakout_resistance": "Ausbruch", "breakdown_support": "Bruch",
}


@dataclass
class Event:
    code: str
    label: str
    direction: int
    detail: str = ""

    def as_dict(self) -> dict:
        return {"code": self.code, "label": self.label, "direction": self.direction, "detail": self.detail}


def _cross_up(a: pd.Series, b: pd.Series | float) -> pd.Series:
    b_prev = b.shift(1) if isinstance(b, pd.Series) else b
    return (a > b) & (a.shift(1) <= b_prev)


def _cross_down(a: pd.Series, b: pd.Series | float) -> pd.Series:
    b_prev = b.shift(1) if isinstance(b, pd.Series) else b
    return (a < b) & (a.shift(1) >= b_prev)


def cross_series(ind: pd.DataFrame, icfg: dict) -> dict[str, pd.Series]:
    ob, os_ = icfg.get("rsi_overbought", 70), icfg.get("rsi_oversold", 30)
    c = ind["close"]
    out = {}
    if "sma_50" in ind and "sma_200" in ind:
        out["golden_cross"] = _cross_up(ind["sma_50"], ind["sma_200"])
        out["death_cross"] = _cross_down(ind["sma_50"], ind["sma_200"])
    if "sma_200" in ind:
        out["sma200_cross_up"] = _cross_up(c, ind["sma_200"])
        out["sma200_cross_down"] = _cross_down(c, ind["sma_200"])
    out["rsi_overbought"] = _cross_up(ind["rsi"], float(ob))
    out["rsi_oversold"] = _cross_down(ind["rsi"], float(os_))
    out["macd_cross_up"] = _cross_up(ind["macd"], ind["macd_signal"])
    out["macd_cross_down"] = _cross_down(ind["macd"], ind["macd_signal"])
    out["bollinger_upper"] = _cross_up(c, ind["bb_upper"])
    out["bollinger_lower"] = _cross_down(c, ind["bb_lower"])
    return {k: v.fillna(False).astype(bool) for k, v in out.items()}


def _label(code: str, icfg: dict, level: float | None = None) -> tuple[str, int]:
    text, direction = LABELS[code]
    return text.format(ob=icfg.get("rsi_overbought", 70), os=icfg.get("rsi_oversold", 30),
                       level=num(level) if level is not None else ""), direction


def detect_events(ind: pd.DataFrame, levels_prev: list[Level], icfg: dict) -> list[Event]:
    """Ereignisse auf der letzten Kerze. levels_prev: Levels ohne die letzte Kerze berechnet."""
    if len(ind) < 3:
        return []
    events: list[Event] = []
    for code, series in cross_series(ind, icfg).items():
        if bool(series.iloc[-1]):
            label, d = _label(code, icfg)
            events.append(Event(code, label, d))

    # Ausbruch/Bruch: vorheriger Schluss vs. Levels der Vortage
    prev_close, close = float(ind["close"].iloc[-2]), float(ind["close"].iloc[-1])
    vol, vol_avg = ind["volume"].iloc[-1], ind["vol_avg20"].iloc[-2] if "vol_avg20" in ind else None
    factor = icfg.get("volume_confirm_factor", 1.5)
    confirmed = bool(pd.notna(vol) and pd.notna(vol_avg) and vol_avg and vol >= factor * vol_avg)
    vol_note = "mit Volumenbestätigung" if confirmed else "ohne Volumenbestätigung (bei laufendem Handel normal)"
    sup, res = nearest_levels(levels_prev, prev_close)
    if res and prev_close <= res.price < close:
        label, d = _label("breakout_resistance", icfg, res.price)
        events.append(Event("breakout_resistance", label, d, vol_note))
    if sup and prev_close >= sup.price > close:
        label, d = _label("breakdown_support", icfg, sup.price)
        events.append(Event("breakdown_support", label, d, vol_note))
    return events


def event_history(ind: pd.DataFrame, icfg: dict, codes: list[str] | None = None) -> pd.DataFrame:
    """Alle Kreuzungs-Ereignisse der Historie (für Chart-Marker)."""
    rows = []
    for code, series in cross_series(ind, icfg).items():
        if codes and code not in codes:
            continue
        label, d = _label(code, icfg)
        for ts in series[series].index:
            rows.append({"date": ts, "code": code, "label": label, "direction": d,
                         "price": float(ind.loc[ts, "close"])})
    return pd.DataFrame(rows, columns=["date", "code", "label", "direction", "price"]).sort_values("date")
