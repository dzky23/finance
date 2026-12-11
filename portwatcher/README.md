# PortWatcher

PortWatcher ist ein privater Monitor für dein Depot und deine Watchlist. Er läuft lokal in Docker im Hintergrund und prüft die Kurse alle 15 Minuten während der Handelszeiten. Alerts schickt er per Telegram. Jeder Wert bekommt eine Chartanalyse mit den klassischen Methoden und einen **Score von 1 bis 5** mit Begründung. Das Depot wird laufend auf Drawdown, Klumpenrisiko, Trend, Score und Abstand zu den Stops geprüft.

![Cockpit im dunklen Modus](docs/cockpit-dark.png)

> Alle Signale sind regelbasierte Heuristiken der technischen Analyse. Sie sind weder eine Prognose noch eine Anlageberatung.

---

## Schnellstart

```bash
cp .env.example .env              # Telegram-Token/Chat-ID eintragen (siehe unten)
docker compose up -d --build      # startet worker + web
open http://localhost:8501        # Cockpit
```

Zum Ausprobieren ohne Internet und ohne eigenes Depot setzt du `PORTWATCHER_DATA_SOURCE=demo` in `.env`. Dann im Cockpit über **⋯ → Depotbestand importieren** die Beispieldatei `tests/fixtures/flatex_depotbestand.csv` hochladen.

Ohne Docker:

```bash
pip install -r requirements.txt
python -m portwatcher worker      # Hintergrunddienst
python -m portwatcher web         # Cockpit auf http://127.0.0.1:8501
```

## Das Cockpit

Ein Bildschirm, drei Spalten, nichts muss gescrollt werden:

| Bereich | Inhalt |
|---|---|
| **Kopfzeile** | Depotwert, heute, seit Einstand, 1 Jahr gegen MSCI World, Risiko bis zu den Stops – und fünf **Kontrollleuchten**: Drawdown, Klumpen, Trend, Score, Stops. Gelb heißt: hier ist etwas zu prüfen. Ein Klick zeigt, was genau. |
| **Links** | Depot und Watchlist mit Kurs, Tagesbewegung, 90-Tage-Verlauf und Score. Suchfeld (`/`): tippe ein Symbol wie `MSFT` oder `SAP.DE`, um einen beliebigen Wert zu öffnen und auf die Watchlist zu setzen. `↑`/`↓` blättert durch die Liste. |
| **Mitte** | Kerzenchart mit SMA 20/50/200, EMA 20, Bollinger-Bändern, den nächsten Unterstützungen und Widerständen, Stop, Einstand, deinen Preis-Marken und Signal-Markern (GC/DC = Golden/Death Cross, Punkte = RSI-Extreme). Darunter Volumen, RSI 14 und MACD 12/26/9. Beim Depot: Wertverlauf gegen die Benchmark (beide auf denselben Startwert normiert) und die Positionstabelle. |
| **Rechts** | Score mit Zerlegung in Trend, Momentum, Volatilität und Chartmarken, die Begründung Punkt für Punkt, Marken mit Abstand zum Kurs, Position mit Stop und Risiko, die letzten Alerts. Beim Depot: Details zu den Kontrollleuchten, Performance, Sektoren, Risiko. |

Hell und dunkel folgen der Systemeinstellung und lassen sich im Menü umschalten. Auf dem Handy zeigt PortWatcher die Liste, ein Tippen öffnet die Detailansicht.

## Telegram einrichten (2 Minuten)

1. In Telegram **@BotFather** öffnen, `/newbot` senden und den Token in `.env` als `TELEGRAM_BOT_TOKEN` eintragen.
2. Deinem neuen Bot eine beliebige Nachricht schicken.
3. `docker compose run --rm worker python -m portwatcher telegram-chat-id` ausführen und die ausgegebene Zeile in `.env` übernehmen.
4. `docker compose up -d`, dann im Cockpit **⋯ → Telegram testen**.

Ohne Token erscheinen die Alerts nur im Cockpit (Glocke) und im Log.

## Depot aus flatex importieren

In flatex unter **Depot → Depotbestand** exportieren (CSV oder Excel) und im Cockpit über **⋯ → Depotbestand importieren** hochladen. Das Cockpit zeigt die erkannten Positionen und das jeweilige Yahoo-Symbol. Ein falsches oder fehlendes Symbol korrigierst du direkt in der Tabelle.

Alternativ per Kommandozeile: `python -m portwatcher import-flatex export.csv`

