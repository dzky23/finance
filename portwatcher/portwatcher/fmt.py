"""Zahlenformat im deutschsprachigen Stil: 1.234,56 · +3,2 % · 12.345 €."""
from __future__ import annotations

import math


def num(x: float | None, nd: int = 2, sign: bool = False) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    s = f"{x:+,.{nd}f}" if sign else f"{x:,.{nd}f}"
    return s.replace(",", " ").replace(".", ",").replace(" ", ".")


def pct(x: float | None, nd: int = 1, sign: bool = True) -> str:
    return "–" if x is None else f"{num(x, nd, sign)} %"


def eur(x: float | None, nd: int = 0, sign: bool = False) -> str:
    return "–" if x is None else f"{num(x, nd, sign)} €"
