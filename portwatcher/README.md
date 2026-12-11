# PortWatcher

```
██████╗  ██████╗ ██████╗ ████████╗██╗    ██╗ █████╗ ████████╗ ██████╗██╗  ██╗███████╗██████╗
██╔══██╗██╔═══██╗██╔══██╗╚══██╔══╝██║    ██║██╔══██╗╚══██╔══╝██╔════╝██║  ██║██╔════╝██╔══██╗
██████╔╝██║   ██║██████╔╝   ██║   ██║ █╗ ██║███████║   ██║   ██║     ███████║█████╗  ██████╔╝
██╔═══╝ ██║   ██║██╔══██╗   ██║   ██║███╗██║██╔══██║   ██║   ██║     ██╔══██║██╔══╝  ██╔══██╗
██║     ╚██████╔╝██║  ██║   ██║   ╚███╔███╔╝██║  ██║   ██║   ╚██████╗██║  ██║███████╗██║  ██║
╚═╝      ╚═════╝ ╚═╝  ╚═╝   ╚═╝    ╚══╝╚══╝ ╚═╝  ╚═╝   ╚═╝    ╚═════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝
▁▁▂▂▂▃▄▅▄▄▃▃▄▃▃▃▄▃▄▄▅▇▇▇▆▇▇▆▆▅▄▄▅▄▅▄▅▇▇█   ○ Drawdown  ◉ Klumpen  ◉ Trend  ○ Score  ○ Stops
                                                 PortWatcher 0.2.0  ·  quiet until it matters
```

![PortWatcher intro](docs/intro.webp)

**A private cockpit for your depot and watchlist: chart analysis, a 1–5 score with reasons and Telegram alerts, running quietly in the background.**
Part of [`finance`](../): small, honest tools for my own money.

> 🇩🇪 Ein privater Monitor für Depot und Watchlist. Läuft lokal in Docker, prüft alle 15 Minuten
> während der Handelszeiten, bewertet jeden Wert mit klassischer Chartanalyse (Score 1–5 mit
> Begründung), überwacht das Depot auf Drawdown, Klumpenrisiko, Trend und Stops und meldet sich
> per Telegram. Das Depot kommt direkt aus dem flatex-Depotbestand. Oberfläche auf Deutsch.

