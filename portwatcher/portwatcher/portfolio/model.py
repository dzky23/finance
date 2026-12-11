"""Depot- und Watchlist-Modell: führt Import, manuelle Positionen und Overrides zusammen."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from ..config import Settings, deep_merge
from .flatex import ImportResult
from .resolver import IsinResolver

log = logging.getLogger(__name__)


@dataclass
class Instrument:
    ticker: str
    name: str | None = None
    isin: str | None = None
    sector: str | None = None
    levels: list[dict] = field(default_factory=list)
    alerts: dict = field(default_factory=dict)       # Overrides der Alert-Regeln
    in_portfolio: bool = False
    in_watchlist: bool = False
    # nur Depot
    quantity: float = 0.0
    cost_price: float | None = None                  # je Stück in cost_currency
    cost_currency: str = "EUR"
    stop: dict | None = None
    source: str | None = None

    @property
    def role(self) -> str:
        if self.in_portfolio and self.in_watchlist:
            return "both"
        return "portfolio" if self.in_portfolio else "watchlist"


def write_import(settings: Settings, result: ImportResult, resolver: IsinResolver,
                 manual_tickers: dict[str, str] | None = None) -> tuple[list[dict], list[str]]:
    """Löst ISINs auf und schreibt data/portfolio_import.yaml. Liefert (Positionen, nicht aufgelöste ISINs)."""
    manual_tickers = manual_tickers or {}
    unresolved = []
    out = []
    for pos in result.positions:
        p = dict(pos)
        ticker = manual_tickers.get(p["isin"]) or resolver.resolve(p["isin"])
        if manual_tickers.get(p["isin"]):
            resolver.set(p["isin"], manual_tickers[p["isin"]])
        if not ticker:
            unresolved.append(p["isin"])
        p["ticker"] = ticker
        out.append(p)
    doc = {
        "imported_at": datetime.now().isoformat(timespec="seconds"),
        "source": "flatex Depotbestand",
        "positions": out,
    }
    settings.import_path.write_text(
        "# Automatisch erzeugt durch den flatex-Import – nicht von Hand ändern.\n"
        + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return out, unresolved


def _override_for(settings: Settings, isin: str | None, ticker: str | None) -> dict:
    merged: dict = {}
    for o in settings.portfolio_overrides:
        if (isin and o.get("isin") == isin) or (ticker and o.get("ticker") == ticker and not o.get("isin")):
            merged = deep_merge(merged, o)
    return merged


def load_instruments(settings: Settings, resolver: IsinResolver | None = None) -> dict[str, Instrument]:
    """Alle beobachteten Instrumente, Schlüssel = Ticker."""
    instruments: dict[str, Instrument] = {}

    # 1) Depot: Import
    imported: list[dict] = []
    if settings.import_path.exists():
        doc = yaml.safe_load(settings.import_path.read_text(encoding="utf-8")) or {}
        imported = doc.get("positions") or []

    def add_position(p: dict, source: str) -> None:
        ov = _override_for(settings, p.get("isin"), p.get("ticker"))
        ticker = ov.get("ticker") or p.get("ticker")
        if not ticker and p.get("isin") and resolver:
            ticker = resolver.resolve(p["isin"])
        if not ticker:
            log.warning("Position %s (%s) ohne Ticker – übersprungen", p.get("name"), p.get("isin"))
            return
        qty = float(p.get("quantity") or 0)
        inst = instruments.get(ticker)
        if inst and inst.in_portfolio:
            # Gleicher Ticker aus zwei Quellen: Stück addieren, Einstand gewichten
            total = inst.quantity + qty
            if inst.cost_price is not None and p.get("cost_price") is not None and total:
                inst.cost_price = (inst.cost_price * inst.quantity + float(p["cost_price"]) * qty) / total
            inst.quantity = total
            return
        instruments[ticker] = Instrument(
            ticker=ticker,
            name=ov.get("name") or p.get("name"),
            isin=p.get("isin"),
            sector=ov.get("sector") or p.get("sector"),
            levels=list(ov.get("levels") or p.get("levels") or []),
            alerts=deep_merge(p.get("alerts") or {}, ov.get("alerts") or {}),
            in_portfolio=True,
            quantity=qty,
            cost_price=float(p["cost_price"]) if p.get("cost_price") is not None else None,
            cost_currency=(p.get("cost_currency") or "EUR").upper(),
            stop=ov.get("stop") or p.get("stop"),
            source=source,
        )

    for p in imported:
        add_position(p, "flatex")
    for p in settings.portfolio_manual:
        add_position(p, "manuell")

    # 2) Watchlist
    for w in settings.watchlist:
        ticker = w.get("ticker")
        if not ticker and w.get("isin") and resolver:
            ticker = resolver.resolve(w["isin"])
        if not ticker:
            log.warning("Watchlist-Eintrag %s ohne Ticker – übersprungen", w)
            continue
        if ticker in instruments:
            inst = instruments[ticker]
            inst.in_watchlist = True
            inst.levels = inst.levels + list(w.get("levels") or [])
            inst.alerts = deep_merge(w.get("alerts") or {}, inst.alerts)
            continue
        instruments[ticker] = Instrument(
            ticker=ticker, name=w.get("name"), isin=w.get("isin"), sector=w.get("sector"),
            levels=list(w.get("levels") or []), alerts=w.get("alerts") or {}, in_watchlist=True,
        )
    return instruments


def append_to_watchlist(config_dir: Path, ticker: str, note: str | None = None) -> bool:
    """Hängt einen Ticker an watchlist.yaml an (Kommentare bleiben erhalten). False, wenn schon vorhanden."""
    path = Path(config_dir) / "watchlist.yaml"
    text = path.read_text(encoding="utf-8") if path.exists() else "watchlist:\n"
    text = re.sub(r"watchlist:\s*\[\s*\]", "watchlist:", text)
    if "watchlist:" not in text:
        text += "\nwatchlist:\n"
    doc = yaml.safe_load(text) or {}
    if any((w or {}).get("ticker") == ticker for w in doc.get("watchlist") or []):
        return False
    note = (note or "").replace("\n", " ").strip()
    line = f"\n  - ticker: {ticker}" + (f"        # {note}" if note else "") + "\n"
    path.write_text(text.rstrip("\n") + "\n" + line, encoding="utf-8")
    return True


def remove_from_watchlist(config_dir: Path, ticker: str) -> bool:
    """Entfernt einen einfachen Eintrag (nur '- ticker: X' ohne weitere Felder). False, wenn nicht möglich."""
    path = Path(config_dir) / "watchlist.yaml"
    if not path.exists():
        return False
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    pat = re.compile(rf"^\s*-\s*ticker:\s*{re.escape(ticker)}\s*(#.*)?$")
    for i, ln in enumerate(lines):
        if pat.match(ln.rstrip("\n")):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if nxt.strip() and not nxt.lstrip().startswith(("-", "#")) and nxt.startswith("    "):
                return False      # Eintrag hat weitere Felder (Levels/Alerts) -> von Hand ändern
            del lines[i]
            path.write_text("".join(lines), encoding="utf-8")
            return True
    return False