Was der Parser kann:
- Er findet die Kopfzeile über die Spalte **ISIN** und erkennt Spalten über Synonyme (Stück/Nominale, Bestand, Einstandskurs, Einstandswert …).
- Er versteht deutsches Zahlenformat und „1.234,56 EUR“.
- Er liest CSV in UTF-8 und Windows-1252, XLS, XLSX und als .xls getarntes HTML.
- Doppelte ISINs (z.B. verschiedene Lagerstellen) fasst er zusammen und gewichtet den Einstand nach Stück.
- Fehlt der Einstandskurs, rechnet er ihn aus Einstandswert ÷ Stück.

**ISIN → Symbol:** Das Tool sucht über Yahoo und nimmt die Heimatbörse laut ISIN-Land: US → NASDAQ/NYSE, DE → Xetra (`.DE`), AT → Wien (`.VI`), IE/LU-ETFs → Xetra. Analysiert wird also auf dem liquidesten Markt, bewertet in EUR. Dauerhafte Korrekturen gehören in `config/portfolio.yaml`:

```yaml
overrides:
  - isin: DE0007164600
    ticker: SAP.DE
```

Der Import ersetzt nur die zuvor importierten Positionen. Manuelle Positionen in `config/portfolio.yaml` bleiben erhalten.

> Der Parser wurde mit nachgebauten flatex-Exporten getestet, nicht mit einem echten. Falls deine Datei andere Spalten hat, zeigt der Import die erkannte Zuordnung an.

## Konfiguration

| Datei | Inhalt |
|---|---|
| `config/config.yaml` | Prüfintervall, Report-Zeit, Benchmark, Indikator-Parameter, Score-Gewichte, alle Alert-Regeln |
| `config/watchlist.yaml` | Beobachtete Werte, Preis-Marken, Alert-Overrides pro Aktie |
| `config/portfolio.yaml` | Manuelle Positionen, Stops/Marken/Overrides für importierte Positionen |
| `.env` | Telegram-Token, Chat-ID, Datenquelle |

Änderungen greifen beim nächsten Prüflauf und beim nächsten Laden des Cockpits. Ein Neustart ist nicht nötig.

### Alerts (alle global und pro Aktie konfigurierbar)

| Regel | Auslöser | Wiederholung |
|---|---|---|
| `daily_move` | Bewegung ggü. Vortagesschluss ≥ Schwelle (Default 3 %, Depot gesamt 1,5 %) | erneut bei 2×, 3× der Schwelle |
| `price_levels` | Kurs kreuzt deine Marke (`below`/`above`) | einmal pro Kreuzung |
| `technical_signals` | Golden/Death Cross, Kurs über/unter SMA 200, RSI über 70/unter 30, MACD-Kreuzung, Ausbruch über Widerstand/Bruch der Unterstützung, Bollinger-Ausbruch | einmal pro Tag |
| `score_change` | Watchlist: Score steigt auf ≥ 4 („Einstieg prüfen“); Depot: Score fällt auf ≤ 2 („Ausstieg prüfen“) | einmal pro Tag |
| `stops` | Kurs unter Stop bzw. weniger als 2 % darüber | einmal pro Kreuzung |
| `portfolio` | Drawdown > 10 % vom 52W-Hoch, Position > 20 % (breite ETFs ausgenommen), Sektor > 40 % | einmal pro Kreuzung |

Beispiel für einen Override pro Aktie:

```yaml
- ticker: NVDA
  levels:
    - {below: 160, note: "Kaufzone"}
  alerts:
    daily_move: {threshold_pct: 5}
    technical_signals: {signals: [golden_cross, death_cross, breakout_resistance]}
```

Mehrere Alerts eines Laufs kommen gebündelt in **einer** Telegram-Nachricht. Signale während der Handelszeit sind als „Intraday“ markiert, weil sie sich erst mit dem Schlusskurs bestätigen.

### Stop-Typen

| Typ | Berechnung |
|---|---|
| `{type: atr, multiple: 3}` | **Default.** Chandelier-Exit: 22-Tage-Hoch − 3 × ATR(14), steigt nur |
| `{type: trailing_percent, value: 12}` | 12 % unter dem höchsten Schluss seit Tracking-Beginn, steigt nur |
| `{type: percent, value: 10}` | 10 % unter Einstand (in EUR gerechnet) |
| `{type: fixed, price: 95}` | fester Kurs in Handelswährung |
| `{type: none}` | kein Stop |

## Score 1–5

Vier Kategorien liefern je einen Teilwert zwischen −1 und +1:

