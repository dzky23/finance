"""Kurs-Cache und Währungsumrechnung.

Pro Tag wird je Ticker einmal die volle Historie geladen; danach nur noch die
letzten 5 Tage (schont das Yahoo-Ratenlimit bei 15-Minuten-Checks).
"""
from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from .providers import PriceProvider
from ..store import Store

log = logging.getLogger(__name__)

# Notierungen in Untereinheiten (Pence, Cent)
SUBUNITS = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01), "ILA": ("ILS", 0.01)}


def fx_ticker(currency: str, base: str = "EUR") -> str:
    return f"{base}{currency}=X"


class MarketData:
    def __init__(self, provider: PriceProvider, store: Store, period: str = "2y",
                 base_currency: str = "EUR", tz: str = "Europe/Vienna"):
        self.provider = provider
        self.store = store
        self.period = period
        self.base = base_currency
        self.tz = ZoneInfo(tz)

    # ------------------------------------------------------------ Laden
    def refresh(self, tickers: list[str], force_full: bool = False) -> dict[str, int]:
        """Aktualisiert den Cache. Liefert Anzahl gespeicherter Zeilen je Ticker."""
        today = datetime.now(self.tz).strftime("%Y-%m-%d")
        tickers = sorted(set(t for t in tickers if t))
        full, partial = [], []
        for t in tickers:
            full_date, _ = self.store.get_fetch_log(t)
            (full if force_full or full_date != today else partial).append(t)

        written: dict[str, int] = {}
        for group, period, is_full in ((full, self.period, True), (partial, "5d", False)):
            if not group:
                continue
            data = self.provider.history(group, period=period)
            for t in group:
                df = data.get(t)
                if df is None or df.empty:
                    log.warning("Keine Kurse für %s (%s)", t, period)
                    continue
                written[t] = self.store.upsert_ohlcv(t, df)
                self.store.set_fetch_log(t, today if is_full else None)
        return written

    def ohlcv(self, ticker: str) -> pd.DataFrame:
        return self.store.load_ohlcv(ticker)

    # ------------------------------------------------------------ Metadaten
    def meta(self, ticker: str, refresh: bool = False) -> dict:
        cached = self.store.get_meta(ticker)
        if cached and not refresh:
            return cached
        try:
            m = self.provider.meta(ticker)
        except Exception as exc:
            log.warning("Metadaten für %s fehlgeschlagen: %s", ticker, exc)
            m = {"name": ticker, "currency": None}
        if not m.get("currency"):
            m["currency"] = guess_currency(ticker)
        self.store.set_meta(ticker, m)
        return self.store.get_meta(ticker) or m

    def currency(self, ticker: str) -> str:
        return self.meta(ticker).get("currency") or guess_currency(ticker)

    # ------------------------------------------------------------ Währungen
    def fx_tickers_for(self, tickers: list[str]) -> list[str]:
        out = set()
        for t in tickers:
            cur, _ = normalize_currency(self.currency(t))
            if cur != self.base:
                out.add(fx_ticker(cur, self.base))
        return sorted(out)

    def fx_series(self, currency: str) -> pd.Series:
        """Einheiten Fremdwährung je 1 EUR (z.B. 1.08 USD), täglich."""
        cur, _ = normalize_currency(currency)
        if cur == self.base:
            return pd.Series(dtype=float)
        df = self.ohlcv(fx_ticker(cur, self.base))
        return df["close"] if not df.empty else pd.Series(dtype=float)

    def to_base_factor(self, currency: str) -> float:
        """Faktor, mit dem ein Kurs in `currency` multipliziert wird, um EUR zu erhalten."""
        cur, sub = normalize_currency(currency)
        if cur == self.base:
            return sub
        fx = self.fx_series(cur)
        if fx.empty:
            log.warning("Kein FX-Kurs für %s – rechne 1:1", cur)
            return sub
        return sub / float(fx.iloc[-1])

    def close_in_base(self, ticker: str, df: pd.DataFrame | None = None) -> pd.Series:
        """Schlusskurse in EUR (historisch mit dem jeweiligen Tages-FX umgerechnet)."""
        df = self.ohlcv(ticker) if df is None else df
        if df.empty:
            return pd.Series(dtype=float)
        cur, sub = normalize_currency(self.currency(ticker))
        close = df["close"] * sub
        if cur == self.base:
            return close
        fx = self.fx_series(cur)
        if fx.empty:
            return close
        fx = fx.reindex(close.index.union(fx.index)).ffill().bfill().reindex(close.index)
        return close / fx


def normalize_currency(currency: str | None) -> tuple[str, float]:
    if not currency:
        return "EUR", 1.0
    if currency in SUBUNITS:
        return SUBUNITS[currency]
    return currency.upper(), 1.0


def guess_currency(ticker: str) -> str:
    from ..benchmarks import INDEX_CURRENCY
    if ticker in INDEX_CURRENCY:
        return INDEX_CURRENCY[ticker]
    eur = (".DE", ".F", ".VI", ".AS", ".PA", ".MI", ".MC", ".BR", ".HE", ".LS", ".IR", ".DU", ".MU", ".SG", ".BE")
    if ticker.endswith("=X"):
        return ticker[3:6]
    if ticker.endswith(eur):
        return "EUR"
    if ticker.endswith(".L"):
        return "GBp"
    if ticker.endswith(".SW"):
        return "CHF"
    return "USD"
