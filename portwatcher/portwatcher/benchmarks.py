"""Vergleichsindizes zur Auswahl im Cockpit.

Indizes sind unterschiedlich gebaut: Ein Kursindex enthält keine Dividenden, ein
Performanceindex (z. B. DAX) schon. Damit ein Depotvergleich fair bleibt, gibt es die
großen Indizes zusätzlich als thesaurierenden ETF in EUR – Dividenden reinvestiert,
nach Fondskosten.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

KINDS = ("etf", "total", "price", "custom")


@dataclass(frozen=True)
class Benchmark:
    key: str
    ticker: str
    name: str
    kind: str           # etf | total | price | custom
    currency: str


PRESETS: tuple[Benchmark, ...] = (
    # Thesaurierende ETFs an Xetra, in EUR gehandelt
    Benchmark("msci_world", "EUNL.DE", "MSCI World", "etf", "EUR"),
    Benchmark("ftse_all_world", "VWCE.DE", "FTSE All-World", "etf", "EUR"),
    Benchmark("msci_acwi", "IUSQ.DE", "MSCI ACWI", "etf", "EUR"),
    Benchmark("sp500_etf", "SXR8.DE", "S&P 500", "etf", "EUR"),
    Benchmark("nasdaq100_etf", "SXRV.DE", "Nasdaq-100", "etf", "EUR"),
    Benchmark("eurostoxx50_etf", "SXRT.DE", "Euro Stoxx 50", "etf", "EUR"),
    # Indizes, wie sie in den Nachrichten stehen
    Benchmark("dax", "^GDAXI", "DAX", "total", "EUR"),
    Benchmark("atx", "^ATX", "ATX", "price", "EUR"),
    Benchmark("eurostoxx50", "^STOXX50E", "Euro Stoxx 50", "price", "EUR"),
    Benchmark("sp500", "^GSPC", "S&P 500", "price", "USD"),
    Benchmark("nasdaq100", "^NDX", "Nasdaq-100", "price", "USD"),
    Benchmark("dow", "^DJI", "Dow Jones", "price", "USD"),
    Benchmark("smi", "^SSMI", "SMI", "price", "CHF"),
    Benchmark("nikkei", "^N225", "Nikkei 225", "price", "JPY"),
)
BY_KEY = {b.key: b for b in PRESETS}
BY_TICKER = {b.ticker: b for b in PRESETS}
# Währung der Indizes – Yahoo-Symbole mit ^ haben keine Börsenendung
INDEX_CURRENCY = {b.ticker: b.currency for b in PRESETS if b.ticker.startswith("^")}


def current(cfg: dict) -> Benchmark:
    """Der eingestellte Vergleichsindex (config.yaml oder Cockpit)."""
    b = cfg.get("benchmark") or {}
    key, ticker = b.get("key"), b.get("ticker")
    if key in BY_KEY and (not ticker or BY_KEY[key].ticker == ticker):
        return BY_KEY[key]
    if ticker in BY_TICKER and not b.get("name"):
        return BY_TICKER[ticker]
    if ticker in BY_TICKER and b.get("name") == BY_TICKER[ticker].name:
        return BY_TICKER[ticker]
    ticker = ticker or "EUNL.DE"
    return Benchmark("custom", ticker, b.get("name") or ticker, "custom", INDEX_CURRENCY.get(ticker, ""))


def as_config(bm: Benchmark) -> dict:
    """So steht der Vergleichsindex in den Einstellungen."""
    return {"key": bm.key, "ticker": bm.ticker, "name": bm.name}


def payload(bm: Benchmark, t) -> dict:
    d = asdict(bm)
    d["kind_label"] = t(f"bm.kind.{bm.kind}")
    d["label"] = t("bm.label", name=bm.name, kind=d["kind_label"])
    return d


def presets_payload(t) -> list[dict]:
    return [payload(b, t) for b in PRESETS]
