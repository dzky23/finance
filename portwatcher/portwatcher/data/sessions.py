"""Handelszeiten je Börse (vereinfacht: Mo–Fr, ohne Feiertage).

An Feiertagen liefert Yahoo keine neuen Kurse – die Checks laufen dann ins
Leere, erzeugen aber keine Fehlalarme.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

# Markt -> (Zeitzone, Öffnung, Schluss)
SESSIONS: dict[str, tuple[str, time, time]] = {
    "US": ("America/New_York", time(9, 30), time(16, 0)),
    "EU": ("Europe/Berlin", time(9, 0), time(17, 30)),       # Xetra, Wien, Euronext, Mailand …
    "LSE": ("Europe/London", time(8, 0), time(16, 30)),
    "SIX": ("Europe/Zurich", time(9, 0), time(17, 30)),
    "FRA": ("Europe/Berlin", time(8, 0), time(22, 0)),       # Frankfurt Parkett / Tradegate-ähnlich
    "FX": ("Europe/London", time(0, 0), time(23, 59)),
}

EU_SUFFIXES = (".DE", ".VI", ".AS", ".PA", ".MI", ".MC", ".BR", ".HE", ".LS", ".IR", ".CO", ".ST", ".OL")


def market_of(ticker: str) -> str:
    if ticker.endswith("=X"):
        return "FX"
    if ticker.endswith(".L"):
        return "LSE"
    if ticker.endswith(".SW"):
        return "SIX"
    if ticker.endswith((".F", ".DU", ".MU", ".SG", ".BE")):
        return "FRA"
    if ticker.endswith(EU_SUFFIXES):
        return "EU"
    return "US"


def is_open(ticker: str, now: datetime | None = None, grace_minutes: int = 0) -> bool:
    tz_name, open_t, close_t = SESSIONS[market_of(ticker)]
    tz = ZoneInfo(tz_name)
    now = (now or datetime.now(tz)).astimezone(tz)
    if now.weekday() >= 5:
        return False
    start = datetime.combine(now.date(), open_t, tz)
    end = datetime.combine(now.date(), close_t, tz) + timedelta(minutes=grace_minutes)
    return start <= now <= end


def any_open(tickers: list[str], now: datetime | None = None, grace_minutes: int = 0) -> bool:
    return any(is_open(t, now, grace_minutes) for t in tickers if not t.endswith("=X"))
