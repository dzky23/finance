"""Kursdaten-Provider.

`YFinanceProvider` holt echte Daten von Yahoo Finance (inoffiziell, ca. 15 Min.
verzögert). `DemoProvider` erzeugt reproduzierbare synthetische Kurse – zum
Ausprobieren ohne Internet und für Tests. Ein weiterer Provider (z.B. Twelve
Data, IBKR) muss nur dieselben drei Methoden implementieren.
"""
from __future__ import annotations

import hashlib
import logging
import time
from abc import ABC, abstractmethod
from datetime import date, datetime

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

OHLCV = ["open", "high", "low", "close", "volume"]


class PriceProvider(ABC):
    name = "base"

    @abstractmethod
    def history(self, tickers: list[str], period: str = "2y") -> dict[str, pd.DataFrame]:
        """Tageskerzen je Ticker (Index: Datum, Spalten: open/high/low/close/volume)."""

    @abstractmethod
    def meta(self, ticker: str) -> dict:
        """name, sector, currency, quote_type, exchange."""

    @abstractmethod
    def search_isin(self, isin: str) -> list[dict]:
        """Kandidaten-Listings: symbol, exchange, quote_type, name."""


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)
    df = df[[c for c in OHLCV if c in df.columns]].copy()
    df = df.dropna(subset=["close"])
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    if "volume" not in df:
        df["volume"] = np.nan
    return df


class YFinanceProvider(PriceProvider):
    name = "yfinance"

    def __init__(self, chunk_size: int = 25, retries: int = 2):
        import yfinance as yf  # lazy, damit Demo-Modus ohne Netz startet

        self.yf = yf
        self.chunk_size = chunk_size
        self.retries = retries

    def history(self, tickers: list[str], period: str = "2y") -> dict[str, pd.DataFrame]:
        out: dict[str, pd.DataFrame] = {}
        tickers = sorted(set(t for t in tickers if t))
        for i in range(0, len(tickers), self.chunk_size):
            chunk = tickers[i:i + self.chunk_size]
            raw = None
            for attempt in range(self.retries + 1):
                try:
                    raw = self.yf.download(
                        chunk, period=period, interval="1d", group_by="ticker", auto_adjust=False,
                        actions=False, progress=False, threads=True, multi_level_index=True, timeout=20,
                    )
                    break
                except Exception as exc:  # Rate-Limit, Netzwerk …
                    log.warning("yfinance download %s fehlgeschlagen (Versuch %d): %s", chunk, attempt + 1, exc)
                    time.sleep(5 * (attempt + 1))
            if raw is None or raw.empty:
                continue
            for t in chunk:
                try:
                    sub = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
                    sub = _clean(sub)
                    if not sub.empty:
                        out[t] = sub
                except KeyError:
                    log.warning("Keine Daten für %s", t)
        return out

    def meta(self, ticker: str) -> dict:
        t = self.yf.Ticker(ticker)
        info: dict = {}
        try:
            info = t.info or {}
        except Exception as exc:
            log.warning("info für %s nicht abrufbar: %s", ticker, exc)
        currency = info.get("currency")
        if not currency:
            try:
                currency = t.fast_info.get("currency")
            except Exception:
                currency = None
        qt = info.get("quoteType")
        sector = info.get("sector") or ("ETF" if qt in ("ETF", "MUTUALFUND") else None)
        return {
            "name": info.get("longName") or info.get("shortName") or ticker,
            "sector": sector,
            "currency": currency,
            "quote_type": qt,
            "exchange": info.get("exchange"),
        }

    def search_isin(self, isin: str) -> list[dict]:
        try:
            s = self.yf.Search(isin, max_results=15, news_count=0, lists_count=0, raise_errors=False)
            quotes = s.quotes or []
        except Exception as exc:
            log.warning("ISIN-Suche %s fehlgeschlagen: %s", isin, exc)
            return []
        return [
            {
                "symbol": q.get("symbol"),
                "exchange": q.get("exchange"),
                "quote_type": q.get("quoteType"),
                "name": q.get("longname") or q.get("shortname"),
            }
            for q in quotes if q.get("symbol")
        ]


