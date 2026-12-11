"""Signal-Ereignisse (Kreuzungen, Ausbrüche) auf Basis der Indikatoren.

Texte liegen in i18n.py unter "sig.<code>"; hier stehen nur Code, Richtung und Zahlen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .indicators import Level, nearest_levels

# code -> Richtung: +1 bullish, -1 bearish, 0 neutral
DIRECTIONS: dict[str, int] = {
    "golden_cross": 1, "death_cross": -1,
    "sma200_cross_up": 1, "sma200_cross_down": -1,
    "rsi_overbought": -1, "rsi_oversold": 1,
    "macd_cross_up": 1, "macd_cross_down": -1,
    "bollinger_upper": 0, "bollinger_lower": 0,
    "breakout_resistance": 1, "breakdown_support": -1,
}


@dataclass
class Event:
    code: str
    direction: int
    params: dict = field(default_factory=dict)
    detail_key: str | None = None          # z.B. "sig.vol_confirmed"

    def label(self, t) -> str:
        return t(f"sig.{self.code}", **self.params)

    def text(self, t) -> str:
        base = self.label(t)
        return f"{base} ({t(self.detail_key)})" if self.detail_key else base

    def as_dict(self, t=None) -> dict:
        d = {"code": self.code, "direction": self.direction, "params": self.params, "detail_key": self.detail_key}
        if t is not None:
            d["label"] = self.label(t)
            d["text"] = self.text(t)
        return d


def signal_params(code: str, icfg: dict, level: float | None = None) -> dict:
    if code == "rsi_overbought":
        return {"ob": icfg.get("rsi_overbought", 70)}
    if code == "rsi_oversold":
        return {"os": icfg.get("rsi_oversold", 30)}
    if code in ("breakout_resistance", "breakdown_support"):
        return {"level": round(float(level), 6)}
    return {}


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


def detect_events(ind: pd.DataFrame, levels_prev: list[Level], icfg: dict) -> list[Event]:
    """Ereignisse auf der letzten Kerze. levels_prev: Levels ohne die letzte Kerze berechnet."""
    if len(ind) < 3:
        return []
    events: list[Event] = []
    for code, series in cross_series(ind, icfg).items():
        if bool(series.iloc[-1]):
            events.append(Event(code, DIRECTIONS[code], signal_params(code, icfg)))

    # Ausbruch/Bruch: vorheriger Schluss vs. Levels der Vortage
    prev_close, close = float(ind["close"].iloc[-2]), float(ind["close"].iloc[-1])
    vol, vol_avg = ind["volume"].iloc[-1], ind["vol_avg20"].iloc[-2] if "vol_avg20" in ind else None
    factor = icfg.get("volume_confirm_factor", 1.5)
    confirmed = bool(pd.notna(vol) and pd.notna(vol_avg) and vol_avg and vol >= factor * vol_avg)
    vol_key = "sig.vol_confirmed" if confirmed else "sig.vol_unconfirmed"
    sup, res = nearest_levels(levels_prev, prev_close)
    if res and prev_close <= res.price < close:
        events.append(Event("breakout_resistance", 1, signal_params("breakout_resistance", icfg, res.price), vol_key))
    if sup and prev_close >= sup.price > close:
        events.append(Event("breakdown_support", -1, signal_params("breakdown_support", icfg, sup.price), vol_key))
    return events


def event_history(ind: pd.DataFrame, icfg: dict, codes: list[str] | None = None) -> pd.DataFrame:
    """Alle Kreuzungs-Ereignisse der Historie (für Chart-Marker)."""
    rows = []
    for code, series in cross_series(ind, icfg).items():
        if codes and code not in codes:
            continue
        for ts in series[series].index:
            rows.append({"date": ts, "code": code, "direction": DIRECTIONS[code], "params": signal_params(code, icfg),
                         "price": float(ind.loc[ts, "close"])})
    return pd.DataFrame(rows, columns=["date", "code", "direction", "params", "price"]).sort_values("date")
