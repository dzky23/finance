"""Bestandslisten lesen (CSV, XLS, XLSX oder als .xls getarntes HTML) – entstanden für den
flatex-Depotbestand, inzwischen für Exporte vieler Broker (siehe imports.py).

Der Parser ist bewusst tolerant: Er sucht die Kopfzeile anhand einer Schlüsselspalte
(ISIN, Symbol, Ticker, WKN), erkennt Spalten über deutsche und englische Synonyme und
versteht deutsches und englisches Zahlenformat ("1.234,56 EUR", "1,234.56"). Mehrere
Zeilen derselben ISIN (z.B. verschiedene Lagerstellen) werden zusammengefasst, der
Einstandskurs stückgewichtet.
"""
from __future__ import annotations

import csv
import io
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..i18n import msg

log = logging.getLogger(__name__)


class ImportProblem(ValueError):
    """Datei nicht lesbar; key/params sind ein i18n-Text (siehe i18n.py, imp.*)."""

    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key = key
        self.params = params

ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
CURRENCY_RE = re.compile(r"\b(EUR|USD|GBP|GBX|CHF|DKK|SEK|NOK|JPY|CAD|AUD|HKD|PLN|CZK|HUF)\b", re.I)

# normalisierter Spaltenname -> Feld
SYNONYMS: dict[str, list[str]] = {
    "isin": ["isin"],
    "wkn": ["wkn"],
    "ticker": ["symbol", "ticker", "tickersymbol", "kuerzel", "yahoosymbol"],
    "name": ["bezeichnung", "wertpapier", "wertpapierbezeichnung", "name", "titel", "produkt", "instrument",
             "description", "security", "securityname", "asset", "assetname", "holding"],
    "quantity": ["stueck", "stueckanzahl", "stueck/nominale", "stueknominale", "stueckenominale", "nominale",
                 "bestand", "anzahl", "menge", "stk", "stuecknominal", "stueckbzwnominale", "stuecknom",
                 "quantity", "shares", "units", "qty", "anteile", "position"],
    "cost_price": ["einstandskurs", "einstandspreis", "kaufkurs", "durchschnittskurs", "einstandskursavg",
                   "oeinstandskurs", "kaufpreis", "einstand", "durchschnittlichereinstandskurs", "einstkurs",
                   "averagecost", "avgcost", "averageprice", "avgprice", "costprice", "averagecostprice",
                   "avgcostprice", "costpershare", "purchaseprice"],
    "cost_value": ["einstandswert", "kaufwert", "anschaffungswert", "einstandsbetrag", "anschaffungskosten",
                   "investiert", "einstandsvolumen", "costbasis", "totalcost", "costvalue", "invested",
                   "purchasevalue", "bookvalue"],
    "currency": ["waehrung", "whg", "devise", "kurswaehrung", "handelswaehrung", "currency", "ccy"],
    "cost_currency": ["einstandswaehrung", "waehrungeinstand", "einstandskurswaehrung"],
    "price": ["kurs", "aktuellerkurs", "letzterkurs", "schlusskurs", "price", "lastprice", "currentprice"],
    "market_value": ["kurswert", "marktwert", "wert", "aktuellerwert", "depotwert", "marketvalue", "value"],
}
# Spalten, an denen die Kopfzeile erkannt wird
KEY_COLUMNS = {"isin", "symbol", "ticker", "wkn", "tickersymbol"}


def _norm(text: str) -> str:
    text = str(text).strip().lower()
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss").replace("ø", "o")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z/]", "", text).replace("/", "")


_NORM_SYNONYMS = {fld: [_norm(s) for s in syns] for fld, syns in SYNONYMS.items()}