# ---------------------------------------------------------------------------
# Demo-Daten
# ---------------------------------------------------------------------------
DEMO_UNIVERSE: dict[str, dict] = {
    "AAPL": {"name": "Apple Inc.", "sector": "Technology", "currency": "USD", "price": 175, "exchange": "NMS"},
    "NVDA": {"name": "NVIDIA Corporation", "sector": "Technology", "currency": "USD", "price": 120, "exchange": "NMS"},
    "MSFT": {"name": "Microsoft Corporation", "sector": "Technology", "currency": "USD", "price": 410, "exchange": "NMS"},
    "AMZN": {"name": "Amazon.com, Inc.", "sector": "Consumer Cyclical", "currency": "USD", "price": 180, "exchange": "NMS"},
    "TSLA": {"name": "Tesla, Inc.", "sector": "Consumer Cyclical", "currency": "USD", "price": 220, "exchange": "NMS"},
    "SAP": {"name": "SAP SE (ADR)", "sector": "Technology", "currency": "USD", "price": 220, "exchange": "NYQ"},
    "ASML": {"name": "ASML Holding N.V. (ADR)", "sector": "Technology", "currency": "USD", "price": 800, "exchange": "NMS"},
    "SAP.DE": {"name": "SAP SE", "sector": "Technology", "currency": "EUR", "price": 200, "exchange": "GER"},
    "DTE.DE": {"name": "Deutsche Telekom AG", "sector": "Communication Services", "currency": "EUR", "price": 26, "exchange": "GER"},
    "ASML.AS": {"name": "ASML Holding N.V.", "sector": "Technology", "currency": "EUR", "price": 750, "exchange": "AMS"},
    "VER.VI": {"name": "Verbund AG", "sector": "Utilities", "currency": "EUR", "price": 72, "exchange": "VIE"},
    "EBS.VI": {"name": "Erste Group Bank AG", "sector": "Financial Services", "currency": "EUR", "price": 55, "exchange": "VIE"},
    "VOE.VI": {"name": "voestalpine AG", "sector": "Basic Materials", "currency": "EUR", "price": 24, "exchange": "VIE"},
    "EUNL.DE": {"name": "iShares Core MSCI World UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 95,
                "exchange": "GER", "quote_type": "ETF"},
    "IWDA.AS": {"name": "iShares Core MSCI World UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 95,
                "exchange": "AMS", "quote_type": "ETF"},
    "SXR8.DE": {"name": "iShares Core S&P 500 UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 520,
                "exchange": "GER", "quote_type": "ETF"},
    # weitere Vergleichsindizes (Cockpit-Auswahl)
    "VWCE.DE": {"name": "Vanguard FTSE All-World UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 125,
                "exchange": "GER", "quote_type": "ETF"},
    "IUSQ.DE": {"name": "iShares MSCI ACWI UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 80,
                "exchange": "GER", "quote_type": "ETF"},
    "SXRV.DE": {"name": "iShares Nasdaq 100 UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 1050,
                "exchange": "GER", "quote_type": "ETF"},
    "SXRT.DE": {"name": "iShares Core EURO STOXX 50 UCITS ETF", "sector": "ETF", "currency": "EUR", "price": 190,
                "exchange": "GER", "quote_type": "ETF"},
    "^GDAXI": {"name": "DAX", "sector": "Index", "currency": "EUR", "price": 23500, "exchange": "GER", "quote_type": "INDEX"},
    "^ATX": {"name": "ATX", "sector": "Index", "currency": "EUR", "price": 4500, "exchange": "VIE", "quote_type": "INDEX"},
    "^STOXX50E": {"name": "Euro Stoxx 50", "sector": "Index", "currency": "EUR", "price": 5400, "exchange": "STOXX",
                  "quote_type": "INDEX"},
    "^GSPC": {"name": "S&P 500", "sector": "Index", "currency": "USD", "price": 6400, "exchange": "SNP", "quote_type": "INDEX"},
    "^NDX": {"name": "Nasdaq-100", "sector": "Index", "currency": "USD", "price": 23000, "exchange": "NIM", "quote_type": "INDEX"},
    "^DJI": {"name": "Dow Jones Industrial Average", "sector": "Index", "currency": "USD", "price": 45000, "exchange": "DJI",
             "quote_type": "INDEX"},
    "^SSMI": {"name": "SMI", "sector": "Index", "currency": "CHF", "price": 12300, "exchange": "SWX", "quote_type": "INDEX"},
    "^N225": {"name": "Nikkei 225", "sector": "Index", "currency": "JPY", "price": 42000, "exchange": "OSA", "quote_type": "INDEX"},
}
DEMO_FX = {"EURUSD=X": 1.10, "EURGBP=X": 0.86, "EURCHF=X": 0.94, "EURJPY=X": 165.0}
DEMO_ISIN = {
    "US0378331005": ["AAPL", "APC.DE"],
    "US67066G1040": ["NVDA", "NVD.DE"],
    "US5949181045": ["MSFT", "MSF.DE"],
    "US0231351067": ["AMZN", "AMZ.DE"],
    "US88160R1014": ["TSLA", "TL0.DE"],
    "DE0007164600": ["SAP", "SAP.DE"],
    "NL0010273215": ["ASML", "ASML.AS"],
    "DE0005557508": ["DTE.DE"],
    "AT0000746409": ["VER.VI"],
    "AT0000652011": ["EBS.VI"],
    "AT0000937503": ["VOE.VI"],
    "IE00B4L5Y983": ["IWDA.AS", "EUNL.DE"],
    "IE00B5BMR087": ["SXR8.DE"],
}
_SUFFIX_EXCHANGE = {".DE": "GER", ".VI": "VIE", ".AS": "AMS", ".F": "FRA", ".PA": "PAR", ".L": "LSE"}


