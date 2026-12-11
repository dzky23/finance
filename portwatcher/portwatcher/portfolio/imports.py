"""Import von Depots aus vielen Quellen.

Erkannt werden:
- Portfolio Performance: Datendatei als XML (auch gezippt), beide Verweis-Arten.
  Verschlüsselte und binäre Dateien (.portfolio) gehen nicht – dort "Speichern unter → XML".
- Buchungslisten, z. B. der Trade-Republic-Transaktionsexport: Käufe und Verkäufe werden zu
  Positionen zusammengerechnet (Einstand gleitend gemittelt, Gebühren eingerechnet).
- Bestandslisten beliebiger Broker (CSV, XLS, XLSX, HTML), z. B. der flatex-Depotbestand.
  Werden die Spalten nicht erkannt, ordnet man sie im Cockpit einmal zu; die Zuordnung wird
  je Dateiaufbau gemerkt.
"""
from __future__ import annotations

import io
import json
import logging
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..i18n import msg
from .flatex import ISIN_RE, ImportProblem, _currency_in, _norm, map_columns, parse_number, read_table

log = logging.getLogger(__name__)

# Felder, die man im Cockpit zuordnen kann
MAP_FIELDS = ("name", "isin", "ticker", "quantity", "cost_price", "cost_value", "currency")
ISIN_SEARCH = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")


@dataclass
class Parsed:
    kind: str                          # holdings | transactions | pp
    broker: str | None
    positions: list[dict]              # isin, ticker, name, quantity, cost_price, cost_currency
    mapping: dict[str, str] = field(default_factory=dict)
    warnings: list[dict] = field(default_factory=list)
    skipped_rows: int = 0
    rows: int = 0                      # gelesene Zeilen bzw. Buchungen


class NeedsMapping(ImportProblem):
    """Spalten nicht eindeutig: Das Cockpit zeigt eine Zuordnung an."""

    def __init__(self, columns: list[str], sample: list[list[str]], guess: dict[str, str]):
        super().__init__("imp.needs_mapping")
        self.columns = columns
        self.sample = sample
        self.guess = guess


# ---------------------------------------------------------------------------
# Zuordnungen merken
# ---------------------------------------------------------------------------
def signature(columns: list[str]) -> str:
    return "|".join(sorted(_norm(c) for c in columns if str(c).strip()))


def load_profiles(path: Path | None) -> dict:
    if not path or not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_profile(path: Path, columns: list[str], mapping: dict[str, str]) -> None:
    prof = load_profiles(path)
    prof[signature(columns)] = {k: v for k, v in mapping.items() if v}
    path.write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------------------
# Einstieg
# ---------------------------------------------------------------------------
def parse_file(path: str | Path, mapping: dict[str, str] | None = None, profiles: Path | None = None) -> Parsed:
    raw = Path(path).read_bytes()
    if raw.startswith(b"PORTFOLIO"):
        raise ImportProblem("imp.pp_encrypted")
    if raw.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = zf.namelist()
            if "xl/workbook.xml" not in names:
                if any(n.endswith(".portfolio") for n in names):
                    raise ImportProblem("imp.pp_binary")
                xml = next((n for n in names if n.endswith(".xml")), None)
                if xml:
                    return parse_pp_xml(zf.read(xml))
    head = raw[:600].lstrip(b"\xef\xbb\xbf").lstrip()
    if head.startswith(b"<") and (b"<client" in head):
        return parse_pp_xml(raw)

    df = read_table(path)
    if df.empty:
        raise ImportProblem("imp.no_table")
    df.columns = [str(c).strip() for c in df.columns]
    if is_transactions(list(df.columns)):
        return parse_transactions(df)
    saved = load_profiles(profiles).get(signature(list(df.columns)))
    return parse_holdings(df, mapping or saved)


# ---------------------------------------------------------------------------
# Bestandslisten
# ---------------------------------------------------------------------------
def _broker_from_columns(cols: list[str]) -> str | None:
    n = {_norm(c) for c in cols}
    if {"stueck/nominale", "stuecknominale"} & n or ("isin" in n and "einstandskurs" in n and "wkn" in n):
        return "flatex"
    return None


