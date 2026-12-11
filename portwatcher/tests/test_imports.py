"""Tests: Import aus vielen Quellen, mehrere Depots, Positionen aus dem Cockpit."""
from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from portwatcher.alerts.telegram import LogNotifier
from portwatcher.app import App
from portwatcher.config import load_settings
from portwatcher.data.providers import DemoProvider
from portwatcher.portfolio.flatex import ImportProblem
from portwatcher.portfolio.imports import NeedsMapping, parse_file
from portwatcher.web import create_app

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"


def by_name(parsed) -> dict:
    return {p["name"]: p for p in parsed.positions}


# ------------------------------------------------------------------ Parser
def test_trade_republic_transactions_add_up():
    r = parse_file(FIX / "tr_transaktionsexport.csv")
    assert r.kind == "transactions" and r.broker == "Trade Republic"
    pos = by_name(r)
    # Apple: 2 Stück für 400 € + 1 € Gebühr, 1 verkauft, dann Split +1 -> 2 Stück, Einstand 200,50 €
    assert pos["Apple"]["quantity"] == pytest.approx(2.0)
    assert pos["Apple"]["cost_price"] == pytest.approx(100.25)
    # ETF-Sparplan: 1,5 + 1,4 Stück für je 150 €
    assert pos["iShares Core MSCI World"]["quantity"] == pytest.approx(2.9)
    assert pos["iShares Core MSCI World"]["cost_price"] == pytest.approx(300 / 2.9, rel=1e-6)
    # SAP gekauft und ganz verkauft -> keine Position; Dividende, Einzahlung, Karte zählen nicht
    assert "SAP" not in pos and r.skipped_rows == 3


def test_iso_dates_are_not_read_day_first():
    # 2026-06-01 (Verkauf) liegt nach 2026-05-04 (Kauf); dayfirst würde das vertauschen
    r = parse_file(FIX / "tr_transaktionsexport.csv")
    assert "SAP" not in by_name(r)


def test_holdings_in_english_with_symbols():
    r = parse_file(FIX / "holdings_english.csv")
    assert r.kind == "holdings"
    pos = {p["ticker"]: p for p in r.positions}
    assert set(pos) == {"AAPL", "MSFT", "SAP.DE"}
    assert pos["MSFT"]["quantity"] == 5 and pos["MSFT"]["cost_price"] == pytest.approx(310.10)
    assert pos["SAP.DE"]["cost_currency"] == "EUR" and r.skipped_rows == 1      # Summenzeile


def test_unknown_layout_asks_for_mapping_then_reads():
    with pytest.raises(NeedsMapping) as exc:
        parse_file(FIX / "holdings_unknown.csv")
    assert exc.value.columns == ["Papier", "Code", "Volumen", "Durchschnitt"] and len(exc.value.sample) == 2
    r = parse_file(FIX / "holdings_unknown.csv",
                   mapping={"name": "Papier", "ticker": "Code", "quantity": "Volumen", "cost_price": "Durchschnitt"})
    pos = {p["ticker"]: p for p in r.positions}
    assert pos["SAP.DE"]["quantity"] == 2 and pos["AAPL"]["cost_price"] == pytest.approx(150.0)


def test_portfolio_performance_relative_references():
    r = parse_file(FIX / "pp_portfolio.xml")
    assert r.kind == "pp" and r.broker == "Portfolio Performance"
    pos = by_name(r)
    # Kauf 10 für 1.010 €, Verkauf 4, Umbuchung 2 Stück zwischen zwei Depots zählt nicht
    assert pos["Apple Inc."]["quantity"] == pytest.approx(6.0)
    assert pos["Apple Inc."]["cost_price"] == pytest.approx(101.0)
    assert pos["Apple Inc."]["ticker"] == "AAPL" and pos["Apple Inc."]["isin"] == "US0378331005"
    # Einlieferung ohne ISIN/Symbol: Position bleibt, das Symbol trägt man im Cockpit ein
    assert pos["Lokale Bank AG"]["quantity"] == pytest.approx(10.0) and pos["Lokale Bank AG"]["isin"] is None


def test_portfolio_performance_id_references_and_referenced_values():
    r = parse_file(FIX / "pp_portfolio_ids.xml")
    pos = by_name(r)
    assert pos["SAP SE"]["quantity"] == pytest.approx(3.0)
    assert pos["SAP SE"]["cost_price"] == pytest.approx((361 + 189) / 3)


def test_portfolio_performance_encrypted_and_binary_are_explained(tmp_path):
    enc = tmp_path / "a.portfolio"
    enc.write_bytes(b"PORTFOLIO\x01" + b"\x00" * 40)
    with pytest.raises(ImportProblem) as exc:
        parse_file(enc)
    assert exc.value.key == "imp.pp_encrypted"
    import zipfile
    zp = tmp_path / "b.portfolio"
    with zipfile.ZipFile(zp, "w") as zf:
        zf.writestr("data.portfolio", b"\x08\x01")
    with pytest.raises(ImportProblem) as exc:
        parse_file(zp)
    assert exc.value.key == "imp.pp_binary"
    zx = tmp_path / "c.zip"
    with zipfile.ZipFile(zx, "w") as zf:
        zf.write(FIX / "pp_portfolio.xml", "data.xml")
    assert parse_file(zx).kind == "pp"


