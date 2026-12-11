"""ISIN -> Yahoo-Ticker.

Reihenfolge: manuelle Overrides > Cache > Yahoo-Suche. Bei mehreren Listings
gewinnt die Heimatbörse laut ISIN-Länderpräfix (Analyse auf dem liquidesten
Markt, Umrechnung in EUR erfolgt separat), danach die Fallback-Liste.
"""
from __future__ import annotations

import logging
from pathlib import Path

import yaml

from ..data.providers import PriceProvider

log = logging.getLogger(__name__)

HOME_EXCHANGES: dict[str, list[str]] = {
    "US": ["NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS"],
    "DE": ["GER", "FRA"],
    "AT": ["VIE"],
    "IE": ["GER", "AMS", "LSE"],   # UCITS-ETFs: Xetra bevorzugt
    "LU": ["GER", "AMS", "LSE"],
    "FR": ["PAR"], "NL": ["AMS"], "BE": ["BRU"], "IT": ["MIL"], "ES": ["MCE"], "PT": ["LIS"],
    "CH": ["EBS"], "GB": ["LSE"], "DK": ["CPH"], "SE": ["STO"], "FI": ["HEL"], "NO": ["OSL"],
    "CA": ["TOR"], "JP": ["JPX"], "HK": ["HKG"], "AU": ["ASX"],
}
SUFFIX_FOR_EXCHANGE = {"GER": ".DE", "FRA": ".F", "VIE": ".VI", "AMS": ".AS", "PAR": ".PA", "MIL": ".MI",
                       "MCE": ".MC", "EBS": ".SW", "LSE": ".L", "BRU": ".BR"}
ALLOWED_TYPES = {"EQUITY", "ETF", "MUTUALFUND", None}


class IsinResolver:
    def __init__(self, provider: PriceProvider, cache_path: Path, fallback_exchanges: list[str],
                 prefer_home_market: bool = True, manual: dict[str, str] | None = None):
        self.provider = provider
        self.cache_path = Path(cache_path)
        self.fallback = fallback_exchanges
        self.prefer_home = prefer_home_market
        self.manual = manual or {}
        self.cache: dict[str, str | None] = {}
        if self.cache_path.exists():
            self.cache = yaml.safe_load(self.cache_path.read_text(encoding="utf-8")) or {}

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            "# Automatisch aufgelöste ISINs (wird vom Tool gepflegt; Korrekturen besser in portfolio.yaml overrides)\n"
            + yaml.safe_dump(self.cache, sort_keys=True, allow_unicode=True),
            encoding="utf-8",
        )

    def rank(self, isin: str, candidates: list[dict]) -> list[dict]:
        order = (HOME_EXCHANGES.get(isin[:2], []) if self.prefer_home else []) + list(self.fallback)

        def key(c: dict):
            ex = c.get("exchange")
            if ex not in order:  # Börsencode evtl. nur über Suffix erkennbar
                ex = next((e for e, s in SUFFIX_FOR_EXCHANGE.items() if str(c.get("symbol", "")).endswith(s)), ex)
            pos = order.index(ex) if ex in order else len(order) + 1
            return (pos, len(str(c.get("symbol", ""))))

        return sorted([c for c in candidates if c.get("quote_type") in ALLOWED_TYPES], key=key)

    def resolve(self, isin: str, use_cache: bool = True) -> str | None:
        if isin in self.manual:
            return self.manual[isin]
        if use_cache and isin in self.cache:
            return self.cache[isin] or None          # None = früher erfolglos gesucht
        ranked = self.rank(isin, self.provider.search_isin(isin))
        if not ranked:
            log.warning("ISIN %s konnte nicht aufgelöst werden", isin)
            self.cache[isin] = None                  # nicht bei jedem Zyklus erneut suchen
            self._save()
            return None
        symbol = ranked[0]["symbol"]
        self.cache[isin] = symbol
        self._save()
        log.info("ISIN %s -> %s (%d Kandidaten)", isin, symbol, len(ranked))
        return symbol

    def candidates(self, isin: str) -> list[dict]:
        return self.rank(isin, self.provider.search_isin(isin))

    def set(self, isin: str, ticker: str) -> None:
        self.cache[isin] = ticker
        self._save()
