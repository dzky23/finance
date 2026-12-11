"""Depot- und Watchlist-Modell: führt Importe, Positionen aus dem Cockpit, manuelle Positionen
(config/portfolio.yaml) und Overrides zusammen.

Jeder Import ist ein eigenes Depot (data/imports/<id>.yaml) – flatex, Trade Republic,
Portfolio Performance … stehen nebeneinander. Ein neuer Import desselben Depots ersetzt nur
dessen Positionen. Positionen aus dem Cockpit liegen in data/positions.yaml.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from ..config import Settings, deep_merge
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
    sources: list[str] = field(default_factory=list)  # Depots, aus denen die Position stammt

    @property
    def role(self) -> str:
        if self.in_portfolio and self.in_watchlist:
            return "both"
        return "portfolio" if self.in_portfolio else "watchlist"


COCKPIT = "cockpit"          # Kennung der Positionen, die im Cockpit angelegt wurden


def imports_dir(settings: Settings) -> Path:
    return settings.data_dir / "imports"


def positions_path(settings: Settings) -> Path:
    return settings.data_dir / "positions.yaml"


def depot_id(name: str | None) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40]
    return slug if slug and slug != COCKPIT else "import"


def position_key(p: dict) -> str:
    """Schlüssel einer Importzeile für die Symbol-Zuordnung im Cockpit."""
    return p.get("isin") or p.get("ticker") or p.get("name") or ""


def migrate_legacy(settings: Settings) -> None:
    """Import aus Version ≤ 0.3 (data/portfolio_import.yaml) wird zum Depot „flatex“."""
    old = settings.import_path
    if not old.exists():
        return
    dest = imports_dir(settings) / "flatex.yaml"
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc = yaml.safe_load(old.read_text(encoding="utf-8")) or {}
        doc = {"depot": "flatex", "broker": "flatex", **{k: v for k, v in doc.items() if k != "source"}}
        dest.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    old.unlink()


def write_import(settings: Settings, result, resolver: IsinResolver, manual_tickers: dict[str, str] | None = None,
                 depot: str | None = None, broker: str | None = None) -> tuple[list[dict], list[str]]:
    """Löst ISINs auf und schreibt data/imports/<depot>.yaml. Liefert (Positionen, Schlüssel ohne Symbol)."""
    manual_tickers = manual_tickers or {}
    unresolved = []
    out = []
    for pos in result.positions:
        p = {k: v for k, v in dict(pos).items() if v is not None and not k.startswith("_")}
        key = position_key(p)
        ticker = manual_tickers.get(key) or p.get("ticker") or (resolver.resolve(p["isin"]) if p.get("isin") else None)
        if manual_tickers.get(key) and p.get("isin"):
            resolver.set(p["isin"], manual_tickers[key])
        if not ticker:
            unresolved.append(key)
        p["ticker"] = ticker
        out.append(p)
    migrate_legacy(settings)
    name = (depot or broker or getattr(result, "broker", None) or "Import").strip()[:40]
    doc = {
        "depot": name,
        "broker": broker or getattr(result, "broker", None),
        "imported_at": datetime.now().isoformat(timespec="seconds"),
        "positions": out,
    }
    path = imports_dir(settings) / f"{depot_id(name)}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Automatisch erzeugt durch den Import – nicht von Hand ändern.\n"
                    + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out, unresolved


def _read_import(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        log.warning("Import %s nicht lesbar", path)
        return {}


def list_depots(settings: Settings) -> list[dict]:
    migrate_legacy(settings)
    out = []
    for path in sorted(imports_dir(settings).glob("*.yaml")):
        doc = _read_import(path)
        out.append({"id": path.stem, "name": doc.get("depot") or path.stem, "broker": doc.get("broker"),
                    "imported_at": doc.get("imported_at"), "count": len(doc.get("positions") or [])})
    cockpit = load_cockpit_positions(settings)
    if cockpit:
        out.append({"id": COCKPIT, "name": None, "broker": None, "imported_at": None, "count": len(cockpit)})
    return out


def delete_depot(settings: Settings, depot: str) -> bool:
    if depot == COCKPIT:
        p = positions_path(settings)
        if p.exists():
            p.unlink()
            return True
        return False
    if not re.fullmatch(r"[a-z0-9-]{1,40}", depot):
        return False
    path = imports_dir(settings) / f"{depot}.yaml"
    if path.exists():
        path.unlink()
        return True
    return False


def load_cockpit_positions(settings: Settings) -> list[dict]:
    p = positions_path(settings)
    if not p.exists():
        return []
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return [x for x in doc.get("positions") or [] if isinstance(x, dict) and x.get("ticker")]


def save_cockpit_positions(settings: Settings, positions: list[dict]) -> None:
    p = positions_path(settings)
    for pos in positions:
        pos.setdefault("id", uuid.uuid4().hex[:8])
    p.write_text("# Positionen aus dem Cockpit – am einfachsten dort ändern.\n"
                 + yaml.safe_dump({"positions": positions}, sort_keys=False, allow_unicode=True), encoding="utf-8")


def data_files(settings: Settings) -> list[Path]:
    """Dateien, deren Änderung den Depotstand ändert (für den Cache der Web-Oberfläche)."""
    return sorted(imports_dir(settings).glob("*.yaml")) + [positions_path(settings), imports_dir(settings)]


def _override_for(settings: Settings, isin: str | None, ticker: str | None) -> dict:
    merged: dict = {}
    for o in settings.portfolio_overrides:
        if (isin and o.get("isin") == isin) or (ticker and o.get("ticker") == ticker and not o.get("isin")):
            merged = deep_merge(merged, o)
    return merged


def load_instruments(settings: Settings, resolver: IsinResolver | None = None) -> dict[str, Instrument]:
    """Alle beobachteten Instrumente, Schlüssel = Ticker."""
    instruments: dict[str, Instrument] = {}

    # 1) Depot: Importe, Positionen aus dem Cockpit, manuelle Positionen
    migrate_legacy(settings)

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
            # Gleicher Ticker aus zwei Depots: Stück addieren, Einstand gewichten
            total = inst.quantity + qty
            if inst.cost_price is not None and p.get("cost_price") is not None and total:
                inst.cost_price = (inst.cost_price * inst.quantity + float(p["cost_price"]) * qty) / total
            inst.quantity = total
            if source not in inst.sources:
                inst.sources.append(source)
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
            sources=[source],
        )

    for path in sorted(imports_dir(settings).glob("*.yaml")):
        doc = _read_import(path)
        for p in doc.get("positions") or []:
            add_position(p, doc.get("depot") or path.stem)
    for p in load_cockpit_positions(settings):
        add_position(p, COCKPIT)
    for p in settings.portfolio_manual:
        add_position(p, "config")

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
