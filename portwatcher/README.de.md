# PortWatcher

[English](README.md) · **Deutsch** · [Glossar DE ↔ EN](docs/GLOSSARY.md)

```
██████╗  ██████╗ ██████╗ ████████╗██╗    ██╗ █████╗ ████████╗ ██████╗██╗  ██╗███████╗██████╗
██╔══██╗██╔═══██╗██╔══██╗╚══██╔══╝██║    ██║██╔══██╗╚══██╔══╝██╔════╝██║  ██║██╔════╝██╔══██╗
██████╔╝██║   ██║██████╔╝   ██║   ██║ █╗ ██║███████║   ██║   ██║     ███████║█████╗  ██████╔╝
██╔═══╝ ██║   ██║██╔══██╗   ██║   ██║███╗██║██╔══██║   ██║   ██║     ██╔══██║██╔══╝  ██╔══██╗
██║     ╚██████╔╝██║  ██║   ██║   ╚███╔███╔╝██║  ██║   ██║   ╚██████╗██║  ██║███████╗██║  ██║
╚═╝      ╚═════╝ ╚═╝  ╚═╝   ╚═╝    ╚══╝╚══╝ ╚═╝  ╚═╝   ╚═╝    ╚═════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝
▁▁▂▂▂▃▄▅▄▄▃▃▄▃▃▃▄▃▄▄▅▇▇▇▆▇▇▆▆▅▄▄▅▄▅▄▅▇▇█   ○ Drawdown  ◉ Klumpen  ◉ Trend  ○ Score  ○ Stops
                                           PortWatcher 0.3.0-alpha  ·  quiet until it matters
```

![PortWatcher Rundgang](docs/de/intro.webp)

**Ein privates Cockpit für Depot und Watchlist: Chartanalyse, ein Score von 1 bis 5 mit Begründung und Alerts per Telegram – leise im Hintergrund. Auf Deutsch und Englisch.**
Teil von [`finance`](../): kleine, ehrliche Werkzeuge für mein eigenes Geld.