def test_flatex_still_detected():
    r = parse_file(FIX / "flatex_depotbestand.csv")
    assert r.kind == "holdings" and r.broker == "flatex" and len(r.positions) == 7


# ------------------------------------------------------------------ API: mehrere Depots, Zuordnung, eigene Positionen
@pytest.fixture
def client(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.setenv("PORTWATCHER_DATA_SOURCE", "demo")
    core = App(load_settings(tmp_path / "config", tmp_path / "data"), notifier=LogNotifier())
    core.provider = core.market.provider = core.resolver.provider = DemoProvider(as_of=date(2026, 10, 16), live_jitter=False)
    with TestClient(create_app(core, warm=False)) as c:
        c.core = core
        yield c


def upload(c, name: str, **commit):
    with open(FIX / name, "rb") as fh:
        pv = c.post("/api/import/preview", files={"file": (name, fh)}).json()
    return pv


def test_two_depots_side_by_side_and_replace_one(client):
    c = client
    pv = upload(c, "flatex_depotbestand.csv")
    assert pv["broker"] == "flatex" and pv["depot"] == "flatex"
    c.post("/api/import/commit", json={"upload_id": pv["upload_id"], "tickers": {}, "depot": "flatex"})
    pv = upload(c, "tr_transaktionsexport.csv")
    assert pv["kind"] == "transactions" and pv["depot"] == "Trade Republic" and pv["replaces"] is None
    r = c.post("/api/import/commit", json={"upload_id": pv["upload_id"], "tickers": {}, "depot": "Trade Republic"}).json()
    assert r["depot"] == "Trade Republic"
    depots = {d["id"]: d for d in c.get("/api/depots").json()["depots"]}
    assert set(depots) == {"flatex", "trade-republic"} and depots["trade-republic"]["count"] == 2
    st = c.get("/api/state").json()
    world = next(i for i in st["instruments"] if i["ticker"] == "EUNL.DE")
    assert sorted(world["sources"]) == ["Trade Republic", "flatex"]            # gleicher ETF aus zwei Depots
    assert world["position"]["quantity"] == pytest.approx(75.412 + 2.9)
    # Neuer Import mit demselben Namen ersetzt nur dieses Depot
    pv = upload(c, "tr_transaktionsexport.csv")
    assert pv["replaces"] == "Trade Republic"
    assert c.delete("/api/depots/trade-republic").status_code == 200
    assert [d["id"] for d in c.get("/api/depots").json()["depots"]] == ["flatex"]


def test_mapping_is_remembered_per_layout(client):
    c = client
    pv = upload(c, "holdings_unknown.csv")
    assert pv["needs_mapping"] and "Volumen" in pv["columns"]
    m = {"name": "Papier", "ticker": "Code", "quantity": "Volumen", "cost_price": "Durchschnitt"}
    res = c.post("/api/import/mapping", json={"upload_id": pv["upload_id"], "mapping": m}).json()
    assert not res["needs_mapping"] and {p["ticker"] for p in res["positions"]} == {"AAPL", "SAP.DE"}
    pv2 = upload(c, "holdings_unknown.csv")                                 # zweites Mal: ohne Rückfrage
    assert not pv2["needs_mapping"]
    r = c.post("/api/import/commit", json={"upload_id": pv2["upload_id"], "tickers": {}, "depot": "Bank"}).json()
    assert r["count"] == 2


def test_pp_position_without_symbol_gets_one_in_preview(client):
    c = client
    pv = upload(c, "pp_portfolio.xml")
    keys = {p["name"]: p["key"] for p in pv["positions"]}
    r = c.post("/api/import/commit", json={"upload_id": pv["upload_id"], "depot": "PP",
                                           "tickers": {keys["Lokale Bank AG"]: "EBS.VI"}}).json()
    assert r["count"] == 2 and r["unresolved"] == []
    tickers = {i["ticker"] for i in c.get("/api/state").json()["instruments"] if i["in_portfolio"]}
    assert {"AAPL", "EBS.VI"} <= tickers


def test_cockpit_positions_crud(client):
    c = client
    r = c.post("/api/positions", json={"ticker": "msft", "quantity": 3, "cost_price": 400})
    assert r.status_code == 200, r.text
    pos = r.json()["position"]
    assert pos["ticker"] == "MSFT" and pos["cost_currency"] == "USD" and pos["id"]
    assert c.post("/api/positions", json={"ticker": "MSFT", "quantity": 1}).status_code == 409
    inst = c.get("/api/instrument/MSFT").json()
    assert inst["in_portfolio"] and inst["cockpit"] and inst["position"]["quantity"] == 3
    c.put(f"/api/positions/{pos['id']}", json={"ticker": "MSFT", "quantity": 5, "cost_price": 390})
    assert c.get("/api/instrument/MSFT").json()["position"]["quantity"] == 5
    assert c.delete(f"/api/positions/{pos['id']}").status_code == 200
    assert not c.get("/api/instrument/MSFT").json()["in_portfolio"]
    assert c.post("/api/positions", json={"ticker": "MSFT", "quantity": 0}).status_code == 422


def test_legacy_import_file_becomes_a_depot(client):
    c = client
    legacy = c.core.settings.import_path
    legacy.write_text("positions:\n- isin: US0378331005\n  ticker: AAPL\n  name: APPLE\n  quantity: 2\n", encoding="utf-8")
    depots = c.get("/api/depots").json()["depots"]
    assert [d["id"] for d in depots] == ["flatex"] and not legacy.exists()
