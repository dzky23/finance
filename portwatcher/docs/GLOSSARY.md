# Glossar · Glossary

[README (English)](../README.md) · [README (Deutsch)](../README.de.md)

Die Begriffe, die PortWatcher in Oberfläche, Alerts, Tagesreport und Doku verwendet – auf Deutsch und
Englisch. Wer Texte ändert oder ergänzt, hält sich an diese Tabelle; die Texte selbst stehen in
`portwatcher/i18n.py` (Server) und `portwatcher/static/i18n.js` (Cockpit).

The terms PortWatcher uses in the interface, alerts, daily report and docs, in German and English.
Anyone changing or adding texts sticks to this table; the texts themselves live in
`portwatcher/i18n.py` (server) and `portwatcher/static/i18n.js` (cockpit).

## Depot und Werte · Portfolio and holdings

| Deutsch | English | Bedeutung · Meaning |
|---|---|---|
| Depot | Portfolio | alle Positionen, die du hältst · all positions you hold |
| Depot gesamt | Whole portfolio | Eintrag oben in der Liste, öffnet die Depotansicht · first list entry, opens the portfolio view |
| Watchlist | Watchlist | beobachtete Werte ohne Position · holdings you watch without owning them |
| Wert | Holding | eine Aktie oder ein ETF in Liste oder Tabelle · a stock or ETF in a list or table |
| Position | Position | ein Wert im Depot mit Stückzahl und Einstand · a holding in the portfolio, with quantity and cost |
| Depotbestand | Holdings export | der flatex-Export *Depot → Depotbestand* · the flatex export *Depot → Depotbestand* |
| Depot importieren | Import portfolio | Menüpunkt und Dialog für den Import · menu item and dialog for the import |
| Bestandsliste | Holdings list | Export mit Stück und Einstand je Wert · export with quantity and cost per holding |
| Buchungen | Transactions | Käufe, Verkäufe, Sparpläne, Splits – zu Positionen zusammengerechnet · buys, sells, savings plans, splits – added up into positions |
| Spaltenzuordnung | Column mapping | welche Spalte welches Feld ist; gemerkt je Dateiaufbau · which column is which field; remembered per layout |
| Im Cockpit angelegt | Added in the cockpit | Depot für Positionen von Hand · portfolio for positions added by hand |
| Gleitender Durchschnitt | Moving average | Einstand aus Buchungen, wie auf österreichischen Depotauszügen · cost from transactions, as on Austrian statements |
| Symbol | Symbol | Yahoo-Kürzel wie `SAP.DE` · Yahoo ticker such as `SAP.DE` |
| Stück | Quantity (Qty) | Anzahl der Anteile · number of shares |
| Einstand, Einstandskurs | Cost, cost price | durchschnittlicher Kaufkurs · average purchase price |
| Kurs | Price | letzter Kurs, ca. 15 Minuten verzögert · last price, about 15 minutes delayed |
| Kurswert | Market value | Stück × Kurs, in EUR · quantity × price, in EUR |
| Depotwert | Portfolio value | Summe der Kurswerte · sum of the market values |
| Gewinn/Verlust | Gain/loss | Kurswert − Einstand · market value − cost |
| Seit Einstand | Since purchase | Gewinn/Verlust seit dem Kauf · gain/loss since purchase |
| Gewicht | Weight | Anteil am Depotwert · share of the portfolio value |
| Tagesbewegung | Daily move | Veränderung gegenüber dem Vortagesschluss · change against the previous close |
| Vergleichsindex | Benchmark | im Cockpit wählbar, Standard MSCI World · selectable in the cockpit, MSCI World by default |
| Kursindex | Price index | ohne Dividenden, z. B. S&P 500, ATX · without dividends, e.g. S&P 500, ATX |
| Performanceindex | Total return index | mit Dividenden, z. B. DAX · dividends included, e.g. DAX |
| thesaurierender ETF | Accumulating ETF | legt Dividenden wieder an – der faire Vergleich · reinvests dividends – the fair comparison |
| Sektor | Sector | Branche laut Yahoo · industry sector according to Yahoo |

## Zustand und Risiko · State and risk

| Deutsch | English | Bedeutung · Meaning |
|---|---|---|
| Kontrollleuchten | Status lights | fünf Anzeigen für den Zustand des Depots · five indicators for the state of the portfolio |
| Drawdown | Drawdown | Abstand zum 52-Wochen-Hoch · distance to the 52-week high |
| Klumpen, Klumpenrisiko | Concentration | Position oder Sektor über der Gewichtungsgrenze · position or sector above its weight limit |
| Grenze | Limit | konfigurierte Schwelle, z. B. 20 % je Position · configured threshold, e.g. 20 % per position |
| Stop | Stop | Kurs, bei dem du aussteigen willst; Standard: Chandelier (ATR) · price at which you want out; default: Chandelier (ATR) |
| Abstand bis Stop (Bis Stop) | Distance to stop (To stop) | wie weit der Kurs über dem Stop liegt · how far the price is above the stop |
| Risiko bis Stop(s) | Risk to stop(s) | Verlust, wenn der Kurs bis zum Stop fällt · loss if the price falls to the stop |
| Größter Rückgang | Largest drawdown | tiefster Einbruch vom Hoch in 12 Monaten · deepest fall from a high within 12 months |
| Prozentpunkte (Pp.) | Percentage points (pp) | Differenz zweier Prozentwerte · difference between two percentages |

## Analyse · Analysis