> [!WARNING]
> **ALPHA für Tester.** PortWatcher ist in Arbeit. Einige Module sind noch nicht getestet – vor allem
> die Live-Verbindungen zu Yahoo Finance und Telegram, ein echter flatex-Export und der Betrieb mit
> Docker; siehe [Teststand](#teststand). Rechne mit Ecken und Kanten, prüfe, was es dir sagt, und melde
> bitte, [was nicht funktioniert](https://github.com/dzky23/finance/issues). Die Signale sind keine
> Anlageberatung.

![status](https://img.shields.io/badge/status-ALPHA%20for%20testers-orange) ![python](https://img.shields.io/badge/python-3.12%2B-blue) ![runs on](https://img.shields.io/badge/runs%20on-Docker-2496ED) ![data](https://img.shields.io/badge/data-Yahoo%20Finance-6001D2) ![languages](https://img.shields.io/badge/languages-EN%20%7C%20DE-555)

## Zweck

Fünfmal am Tag in die Broker-App zu schauen ist ein schlechter Weg, ein Depot zu pflegen. Man sieht
das Rauschen, verpasst die eine Bewegung, die zählt, und bekommt nie einen ruhigen Überblick über das
Risiko, das man tatsächlich trägt.

PortWatcher übernimmt das Beobachten. Es wendet auf jede Position alle fünfzehn Minuten dieselben
Regeln an und meldet sich nur, wenn eine davon anschlägt: Ein Stop ist nah, eine Unterstützung ist
gebrochen, eine Position ist zu groß geworden, der Score eines Watchlist-Werts ist positiv geworden.
Jedes Urteil kommt mit Begründung, damit man widersprechen kann.

Es ist ein diszipliniertes zweites Paar Augen, kein Orakel. Die Signale sind regelbasierte
Heuristiken der klassischen Chartanalyse – keine Prognose und keine Anlageberatung.

Vier Grundsätze:

- **Standardmäßig still.** Ein Alert kommt einmal pro Übertritt oder einmal pro Tag; die Alerts eines Laufs kommen als eine Nachricht.
- **Nachvollziehbar.** Jeder Score nennt die Messwerte dahinter; nichts ist eine Blackbox.
- **Lokal.** Es läuft auf deinem Rechner. Nur Symbole und ISINs gehen an Yahoo, Alert-Texte an deinen Telegram-Bot.
- **Ein Bildschirm.** Alles Wichtige ist auf einen Blick sichtbar, ohne zu scrollen.

## Anforderungen

### Was es können muss

Der Auftrag hinter dem Werkzeug, als Anforderungen aufgeschrieben – mit dem Ort der Umsetzung und dem
Test, der sie prüft. Die Tests liegen in [`tests/`](tests).

| ID | Anforderung | Umgesetzt in | Geprüft durch |
|---|---|---|---|
| REQ-01 | Unbeaufsichtigt im Hintergrund laufen, nur prüfen, solange die Börse offen ist | `worker.py`, `data/sessions.py` | `test_worker_schedules_jobs`, `test_sessions` |
| REQ-02 | Eigenes Depot und Watchlist an einem Ort verknüpfen | `portfolio/model.py`, Cockpit | `test_end_to_end_import_cycle_report`, `test_import_state_and_instrument` |
| REQ-03 | Alert, wenn ein Wert steigt oder fällt | `alerts/engine.py` (Tagesbewegung, Preismarken) | `test_level_alert_fires_once`, `test_check_creates_alerts_once` |
| REQ-04 | Jeder Alert-Auslöser frei konfigurierbar, global und je Aktie | `config.yaml` + `alerts:` je Symbol | `test_deep_merge_override` |
| REQ-05 | Hinweise zum Zustand des Depots | fünf Kontrollleuchten: Drawdown, Klumpen, Trend, Score, Stops | `test_import_state_and_instrument` |
| REQ-06 | Hinweise auf mögliche Ein- und Ausstiege | Score 1–5 mit Empfehlung je Rolle, Alerts bei Score-Wechsel, Stops | `test_score_uptrend_vs_downtrend`, `test_score_mapping_edges` |
| REQ-07 | Grobe Chartanalyse mit Standardmethoden | `analysis/` – SMA, EMA, RSI, MACD, Bollinger, ATR, Unterstützung/Widerstand | `test_rsi_wilder_reference`, `test_golden_cross_detected`, `test_breakout_event_on_last_bar`, `test_support_resistance_finds_range_levels` |
| REQ-08 | Depot aus flatex importieren | `portfolio/flatex.py`, `portfolio/resolver.py` | `test_flatex_depotbestand`, `test_flatex_xlsx_cost_value`, `test_parse_number` |
| REQ-09 | Alerts aufs Handy schicken | `alerts/telegram.py`, gebündelt je Lauf, Tagesreport | `test_end_to_end_import_cycle_report` (mit Ersatz-Notifier); live über **⋯ → Telegram testen** |
| REQ-10 | Alles in EUR bewerten, egal in welcher Währung gehandelt wird | `data/market.py` (tägliche Wechselkurse) | `test_end_to_end_import_cycle_report` |
| REQ-11 | Datenquelle austauschbar halten | `PriceProvider` in `data/providers.py` | `test_yfinance_provider_normalizes` |
| REQ-12 | Alles auf einem Bildschirm, hell und dunkel, auch am Handy nutzbar | `web.py`, `static/` | `test_ui_is_served`; Layout per Screenshots bei 1600, 1440, 1280 und 390 px geprüft |
| REQ-13 | Oberfläche, Alerts, Tagesreport und Kommandozeile auf Deutsch und Englisch, mit einheitlichen Begriffen | `i18n.py`, `static/i18n.js`, [Glossar](docs/GLOSSARY.md) | `test_catalog_has_both_languages_and_same_placeholders`, `test_ui_dictionary_complete`, `test_api_speaks_one_language`, `test_alerts_exist_in_both_languages`; jede Ansicht im Browser in beiden Sprachen geprüft |

### Was es bewusst nicht tut

- **Kein Handel.** Es gibt nie eine Order auf und hat keinen Zugang zum Broker.
- **Keine Prognosen.** Keine Kursvorhersage, kein maschinelles Lernen auf Kursen.
- **Keine Echtzeit-Ticks.** Tageskerzen, etwa 15 Minuten verzögert.
- **Keine Steuersicht.** Realisierte Gewinne brauchen die Umsatzhistorie, die noch nicht importiert wird.
- **Keine Konten.** Ein Nutzer, kein Login; das Cockpit lauscht nur auf `127.0.0.1`.

### Was du brauchst

| | Anforderung | Hinweise |
|---|---|---|
| **Rechner** | jeder 64-Bit-Rechner, auf dem Docker läuft (x86-64 oder ARM64) | gemessen: Worker ≈ 90 MB RAM, Web ≈ 110 MB RAM; Image ≈ 0,5 GB (geschätzt). ARM ist ungetestet. |
| **Software** | Docker Engine mit Compose v2 – oder Python 3.12+ | getestet mit Python 3.13 |
| **Netz** | ausgehendes HTTPS zu Yahoo Finance und `api.telegram.org` | keine eingehenden Ports; der Demo-Modus läuft offline |
| **Broker-Daten** | ein flatex-Depotbestand (CSV, XLS oder XLSX) | optional: Positionen lassen sich auch in `config/portfolio.yaml` eintragen |
| **Handy** | ein Telegram-Konto und ein Bot-Token | optional: ohne erscheinen Alerts nur im Cockpit |
| **Browser** | aktueller Chrome, Edge, Firefox oder Safari | gebaut für ≥ 1280 px Breite; am Handy gibt es Liste und Detailansicht |

## Das Cockpit

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│ ◎ PortWatcher   30.984 €  +130 € +0,4 %    ○ Drawdown ◉ Klumpen ◉ Trend ◉ Score ○ Stops     │
├──────────────────┬──────────────────────────────────────────────────┬───────────────────────┤
│ Depot gesamt     │ Apple Inc.  AAPL  NASDAQ          326,81 USD     │ Einschätzung          │
│  30.984 € +0,4 % │ 3M 6M 1J 2J Max   SMA 20  SMA 50  SMA 200  …     │ 5/5 Deutlich positiv  │
│                  │                                                  │ █████ Halten          │
│ Depot           6│           ┃    ╻┃      ╻  ┃┃╻   ─ ─ Widerstand   │                       │
│ EUNL.DE  ╱╲╱╲  3 │    ╻   ┃ ┃┃╻ ┃┃┃╻   ╻┃┃┃┃┃┃                      │ Trend      ████  +0,84│
│ NVDA     ╱╱╲╱  4 │  ╻┃┃┃ ┃┃┃┃┃┃┃┃ ┃┃┃╻┃┃┃┃┃┃ ┃┃   ─ ─ Unterstützung │ Momentum      ▌  +0,25│
│ AAPL     ╱╲╱╱  5 │ ┃┃ ┃┃┃┃  ┃  ╹┃┃┃┃┃ ╹ ┃  ╹ ╹  ━━━ SMA 50          │ Volatilität  ▐   −0,34│
│ VER.VI   ╲╲╱╲  2 │ ╹  ╹  ╹      ╹ ╹           ╍╍╍ Stop              │ Chartmarken ████ +1,00│
│ EBS.VI   ╲╲╲╱  3 │ ▁▂▁▃▂▁▂▃▅▂▁▂▁▂▃▁▂▁▃▂▁▂▁▄▂▁▂▃▂  Volumen           │                       │
│                  │ ──────────────────────────────────────────────── │ ↑ über 200-Tage-Linie │
│ Watchlist       1│ RSI 14  ─╮╭──╮╭─╮ ╭──╮╭───╮╭──╮╭─  70/30         │ ↑ SMA 50 über SMA 200 │
│ ASML.AS  ╱╱╲╱  5 │ ──────────────────────────────────────────────── │ ↓ nahe oberem Band    │
│                  │ MACD    ─╯╰─╮╭╯ ╰─╯  ╰╯   ╰╯  ╰╯                 │                       │
│                  │                                                  │ Marken · Position     │
└──────────────────┴──────────────────────────────────────────────────┴───────────────────────┘
```

| Bereich | Was er zeigt |
|---|---|
| **Kopfzeile** | Depotwert, heute, seit Einstand, ein Jahr gegen den MSCI World, Risiko bis zu den Stops – und fünf **Kontrollleuchten** (*Drawdown, Klumpen, Trend, Score, Stops*). Orange heißt: hier hinschauen. Ein Klick zeigt, was genau. |
| **Links** | Depot und Watchlist mit Kurs, Tagesbewegung, 90-Tage-Verlauf und Score. Suche mit `/`; ein beliebiges Symbol wie `MSFT` oder `SAP.DE` öffnet den Wert und setzt ihn auf Wunsch auf die Watchlist. `↑`/`↓` blättert durch die Liste. |
| **Mitte** | Kerzen mit SMA 20/50/200, EMA 20, Bollinger-Bändern, den nächsten Unterstützungen und Widerständen, Stop, Einstand, deinen eigenen Preismarken und Signalmarkern (GC/DC = Golden/Death Cross, Punkte = RSI-Extreme); darunter Volumen, RSI 14 und MACD 12/26/9. Für das ganze Depot: Wertverlauf gegen die Benchmark, beide auf denselben Startwert gesetzt, und die Positionstabelle. |
| **Rechts** | der Score und seine Zusammensetzung aus Trend, Momentum, Volatilität und Chartmarken, die Begründung Zeile für Zeile, Marken mit ihrem Abstand zum Kurs, die Position mit Stop und Risiko, die letzten Alerts. |

<p>
  <img src="docs/de/depot-dark.png" width="49%" alt="Depotansicht">
  <img src="docs/de/cockpit-light.png" width="49%" alt="Helle Darstellung">
</p>

## Sprachen

PortWatcher spricht Deutsch und Englisch, mit denselben Begriffen überall; das
[Glossar](docs/GLOSSARY.md) stellt sie gegenüber.

| Was | Sprache kommt aus | Standard |
|---|---|---|
| **Cockpit** | **⋯ → Sprache**, gemerkt je Browser | die Browsersprache: Deutsch bei `de-*`, sonst Englisch |
| **Alerts, Telegram, Tagesreport, Kommandozeile** | `general.language` in `config/config.yaml` oder `PORTWATCHER_LANG` in `.env` | `de` |
| **Alert-Verlauf im Cockpit** | die Sprache des Cockpits: jeder Alert wird beim Entstehen in beiden Sprachen geschrieben | – |

Zahlen richten sich nach der Sprache: `1.234,56 · +3,2 % · 12.345 €` auf Deutsch, `1,234.56 · +3.2% · €12,345`
auf Englisch. Firmennamen, Symbole und flatex-Menüpfade (*Depot → Depotbestand*) bleiben, wie sie sind.
Die Schlüssel in den YAML-Dateien sind in beiden Sprachen gleich.

## Schnellstart

```bash
cp .env.example .env              # Telegram-Token und Chat-ID eintragen (siehe unten)
docker compose up -d --build      # startet Worker + Web
open http://localhost:8501        # das Cockpit
```

Zum Ausprobieren ohne Internet und ohne Depot `PORTWATCHER_DATA_SOURCE=demo` in `.env` setzen und
`tests/fixtures/flatex_depotbestand.csv` über **⋯ → Depotbestand importieren** hochladen.

Ohne Docker:

```bash
pip install -r requirements.txt
python -m portwatcher intro       # das Startbild oben, in Farbe
python -m portwatcher worker      # Hintergrunddienst
python -m portwatcher web         # Cockpit auf http://127.0.0.1:8501
```

## Telegram in zwei Minuten

1. In Telegram **@BotFather** öffnen, `/newbot` senden und das Token in `.env` als `TELEGRAM_BOT_TOKEN` eintragen.
2. Dem neuen Bot eine beliebige Nachricht schreiben.
3. `docker compose run --rm worker python -m portwatcher telegram-chat-id` ausführen und die ausgegebene Zeile in `.env` übernehmen.
4. `docker compose up -d`, dann im Cockpit **⋯ → Telegram testen**.

## Depot aus flatex importieren

Die Liste in flatex unter **Depot → Depotbestand** exportieren und über
**⋯ → Depotbestand importieren** hochladen. Das Cockpit zeigt jede Position mit dem gefundenen
Yahoo-Symbol; ein falsches oder fehlendes korrigierst du direkt in der Tabelle. Über die
Kommandozeile: `python -m portwatcher import-flatex export.csv`.

Der Parser findet die Kopfzeile an der Spalte **ISIN**, erkennt Spalten an Synonymen
(*Stück/Nominale, Bestand, Einstandskurs, Einstandswert …*), liest deutsche Zahlen wie
`1.234,56 EUR`, verarbeitet CSV in UTF-8 und Windows-1252, XLS, XLSX und als `.xls` getarntes HTML,
fasst doppelte ISINs mit mengengewichtetem Einstand zusammen und leitet einen fehlenden Einstandskurs
aus dem Einstandswert ab.

ISINs werden der Heimatbörse des Emittenten zugeordnet: US → NASDAQ/NYSE, DE → Xetra (`.DE`),
AT → Wien (`.VI`), IE/LU-Fonds → Xetra. Dauerhafte Korrekturen gehören in `config/portfolio.yaml`:

```yaml
overrides:
  - isin: DE0007164600
    ticker: SAP.DE
    stop: {type: trailing_percent, value: 12}
```

Ein Import ersetzt nur zuvor importierte Positionen; manuelle Positionen in `config/portfolio.yaml` bleiben.

> Der Parser ist gegen nachgebaute flatex-Exporte getestet, nicht gegen einen echten. Hat deiner
> andere Spalten, zeigt der Import die erkannte Zuordnung.

## Konfiguration

| Datei | Inhalt |
|---|---|
| `config/config.yaml` | Sprache von Alerts und Report, Prüfintervall, Report-Uhrzeit, Benchmark, Indikator-Parameter, Score-Gewichte, alle Alert-Regeln |
| `config/watchlist.yaml` | beobachtete Werte, Preismarken, Alert-Regeln je Aktie |
| `config/portfolio.yaml` | manuelle Positionen; Stops, Marken und Korrekturen für importierte Positionen |
| `.env` | Telegram-Token und Chat-ID, Datenquelle, optional `PORTWATCHER_LANG` |

Änderungen gelten ab der nächsten Prüfung und dem nächsten Neuladen des Cockpits. Kein Neustart nötig.

### Alerts

| Regel | Schlägt an, wenn | Wiederholt sich |
|---|---|---|
| `daily_move` | Bewegung gegenüber dem Vortagesschluss ≥ Schwelle (Standard 3 %, ganzes Depot 1,5 %) | erneut bei 2× und 3× der Schwelle |
| `price_levels` | der Kurs eine deiner Marken kreuzt (`below` / `above`) | einmal pro Übertritt |
| `technical_signals` | Golden/Death Cross, Kurs über/unter SMA 200, RSI über 70/unter 30, MACD-Kreuzung, Ausbruch über den Widerstand, Bruch der Unterstützung, Schluss außerhalb der Bollinger-Bänder | einmal pro Tag |
| `score_change` | Score eines Watchlist-Werts steigt auf ≥ 4 (*Einstieg prüfen*); Score einer Depotposition fällt auf ≤ 2 (*Ausstieg prüfen*) | einmal pro Tag |
| `stops` | Kurs unter dem Stop oder weniger als 2 % darüber | einmal pro Übertritt |
| `portfolio` | Depot mehr als 10 % unter dem 52-Wochen-Hoch, eine Position über 20 % (breite ETFs ausgenommen), ein Sektor über 40 % | einmal pro Übertritt |

Regeln je Aktie überschreiben:

```yaml
- ticker: NVDA
  levels:
    - {below: 160, note: "Kaufzone"}
  alerts:
    daily_move: {threshold_pct: 5}
    technical_signals: {signals: [golden_cross, death_cross, breakout_resistance]}
```

Die `note` ist dein eigener Text und erscheint so, wie sie dasteht. Signale während der Handelszeit
sind als *Intraday* markiert: Sie bestätigen sich erst mit dem Schlusskurs.

### Stops

| Typ | Regel |
|---|---|
| `{type: atr, multiple: 3}` | **Standard.** Chandelier Exit: 22-Tage-Hoch − 3 × ATR(14), steigt nur |
| `{type: trailing_percent, value: 12}` | 12 % unter dem höchsten Schlusskurs seit Beobachtungsbeginn, steigt nur |
| `{type: percent, value: 10}` | 10 % unter dem Einstand, gerechnet in EUR |
| `{type: fixed, price: 95}` | ein fester Kurs in der Handelswährung |
| `{type: none}` | kein Stop |

## Der Score

Vier Kategorien liefern je einen Teilwert zwischen −1 und +1:

| Kategorie | Gewicht | Liest |
|---|---|---|
| **Trend** | 35 % | Kurs gegen SMA 200 und SMA 50, SMA 50 gegen SMA 200, Steigung der 50-Tage-Linie |
| **Momentum** | 25 % | RSI-Zonen (über 70 überkauft, unter 30 überverkauft), MACD gegen Signallinie und Richtung des Histogramms |
| **Volatilität** | 15 % | Lage in den Bollinger-Bändern, ATR gegen ihren Jahresmedian, Squeeze |
| **Chartmarken** | 25 % | Abstand zu Unterstützung und Widerstand aus gebündelten Hoch- und Tiefpunkten, Chance/Risiko, Ausbruch oder Bruch |

Der gewichtete Mittelwert wird über feste Schwellen auf 1–5 abgebildet; Gewichte und Schwellen stehen in `config.yaml`.

| Score | Bezeichnung | Im Depot | Auf der Watchlist |
|---|---|---|---|
| 1 | Deutlich negativ | Ausstieg oder Absicherung prüfen | Kein Einstieg |
| 2 | Negativ | Stop prüfen, Position beobachten | Kein Einstieg |
| 3 | Neutral | Halten | Abwarten |
| 4 | Positiv | Halten | Einstieg prüfen |
| 5 | Deutlich positiv | Halten, Aufstocken möglich | Einstieg prüfen (starkes Setup) |

Die Indikatoren sind gegen Referenzen geprüft: RSI und ATR folgen Wilder und stimmen mit TA-Lib
überein; MACD und Bollinger stimmen exakt mit der Bibliothek `ta` überein.

## Kommandozeile

```text
python -m portwatcher intro                 # Startbild und Version
python -m portwatcher web                   # Cockpit
python -m portwatcher worker                # Hintergrunddienst
python -m portwatcher run --all             # jetzt einmal prüfen, auch geschlossene Börsen
python -m portwatcher report --no-send      # Tagesreport ausgeben
python -m portwatcher import-flatex DATEI   # Depotbestand importieren
python -m portwatcher resolve ISIN          # Symbol-Kandidaten zu einer ISIN
python -m portwatcher telegram-test
python -m portwatcher telegram-chat-id
```

`--help` und alle Ausgaben folgen `general.language`; `PORTWATCHER_LANG=en python -m portwatcher …` schaltet für einen Aufruf um.

## Architektur

```
                       ┌──────────────────── docker compose ────────────────────┐
  Yahoo Finance ──────►│ worker  alle 15 Min., solange die Börse offen ist      │──► Telegram
  Tageskerzen,         │         Kurse → Indikatoren → Score → Regeln → Alerts  │    gebündelt,
  ~15 Min. verzögert   │                            │                           │    Tagesreport
                       │                            ▼                           │
                       │           data/portwatcher.db   (SQLite, WAL)          │
                       │                            ▲                           │
  config/*.yaml ──────►│ web     FastAPI  /api/*  +  Cockpit (HTML/CSS/JS)      │◄── Browser
  flatex-Export        └────────────────────────────────────────────────────────┘    127.0.0.1:8501
```

| Modul | Aufgabe |
|---|---|
| `data/` | Kursquellen (Yahoo, Demo) hinter einer Schnittstelle; SQLite-Cache mit einem vollen Download pro Tag und 5-Tage-Updates dazwischen; Wechselkurse nach EUR; Handelszeiten |
| `analysis/` | Indikatoren, Unterstützung und Widerstand, Signale, der Score |
| `portfolio/` | flatex-Parser, ISIN-Auflösung, Depotmodell, Stops, Depotzustand und Kontrollleuchten |
| `alerts/` | Regel-Engine mit Doppelschutz über Tagesschlüssel und Kreuzungszustand; Telegram |
| `i18n.py` | jeder Text, den der Server schreibt, auf Deutsch und Englisch, samt Zahlenformaten; Analyse und Regeln liefern Schlüssel und Werte, Text entsteht erst bei der Ausgabe |
| `app.py`, `worker.py` | ein Prüflauf und der Tagesreport; Zeitplan für Intervall und Report |
| `web.py`, `static/` | FastAPI mit `/api/*` (Doku unter `/api/docs`, Sprache über den Header `X-Lang` oder `?lang=`) und das Cockpit: reines HTML, CSS und JS ohne Build-Schritt, Texte in `static/i18n.js`, Charts von TradingView Lightweight Charts |

Worker und Web teilen sich eine SQLite-Datei im WAL-Modus. Das Cockpit liest, was der Worker
geschrieben hat, und aktualisiert sich jede Minute.

## Teststand

PortWatcher ist eine Alpha. Die automatischen Tests (`python -m pytest tests`, 45 Tests) laufen mit
Demo-Kursen und ohne Netz. Das decken sie ab – und das ist noch nicht getestet.

| Bereich | Durch automatische Tests abgedeckt | Noch nicht getestet |
|---|---|---|
| Indikatoren und Score | SMA, EMA, RSI und ATR (Wilder, wie TA-Lib), MACD, Bollinger, Unterstützung und Widerstand, Signale, Score-Abbildung | – |
| Kursdaten | Demo-Kurse; Lesen von Yahoo-Antworten aus vorbereiteten Daten, auch mit Lücke an einer Börse | Yahoo Finance live über Tage und Wochen, Drosselung, Feiertage |
| ISIN → Symbol | Regeln zur Heimatbörse, mit vorbereiteten Suchergebnissen | Yahoo-Suche live |
| Währung | Umrechnung in EUR mit Demo-Kursen | echte Wechselkurse |
| flatex-Import | nachgebaute Exporte (CSV, XLSX, als `.xls` gespeichertes HTML), deutsche Zahlen, Spalten-Synonyme | ein echter flatex-Export |
| Alert-Regeln | Preismarken einmal pro Übertritt, keine Duplikate im zweiten Lauf, Texte in beiden Sprachen | Score-Wechsel, Stop erreicht/nahe und Drawdown haben keine eigenen Tests |
| Stops | – | Chandelier-Ratsche, Trailing-, Prozent- und fester Stop haben keine eigenen Tests |
| Telegram | Nachrichtentext, Bündelung und Tagesreport, an einen Ersatz geschickt | Senden über einen echten Bot |
| Hintergrunddienst | Prüfung und Tagesreport werden eingeplant | lange Läufe über echte Handelstage |
| Cockpit und API | alle Endpunkte im Demo-Modus, beide Sprachen; Layout in Chromium bei 1600, 1440, 1280 und 390 px | Firefox, Safari, echte Handys |
| Docker | – | Image bauen und `docker compose up` |
| ARM | – | alles |

## Bekannte Grenzen

- **yfinance** ist eine inoffizielle Schnittstelle. Kurse sind etwa 15 Minuten alt, Yahoo kann drosseln; der Cache hält die Anfragen gering.
- **Feiertage** sind nicht abgebildet. An diesen Tagen kommen einfach keine neuen Kurse.
- **Der Depotverlauf** wird mit den heutigen Stückzahlen zurückgerechnet; frühere Käufe und Verkäufe brauchen den Umsatz-Import.
- **Volumenbestätigung** von Ausbrüchen ist im laufenden Handel unzuverlässig, weil das Tagesvolumen noch nicht vollständig ist.
- **Alerts aus Version 0.2.0** gibt es nur in einer Sprache; das Cockpit weist unter der Liste darauf hin.
- **Log-Meldungen, Code-Kommentare und die Kommentare in den YAML-Dateien** sind deutsch.

## Ausblick

Umsatz-Import aus flatex (*Depotumsätze*) für realisierte Gewinne und einen echten Performance-Verlauf ·
Feiertagskalender je Börse · eine zweite Datenquelle (Twelve Data oder IBKR) · Marktblasen-Monitor
für den MSCI World auf ein bis drei Jahre als Modul · Login für den Zugriff von außerhalb des
Heimnetzes.

## Tests

```bash
pip install pytest httpx
python -m pytest tests
```

Die Sprachtests brauchen Node.js, um `static/i18n.js` zu lesen; ohne Node werden sie übersprungen.

## Lizenz

PortWatcher selbst hat noch keine Lizenzdatei. Fremde Teile: Charts von
[TradingView Lightweight Charts™](https://www.tradingview.com/lightweight-charts/) (Apache-2.0,
© TradingView, Inc.), Schrift Barlow Semi Condensed (SIL Open Font License). Beide Lizenztexte
liegen in `portwatcher/static/`.