- **Trend (35 %):** Kurs vs. SMA 200 und SMA 50, SMA 50 vs. SMA 200, Steigung der 50-Tage-Linie
- **Momentum (25 %):** RSI-Zonen (über 70 überkauft, unter 30 überverkauft), MACD vs. Signallinie und Histogramm-Richtung
- **Volatilität (15 %):** Lage in den Bollinger-Bändern, ATR im Vergleich zum Jahresmedian, Squeeze-Hinweis
- **Chartmarken (25 %):** Abstand zu Unterstützung und Widerstand (aus geclusterten Swing-Hochs/-Tiefs), Chance/Risiko-Verhältnis, Ausbruch oder Bruch

Der gewichtete Mittelwert wird über Schwellen auf 1–5 abgebildet. Gewichte und Schwellen stellst du in `config.yaml` ein.

| Score | Depot | Watchlist |
|---|---|---|
| 1 | Ausstieg/Absicherung prüfen | kein Einstieg |
| 2 | Stop prüfen | kein Einstieg |
| 3 | Halten | abwarten |
| 4 | Halten | Einstieg prüfen |
| 5 | Halten, Aufstocken möglich | Einstieg prüfen (starkes Setup) |

Die Indikatoren sind gegen Referenzwerte getestet: RSI und ATR nach Wilder entsprechen TA-Lib, MACD und Bollinger sind identisch zur `ta`-Bibliothek.

## Kommandozeile

```
python -m portwatcher web                 # Cockpit
python -m portwatcher worker              # Hintergrunddienst
python -m portwatcher run --all           # einmaliger Prüflauf (auch geschlossene Börsen)
python -m portwatcher report --no-send    # Tagesreport anzeigen
python -m portwatcher import-flatex FILE  # Depotbestand importieren
python -m portwatcher resolve ISIN        # Symbol-Kandidaten einer ISIN
python -m portwatcher telegram-test
python -m portwatcher telegram-chat-id
```

## Architektur

```
portwatcher/
  data/providers.py    yfinance + Demo (austauschbar: history/meta/search_isin)
  data/market.py       Kurs-Cache in SQLite (1x täglich volle Historie, sonst 5 Tage), FX nach EUR
  data/sessions.py     Handelszeiten US/EU/LSE/SIX
  analysis/            Indikatoren, Unterstützung/Widerstand, Signale, Score
  portfolio/           flatex-Parser, ISIN-Resolver, Depotmodell, Stops, Depot-Zustand
  alerts/              Regel-Engine (Dedupe per Tagesschlüssel/Kreuzungszustand), Telegram
  app.py               Prüflauf + Tagesreport
  worker.py            APScheduler: Intervall + Cron
  web.py               FastAPI: JSON-API (/api/*, Doku unter /api/docs) + Cockpit
  static/              Cockpit: HTML/CSS/JS ohne Build-Schritt, TradingView Lightweight Charts
data/                  SQLite, Import, ISIN-Cache (Volume)
```

Worker und Cockpit teilen sich die SQLite-Datei (WAL-Modus). Das Cockpit liest den Stand, den der Worker geschrieben hat, und aktualisiert sich jede Minute.

## Bekannte Grenzen

- **yfinance** ist eine inoffizielle Schnittstelle: Kurse kommen ca. 15 Min. verzögert, Yahoo kann Abrufe drosseln. Der Cache hält die Anfragen gering. Die Datenquelle ist austauschbar.
- **Feiertage** werden nicht explizit berücksichtigt. An solchen Tagen kommen einfach keine neuen Kurse.
- **Depotverlauf** wird mit den heutigen Stückzahlen zurückgerechnet. Käufe und Verkäufe der Vergangenheit fließen nicht ein, dafür bräuchte es den Import der Depotumsätze.
- **Volumenbestätigung** von Ausbrüchen ist während des Handels unzuverlässig, weil das Tagesvolumen noch nicht vollständig ist.
- Das Cockpit hat **keine Anmeldung**. Es ist deshalb nur auf `127.0.0.1` erreichbar. Wer es ins Netz stellen will, braucht davor einen Reverse-Proxy mit Login.

## Tests

```bash
pip install pytest httpx && python -m pytest tests
```

## Lizenzen

Charts: [TradingView Lightweight Charts™](https://www.tradingview.com/lightweight-charts/) (Apache 2.0, Copyright TradingView, Inc.). Schrift: Barlow Semi Condensed (SIL Open Font License). Beide liegen mit Lizenztext unter `portwatcher/static/`.
