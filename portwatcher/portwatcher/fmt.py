"""Zahlenformat je Sprache.

de: 1.234,56 · +3,2 % · 12.345 €        en: 1,234.56 · +3.2% · €12,345
Minus ist das typografische "−" (U+2212).
"""
from __future__ import annotations

import math

LANGS = ("de", "en")


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def num(x: float | None, nd: int = 2, sign: bool = False, lang: str = "de") -> str:
    if not _ok(x):
        return "–"
    s = f"{abs(x):,.{nd}f}"
    if lang == "de":
        s = s.replace(",", " ").replace(".", ",").replace(" ", ".")
    if abs(x) < 0.5 * 10 ** -nd:
        return s
    return ("−" if x < 0 else "+" if sign else "") + s


def num_g(x: float | None, lang: str = "de") -> str:
    """Ohne überflüssige Nachkommastellen: 12 · 2,5 · 0,25."""
    if not _ok(x):
        return "–"
    s = f"{x:g}"
    return s.replace(".", ",") if lang == "de" else s


def pct(x: float | None, nd: int = 1, sign: bool = True, lang: str = "de") -> str:
    if not _ok(x):
        return "–"
    return num(x, nd, sign, lang) + (" %" if lang == "de" else "%")


def eur(x: float | None, nd: int = 0, sign: bool = False, lang: str = "de") -> str:
    if not _ok(x):
        return "–"
    if lang == "de":
        return num(x, nd, sign, lang) + " €"
    body = num(abs(x), nd, False, lang)
    lead = "−" if x < 0 and abs(x) >= 0.5 * 10 ** -nd else ("+" if sign and x > 0 else "")
    return f"{lead}€{body}"


def price_decimals(p: float | None) -> int:
    if not _ok(p):
        return 2
    return 4 if abs(p) < 1 else 0 if abs(p) >= 10000 else 2


def price(p: float | None, lang: str = "de") -> str:
    return num(p, price_decimals(p), False, lang)