def map_columns(columns: list[str]) -> dict[str, str]:
    """Ordnet Original-Spaltennamen den Feldern zu (exakter Treffer vor Präfix-Treffer)."""
    mapping: dict[str, str] = {}
    normed = {c: _norm(c) for c in columns}
    for exact in (True, False):
        for fld, syns in _NORM_SYNONYMS.items():
            if fld in mapping:
                continue
            for col, n in normed.items():
                if col in mapping.values() or not n:
                    continue
                if (n in syns) if exact else any(n.startswith(s) for s in syns if len(s) >= 4):
                    mapping[fld] = col
                    break
    return mapping


def parse_number(value) -> float | None:
    """'1.234,56 EUR' -> 1234.56 ; '12,5 %' -> 12.5 ; '1,234.56' -> 1234.56."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace("\xa0", "").replace(" ", "").replace("'", "")
    s = re.sub(r"[A-Za-z%€$£]+\.?", "", s)
    if not s or s in ("-", "--"):
        return None
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("()+-")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", s):
        s = s.replace(".", "")
    try:
        num = float(s)
    except ValueError:
        return None
    return -num if neg else num


def _currency_in(value) -> str | None:
    if value is None:
        return None
    m = CURRENCY_RE.search(str(value))
    return m.group(1).upper() if m else None


# ---------------------------------------------------------------------------
# Datei lesen
# ---------------------------------------------------------------------------
def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _frame_with_header(df: pd.DataFrame) -> pd.DataFrame:
    """Sucht in einem headerlosen DataFrame die Kopfzeile (Spalte ISIN/Symbol/…) und macht sie zum Header."""
    for i in range(min(len(df), 40)):
        cells = [str(c) for c in df.iloc[i].tolist()]
        if any(_norm(c) in KEY_COLUMNS for c in cells):
            body = df.iloc[i + 1:].copy()
            body.columns = [c if c and c != "nan" else f"col{j}" for j, c in enumerate(cells)]
            return body.reset_index(drop=True)
    # Kein ISIN-Header: evtl. hat die Datei die ISIN in einer kombinierten Spalte
    df.columns = [str(c) for c in df.iloc[0].tolist()]
    return df.iloc[1:].reset_index(drop=True)


def _read_html_table(text: str) -> pd.DataFrame:
    """Größte HTML-Tabelle als Strings (pd.read_html würde '65,412' als 65412 lesen)."""
    from lxml import html as lxml_html

    doc = lxml_html.fromstring(text)
    best: list[list[str]] = []
    for table in doc.iter("table"):
        rows = [[" ".join(c.text_content().split()) for c in tr.iter("td", "th")] for tr in table.iter("tr")]
        rows = [r for r in rows if any(r)]
        if sum(map(len, rows)) > sum(map(len, best)):
            best = rows
    if not best:
        return pd.DataFrame()
    width = max(map(len, best))
    return pd.DataFrame([r + [""] * (width - len(r)) for r in best])


def read_table(path: str | Path) -> pd.DataFrame:
    raw = Path(path).read_bytes()
    head = raw[:8]
    if head.startswith(b"PK"):
        return _frame_with_header(pd.read_excel(io.BytesIO(raw), header=None, dtype=str, engine="openpyxl"))
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return _frame_with_header(pd.read_excel(io.BytesIO(raw), header=None, dtype=str, engine="xlrd"))
    text = _decode(raw)
    if text.lstrip().startswith("<"):
        return _frame_with_header(_read_html_table(text))

    lines = text.splitlines()
    key = r"(^|[;,\t\"])\s*(ISIN|Symbol|Ticker|WKN|Tickersymbol)\s*([;,\t\"]|$)"
    hdr = next((i for i, ln in enumerate(lines[:60]) if re.search(key, ln, re.I)), 0)
    header_line = lines[hdr] if lines else ""
    sep = max([";", "\t", ","], key=header_line.count)
    body = "\n".join(lines[hdr:])
    reader = csv.reader(io.StringIO(body), delimiter=sep, quotechar='"')
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        return pd.DataFrame()
    width = len(rows[0])
    rows = [r + [""] * (width - len(r)) if len(r) < width else r[:width] for r in rows]
    return pd.DataFrame(rows[1:], columns=[c.strip() for c in rows[0]])


# ---------------------------------------------------------------------------
# Positionen extrahieren
# ---------------------------------------------------------------------------
@dataclass
class ImportResult:
    positions: list[dict]
    column_mapping: dict[str, str]
    warnings: list[dict] = field(default_factory=list)     # i18n: {"key", "params"}
    skipped_rows: int = 0


def parse_depotbestand(path: str | Path, default_cost_currency: str = "EUR") -> ImportResult:
    df = read_table(path)
    if df.empty:
        raise ImportProblem("imp.no_table")
    mapping = map_columns(list(df.columns))
    warnings: list[dict] = []

    if "isin" not in mapping:
        # Fallback: ISIN steht evtl. in der Bezeichnungs-Spalte ("SAP SE DE0007164600")
        for col in df.columns:
            if df[col].astype(str).str.contains(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", regex=True).sum() >= max(1, len(df) // 3):
                mapping["isin"] = col
                warnings.append(msg("imp.isin_from_column", col=col))
                break
    if "isin" not in mapping:
        raise ImportProblem("imp.no_isin", cols=", ".join(map(str, df.columns)))
    if "quantity" not in mapping:
        raise ImportProblem("imp.no_quantity", cols=", ".join(map(str, df.columns)))
    if "cost_price" not in mapping and "cost_value" not in mapping:
        warnings.append(msg("imp.no_cost"))

    agg: dict[str, dict] = {}
    skipped = 0
    for _, row in df.iterrows():
        isin_raw = str(row.get(mapping["isin"], "")).upper()
        m = re.search(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", isin_raw)
        name = str(row.get(mapping.get("name", ""), "") or "").strip()
        if not m or _norm(name).startswith(("summe", "gesamt", "total")):
            skipped += 1
            continue
        isin = m.group(0)
        qty = parse_number(row.get(mapping["quantity"]))
        if not qty or qty <= 0:
            skipped += 1
            continue

        cost_price = parse_number(row.get(mapping["cost_price"])) if "cost_price" in mapping else None
        cost_value = parse_number(row.get(mapping["cost_value"])) if "cost_value" in mapping else None
        if cost_price is None and cost_value is not None:
            cost_price = abs(cost_value) / qty
        cost_ccy = (
            (_currency_in(row.get(mapping["cost_currency"])) if "cost_currency" in mapping else None)
            or (_currency_in(row.get(mapping["cost_price"])) if "cost_price" in mapping else None)
            or (_currency_in(row.get(mapping["cost_value"])) if "cost_value" in mapping else None)
            or default_cost_currency
        )
        trade_ccy = (_currency_in(row.get(mapping["currency"])) if "currency" in mapping else None) or \
                    (_currency_in(row.get(mapping["price"])) if "price" in mapping else None)

        wkn = str(row.get(mapping.get("wkn", ""), "") or "").strip() or None
        entry = agg.setdefault(isin, {"isin": isin, "wkn": wkn, "name": name or isin, "quantity": 0.0,
                                      "_cost_total": 0.0, "_cost_qty": 0.0, "cost_currency": cost_ccy,
                                      "trade_currency": trade_ccy})
        entry["quantity"] += qty
        if cost_price is not None:
            entry["_cost_total"] += cost_price * qty
            entry["_cost_qty"] += qty

    positions = []
    for e in agg.values():
        cost = e.pop("_cost_total")
        cqty = e.pop("_cost_qty")
        e["cost_price"] = round(cost / cqty, 6) if cqty else None
        e["quantity"] = round(e["quantity"], 6)
        positions.append(e)

    if not positions:
        warnings.append(msg("imp.none"))
    log.info("flatex-Import: %d Positionen, %d Zeilen übersprungen, Mapping %s", len(positions), skipped, mapping)
    return ImportResult(positions=positions, column_mapping=mapping, warnings=warnings, skipped_rows=skipped)
