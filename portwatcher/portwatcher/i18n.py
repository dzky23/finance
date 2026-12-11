"""Texte auf Deutsch und Englisch.

Der Kern speichert nur Schlüssel und Zahlen (z.B. {"key": "r.trend.above_sma200",
"params": {"d": 7.0}}); formuliert wird erst bei der Ausgabe in der gewünschten
Sprache. Platzhalter mit Format:

  {d:pct}   +3,2 %     vorzeichenbehaftet, 1 Nachkommastelle     {d:pct2}  2 Stellen
  {d:pct1u} 3,2 %      ohne Vorzeichen                           {d:pct0u} 3 %
  {v:num}   1.234,56   {v:num1} 1 Stelle   {v:num0} ganzzahlig    {v:num_g} 2,5 / 12
  {p:price} Kurs mit passender Stellenzahl
  {v:eur}   12.345 €   {v:eurs} +130 €
  {s:sector} Sektorname aus Yahoo, übersetzt

Begriffe sind in docs/GLOSSARY.md festgelegt; beide Sprachen nutzen sie gleich.
"""
from __future__ import annotations

import string

from . import fmt

LANGS = ("de", "en")
DEFAULT_LANG = "de"

C: dict[str, tuple[str, str]] = {
    # ------------------------------------------------------------ Score
    "score.1": ("Deutlich negativ", "Strongly negative"),
    "score.2": ("Negativ", "Negative"),
    "score.3": ("Neutral", "Neutral"),
    "score.4": ("Positiv", "Positive"),
    "score.5": ("Deutlich positiv", "Strongly positive"),
    "cat.trend": ("Trend", "Trend"),
    "cat.momentum": ("Momentum", "Momentum"),
    "cat.volatility": ("Volatilität", "Volatility"),
    "cat.levels": ("Chartmarken", "Chart levels"),
    "cat.events": ("Heute", "Today"),
    "advice.portfolio.1": ("Ausstieg oder Absicherung prüfen", "Consider exit or hedge"),
    "advice.portfolio.2": ("Stop prüfen, Position beobachten", "Check the stop, watch the position"),
    "advice.portfolio.3": ("Halten", "Hold"),
    "advice.portfolio.4": ("Halten", "Hold"),
    "advice.portfolio.5": ("Halten, Aufstocken möglich", "Hold, adding possible"),
    "advice.watchlist.1": ("Kein Einstieg", "No entry"),
    "advice.watchlist.2": ("Kein Einstieg", "No entry"),
    "advice.watchlist.3": ("Abwarten", "Wait"),
    "advice.watchlist.4": ("Einstieg prüfen", "Consider entry"),
    "advice.watchlist.5": ("Einstieg prüfen (starkes Setup)", "Consider entry (strong setup)"),

    # ------------------------------------------------------------ Gründe: Trend
    "r.trend.above_sma200": ("Kurs über der 200-Tage-Linie ({d:pct})", "Price above the 200-day line ({d:pct})"),
    "r.trend.below_sma200": ("Kurs unter der 200-Tage-Linie ({d:pct})", "Price below the 200-day line ({d:pct})"),
    "r.trend.sma50_over_sma200": ("SMA 50 über SMA 200 – übergeordneter Aufwärtstrend", "SMA 50 above SMA 200 – primary uptrend"),
    "r.trend.sma50_under_sma200": ("SMA 50 unter SMA 200 – übergeordneter Abwärtstrend", "SMA 50 below SMA 200 – primary downtrend"),
    "r.trend.above_sma50": ("Kurs über der 50-Tage-Linie ({d:pct})", "Price above the 50-day line ({d:pct})"),
    "r.trend.below_sma50": ("Kurs unter der 50-Tage-Linie ({d:pct})", "Price below the 50-day line ({d:pct})"),
    "r.trend.sma50_rising": ("50-Tage-Linie steigt ({d:pct} in 10 Tagen)", "50-day line rising ({d:pct} in 10 days)"),
    "r.trend.sma50_falling": ("50-Tage-Linie fällt ({d:pct} in 10 Tagen)", "50-day line falling ({d:pct} in 10 days)"),
    # Momentum
    "r.mom.rsi_overbought": ("RSI {v:num0} – überkauft, Rücksetzer möglich", "RSI {v:num0} – overbought, pullback possible"),
    "r.mom.rsi_oversold": ("RSI {v:num0} – überverkauft, Gegenbewegung möglich", "RSI {v:num0} – oversold, rebound possible"),
    "r.mom.rsi_strong": ("RSI {v:num0} – positives Momentum", "RSI {v:num0} – positive momentum"),
    "r.mom.rsi_weak": ("RSI {v:num0} – schwaches Momentum", "RSI {v:num0} – weak momentum"),
    "r.mom.rsi_neutral": ("RSI {v:num0} – neutral", "RSI {v:num0} – neutral"),
    "r.mom.macd_above_growing": ("MACD über der Signallinie, Histogramm wächst", "MACD above its signal line, histogram growing"),
    "r.mom.macd_above_shrinking": ("MACD über der Signallinie, Histogramm schrumpft", "MACD above its signal line, histogram shrinking"),
    "r.mom.macd_below_growing": ("MACD unter der Signallinie, Histogramm wächst", "MACD below its signal line, histogram growing"),
    "r.mom.macd_below_shrinking": ("MACD unter der Signallinie, Histogramm schrumpft", "MACD below its signal line, histogram shrinking"),
    # Volatilität
    "r.vol.above_upper": ("Kurs über dem oberen Bollinger-Band – kurzfristig überdehnt",
                          "Price above the upper Bollinger band – stretched short-term"),
    "r.vol.below_lower": ("Kurs unter dem unteren Bollinger-Band – kurzfristig nach unten überdehnt",
                          "Price below the lower Bollinger band – stretched to the downside"),
    "r.vol.near_upper": ("Kurs nahe dem oberen Bollinger-Band", "Price near the upper Bollinger band"),
    "r.vol.near_lower": ("Kurs nahe dem unteren Bollinger-Band", "Price near the lower Bollinger band"),
    "r.vol.high": ("Volatilität erhöht: ATR {atr:pct1u}, {rel:num1}× so hoch wie üblich",
                   "Volatility elevated: ATR {atr:pct1u}, {rel:num1}× the usual level"),
    "r.vol.low": ("Volatilität niedrig: ATR {atr:pct1u}", "Volatility low: ATR {atr:pct1u}"),
    "r.vol.squeeze": ("Bollinger-Squeeze: Bänder sehr eng, größere Bewegung wahrscheinlich",
                      "Bollinger squeeze: bands very tight, a bigger move is likely"),
    # Chartmarken
    "r.lv.breakout": ("Ausbruch über einen Widerstand", "Breakout above a resistance"),
    "r.lv.breakdown": ("Unterstützung gebrochen", "Support broken"),
    "r.lv.no_resistance": ("Kein Widerstand im Rückblick – Kurs nahe dem Jahreshoch",
                           "No resistance in the lookback – price near its yearly high"),
    "r.lv.no_support": ("Keine Unterstützung darunter – Kurs nahe dem Jahrestief",
                        "No support below – price near its yearly low"),
    "r.lv.near_support": ("Nahe der Unterstützung {p:price} ({d:pct1u} darüber)", "Close to support {p:price} ({d:pct1u} above it)"),
    "r.lv.near_resistance": ("Nahe dem Widerstand {p:price} ({d:pct1u} darunter)", "Close to resistance {p:price} ({d:pct1u} below it)"),
    "r.lv.between": ("Zwischen Unterstützung {s:price} und Widerstand {r:price}", "Between support {s:price} and resistance {r:price}"),
    "r.lv.good_rr": ("Chance/Risiko bis Widerstand und Unterstützung ≈ {x:num1} : 1",
                     "Reward/risk to resistance and support ≈ {x:num1} : 1"),
    "r.lv.poor_rr": ("Chance/Risiko ungünstig ≈ {x:num1} : 1", "Reward/risk unfavourable ≈ {x:num1} : 1"),

    # ------------------------------------------------------------ Signale
    "sig.golden_cross": ("Golden Cross: SMA 50 kreuzt SMA 200 nach oben", "Golden cross: SMA 50 crosses above SMA 200"),
    "sig.death_cross": ("Death Cross: SMA 50 kreuzt SMA 200 nach unten", "Death cross: SMA 50 crosses below SMA 200"),
    "sig.sma200_cross_up": ("Kurs steigt über die 200-Tage-Linie", "Price rises above the 200-day line"),
    "sig.sma200_cross_down": ("Kurs fällt unter die 200-Tage-Linie", "Price falls below the 200-day line"),
    "sig.rsi_overbought": ("RSI steigt über {ob:num0} – überkauft", "RSI rises above {ob:num0} – overbought"),
    "sig.rsi_oversold": ("RSI fällt unter {os:num0} – überverkauft", "RSI falls below {os:num0} – oversold"),
    "sig.macd_cross_up": ("MACD kreuzt die Signallinie nach oben", "MACD crosses above its signal line"),
    "sig.macd_cross_down": ("MACD kreuzt die Signallinie nach unten", "MACD crosses below its signal line"),
    "sig.bollinger_upper": ("Schluss über dem oberen Bollinger-Band", "Close above the upper Bollinger band"),
    "sig.bollinger_lower": ("Schluss unter dem unteren Bollinger-Band", "Close below the lower Bollinger band"),
    "sig.breakout_resistance": ("Ausbruch über den Widerstand {level:price}", "Breakout above resistance {level:price}"),
    "sig.breakdown_support": ("Bruch der Unterstützung {level:price}", "Break of support {level:price}"),
    "sig.vol_confirmed": ("mit Volumenbestätigung", "confirmed by volume"),
    "sig.vol_unconfirmed": ("ohne Volumenbestätigung – im laufenden Handel normal",
                            "not confirmed by volume yet – normal during the session"),

    # ------------------------------------------------------------ Stops
    "stop.none": ("kein Stop", "no stop"),
    "stop.fixed": ("fester Stop bei {p:price}", "fixed stop at {p:price}"),
    "stop.percent_nocost": ("Ein Prozent-Stop braucht einen Einstandskurs", "A percent stop needs a cost price"),
    "stop.percent": ("{v:num_g} % unter dem Einstand", "{v:num_g}% below cost"),
    "stop.trailing": ("{v:num_g} % unter dem Hoch von {h:price}", "{v:num_g}% below the high of {h:price}"),
    "stop.atr": ("Chandelier: 22-Tage-Hoch − {k:num_g} × ATR 14", "Chandelier: 22-day high − {k:num_g} × ATR 14"),
    "stop.unknown": ("unbekannter Stop-Typ „{kind}“", "unknown stop type “{kind}”"),

    # ------------------------------------------------------------ Depot-Hinweise
    "h.drawdown_warn": ("Das Depot liegt {d:pct1u} unter dem 52-Wochen-Hoch (Grenze {lim:num_g} %).",
                        "The portfolio is {d:pct1u} below its 52-week high (limit {lim:num_g}%)."),
    "h.drawdown_info": ("Das Depot liegt {d:pct1u} unter dem 52-Wochen-Hoch.",
                        "The portfolio is {d:pct1u} below its 52-week high."),
    "h.underperformance": ("3 Monate: Depot {p:pct}, {bm} {b:pct} – deutlich schwächer.",
                           "3 months: portfolio {p:pct}, {bm} {b:pct} – clearly behind."),
    "h.position_weight": ("{name} macht {w:pct0u} des Depots aus (Grenze {lim:num_g} %).",
                          "{name} makes up {w:pct0u} of the portfolio (limit {lim:num_g}%)."),
    "h.sector_weight": ("Sektor {sector:sector}: {w:pct0u} des Depots (Grenze {lim:num_g} %).",
                        "Sector {sector:sector}: {w:pct0u} of the portfolio (limit {lim:num_g}%)."),
    "h.below_sma200": ("{n} von {total} Positionen unter der 200-Tage-Linie.", "{n} of {total} positions below the 200-day line."),
    "h.weak_score": ("Score 1 oder 2 – Ausstieg oder Stop prüfen.", "Score 1 or 2 – check exit or stop."),
    "h.stop_hit": ("{t} notiert unter dem Stop ({p:price} {ccy}).", "{t} trades below its stop ({p:price} {ccy})."),
    "h.stop_near": ("{t} notiert nur {d:pct1u} über dem Stop ({p:price} {ccy}).",
                    "{t} trades only {d:pct1u} above its stop ({p:price} {ccy})."),
    "h.risk": ("Risiko bis zu den Stops: {r:eur} ({s:pct1u} des Depots).", "Risk to the stops: {r:eur} ({s:pct1u} of the portfolio)."),
    "h.no_stop": ("Positionen ohne Stop.", "Positions without a stop."),
    "h.ok": ("Keine Warnungen – das Depot ist innerhalb aller Grenzen.", "No warnings – the portfolio is within all limits."),
    "lamp.drawdown": ("Drawdown", "Drawdown"),
    "lamp.concentration": ("Klumpen", "Concentration"),
    "lamp.trend": ("Trend", "Trend"),
    "lamp.score": ("Score", "Score"),
    "lamp.stop": ("Stops", "Stops"),
    "perf.1M": ("1 Monat", "1 month"),
    "perf.3M": ("3 Monate", "3 months"),
    "perf.YTD": ("Seit Jahresbeginn", "Year to date"),
    "perf.1J": ("1 Jahr", "1 year"),

    # ------------------------------------------------------------ Sektoren (Yahoo liefert Englisch)
    "sector.Technology": ("Technologie", "Technology"),
    "sector.Financial Services": ("Finanzdienstleistungen", "Financial services"),
    "sector.Healthcare": ("Gesundheit", "Healthcare"),
    "sector.Consumer Cyclical": ("Zyklischer Konsum", "Consumer cyclical"),
    "sector.Consumer Defensive": ("Basiskonsum", "Consumer defensive"),
    "sector.Communication Services": ("Kommunikation", "Communication services"),
    "sector.Industrials": ("Industrie", "Industrials"),
    "sector.Basic Materials": ("Grundstoffe", "Basic materials"),
    "sector.Energy": ("Energie", "Energy"),
    "sector.Utilities": ("Versorger", "Utilities"),
    "sector.Real Estate": ("Immobilien", "Real estate"),
    "sector.ETF": ("ETF", "ETF"),
    "sector.Unknown": ("Unbekannt", "Unknown"),

    # ------------------------------------------------------------ Alerts (Telegram + Verlauf)
    "a.ctx": ("Kurs {p:price} {ccy} · Tag {d:pct} · Score {s}/5 – {advice}",
              "Price {p:price} {ccy} · day {d:pct} · score {s}/5 – {advice}"),
    "a.intraday": ("Intraday – bestätigt sich erst mit dem Schlusskurs", "Intraday – confirmed only by the close"),
    "a.move.title": ("{head} {d:pct}", "{head} {d:pct}"),
    "a.move.msg": ("Bewegung gegenüber dem Vortagesschluss {prev:price} über der Schwelle von {th:num_g} %.",
                   "Move against the previous close {prev:price} beyond the {th:num_g}% threshold."),
    "a.level_below.title": ("{head} unter {p:price} {ccy}", "{head} below {p:price} {ccy}"),
    "a.level_above.title": ("{head} über {p:price} {ccy}", "{head} above {p:price} {ccy}"),
    "a.signal.title": ("{head}: {label}", "{head}: {label}"),
    "a.score_entry.title": ("{head}: Score {a} → {b} – Einstieg prüfen", "{head}: score {a} → {b} – consider entry"),
    "a.score_exit.title": ("{head}: Score {a} → {b} – Ausstieg oder Stop prüfen", "{head}: score {a} → {b} – check exit or stop"),
    "a.reasons": ("Gründe: {r}", "Reasons: {r}"),
    "a.stop_hit.title": ("{head} unter dem Stop {p:price} {ccy}", "{head} below its stop {p:price} {ccy}"),
    "a.stop_near.title": ("{head} nur {d:pct1u} über dem Stop", "{head} only {d:pct1u} above its stop"),
    "a.stop_near.msg": ("Stop {p:price} {ccy} ({desc}).", "Stop {p:price} {ccy} ({desc})."),
    "a.portfolio_move.title": ("Depot {d:pct} heute", "Portfolio {d:pct} today"),
    "a.portfolio_move.msg": ("{c:eurs} · Depotwert {v:eur}", "{c:eurs} · portfolio value {v:eur}"),
    "a.drawdown.title": ("Depot {d:pct1u} unter dem 52-Wochen-Hoch", "Portfolio {d:pct1u} below its 52-week high"),
    "a.drawdown.msg": ("Grenze von {lim:num_g} % überschritten. Die größten Verlierer prüfen.",
                       "Limit of {lim:num_g}% exceeded. Check the biggest losers."),
    "a.concentration.title": ("Klumpenrisiko: {name} macht {w:pct0u} des Depots aus", "Concentration: {name} makes up {w:pct0u} of the portfolio"),
    "a.concentration_sector.title": ("Klumpenrisiko: Sektor {sector:sector} bei {w:pct0u}", "Concentration: sector {sector:sector} at {w:pct0u}"),
    "a.limit": ("Grenze {lim:num_g} %.", "Limit {lim:num_g}%."),
    "a.telegram_test": ("✅ <b>PortWatcher</b> ist verbunden.", "✅ <b>PortWatcher</b> is connected."),

    # ------------------------------------------------------------ Tagesreport
    "rep.title": ("📊 PortWatcher Tagesreport – {date}", "📊 PortWatcher daily report – {date}"),
    "rep.portfolio": ("Depot", "Portfolio"),
    "rep.value": ("Wert {v:eur} · heute {c:eurs} ({d:pct2})", "Value {v:eur} · today {c:eurs} ({d:pct2})"),
    "rep.pnl": ("Seit Einstand {p:eurs} ({q:pct})", "Since purchase {p:eurs} ({q:pct})"),
    "rep.drawdown": ("Abstand zum 52-Wochen-Hoch {d:pct}", "Distance to the 52-week high {d:pct}"),
    "rep.perf": ("Performance: {items}", "Performance: {items}"),
    "rep.perf_item": ("{label} {p:pct}", "{label} {p:pct}"),
    "rep.perf_item_bm": ("{label} {p:pct} ({bm} {b:pct})", "{label} {p:pct} ({bm} {b:pct})"),
    # Vergleichsindex
    "bm.kind.etf": ("ETF in EUR, mit Dividenden", "ETF in EUR, dividends included"),
    "bm.kind.total": ("Performanceindex, mit Dividenden", "total return index, dividends included"),
    "bm.kind.price": ("Kursindex, ohne Dividenden", "price index, no dividends"),
    "bm.kind.custom": ("eigenes Symbol", "your own symbol"),
    "bm.label": ("{name} ({kind})", "{name} ({kind})"),
    "e.bench_no_prices": ("Für {t} gibt es keine Kurse – als Vergleichsindex nicht nutzbar.",
                          "There are no prices for {t}, so it can't be used as a benchmark."),
    "e.bench_unknown": ("Unbekannter Vergleichsindex.", "Unknown benchmark."),
    "e.settings_time": ("Uhrzeit bitte als HH:MM angeben, z. B. 22:30.", "Enter the time as HH:MM, e.g. 22:30."),
    "e.settings_unknown": ("Unbekannte Einstellung: {k}", "Unknown setting: {k}"),
    "e.settings_range": ("Wert bitte zwischen {lo:num_g} und {hi:num_g}.", "Enter a value between {lo:num_g} and {hi:num_g}."),
    "e.tg_token_format": ("Das sieht nicht wie ein Bot-Token aus. Es hat die Form 123456789:ABC…",
                          "That doesn't look like a bot token. It looks like 123456789:ABC…"),
    "e.tg_token_wrong": ("Telegram kennt dieses Token nicht. Bitte bei @BotFather kopieren.",
                         "Telegram doesn't know this token. Copy it again from @BotFather."),
    "e.tg_offline": ("Telegram ist gerade nicht erreichbar. Internetverbindung prüfen.",
                     "Telegram can't be reached right now. Check the internet connection."),
    "e.tg_no_token": ("Zuerst das Bot-Token eintragen.", "Enter the bot token first."),
    "tray.open": ("Cockpit öffnen", "Open cockpit"),
    "tray.check": ("Jetzt prüfen", "Check now"),
    "tray.autostart": ("Beim Anmelden starten", "Start at login"),
    "tray.quit": ("PortWatcher beenden", "Quit PortWatcher"),
    "tray.running": ("prüft im Hintergrund", "checking in the background"),
    "e.not_desktop": ("Nur im PortWatcher-Programm möglich.", "Only possible in the PortWatcher app."),
    "depot.cockpit": ("Im Cockpit angelegt", "Added in the cockpit"),
    "depot.config": ("config/portfolio.yaml", "config/portfolio.yaml"),
    "e.depot_unknown": ("Dieses Depot gibt es nicht (mehr).", "This portfolio doesn't exist (any more)."),
    "e.pos_exists": ("{t} steht schon unter „Im Cockpit angelegt“ – bitte dort bearbeiten.",
                     "{t} is already under “Added in the cockpit” – edit it there."),
    "e.pos_unknown": ("Diese Position gibt es nicht (mehr).", "This position doesn't exist (any more)."),
    "e.pos_currency": ("Währung bitte als Kürzel mit drei Buchstaben, z. B. EUR.", "Enter the currency as a three-letter code, e.g. EUR."),
    "e.tg_chat_format": ("Die Chat-ID ist eine Zahl, z. B. 123456789.", "The chat ID is a number, e.g. 123456789."),
    "rep.positions": ("Positionen (Tag · Score)", "Positions (day · score)"),
    "rep.stop_dist": (" · Stop {d:pct0u} entfernt", " · stop {d:pct0u} away"),
    "rep.hints": ("Hinweise", "Notices"),
    "rep.watchlist": ("Watchlist (Score)", "Watchlist (score)"),
    "rep.alerts_today": ("Alerts heute: {n}", "Alerts today: {n}"),
    "disclaimer": ("Technische Heuristik, keine Anlageberatung.", "Technical heuristics, not investment advice."),
    "alpha": ("Alpha für Tester – einige Module sind noch nicht getestet.",
              "Alpha for testers – some modules are not tested yet."),

    # ------------------------------------------------------------ Fehler der API
    "e.bad_ticker": ("„{raw}“ ist kein gültiges Symbol. Beispiele: NVDA, SAP.DE, VER.VI.",
                     "“{raw}” is not a valid symbol. Examples: NVDA, SAP.DE, VER.VI."),
    "e.no_data": ("Für {t} gibt es keine oder zu wenige Kursdaten. Stimmt das Symbol? "
                  "Europäische Börsen brauchen ein Suffix, z. B. SAP.DE oder VER.VI.",
                  "There is no or too little price data for {t}. Is the symbol right? "
                  "European exchanges need a suffix, e.g. SAP.DE or VER.VI."),
    "e.watch_no_prices": ("Keine Kurse für {t} gefunden. Europäische Börsen brauchen ein Suffix, "
                          "z. B. SAP.DE (Xetra) oder VER.VI (Wien).",
                          "No prices found for {t}. European exchanges need a suffix, "
                          "e.g. SAP.DE (Xetra) or VER.VI (Vienna)."),
    "e.watch_manual": ("{t} hat in config/watchlist.yaml eigene Marken oder Regeln. Bitte dort von Hand entfernen.",
                       "{t} has its own levels or rules in config/watchlist.yaml. Please remove it there by hand."),
    "e.upload_size": ("Die Datei ist größer als 5 MB. Ist es wirklich der Depotbestand?",
                      "The file is larger than 5 MB. Is it really the holdings export?"),
    "e.upload_type": ("Bitte eine CSV-, Excel- oder XML-Datei hochladen (Broker-Export oder Portfolio Performance).",
                      "Please upload a CSV, Excel or XML file (broker export or Portfolio Performance)."),
    "e.upload_read": ("Die Datei ließ sich nicht lesen: {err}", "The file could not be read: {err}"),
    "e.upload_invalid": ("Ungültiger Upload.", "Invalid upload."),
    "e.upload_gone": ("Der Upload ist nicht mehr vorhanden. Bitte die Datei noch einmal wählen.",
                      "The upload is no longer there. Please choose the file again."),

    # ------------------------------------------------------------ flatex-Import
    "imp.no_table": ("Die Datei enthält keine Tabelle.", "The file contains no table."),
    "imp.no_isin": ("Keine ISIN-Spalte gefunden. Gefundene Spalten: {cols}", "No ISIN column found. Columns found: {cols}"),
    "imp.no_quantity": ("Keine Stückzahl-Spalte gefunden. Gefundene Spalten: {cols}", "No quantity column found. Columns found: {cols}"),
    "imp.isin_from_column": ("ISIN aus der Spalte „{col}“ gelesen.", "ISIN read from the column “{col}”."),
    "imp.no_cost": ("Kein Einstandskurs oder Einstandswert gefunden – Gewinn/Verlust wird nicht berechnet.",
                    "No cost price or cost value found – gain/loss will not be calculated."),
    "imp.none": ("Keine Positionen erkannt – bitte die Spaltenzuordnung prüfen.",
                 "No positions recognised – please check the column mapping."),
    "imp.needs_mapping": ("Die Spalten wurden nicht eindeutig erkannt. Bitte einmal zuordnen.",
                          "The columns weren't recognised clearly. Please map them once."),
    "imp.pp_encrypted": ("Diese Portfolio-Performance-Datei ist verschlüsselt. In Portfolio Performance: Datei → "
                         "Speichern unter → XML, dann diese Datei hochladen.",
                         "This Portfolio Performance file is encrypted. In Portfolio Performance: File → Save as → "
                         "XML, then upload that file."),
    "imp.pp_binary": ("Diese Portfolio-Performance-Datei ist im Binärformat gespeichert. In Portfolio Performance: "
                      "Datei → Speichern unter → XML, dann diese Datei hochladen.",
                      "This Portfolio Performance file uses the binary format. In Portfolio Performance: File → "
                      "Save as → XML, then upload that file."),
    "imp.pp_xml": ("Die XML-Datei ist nicht lesbar: {err}", "The XML file can't be read: {err}"),
    "imp.from_transactions": ("{n} Käufe und Verkäufe zu Positionen zusammengerechnet; Dividenden und "
                              "Kontobuchungen zählen nicht.",
                              "{n} buys and sells added up into positions; dividends and cash bookings don't count."),
    "imp.from_pp": ("{n} Buchungen aus Portfolio Performance zusammengerechnet; alle Depots der Datei sind zusammengefasst.",
                    "{n} transactions from Portfolio Performance added up; all security accounts in the file are combined."),

    # ------------------------------------------------------------ Kommandozeile
    "cli.help": ("PortWatcher – Depot und Watchlist im Blick. Alpha für Tester: in Arbeit, einige Module sind noch "
                 "nicht getestet. Sprache: general.language oder PORTWATCHER_LANG.",
                 "PortWatcher – keeps an eye on your portfolio and watchlist. Alpha for testers: work in progress, "
                 "some modules are not tested yet. Language: general.language or PORTWATCHER_LANG."),
    "cli.h.intro": ("Startbild und Version", "Banner and version"),
    "cli.h.desktop": ("Alles in einem: Cockpit, Prüfung im Hintergrund, Symbol neben der Uhr",
                      "All in one: cockpit, background checks, tray icon"),
    "cli.h.web": ("Web-Oberfläche (Cockpit) starten", "Start the web interface (cockpit)"),
    "cli.h.worker": ("Hintergrunddienst: Prüfungen und Tagesreport", "Background service: checks and daily report"),
    "cli.h.run": ("Einmal prüfen", "Run one check"),
    "cli.h.all": ("auch Werte prüfen, deren Börse geschlossen ist", "also check holdings whose exchange is closed"),
    "cli.h.no_send": ("nichts an Telegram senden", "don't send anything to Telegram"),
    "cli.h.report": ("Tagesreport jetzt erzeugen", "Create the daily report now"),
    "cli.h.import": ("Depot importieren: Broker-Export (CSV/XLS/XLSX), Trade-Republic-Buchungen oder Portfolio-Performance-XML",
                     "Import a portfolio: broker export (CSV/XLS/XLSX), Trade Republic transactions or Portfolio Performance XML"),
    "cli.h.import_flatex": ("wie import (früherer Name)", "same as import (former name)"),
    "cli.h.depot": ("Name des Depots, z. B. flatex oder Trade Republic", "Name of the portfolio, e.g. flatex or Trade Republic"),
    "cli.map_in_cockpit": ("Die Zuordnung geht im Cockpit (⋯ → Depot importieren).",
                           "Map them in the cockpit (⋯ → Import portfolio)."),
    "cli.columns": ("Spalten:", "Columns:"),
    "cli.detected": ("Erkannt: {kind} · {broker}", "Detected: {kind} · {broker}"),
    "imp.kind.holdings": ("Bestandsliste", "holdings list"),
    "imp.kind.transactions": ("Buchungen", "transactions"),
    "imp.kind.pp": ("Portfolio-Performance-Datei", "Portfolio Performance file"),
    "cli.h.resolve": ("Symbol-Kandidaten zu einer ISIN anzeigen", "Show symbol candidates for an ISIN"),
    "cli.h.tg_test": ("Testnachricht an Telegram senden", "Send a test message to Telegram"),
    "cli.h.tg_chat": ("Chat-ID ermitteln (vorher dem Bot schreiben)", "Find your chat ID (message the bot first)"),
    "cli.mapping": ("Spaltenzuordnung:", "Column mapping:"),
    "cli.note": ("Hinweis:", "Note:"),
    "cli.position": ("  {isin}  {ticker:<10} {qty:>10} Stk.  Einstand {cost} {ccy}  {name}",
                     "  {isin}  {ticker:<10} {qty:>10} sh.  cost {cost} {ccy}  {name}"),
    "cli.unresolved": ("Nicht aufgelöst – bitte in config/portfolio.yaml unter overrides ein Symbol setzen:",
                       "Not resolved – please set a symbol under overrides in config/portfolio.yaml:"),
    "cli.saved": ("{n} Positionen gespeichert in {path}", "{n} positions saved to {path}"),
    "cli.run_summary": ("{checked} geprüft, {new} neue Alerts.", "{checked} checked, {new} new alerts."),
    "cli.sent": ("gesendet", "sent"),
    "cli.send_failed": ("Fehler – Token und Chat-ID prüfen", "Failed – check token and chat ID"),
    "cli.no_token": ("TELEGRAM_BOT_TOKEN fehlt in .env", "TELEGRAM_BOT_TOKEN is missing in .env"),
    "cli.no_chats": ("Keine Chats gefunden – schreib dem Bot zuerst eine Nachricht.",
                     "No chats found – send your bot a message first."),
}


