"""Depot-Zustand: Bewertung in EUR, Performance, Drawdown, Klumpenrisiko,
technischer Zustand und Risiko bis zum Stop."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ..analysis.analyze import Analysis
from ..analysis.scoring import advice_key
from ..benchmarks import current as current_benchmark
from ..data.market import MarketData
from ..store import Store
from .model import Instrument
from .stops import StopInfo, compute_stop

PERF_WINDOWS = {"1M": 21, "3M": 63, "YTD": None, "1J": 252}


@dataclass
class PortfolioView:
    positions: pd.DataFrame
    total_value: float = 0.0
    total_cost: float | None = None
    pnl: float | None = None
    pnl_pct: float | None = None
    day_change: float = 0.0
    day_pct: float | None = None
    series: pd.DataFrame = field(default_factory=pd.DataFrame)   # value, benchmark (EUR, gleicher Startwert)
    drawdown_pct: float | None = None
    max_drawdown_1y: float | None = None
    perf: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    sector_weights: pd.Series = field(default_factory=pd.Series)
    total_risk: float | None = None
    hints: list[dict] = field(default_factory=list)              # {level, key, params, tickers, kind, listed}
    stops: dict[str, StopInfo] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return self.positions.empty


def _cost_in_eur(inst: Instrument, market: MarketData) -> float | None:
    if inst.cost_price is None:
        return None
    return inst.cost_price * market.to_base_factor(inst.cost_currency)


def build_portfolio(instruments: dict[str, Instrument], analyses: dict[str, Analysis], market: MarketData,
                    cfg: dict, store: Store | None = None, benchmark: str | None = None) -> PortfolioView:
    pcfg = cfg["alerts"]["portfolio"]
    scfg = cfg["alerts"]["stops"]
    rows, stops = [], {}
    for t, inst in instruments.items():
        if not inst.in_portfolio or t not in analyses:
            continue
        a = analyses[t]
        meta = market.meta(t)
        ccy = meta.get("currency") or "EUR"
        fx = market.to_base_factor(ccy)                   # Handelswährung -> EUR
        price_eur = a.last * fx
        value = price_eur * inst.quantity
        cost_unit_eur = _cost_in_eur(inst, market)
        cost = cost_unit_eur * inst.quantity if cost_unit_eur is not None else None
        prev_eur = a.prev_close * fx if a.prev_close else None
        cost_trade = cost_unit_eur / fx if cost_unit_eur is not None and fx else None  # Einstand in Handelswährung

        spec = inst.stop if inst.stop else scfg["default"]
        stop = compute_stop(t, spec, a, cost_trade, store)
        stops[t] = stop
        dist = (a.last / stop.price - 1) * 100 if stop.price else None
        risk = max(0.0, (a.last - stop.price)) * fx * inst.quantity if stop.price else None
        s200 = a.ind["sma_200"].iloc[-1] if "sma_200" in a.ind else None

        rows.append({
            "ticker": t, "name": inst.name or meta.get("name") or t, "isin": inst.isin,
            "sector": inst.sector or meta.get("sector") or "Unknown",
            "quantity": inst.quantity, "currency": ccy, "price": a.last, "price_eur": price_eur,
            "value_eur": value, "cost_eur": cost, "cost_trade": cost_trade,
            "pnl_eur": value - cost if cost is not None else None,
            "pnl_pct": (value / cost - 1) * 100 if cost else None,
            "day_pct": a.day_pct, "day_eur": (price_eur - prev_eur) * inst.quantity if prev_eur else 0.0,
            "score": a.score.score, "advice_key": advice_key(a.score.score, "portfolio"),
            "above_sma200": bool(a.last > s200) if pd.notna(s200) else None,
            "stop_price": stop.price, "stop_desc_key": stop.desc_key, "stop_desc_params": stop.desc_params,
            "stop_dist_pct": dist, "risk_eur": risk,
        })

    df = pd.DataFrame(rows)
    view = PortfolioView(positions=df, stops=stops)
    if df.empty:
        return view

    view.total_value = float(df["value_eur"].sum())
    df["weight_pct"] = df["value_eur"] / view.total_value * 100
    view.positions = df.sort_values("value_eur", ascending=False).reset_index(drop=True)
    has_cost = df["cost_eur"].notna()
    if has_cost.any():
        view.total_cost = float(df.loc[has_cost, "cost_eur"].sum())
        view.pnl = float(df.loc[has_cost, "value_eur"].sum() - view.total_cost)
        view.pnl_pct = view.pnl / view.total_cost * 100 if view.total_cost else None
    view.day_change = float(df["day_eur"].sum())
    prev_total = view.total_value - view.day_change
    view.day_pct = view.day_change / prev_total * 100 if prev_total else None
    view.sector_weights = df.groupby("sector")["value_eur"].sum().sort_values(ascending=False) / view.total_value * 100
    risks = df["risk_eur"].dropna()
    view.total_risk = float(risks.sum()) if not risks.empty else None

    # Historische Wertreihe der aktuellen Positionen (konstante Stückzahl) + Benchmark
    parts = {}
    for _, r in df.iterrows():
        s = market.close_in_base(r["ticker"])
        if not s.empty:
            parts[r["ticker"]] = s * r["quantity"]
    if parts:
        values = pd.DataFrame(parts).sort_index().ffill().dropna(how="any").tail(260)
        series = pd.DataFrame({"value": values.sum(axis=1)})
        if benchmark:
            b = market.close_in_base(benchmark)
            if not b.empty:
                b = b.reindex(series.index).ffill()
                if b.notna().any():
                    first = b.first_valid_index()
                    series["benchmark"] = b / b.loc[first] * series.loc[first, "value"]
        view.series = series
        v = series["value"]
        peak = v.cummax()
        view.drawdown_pct = float((v.iloc[-1] / peak.iloc[-1] - 1) * 100)
        view.max_drawdown_1y = float(((v / peak) - 1).min() * 100)
        for label, n in PERF_WINDOWS.items():
            if n is None:
                ytd = series[series.index.year == series.index[-1].year]
                base = ytd.iloc[0] if len(ytd) else None
            else:
                base = series.iloc[-n - 1] if len(series) > n else None
            if base is None:
                view.perf[label] = (None, None)
                continue
            p = (series["value"].iloc[-1] / base["value"] - 1) * 100
            bm = (series["benchmark"].iloc[-1] / base["benchmark"] - 1) * 100 \
                if "benchmark" in series and pd.notna(base.get("benchmark")) else None
            view.perf[label] = (p, bm)

    view.hints = _hints(view, pcfg, scfg, current_benchmark(cfg).name)
    return view


def over_weight(df: pd.DataFrame, pcfg: dict) -> pd.DataFrame:
    """Positionen über der Gewichtungsgrenze (ETFs optional ausgenommen)."""
    mask = df["weight_pct"] > float(pcfg["max_position_weight_pct"])
    if pcfg.get("position_limit_ignores_etfs", True):
        mask &= df["sector"] != "ETF"
    return df[mask]


def _hints(view: PortfolioView, pcfg: dict, scfg: dict, bm_name: str) -> list[dict]:
    """Hinweise als Schlüssel + Zahlen; formuliert wird erst bei der Ausgabe (siehe hint_text)."""
    h: list[dict] = []
    df = view.positions

    def add(level: str, key: str, tickers: list[str] | None = None, kind: str = "", listed: bool = False, **params) -> None:
        h.append({"level": level, "key": key, "params": params, "tickers": tickers or [], "kind": kind, "listed": listed})

    # Performance & Drawdown
    if view.drawdown_pct is not None:
        dd = view.drawdown_pct
        if dd <= -pcfg["max_drawdown_pct"]:
            add("warn", "h.drawdown_warn", kind="drawdown", d=abs(dd), lim=pcfg["max_drawdown_pct"])
        elif dd <= -pcfg["max_drawdown_pct"] / 2:
            add("info", "h.drawdown_info", kind="drawdown", d=abs(dd))
    p3, b3 = view.perf.get("3M", (None, None))
    if p3 is not None and b3 is not None and p3 - b3 <= -5:
        add("info", "h.underperformance", kind="performance", p=p3, b=b3, bm=bm_name)

    # Klumpenrisiko
    for _, r in over_weight(df, pcfg).iterrows():
        add("warn", "h.position_weight", [r["ticker"]], "concentration", name=r["name"], w=float(r["weight_pct"]),
            lim=pcfg["max_position_weight_pct"])
    for sector, w in view.sector_weights.items():
        if w > pcfg["max_sector_weight_pct"] and sector not in ("ETF",):
            add("warn", "h.sector_weight", df.loc[df["sector"] == sector, "ticker"].tolist(), "concentration",
                sector=sector, w=float(w), lim=pcfg["max_sector_weight_pct"])

    # Technischer Zustand
    below = df[df["above_sma200"] == False]  # noqa: E712
    if len(below):
        add("warn" if len(below) / len(df) >= 0.5 else "info", "h.below_sma200", below["ticker"].tolist(), "trend", True,
            n=len(below), total=len(df))
    weak = df[df["score"] <= 2]
    if len(weak):
        add("warn", "h.weak_score", weak["ticker"].tolist(), "score", True)

    # Risiko je Position
    warn = scfg.get("warn_distance_pct", 2.0)
    near = df[df["stop_dist_pct"].notna() & (df["stop_dist_pct"] <= warn)]
    for _, r in near.iterrows():
        hit = r["stop_dist_pct"] <= 0
        add("warn", "h.stop_hit" if hit else "h.stop_near", [r["ticker"]], "stop",
            t=r["ticker"], d=float(r["stop_dist_pct"]), p=float(r["stop_price"]), ccy=r["currency"])
    if view.total_risk is not None and view.total_value:
        add("info", "h.risk", kind="risk", r=view.total_risk, s=view.total_risk / view.total_value * 100)
    no_stop = df[df["stop_price"].isna()]
    if len(no_stop):
        add("info", "h.no_stop", no_stop["ticker"].tolist(), "stop", True)

    if not any(x["level"] == "warn" for x in h):
        h.insert(0, {"level": "ok", "key": "h.ok", "params": {}, "tickers": [], "kind": "ok", "listed": False})
    return h


def hint_text(h: dict, t, full: bool = False) -> str:
    """Hinweis formulieren. full=True hängt die Ticker an (für Telegram, wo es keine Chips gibt)."""
    text = t(h["key"], **h["params"])
    if full and h.get("listed") and h["tickers"]:
        return text.rstrip(".") + ": " + ", ".join(h["tickers"]) + "."
    return text
