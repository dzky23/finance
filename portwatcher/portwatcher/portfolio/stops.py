"""Stop-Berechnung je Position. Trailing- und ATR-Stops laufen nur nach oben (Ratchet)."""
from __future__ import annotations

from dataclasses import dataclass

from ..analysis.analyze import Analysis
from ..fmt import num
from ..store import Store


@dataclass
class StopInfo:
    price: float | None           # in Handelswährung
    kind: str
    description: str


def compute_stop(ticker: str, spec: dict | None, analysis: Analysis, cost_in_trade_ccy: float | None,
                 store: Store | None = None) -> StopInfo:
    spec = spec or {"type": "none"}
    kind = (spec.get("type") or "none").lower()
    ind = analysis.ind
    last = analysis.last

    if kind == "none":
        return StopInfo(None, kind, "kein Stop")

    if kind == "fixed":
        price = float(spec["price"])
        return StopInfo(price, kind, f"fixer Stop {num(price)}")

    if kind == "percent":
        if cost_in_trade_ccy is None:
            return StopInfo(None, kind, "Prozent-Stop ohne Einstandskurs nicht berechenbar")
        p = float(spec.get("value", 10))
        return StopInfo(cost_in_trade_ccy * (1 - p / 100), kind, f"{p:g} % unter Einstand")

    if kind == "trailing_percent":
        p = float(spec.get("value", 10))
        key = f"trail_high:{ticker}"
        prev = store.get_state(key) if store else None
        start = prev if prev is not None else float(ind["close"].tail(20).max())  # Start: Hoch der letzten 20 Tage
        high = max(start, last)
        if store:
            store.set_state(key, high)
        return StopInfo(high * (1 - p / 100), kind, f"{p:g} % unter Hoch {num(high)}")

    if kind == "atr":
        k = float(spec.get("multiple", 3.0))
        h22, a = ind["high_22"].iloc[-1], ind["atr"].iloc[-1]
        current = float(h22 - k * a)
        key = f"atr_stop:{ticker}:{k:g}"
        prev = store.get_state(key) if store else None
        price = max(current, prev) if prev is not None else current
        if store:
            store.set_state(key, price)
        return StopInfo(price, kind, f"Chandelier: 22-Tage-Hoch − {k:g}× ATR")

    return StopInfo(None, kind, f"unbekannter Stop-Typ '{kind}'")