def _seed(text: str) -> int:
    return int(hashlib.md5(text.encode()).hexdigest()[:8], 16)


class DemoProvider(PriceProvider):
    """Synthetische, aber realistisch aussehende Kursreihen mit Trendphasen."""

    name = "demo"

    def __init__(self, as_of: date | None = None, live_jitter: bool = True):
        self.as_of = pd.Timestamp(as_of or date.today()).normalize()
        self.live_jitter = live_jitter

    def _series(self, ticker: str, days: int) -> pd.DataFrame:
        rng = np.random.default_rng(_seed(ticker))
        spec = DEMO_UNIVERSE.get(ticker, {})
        is_fx = ticker.endswith("=X")
        base = DEMO_FX.get(ticker) or spec.get("price") or float(rng.uniform(20, 300))
        vol = 0.004 if is_fx else (0.011 if spec.get("quote_type") == "ETF" else float(rng.uniform(0.014, 0.026)))
        idx = pd.bdate_range(end=self.as_of, periods=days)
        n = len(idx)

        # Trendphasen: zufällige Längen und Driften -> Kreuzungen, Ausbrüche, Rücksetzer
        drift = np.empty(n)
        pos = 0
        while pos < n:
            length = int(rng.integers(40, 140))
            mu = 0.0 if is_fx else float(rng.normal(0.0005, 0.0012))
            drift[pos:pos + length] = mu
            pos += length
        rets = drift + rng.normal(0, vol, n)
        close = base * np.exp(np.cumsum(rets))
        if self.live_jitter and not is_fx:
            slot = int(datetime.now().timestamp() // 900)  # ändert sich alle 15 Minuten
            close[-1] *= 1 + np.random.default_rng(_seed(ticker) + slot).normal(0, vol)
        spread = np.abs(rng.normal(0, vol * 0.8, n)) * close
        open_ = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, vol * 0.3, n))
        high = np.maximum(open_, close) + spread
        low = np.minimum(open_, close) - spread
        volume = np.nan if is_fx else rng.lognormal(mean=13.5, sigma=0.35, size=n) * (1 + 3 * np.abs(rets) / vol * 0.15)
        return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx)

    def history(self, tickers: list[str], period: str = "2y") -> dict[str, pd.DataFrame]:
        years = {"1y": 1, "2y": 2, "3y": 3, "5y": 5}.get(period, 2)
        total = 260 * max(years, 2) + 5
        out = {}
        for t in tickers:
            # Immer dieselbe Gesamtreihe erzeugen -> "5d" ist konsistent mit dem Vollabruf
            df = self._series(t, total)
            out[t] = df.tail(5) if period == "5d" else df.tail(260 * years + 5)
        return out

    def meta(self, ticker: str) -> dict:
        spec = DEMO_UNIVERSE.get(ticker)
        if spec:
            return {
                "name": spec["name"], "sector": spec["sector"], "currency": spec["currency"],
                "quote_type": spec.get("quote_type", "EQUITY"), "exchange": spec["exchange"],
            }
        suffix = next((s for s in _SUFFIX_EXCHANGE if ticker.endswith(s)), None)
        cur = "EUR" if suffix in (".DE", ".VI", ".AS", ".F", ".PA") else ("GBp" if suffix == ".L" else "USD")
        return {"name": f"{ticker} (Demo)", "sector": "Unknown", "currency": cur, "quote_type": "EQUITY",
                "exchange": _SUFFIX_EXCHANGE.get(suffix or "", "NMS")}

    def search_isin(self, isin: str) -> list[dict]:
        out = []
        for sym in DEMO_ISIN.get(isin, []):
            m = self.meta(sym)
            out.append({"symbol": sym, "exchange": m["exchange"], "quote_type": m["quote_type"], "name": m["name"]})
        return out


def make_provider(source: str) -> PriceProvider:
    if source == "demo":
        return DemoProvider()
    if source == "yfinance":
        return YFinanceProvider()
    raise ValueError(f"Unbekannte Datenquelle: {source}")
