"""Tests: Zweisprachigkeit (Deutsch/Englisch) in Katalog, Oberfläche, API und Alerts."""
from __future__ import annotations

import json
import re
import shutil
import string
import subprocess
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from portwatcher.alerts.telegram import LogNotifier
from portwatcher.app import App
from portwatcher.config import load_settings
from portwatcher.data.providers import DemoProvider
from portwatcher.i18n import C, LANGS, T
from portwatcher.web import create_app

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
STATIC = ROOT / "portwatcher" / "static"

# Wörter, die in englischen Texten nicht vorkommen dürfen (und umgekehrt)
GERMAN = re.compile(r"[äöüÄÖÜß]|\b(Depot|Kurs|Stück|Einstand|Gewicht|Abstand|Grenze|Hinweis|Heute|nicht|und|über|unter)\b")
ENGLISH = re.compile(r"\b(Portfolio value|Price|Quantity|Weight|Distance|Limit|Notice|Today|not|and|above|below)\b")


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


# ------------------------------------------------------------------ Server-Katalog
def test_catalog_has_both_languages_and_same_placeholders():
    assert LANGS == ("de", "en")
    for key, pair in C.items():
        assert len(pair) == 2 and all(pair), key
        de, en = pair
        assert fields(de) == fields(en), key


def test_catalog_english_has_no_german():
    bad = {k: en for k, (de, en) in C.items() if GERMAN.search(en) and not k.startswith("imp.")}
    assert not bad, bad


def test_number_formats():
    de, en = T("de"), T("en")
    assert de.pct(3.2, sign=True) == "+3,2 %" and en.pct(3.2, sign=True) == "+3.2%"
    assert de.eur(12345) == "12.345 €" and en.eur(12345) == "€12,345"
    assert en.eur(-130, sign=True) == "−€130"
    assert de("r.trend.above_sma200", d=7.0) == "Kurs über der 200-Tage-Linie (+7,0 %)"
    assert en("r.trend.above_sma200", d=7.0) == "Price above the 200-day line (+7.0%)"


# ------------------------------------------------------------------ Oberfläche
@pytest.fixture(scope="module")
def ui():
    shim = "globalThis.window = globalThis;\n"
    js = shim + (STATIC / "i18n.js").read_text()
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", "-e", js + "\nprocess.stdout.write(JSON.stringify(window.PW_I18N))"],
                         capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_ui_dictionary_complete(ui):
    assert set(ui) == {"de", "en"}
    assert set(ui["de"]) == set(ui["en"])
    for k in ui["de"]:
        assert set(re.findall(r"\{(\w+)\}", ui["de"][k])) == set(re.findall(r"\{(\w+)\}", ui["en"][k])), k
    flatex_terms = {"dep.empty.text", "dep.how.1", "imp.step1"}   # flatex-Menüpunkte heißen auf Deutsch
    bad = {k: v for k, v in ui["en"].items() if k not in flatex_terms and GERMAN.search(v)}
    assert not bad, bad


def test_every_ui_key_used_in_code_exists(ui):
    code = (STATIC / "app.js").read_text()
    html = (STATIC / "index.html").read_text()
    used = set(re.findall(r"""\bL\("([a-z0-9_.]+)"[,)]""", code))
    used |= set(re.findall(r'data-i18n(?:-html)?="([a-z0-9_.]+)"', html))
    used |= {k for pair in re.findall(r'data-i18n-attr="([^"]+)"', html) for k in
             (x.split(":")[1] for x in pair.split(";"))}
    missing = sorted(k for k in used if k not in ui["de"])
    assert not missing, missing