![status](https://img.shields.io/badge/status-PoC-orange) ![python](https://img.shields.io/badge/python-3.12%2B-blue) ![runs on](https://img.shields.io/badge/runs%20on-Docker-2496ED) ![data](https://img.shields.io/badge/data-Yahoo%20Finance-6001D2)

## Purpose

Checking a broker app five times a day is a bad way to look after a portfolio. You see the noise,
you miss the one move that mattered, and you never get a calm overview of the risk you are
actually carrying.

PortWatcher does the watching instead. It applies the same rules to every position, every
fifteen minutes, and only speaks up when one of them fires: a stop is close, a support broke, a
position has grown too large, the score of a watchlist value turned positive. Every verdict comes
with its reasons, so you can disagree with it.

It is a disciplined second pair of eyes, not an oracle. The signals are rule-based heuristics of
classic technical analysis. They are no forecast and no investment advice.

Four principles shape it:

- **Quiet by default.** An alert fires once per crossing or once per day, and alerts from one run arrive as one message.
- **Explainable.** Every score lists the readings behind it; nothing is a black box.
- **Local.** It runs on your machine. Only ticker symbols and ISINs go to Yahoo, and alert texts go to your Telegram bot.
- **One screen.** Everything that matters is visible at a glance, without scrolling.

## Requirements

### What it has to do

The brief behind this tool, written down as requirements and traced to where they are built and how
they are checked. Tests live in [`tests/`](tests).

| ID | Requirement | Built in | Verified by |
|---|---|---|---|
| REQ-01 | Run unattended in the background, check only while the exchange is open | `worker.py`, `data/sessions.py` | `test_worker_schedules_jobs`, `test_sessions` |
| REQ-02 | Link the own portfolio and the watchlist in one place | `portfolio/model.py`, cockpit | `test_end_to_end_import_cycle_report`, `test_import_state_and_instrument` |
| REQ-03 | Alert when a value rises or falls | `alerts/engine.py` (daily move, price levels) | `test_level_alert_fires_once`, `test_check_creates_alerts_once` |
| REQ-04 | Every alert trigger freely configurable, globally and per stock | `config.yaml` + per-ticker `alerts:` overrides | `test_deep_merge_override` |
| REQ-05 | Hints on the state of the portfolio | five control lamps: drawdown, concentration, trend, score, stops | `test_import_state_and_instrument` |
| REQ-06 | Hints on possible entries and exits | score 1–5 with role-specific advice, score-change alerts, stops | `test_score_uptrend_vs_downtrend`, `test_score_mapping_edges` |
| REQ-07 | Rough chart analysis with standard methods | `analysis/` – SMA, EMA, RSI, MACD, Bollinger, ATR, support/resistance | `test_rsi_wilder_reference`, `test_golden_cross_detected`, `test_breakout_event_on_last_bar`, `test_support_resistance_finds_range_levels` |
| REQ-08 | Import the depot from flatex | `portfolio/flatex.py`, `portfolio/resolver.py` | `test_flatex_depotbestand`, `test_flatex_xlsx_cost_value`, `test_parse_number` |
| REQ-09 | Push alerts to the phone | `alerts/telegram.py`, bundled per run, daily report | `test_end_to_end_import_cycle_report` (with a stand-in notifier); live via **⋯ → Telegram testen** |
| REQ-10 | Value everything in EUR, whatever the trading currency | `data/market.py` (daily FX) | `test_end_to_end_import_cycle_report` |
| REQ-11 | Keep the data source replaceable | `PriceProvider` in `data/providers.py` | `test_yfinance_provider_normalizes` |
| REQ-12 | Show everything on one screen, light and dark, usable on a phone | `web.py`, `static/` | `test_ui_is_served`; layout checked by screenshots at 1600, 1440, 1280 and 390 px |

### What it deliberately does not do

- **No trading.** It never places an order and has no access to the broker.
- **No forecasts.** No price prediction, no machine learning on prices.
- **No real-time ticks.** Daily candles, about 15 minutes delayed.
- **No tax view.** Realised gains need the transaction history, which is not imported yet.
- **No accounts.** One user, no login; the cockpit listens on `127.0.0.1` only.

### What you need

| | Requirement | Notes |
|---|---|---|
| **Machine** | any 64-bit computer that runs Docker (x86-64 or ARM64) | measured: worker ≈ 90 MB RAM, web ≈ 110 MB RAM; image ≈ 0.5 GB on disk (estimate). ARM is untested. |
| **Software** | Docker Engine with Compose v2 – or Python 3.12+ | tested with Python 3.13 |
| **Network** | outbound HTTPS to Yahoo Finance and `api.telegram.org` | no inbound ports; demo mode works offline |
| **Broker data** | a flatex *Depotbestand* export (CSV, XLS or XLSX) | optional: positions can also be typed into `config/portfolio.yaml` |
| **Phone** | a Telegram account and a bot token | optional: without it, alerts appear in the cockpit only |
| **Browser** | a current Chrome, Edge, Firefox or Safari | designed for ≥ 1280 px wide; phones get a list and a detail view |

## The cockpit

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

| Area | What it shows |
|---|---|
| **Top bar** | depot value, today, since purchase, one year against the MSCI World, risk to the stops – and five **control lamps** (*Drawdown, Klumpen, Trend, Score, Stops*). Amber means: look here. A click shows what exactly. |
| **Left** | depot and watchlist with price, day move, 90-day line and score. Search with `/`, type any symbol such as `MSFT` or `SAP.DE` to open it and put it on the watchlist. `↑`/`↓` steps through the list. |
| **Centre** | candles with SMA 20/50/200, EMA 20, Bollinger bands, nearest supports and resistances, stop, purchase price, your own price marks and signal markers (GC/DC = golden/death cross, dots = RSI extremes); below them volume, RSI 14 and MACD 12/26/9. For the depot: value against the benchmark, both rebased to the same start, and the positions table. |
| **Right** | the score and its breakdown into trend, momentum, volatility and chart levels, the reasons line by line, levels with their distance to the price, the position with stop and risk, the latest alerts. |

<p>
  <img src="docs/depot-dark.png" width="49%" alt="Depot view">
  <img src="docs/cockpit-light.png" width="49%" alt="Light mode">
</p>

## Quick start

```bash
cp .env.example .env              # add Telegram token and chat ID (see below)
docker compose up -d --build      # starts worker + web
open http://localhost:8501        # the cockpit
```

To try it without internet and without a depot, set `PORTWATCHER_DATA_SOURCE=demo` in `.env`, then
upload `tests/fixtures/flatex_depotbestand.csv` via **⋯ → Depotbestand importieren**.

Without Docker:

```bash
pip install -r requirements.txt
python -m portwatcher intro       # the banner above, in colour
python -m portwatcher worker      # background service
python -m portwatcher web         # cockpit on http://127.0.0.1:8501
```

## Telegram in two minutes

1. Open **@BotFather** in Telegram, send `/newbot` and put the token into `.env` as `TELEGRAM_BOT_TOKEN`.
2. Send any message to your new bot.
3. Run `docker compose run --rm worker python -m portwatcher telegram-chat-id` and copy the printed line into `.env`.
4. `docker compose up -d`, then **⋯ → Telegram testen** in the cockpit.

## Importing the depot from flatex

Export the list in flatex under **Depot → Depotbestand** and upload it via
**⋯ → Depotbestand importieren**. The cockpit shows every position with the Yahoo symbol it found;
fix a wrong or missing one right in the table. From the command line:
`python -m portwatcher import-flatex export.csv`.

The parser finds the header row by its **ISIN** column, recognises columns by synonyms
(*Stück/Nominale, Bestand, Einstandskurs, Einstandswert …*), reads German number formats such as
`1.234,56 EUR`, handles CSV in UTF-8 and Windows-1252, XLS, XLSX and HTML disguised as `.xls`,
merges duplicate ISINs with a quantity-weighted purchase price and derives a missing purchase price
from the purchase value.

ISINs resolve to the home exchange of the issuer: US → NASDAQ/NYSE, DE → Xetra (`.DE`),
AT → Vienna (`.VI`), IE/LU funds → Xetra. Permanent corrections go into `config/portfolio.yaml`:

```yaml
overrides:
  - isin: DE0007164600
    ticker: SAP.DE
    stop: {type: trailing_percent, value: 12}
```

An import replaces earlier imported positions only; manual positions in `config/portfolio.yaml` stay.

> The parser is tested against reconstructed flatex exports, not a real one. If yours has other
> columns, the import shows the mapping it detected.

## Configuration

| File | Contents |
|---|---|
| `config/config.yaml` | check interval, report time, benchmark, indicator parameters, score weights, all alert rules |
| `config/watchlist.yaml` | watched values, price marks, per-stock alert overrides |
| `config/portfolio.yaml` | manual positions; stops, marks and overrides for imported positions |
| `.env` | Telegram token and chat ID, data source |

Changes apply on the next check and the next reload of the cockpit. No restart needed.

### Alerts

| Rule | Fires when | Repeats |
|---|---|---|
| `daily_move` | move against the previous close ≥ threshold (default 3 %, whole depot 1.5 %) | again at 2× and 3× the threshold |
| `price_levels` | the price crosses one of your marks (`below` / `above`) | once per crossing |
| `technical_signals` | golden/death cross, price above/below SMA 200, RSI above 70/below 30, MACD cross, breakout above resistance, break of support, close outside the Bollinger bands | once per day |
| `score_change` | watchlist score rises to ≥ 4 (*check entry*); depot score falls to ≤ 2 (*check exit*) | once per day |
| `stops` | price below the stop, or less than 2 % above it | once per crossing |
| `portfolio` | depot more than 10 % below its 52-week high, a position above 20 % (broad ETFs exempt), a sector above 40 % | once per crossing |

Overrides per stock:

```yaml
- ticker: NVDA
  levels:
    - {below: 160, note: "Kaufzone"}
  alerts:
    daily_move: {threshold_pct: 5}
    technical_signals: {signals: [golden_cross, death_cross, breakout_resistance]}
```

Signals during trading hours are marked *intraday*: they are only confirmed by the close.

### Stops

| Type | Rule |
|---|---|
| `{type: atr, multiple: 3}` | **default.** Chandelier exit: 22-day high − 3 × ATR(14), only moves up |
| `{type: trailing_percent, value: 12}` | 12 % below the highest close since tracking began, only moves up |
| `{type: percent, value: 10}` | 10 % below the purchase price, computed in EUR |
| `{type: fixed, price: 95}` | a fixed price in the trading currency |
| `{type: none}` | no stop |

## The score

Four categories each give a reading between −1 and +1:

| Category | Weight | Reads |
|---|---|---|
| **Trend** | 35 % | price vs. SMA 200 and SMA 50, SMA 50 vs. SMA 200, slope of the 50-day line |
| **Momentum** | 25 % | RSI zones (above 70 overbought, below 30 oversold), MACD vs. signal and the direction of the histogram |
| **Volatility** | 15 % | position inside the Bollinger bands, ATR against its one-year median, squeeze |
| **Chart levels** | 25 % | distance to support and resistance from clustered swing highs and lows, reward/risk, breakout or break |

The weighted mean maps to 1–5 through fixed thresholds; weights and thresholds live in `config.yaml`.

| Score | In the depot | On the watchlist |
|---|---|---|
| 1 | check exit or hedge | no entry |
| 2 | check the stop | no entry |
| 3 | hold | wait |
| 4 | hold | check entry |
| 5 | hold, adding possible | check entry (strong setup) |

The indicators are checked against references: RSI and ATR follow Wilder and match TA-Lib; MACD and
Bollinger match the `ta` library exactly.

## Command line

```text
python -m portwatcher intro                 # banner and version
python -m portwatcher web                   # cockpit
python -m portwatcher worker                # background service
python -m portwatcher run --all             # one check now, closed exchanges included
python -m portwatcher report --no-send      # print the daily report
python -m portwatcher import-flatex FILE    # import a Depotbestand
python -m portwatcher resolve ISIN          # symbol candidates for an ISIN
python -m portwatcher telegram-test
python -m portwatcher telegram-chat-id
```

## Architecture

```
                       ┌──────────────────── docker compose ────────────────────┐
  Yahoo Finance ──────►│ worker  every 15 min while the exchange is open        │──► Telegram
  daily candles,       │         prices → indicators → score → rules → alerts   │    bundled push,
  ~15 min delayed      │                            │                           │    daily report
                       │                            ▼                           │
                       │           data/portwatcher.db   (SQLite, WAL)          │
                       │                            ▲                           │
  config/*.yaml ──────►│ web     FastAPI  /api/*  +  cockpit (HTML/CSS/JS)      │◄── browser
  flatex export        └────────────────────────────────────────────────────────┘    127.0.0.1:8501
```

| Module | Role |
|---|---|
| `data/` | price providers (Yahoo, demo) behind one interface; SQLite cache with one full download a day and 5-day updates in between; FX to EUR; exchange hours |
| `analysis/` | indicators, support and resistance, signal events, the score |
| `portfolio/` | flatex parser, ISIN resolver, depot model, stops, depot health and lamps |
| `alerts/` | rule engine with de-duplication by day key and crossing state; Telegram |
| `app.py`, `worker.py` | one check run and the daily report; scheduler for interval and report |
| `web.py`, `static/` | FastAPI with `/api/*` (docs at `/api/docs`) and the cockpit: plain HTML, CSS and JS, no build step, charts by TradingView Lightweight Charts |

Worker and web share one SQLite file in WAL mode. The cockpit reads what the worker wrote and
refreshes every minute.

## Known limits

- **yfinance** is an unofficial interface. Prices are about 15 minutes late and Yahoo may throttle; the cache keeps requests low.
- **Holidays** are not modelled. On those days simply no new prices arrive.
- **The depot history** is rebuilt with today's quantities; past buys and sells need the transaction import.
- **Volume confirmation** of breakouts is unreliable during the session, because the day's volume is not complete yet.

## Roadmap

Transaction import from flatex (*Depotumsätze*) for realised gains and a true performance history ·
holiday calendars per exchange · a second data source (Twelve Data or IBKR) · market-bubble monitor
for the MSCI World on a one-to-three-year horizon as a module · login for access from outside the
home network.

## Tests

```bash
pip install pytest httpx
python -m pytest tests
```

## License

PortWatcher itself has no license file yet. Third-party parts: charts by
[TradingView Lightweight Charts™](https://www.tradingview.com/lightweight-charts/) (Apache-2.0,
© TradingView, Inc.), typeface Barlow Semi Condensed (SIL Open Font License). Both licence texts
are in `portwatcher/static/`.
