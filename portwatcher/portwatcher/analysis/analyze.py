"""Bündelt Indikatoren, Levels, Ereignisse und Score für einen Ticker."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import indicators as ti
from .scoring import ScoreResult, score
from .signals import Event, detect_events


@dataclass
class Analysis:
    ticker: str
    ind: pd.DataFrame
    levels: list[ti.Level]
    events: list[Event]
    score: ScoreResult

    @property
    def last(self) -> float:
        return float(self.ind["close"].iloc[-1])

    @property
    def prev_close(self) -> float | None:
        return float(self.ind["close"].iloc[-2]) if len(self.ind) > 1 else None

    @property
    def day_pct(self) -> float | None:
        p = self.prev_close
        return (self.last / p - 1) * 100 if p else None

    @property
    def date(self) -> str:
        return self.ind.index[-1].strftime("%Y-%m-%d")

    def nearest(self) -> tuple[ti.Level | None, ti.Level | None]:
        return ti.nearest_levels(self.levels, self.last)


MIN_BARS = 30


def analyze(ticker: str, df: pd.DataFrame, cfg: dict) -> Analysis | None:
    if df is None or len(df) < MIN_BARS:
        return None
    icfg = cfg["indicators"]
    ind = ti.compute(df, icfg)
    srcfg = icfg.get("support_resistance", {})
    levels = ti.support_resistance(ind, srcfg)
    levels_prev = ti.support_resistance(ind.iloc[:-1], srcfg)
    events = detect_events(ind, levels_prev, icfg)
    return Analysis(ticker=ticker, ind=ind, levels=levels, events=events, score=score(ind, levels, events, cfg))