def parse_holdings(df: pd.DataFrame, mapping: dict[str, str] | None = None) -> Parsed:
    cols = list(df.columns)
    guess = map_columns(cols)
    # Steht in der Symbol-Spalte eine ISIN (z. B. Trade Republic), ist es die ISIN-Spalte
    if "ticker" in guess and "isin" not in guess:
        vals = df[guess["ticker"]].astype(str).str.strip().str.upper()
        if vals.str.match(ISIN_RE).sum() >= max(1, len(df) // 2):
            guess["isin"] = guess.pop("ticker")
    if "isin" not in guess and "ticker" not in guess:
        for col in cols:          # ISIN steckt evtl. in der Bezeichnung ("SAP SE DE0007164600")
            if df[col].astype(str).str.contains(ISIN_SEARCH.pattern, regex=True).sum() >= max(1, len(df) // 3):
                guess["isin"] = col
                break
    m = {k: v for k, v in (mapping or guess).items() if v in cols}
    if ("isin" not in m and "ticker" not in m) or "quantity" not in m:
        sample = df.head(5).astype(str).values.tolist()
        raise NeedsMapping(cols, sample, guess)

    warnings: list[dict] = []
    if "cost_price" not in m and "cost_value" not in m:
        warnings.append(msg("imp.no_cost"))
    agg: dict[str, dict] = {}
    skipped = 0
    for _, row in df.iterrows():
        name = str(row.get(m.get("name", ""), "") or "").strip()
        isin = None
        if "isin" in m:
            hit = ISIN_SEARCH.search(str(row.get(m["isin"], "")).upper())
            isin = hit.group(0) if hit else None
        ticker = str(row.get(m["ticker"], "") or "").strip().upper() if "ticker" in m else ""
        if ticker and ISIN_RE.match(ticker):
            isin, ticker = isin or ticker, ""
        if (not isin and not ticker) or _norm(name).startswith(("summe", "gesamt", "total")):
            skipped += 1
            continue
        qty = parse_number(row.get(m["quantity"]))
        if not qty or qty <= 0:
            skipped += 1
            continue
        cost_price = parse_number(row.get(m["cost_price"])) if "cost_price" in m else None
        cost_value = parse_number(row.get(m["cost_value"])) if "cost_value" in m else None
        if cost_price is None and cost_value is not None:
            cost_price = abs(cost_value) / qty
        ccy = ((_currency_in(row.get(m["currency"])) if "currency" in m else None)
               or (_currency_in(row.get(m["cost_price"])) if "cost_price" in m else None)
               or (_currency_in(row.get(m["cost_value"])) if "cost_value" in m else None) or "EUR")
        key = isin or ticker
        e = agg.setdefault(key, {"isin": isin, "ticker": ticker or None, "name": name or key, "quantity": 0.0,
                                 "_c": 0.0, "_q": 0.0, "cost_currency": ccy})
        e["quantity"] += qty
        if cost_price is not None:
            e["_c"] += cost_price * qty
            e["_q"] += qty
    positions = _finish(agg)
    if not positions:
        warnings.append(msg("imp.none"))
    return Parsed("holdings", _broker_from_columns(cols), positions, m, warnings, skipped, len(df))


def _finish(agg: dict[str, dict]) -> list[dict]:
    out = []
    for e in agg.values():
        c, q = e.pop("_c"), e.pop("_q")
        e["cost_price"] = round(c / q, 6) if q else None
        e["quantity"] = round(e["quantity"], 8)
        if e["quantity"] > 1e-9:
            out.append(e)
    return out


# ---------------------------------------------------------------------------
# Buchungslisten (Trade Republic u. a.)
# ---------------------------------------------------------------------------
TX_FIELDS = {
    "date": ["datetime", "date", "datum", "buchungstag", "buchungsdatum", "handelstag", "tradedate", "valuta"],
    "type": ["type", "typ", "transaktionstyp", "transactiontype", "buchungsart", "art", "vorgang", "action"],
    "category": ["category", "kategorie"],
    "isin": ["isin", "symbol"],
    "name": ["name", "bezeichnung", "wertpapier", "asset", "description"],
    "shares": ["shares", "anzahl", "stueck", "quantity", "menge", "units"],
    "amount": ["amount", "betrag", "wert", "value", "total", "gesamtbetrag"],
    "fee": ["fee", "gebuehr", "gebuehren", "fees", "kosten"],
    "currency": ["currency", "waehrung"],
}
_TX_NORM = {k: [_norm(s) for s in v] for k, v in TX_FIELDS.items()}
SELL_WORDS = ("sell", "verkauf", "sale", "outbound", "auslieferung", "transferout", "removal")
BUY_WORDS = ("buy", "kauf", "savingsplan", "sparplan", "purchase", "inbound", "einlieferung", "transferin",
             "gift", "bonus", "saveback", "roundup", "stockperk", "split", "spinoff", "exchange",
             "corporateaction", "kapitalmassnahme")
SKIP_WORDS = ("dividend", "ausschuettung", "interest", "zins", "tax", "steuer", "deposit", "einzahlung",
              "withdrawal", "auszahlung", "card", "karte", "fee", "transfer", "payment")


def _tx_map(cols: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    normed = {c: _norm(c) for c in cols}
    for fld, syns in _TX_NORM.items():
        for col, n in normed.items():
            if n in syns and col not in out.values():
                out[fld] = col
                break
    return out


def is_transactions(cols: list[str]) -> bool:
    m = _tx_map(cols)
    return {"date", "type", "isin", "shares"} <= set(m)


def _broker_from_tx(cols: list[str]) -> str | None:
    n = {_norm(c) for c in cols}
    if {"accounttype", "category", "transactionid"} <= n or ({"datum", "typ", "wert", "isin", "anzahl"} <= n):
        return "Trade Republic"
    return None


def _dates(col: pd.Series) -> pd.Series:
    """ISO-Daten (2026-04-01) wörtlich, sonst deutsch (01.04.2026) – dayfirst würde ISO-Daten vertauschen."""
    raw = col.astype(str).str.strip().str.slice(0, 19)
    iso = raw.str.match(r"^\d{4}-\d{2}-\d{2}")
    out = pd.Series(pd.NaT, index=col.index, dtype="datetime64[ns]")
    if iso.any():
        out[iso] = pd.to_datetime(raw[iso], format="ISO8601", errors="coerce")
    if (~iso).any():
        out[~iso] = pd.to_datetime(raw[~iso], errors="coerce", dayfirst=True)
    return out


def parse_transactions(df: pd.DataFrame) -> Parsed:
    cols = list(df.columns)
    m = _tx_map(cols)
    rows = df.copy()
    rows["_d"] = _dates(rows[m["date"]])
    rows = rows.sort_values("_d", kind="stable")
    agg: dict[str, dict] = {}
    used = skipped = 0
    for _, r in rows.iterrows():
        isin = str(r.get(m["isin"], "") or "").strip().upper()
        if not ISIN_RE.match(isin):
            skipped += 1
            continue
        shares = parse_number(r.get(m["shares"]))
        if not shares:
            skipped += 1
            continue
        typ = _norm(r.get(m["type"], ""))
        cat = _norm(r.get(m["category"], "")) if "category" in m else ""
        if cat:
            if cat not in ("trading", "corporateaction"):
                skipped += 1
                continue
        elif any(w in typ for w in SKIP_WORDS) and not any(w in typ for w in BUY_WORDS + SELL_WORDS):
            skipped += 1
            continue
        if shares > 0 and any(w in typ for w in SELL_WORDS):
            shares = -shares
        amount = parse_number(r.get(m["amount"])) if "amount" in m else None
        fee = parse_number(r.get(m["fee"])) if "fee" in m else None
        ccy = (str(r.get(m["currency"], "") or "").strip().upper() if "currency" in m else "") or "EUR"
        e = agg.setdefault(isin, {"isin": isin, "ticker": None, "name": str(r.get(m.get("name", ""), "") or isin).strip() or isin,
                                  "quantity": 0.0, "_cost": 0.0, "cost_currency": ccy})
        if shares > 0:
            if amount is not None and cat != "corporateaction":
                e["_cost"] += abs(amount) + abs(fee or 0)
            e["quantity"] += shares
        else:
            sold = min(-shares, e["quantity"])
            if e["quantity"] > 0:
                e["_cost"] -= e["_cost"] * sold / e["quantity"]
            e["quantity"] -= sold
        used += 1
    positions = []
    for e in agg.values():
        cost = e.pop("_cost")
        e["quantity"] = round(e["quantity"], 8)
        if e["quantity"] > 1e-9:
            e["cost_price"] = round(cost / e["quantity"], 6) if cost > 0 else None
            positions.append(e)
    warnings = [msg("imp.from_transactions", n=used)]
    if not positions:
        warnings.append(msg("imp.none"))
    return Parsed("transactions", _broker_from_tx(cols), positions, m, warnings, skipped, len(df))


# ---------------------------------------------------------------------------
# Portfolio Performance (XML)
# ---------------------------------------------------------------------------
# Umbuchungen zwischen zwei Depots (TRANSFER_IN/OUT) heben sich auf, weil alle Depots der Datei
# zusammengefasst werden – sie zählen deshalb nicht.
PP_IN = ("BUY", "DELIVERY_INBOUND")
PP_OUT = ("SELL", "DELIVERY_OUTBOUND")


def parse_pp_xml(raw: bytes) -> Parsed:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=False)
    try:
        root = etree.fromstring(raw, parser)
    except etree.XMLSyntaxError as exc:
        raise ImportProblem("imp.pp_xml", err=str(exc)[:120])
    if root.tag != "client":
        raise ImportProblem("imp.no_table")
    version = int(root.findtext("version") or 0)
    factor = 1e8 if version >= 49 else (1e6 if version >= 26 else 1e5)   # Nachkommastellen der Stückzahl
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")} if root.get("id") else None

    def res(el):
        seen = 0
        while el is not None and el.get("reference") is not None and seen < 50:
            ref = el.get("reference")
            if by_id is not None:
                el = by_id.get(ref)
            else:
                hits = el.xpath(ref)
                el = hits[0] if hits else None
            seen += 1
        return el

    def val(el, tag: str) -> str | None:
        """Text eines Kindelements – auch Werte wie <date> können Verweise sein."""
        c = el.find(tag)
        c = res(c) if c is not None else None
        return c.text.strip() if c is not None and c.text and c.text.strip() else None

    def is_portfolio_tx(el) -> bool:
        if el.tag in ("portfolio-transaction", "portfolioTransaction"):
            return True
        if el.tag in ("transactionFrom", "transactionTo"):
            cross = el.getparent()
            return cross is not None and cross.get("class") == "portfolio-transfer"
        return False

    txs = {}
    for el in root.iter("portfolio-transaction", "portfolioTransaction", "transactionFrom", "transactionTo"):
        if not is_portfolio_tx(el):
            continue
        t = res(el)
        if t is None or t.find("security") is None or val(t, "type") is None:
            continue
        txs.setdefault(val(t, "uuid") or str(id(t)), t)

    agg: dict[str, dict] = {}
    rows = sorted(txs.values(), key=lambda t: val(t, "date") or "")
    for t in rows:
        sec = res(t.find("security"))
        if sec is None:
            continue
        typ = val(t, "type")
        shares = int(val(t, "shares") or 0) / factor
        amount = int(val(t, "amount") or 0) / 100
        isin = (val(sec, "isin") or "").upper() or None
        ticker = (val(sec, "tickerSymbol") or "").upper() or None
        key = isin or ticker or (val(sec, "uuid") or "")
        if not key:
            continue
        e = agg.setdefault(key, {"isin": isin, "ticker": ticker, "name": val(sec, "name") or key,
                                 "quantity": 0.0, "_cost": 0.0, "cost_currency": val(t, "currencyCode") or "EUR"})
        if typ in PP_IN:
            e["_cost"] += amount
            e["quantity"] += shares
        elif typ in PP_OUT:
            sold = min(shares, e["quantity"])
            if e["quantity"] > 0:
                e["_cost"] -= e["_cost"] * sold / e["quantity"]
            e["quantity"] -= sold
    positions = []
    for e in agg.values():
        cost = e.pop("_cost")
        e["quantity"] = round(e["quantity"], 8)
        if e["quantity"] > 1e-9:
            e["cost_price"] = round(cost / e["quantity"], 6) if cost > 0 else None
            positions.append(e)
    warnings = [msg("imp.from_pp", n=len(txs))]
    if not positions:
        warnings.append(msg("imp.none"))
    return Parsed("pp", "Portfolio Performance", positions, {}, warnings, 0, len(txs))