| Deutsch | English | Bedeutung · Meaning |
|---|---|---|
| Score | Score | Gesamturteil 1–5 · overall rating 1–5 |
| Einschätzung | Assessment | Score mit Bezeichnung und Empfehlung · score with label and advice |
| Zusammensetzung | Breakdown | Teilwerte −1 bis +1 je Kategorie · readings from −1 to +1 per category |
| Begründung | Reasons | die Messwerte hinter dem Score · the readings behind the score |
| Trend · Momentum · Volatilität · Chartmarken | Trend · Momentum · Volatility · Chart levels | die vier Score-Kategorien · the four score categories |
| Marken | Levels | Kursmarken im Inspektor: Widerstand, Unterstützung, 52-Wochen-Hoch/-Tief … · price levels in the inspector |
| Preismarke, deine Marke | Price level, your level | selbst gesetzte Marke `below`/`above` · a level you set yourself |
| Unterstützung | Support | Kursbereich, an dem der Kurs mehrfach nach oben drehte · price zone where the price turned up repeatedly |
| Widerstand | Resistance | Kursbereich, an dem der Kurs mehrfach nach unten drehte · price zone where the price turned down repeatedly |
| Ausbruch über den Widerstand | Breakout above resistance | Schluss über einem Widerstand · close above a resistance |
| Bruch der Unterstützung | Break of support | Schluss unter einer Unterstützung · close below a support |
| Volumenbestätigung | Volume confirmation | Volumen über dem Durchschnitt beim Ausbruch · above-average volume on a breakout |
| 200-Tage-Linie, 50-Tage-Linie | 200-day line, 50-day line | gleitende Durchschnitte SMA 200, SMA 50 · simple moving averages |
| Golden Cross · Death Cross | Golden cross · Death cross | SMA 50 kreuzt SMA 200 nach oben · nach unten · SMA 50 crosses above · below SMA 200 |
| Signallinie | Signal line | 9-Tage-EMA des MACD · 9-day EMA of the MACD |
| überkauft · überverkauft | overbought · oversold | RSI über 70 · unter 30 · RSI above 70 · below 30 |
| Bollinger-Bänder, Squeeze | Bollinger bands, squeeze | Volatilitätsband; Squeeze = sehr enge Bänder · volatility band; squeeze = very tight bands |
| Chance/Risiko | Reward/risk | Abstand zum Widerstand ÷ Abstand zur Unterstützung · distance to resistance ÷ distance to support |
| Intraday | Intraday | im laufenden Handel, bestätigt sich erst mit dem Schlusskurs · during the session, confirmed only by the close |

## Empfehlungen · Advice

| Score | Bezeichnung · Label | Im Depot · In the portfolio | Watchlist |
|---|---|---|---|
| 1 | Deutlich negativ · Strongly negative | Ausstieg oder Absicherung prüfen · Consider exit or hedge | Kein Einstieg · No entry |
| 2 | Negativ · Negative | Stop prüfen, Position beobachten · Check the stop, watch the position | Kein Einstieg · No entry |
| 3 | Neutral · Neutral | Halten · Hold | Abwarten · Wait |
| 4 | Positiv · Positive | Halten · Hold | Einstieg prüfen · Consider entry |
| 5 | Deutlich positiv · Strongly positive | Halten, Aufstocken möglich · Hold, adding possible | Einstieg prüfen (starkes Setup) · Consider entry (strong setup) |

## Alerts und Bedienung · Alerts and controls

| Deutsch | English | Bedeutung · Meaning |
|---|---|---|
| Alert | Alert | Meldung einer Regel, im Cockpit und per Telegram · a rule's message, in the cockpit and via Telegram |
| Dringend · Warnung · Info | Urgent · Warning · Info | Stufen eines Alerts · alert severities |
| Tagesreport | Daily report | Zusammenfassung am Abend per Telegram · evening summary via Telegram |
| Jetzt prüfen | Check now | einen Prüflauf sofort starten · start a check right away |
| Kurse aktualisieren | Update prices | Kurse neu laden, ohne Alerts · reload prices, no alerts |
| Darstellung: System · Hell · Dunkel | Appearance: System · Light · Dark | Farbschema · colour scheme |
| Sprache | Language | Sprache des Cockpits · language of the cockpit |
| Einstellungen | Settings | Telegram, Alerts, Schwellen, Vergleichsindex, Depots · Telegram, alerts, thresholds, benchmark, portfolios |
| Schwelle | Threshold | Wert, ab dem ein Alert kommt · value at which an alert fires |
| Symbol neben der Uhr | Tray icon | beim Programm ohne Installation; unter macOS in der Menüleiste · in the app without installation; on macOS in the menu bar |
| Beim Anmelden starten | Start at login | Programm startet mit dem Rechner · the app starts with the computer |
| PortWatcher beenden | Quit PortWatcher | Programm und Hintergrundprüfung stoppen · stops the app and the background checks |
| Demo-Daten | Demo data | synthetische Kurse ohne Internet · synthetic prices, offline |
| Stand | As of | Zeitpunkt der Daten · time of the data |
| Seit Jahresbeginn | Year to date | Zeitraum ab 1. Jänner · period since 1 January |

## Schreibweisen · Formats

| | Deutsch | English |
|---|---|---|
| Zahl · Number | `1.234,56` | `1,234.56` |
| Prozent · Percent | `+3,2 %` | `+3.2%` |
| Betrag · Amount | `12.345 €`, `+130 €` | `€12,345`, `+€130` |
| Minus · Minus sign | `−` (U+2212) | `−` (U+2212) |
| Datum · Date | `11.12.2026` | `11 Dec 2026` |
| Monate im Chart · Chart months | Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez | Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec |

Firmennamen, Symbole, ISINs, Indikatornamen (SMA, EMA, RSI, MACD, ATR) und die Schlüssel in den
YAML-Dateien bleiben in beiden Sprachen gleich.

Company names, symbols, ISINs, indicator names (SMA, EMA, RSI, MACD, ATR) and the keys in the YAML
files stay the same in both languages.