class _Fmt(string.Formatter):
    def __init__(self, lang: str):
        super().__init__()
        self.lang = lang

    def format_field(self, value, spec):
        L = self.lang
        if spec == "pct":
            return fmt.pct(value, 1, True, L)
        if spec == "pct2":
            return fmt.pct(value, 2, True, L)
        if spec == "pct1u":
            return fmt.pct(value, 1, False, L)
        if spec == "pct0u":
            return fmt.pct(value, 0, False, L)
        if spec == "num":
            return fmt.num(value, 2, False, L)
        if spec == "num1":
            return fmt.num(value, 1, False, L)
        if spec == "num0":
            return fmt.num(value, 0, False, L)
        if spec == "num_g":
            return fmt.num_g(value, L)
        if spec == "price":
            return fmt.price(value, L)
        if spec == "eur":
            return fmt.eur(value, 0, False, L)
        if spec == "eurs":
            return fmt.eur(value, 0, True, L)
        if spec == "sector":
            return sector_name(value, L)
        return super().format_field(value, spec)


def norm_lang(lang: str | None) -> str:
    lang = (lang or "").strip().lower()[:2]
    return lang if lang in LANGS else DEFAULT_LANG


def sector_name(sector: str | None, lang: str) -> str:
    key = f"sector.{sector or 'Unknown'}"
    if key in C:
        return C[key][LANGS.index(lang)]
    return sector or C["sector.Unknown"][LANGS.index(lang)]


