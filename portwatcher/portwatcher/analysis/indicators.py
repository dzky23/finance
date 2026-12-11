"""Standard-Indikatoren der technischen Analyse (pandas, ohne TA-Lib).

Konventionen wie TA-Lib: RSI und ATR nach Wilder
(SMA-Start, dann Glättung mit 1/n), MACD mit EMAs (adjust=False),
Bollinger mit Populations-Standardabweichung.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(x: pd.Series, n: int) -> pd.Series:
    """Wilder-Glättung (RMA): Start mit dem einfachen Mittel der ersten n Werte, dann
    rma_t = (rma_{t-1} * (n-1) + x_t) / n  – wie TA-Lib/TradingView."""
    vals = x.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan)
    valid = np.flatnonzero(~np.isnan(vals))
    if len(valid) < n:
        return pd.Series(out, index=x.index)
    start = valid[0] + n - 1
    out[start] = np.nanmean(vals[valid[0]:start + 1])
    for i in range(start + 1, len(vals)):
        v = vals[i] if not np.isnan(vals[i]) else 0.0
        out[i] = (out[i - 1] * (n - 1) + v) / n
    return pd.Series(out, index=x.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    avg_gain = wilder(delta.clip(lower=0), n)
    avg_loss = wilder(-delta.clip(upper=0), n)
    rs = avg_gain / avg_loss
    out = 100 - 100 / (1 + rs)
    out = out.where(avg_loss != 0, 100.0)
    return out.where(avg_gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "macd_signal": sig, "macd_hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    std = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * std, mid - k * std
    width = (upper - lower) / mid
    pctb = (close - lower) / (upper - lower)
    return pd.DataFrame({"bb_mid": mid, "bb_upper": upper, "bb_lower": lower, "bb_pctb": pctb, "bb_width": width})


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tr = true_range(df)
    tr.iloc[0] = np.nan            # erste TR hat keinen Vortagesschluss
    return wilder(tr, n)


def compute(df: pd.DataFrame, icfg: dict) -> pd.DataFrame:
    """Alle Indikatoren als zusätzliche Spalten."""
    out = df.copy()
    c = out["close"]
    for n in icfg.get("sma", [20, 50, 200]):
        out[f"sma_{n}"] = sma(c, n)
    for n in icfg.get("ema", [20]):
        out[f"ema_{n}"] = ema(c, n)
    out["rsi"] = rsi(c, icfg.get("rsi_period", 14))
    f, s, g = icfg.get("macd", [12, 26, 9])
    out = out.join(macd(c, f, s, g))
    bb = icfg.get("bollinger", {})
    out = out.join(bollinger(c, bb.get("period", 20), bb.get("std", 2.0)))
    out["atr"] = atr(out, icfg.get("atr_period", 14))
    out["atr_pct"] = out["atr"] / c * 100
    out["vol_avg20"] = out["volume"].rolling(20, min_periods=10).mean()
    out["high_22"] = out["high"].rolling(22, min_periods=5).max()
    return out


# ---------------------------------------------------------------------------
# Unterstützung / Widerstand
# ---------------------------------------------------------------------------
@dataclass
class Level:
    price: float
    touches: int
    last_touch: pd.Timestamp
    kind: str = ""          # "support" | "resistance" (relativ zum aktuellen Kurs)

    def as_dict(self) -> dict:
        return {"price": round(self.price, 4), "touches": self.touches,
                "last_touch": self.last_touch.strftime("%Y-%m-%d"), "kind": self.kind}


def swing_points(df: pd.DataFrame, window: int = 5) -> tuple[pd.Series, pd.Series]:
    """Swing-Hochs/-Tiefs: Extremwert im Fenster ±window (nur bestätigte, also nicht die letzten window Bars)."""
    span = 2 * window + 1
    hi = df["high"]
    lo = df["low"]
    is_hi = hi == hi.rolling(span, center=True, min_periods=span).max()
    is_lo = lo == lo.rolling(span, center=True, min_periods=span).min()
    return hi[is_hi], lo[is_lo]


def support_resistance(df: pd.DataFrame, srcfg: dict, ref_price: float | None = None) -> list[Level]:
    """Clustert Swing-Punkte zu horizontalen Levels und klassifiziert sie relativ zu ref_price."""
    window = srcfg.get("swing_window", 5)
    lookback = srcfg.get("lookback_days", 250)
    cluster_pct = srcfg.get("cluster_pct", 1.5) / 100
    min_touches = srcfg.get("min_touches", 2)

    data = df.tail(lookback)
    if len(data) < 2 * window + 2:
        return []
    highs, lows = swing_points(data, window)
    pts = pd.concat([highs, lows]).sort_values()
    if pts.empty:
        return []

    clusters: list[list[tuple[pd.Timestamp, float]]] = []
    for ts, price in pts.items():
        if clusters:
            mean = np.mean([p for _, p in clusters[-1]])
            if abs(price - mean) / mean <= cluster_pct:
                clusters[-1].append((ts, price))
                continue
        clusters.append([(ts, price)])

    ref = ref_price if ref_price is not None else float(data["close"].iloc[-1])
    levels = []
    for cl in clusters:
        if len(cl) < min_touches:
            continue
        price = float(np.mean([p for _, p in cl]))
        last = max(ts for ts, _ in cl)
        levels.append(Level(price=price, touches=len(cl), last_touch=last,
                            kind="support" if price < ref else "resistance"))

    # 52-Wochen-Hoch/-Tief immer als Level aufnehmen (auch mit nur einem Touch)
    for price, ts in ((float(data["high"].max()), data["high"].idxmax()), (float(data["low"].min()), data["low"].idxmin())):
        if all(abs(price - lv.price) / lv.price > cluster_pct for lv in levels):
            levels.append(Level(price=price, touches=1, last_touch=ts, kind="support" if price < ref else "resistance"))
    return sorted(levels, key=lambda lv: lv.price)


def nearest_levels(levels: list[Level], price: float) -> tuple[Level | None, Level | None]:
    sup = [lv for lv in levels if lv.price < price]
    res = [lv for lv in levels if lv.price >= price]
    return (sup[-1] if sup else None), (res[0] if res else None)
