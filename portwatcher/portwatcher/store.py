"""SQLite-Speicher für Kurse, Metadaten, Scores, Alerts und Zustände.

WAL-Modus, damit Worker und Web-UI gleichzeitig zugreifen können.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS ohlcv (
    ticker TEXT NOT NULL, date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS fetch_log (
    ticker TEXT PRIMARY KEY, full_refresh_date TEXT, last_fetch TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    ticker TEXT PRIMARY KEY, name TEXT, sector TEXT, currency TEXT,
    quote_type TEXT, exchange TEXT, updated TEXT
);
CREATE TABLE IF NOT EXISTS scores (
    ticker TEXT NOT NULL, date TEXT NOT NULL, score INTEGER, raw REAL, details TEXT,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL, ticker TEXT, rule TEXT, severity TEXT,
    title TEXT, message TEXT, dedupe_key TEXT UNIQUE, sent INTEGER DEFAULT 0,
    texts TEXT
);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
"""


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as con:
            con.executescript(SCHEMA)
            cols = {r[1] for r in con.execute("PRAGMA table_info(alerts)")}
            if "texts" not in cols:   # Datenbanken aus 0.2.0: Texte nur in einer Sprache
                con.execute("ALTER TABLE alerts ADD COLUMN texts TEXT")

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=30)
        con.execute("PRAGMA journal_mode=WAL")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    # ------------------------------------------------------------ Kurse
    def upsert_ohlcv(self, ticker: str, df: pd.DataFrame) -> int:
        if df is None or df.empty:
            return 0
        rows = [
            (ticker, idx.strftime("%Y-%m-%d"), *(None if pd.isna(v) else float(v) for v in
                                                (r.open, r.high, r.low, r.close, r.volume)))
            for idx, r in df.iterrows()
        ]
        with self._conn() as con:
            con.executemany(
                "INSERT OR REPLACE INTO ohlcv (ticker,date,open,high,low,close,volume) VALUES (?,?,?,?,?,?,?)",
                rows,
            )
        return len(rows)

    def load_ohlcv(self, ticker: str) -> pd.DataFrame:
        with self._conn() as con:
            df = pd.read_sql_query(
                "SELECT date,open,high,low,close,volume FROM ohlcv WHERE ticker=? ORDER BY date",
                con, params=(ticker,),
            )
        if df.empty:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        df["date"] = pd.to_datetime(df["date"])
        return df.set_index("date")

    def get_fetch_log(self, ticker: str) -> tuple[str | None, str | None]:
        with self._conn() as con:
            row = con.execute("SELECT full_refresh_date,last_fetch FROM fetch_log WHERE ticker=?", (ticker,)).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def last_fetch(self) -> str | None:
        with self._conn() as con:
            row = con.execute("SELECT MAX(last_fetch) FROM fetch_log").fetchone()
        return row[0] if row else None

    def set_fetch_log(self, ticker: str, full_refresh_date: str | None) -> None:
        with self._conn() as con:
            if full_refresh_date:
                con.execute(
                    "INSERT INTO fetch_log (ticker,full_refresh_date,last_fetch) VALUES (?,?,?) "
                    "ON CONFLICT(ticker) DO UPDATE SET full_refresh_date=excluded.full_refresh_date, last_fetch=excluded.last_fetch",
                    (ticker, full_refresh_date, utcnow_iso()),
                )
            else:
                con.execute(
                    "INSERT INTO fetch_log (ticker,last_fetch) VALUES (?,?) "
                    "ON CONFLICT(ticker) DO UPDATE SET last_fetch=excluded.last_fetch",
                    (ticker, utcnow_iso()),
                )

    # ------------------------------------------------------------ Metadaten
    def get_meta(self, ticker: str) -> dict | None:
        with self._conn() as con:
            row = con.execute(
                "SELECT name,sector,currency,quote_type,exchange,updated FROM meta WHERE ticker=?", (ticker,)
            ).fetchone()
        if not row:
            return None
        return dict(zip(["name", "sector", "currency", "quote_type", "exchange", "updated"], row))

    def set_meta(self, ticker: str, meta: dict) -> None:
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO meta (ticker,name,sector,currency,quote_type,exchange,updated) VALUES (?,?,?,?,?,?,?)",
                (ticker, meta.get("name"), meta.get("sector"), meta.get("currency"),
                 meta.get("quote_type"), meta.get("exchange"), utcnow_iso()),
            )

    # ------------------------------------------------------------ Scores
    def save_score(self, ticker: str, date: str, score: int, raw: float, details: dict) -> None:
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO scores (ticker,date,score,raw,details) VALUES (?,?,?,?,?)",
                (ticker, date, int(score), float(raw), json.dumps(details, ensure_ascii=False, default=str)),
            )

    def score_history(self, ticker: str, limit: int = 60) -> pd.DataFrame:
        with self._conn() as con:
            return pd.read_sql_query(
                "SELECT date,score,raw FROM scores WHERE ticker=? ORDER BY date DESC LIMIT ?",
                con, params=(ticker, limit),
            )

    # ------------------------------------------------------------ Alerts
    def alert_exists(self, dedupe_key: str) -> bool:
        with self._conn() as con:
            return con.execute("SELECT 1 FROM alerts WHERE dedupe_key=?", (dedupe_key,)).fetchone() is not None

    def add_alert(self, ticker: str | None, rule: str, severity: str, title: str, message: str,
                  dedupe_key: str, texts: dict | None = None) -> int | None:
        with self._conn() as con:
            try:
                cur = con.execute(
                    "INSERT INTO alerts (ts,ticker,rule,severity,title,message,dedupe_key,texts) VALUES (?,?,?,?,?,?,?,?)",
                    (utcnow_iso(), ticker, rule, severity, title, message, dedupe_key,
                     json.dumps(texts, ensure_ascii=False) if texts else None),
                )
                return cur.lastrowid
            except sqlite3.IntegrityError:
                return None

    def mark_sent(self, alert_id: int) -> None:
        with self._conn() as con:
            con.execute("UPDATE alerts SET sent=1 WHERE id=?", (alert_id,))

    def list_alerts(self, limit: int = 500, since_iso: str | None = None, ticker: str | None = None) -> pd.DataFrame:
        q = "SELECT id,ts,ticker,rule,severity,title,message,sent,texts FROM alerts"
        where, params = [], []
        if since_iso:
            where.append("ts >= ?")
            params.append(since_iso)
        if ticker:
            where.append("ticker = ?")
            params.append(ticker)
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY ts DESC, id DESC LIMIT ?"
        params.append(limit)
        with self._conn() as con:
            df = pd.read_sql_query(q, con, params=tuple(params))
        if not df.empty:
            df["ts"] = pd.to_datetime(df["ts"], utc=True)
        return df

    # ------------------------------------------------------------ Zustand
    def get_state(self, key: str, default: Any = None) -> Any:
        with self._conn() as con:
            row = con.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_state(self, key: str, value: Any) -> None:
        with self._conn() as con:
            con.execute("INSERT OR REPLACE INTO state (key,value) VALUES (?,?)",
                        (key, json.dumps(value, default=str)))