class T:
    """Übersetzer für eine Sprache:  t = T("en");  t("score.4")  ->  "Positive"."""

    def __init__(self, lang: str | None = None):
        self.lang = norm_lang(lang)
        self._i = LANGS.index(self.lang)
        self._f = _Fmt(self.lang)

    def __call__(self, key: str, **params) -> str:
        entry = C.get(key)
        if entry is None:
            return key
        return self._f.format(entry[self._i], **params)

    def item(self, d: dict | None) -> str:
        """Ein gespeichertes {'key':…, 'params':…} formulieren."""
        if not d:
            return ""
        return self(d["key"], **(d.get("params") or {}))

    # Zahlen in dieser Sprache
    def num(self, x, nd=2, sign=False):
        return fmt.num(x, nd, sign, self.lang)

    def pct(self, x, nd=1, sign=True):
        return fmt.pct(x, nd, sign, self.lang)

    def eur(self, x, nd=0, sign=False):
        return fmt.eur(x, nd, sign, self.lang)

    def price(self, p):
        return fmt.price(p, self.lang)

    def sector(self, s):
        return sector_name(s, self.lang)


def msg(key: str, **params) -> dict:
    """Sprachneutraler Text für später: {'key': …, 'params': {…}}."""
    return {"key": key, "params": params}