# ------------------------------------------------------------------ API in beiden Sprachen
@pytest.fixture
def client(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.setenv("PORTWATCHER_DATA_SOURCE", "demo")
    monkeypatch.setenv("PORTWATCHER_LANG", "de")
    core = App(load_settings(tmp_path / "config", tmp_path / "data"), notifier=LogNotifier())
    core.provider = core.market.provider = core.resolver.provider = DemoProvider(as_of=date(2026, 10, 16), live_jitter=False)
    with TestClient(create_app(core, warm=False)) as c:
        with open(FIX / "flatex_depotbestand.csv", "rb") as fh:
            pv = c.post("/api/import/preview", files={"file": ("depot.csv", fh)}).json()
        c.post("/api/import/commit", json={"upload_id": pv["upload_id"], "tickers": {}})
        yield c


def texts(obj) -> list[str]:
    """Alle von Menschen lesbaren Texte einer API-Antwort (ohne Namen, Symbole, Zahlen)."""
    keys = {"text", "label", "advice", "score_label", "stop_desc", "disclaimer", "sector_name", "title", "message"}
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and isinstance(v, str):
                out.append(v)
            elif k == "categories" and isinstance(v, dict):
                out.extend(v.values())
            else:
                out.extend(texts(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(texts(v))
    return out


def strip_names(s: str) -> str:
    # Firmennamen aus den Stammdaten (z.B. "Erste Group Bank AG") sind keine Übersetzungsfehler
    return re.sub(r"\b(Erste Group Bank AG|VERBUND AG|SAP SE)\b", "", s)


@pytest.mark.parametrize("lang,wrong", [("en", GERMAN), ("de", ENGLISH)])
def test_api_speaks_one_language(client, lang, wrong):
    c = client
    c.post("/api/check")
    st = c.get("/api/state", headers={"X-Lang": lang}).json()
    assert st["meta"]["lang"] == lang and st["meta"]["alert_lang"] == "de"
    found = list(texts(st["depot"])) + texts(st["instruments"])
    for tk in ("NVDA", "EBS.VI", "ASML.AS"):
        found += texts(c.get(f"/api/instrument/{tk}", params={"lang": lang}).json())
    found += texts(c.get("/api/alerts", headers={"X-Lang": lang}).json())
    assert found
    bad = [s for s in found if wrong.search(strip_names(s))]
    assert not bad, bad[:8]


def test_alerts_exist_in_both_languages(client):
    c = client
    assert c.post("/api/check").json()["new"] > 0
    de = c.get("/api/alerts", headers={"X-Lang": "de"}).json()["alerts"]
    en = c.get("/api/alerts", headers={"X-Lang": "en"}).json()["alerts"]
    assert len(de) == len(en) and all(a["translated"] for a in de + en)
    assert [a["id"] for a in de] == [a["id"] for a in en]
    assert any(a["title"] != b["title"] for a, b in zip(de, en))


def test_errors_follow_language(client):
    c = client
    de = c.get("/api/instrument/%3Cscript%3E", headers={"X-Lang": "de"})
    en = c.get("/api/instrument/%3Cscript%3E", headers={"X-Lang": "en"})
    assert de.status_code == en.status_code == 400
    assert de.json()["detail"] != en.json()["detail"]


def test_old_database_gets_text_column(tmp_path):
    """Datenbanken aus 0.2.0 haben keine Spalte texts – sie wird ergänzt, alte Alerts bleiben lesbar."""
    import sqlite3

    from portwatcher.store import Store
    from portwatcher.web import alert_text
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, ticker TEXT, rule TEXT,"
                " severity TEXT, title TEXT, message TEXT, dedupe_key TEXT UNIQUE, sent INTEGER DEFAULT 0)")
    con.execute("INSERT INTO alerts (ts,ticker,rule,severity,title,message,dedupe_key) VALUES "
                "('2026-12-01T10:00:00+00:00','NVDA','x','info','Alt','Nur deutsch','k1')")
    con.commit()
    con.close()
    store = Store(db)
    store.add_alert("NVDA", "x", "info", "Neu", "Text", "k2", texts={"de": ["Neu", "Text"], "en": ["New", "Text"]})
    rows = {r["title"]: r for r in store.list_alerts().to_dict("records")}
    old, new = rows["Alt"], rows["Neu"]
    assert alert_text(old, "en") == ("Alt", "Nur deutsch", False)
    assert alert_text(new, "en") == ("New", "Text", True)
