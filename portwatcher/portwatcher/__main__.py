"""Kommandozeile:  python -m portwatcher <befehl>

  intro                   Startbild und Version
  web [--port 8501]       Web-Oberfläche (Cockpit)
  worker                  Hintergrunddienst (Checks + Tagesreport)
  run [--all] [--no-send] Einmaliger Prüflauf (--all: auch geschlossene Börsen)
  report [--no-send]      Tagesreport jetzt erzeugen
  import-flatex DATEI     flatex-Depotbestand importieren
  resolve ISIN            ISIN -> Ticker-Kandidaten anzeigen
  telegram-test           Testnachricht senden
  telegram-chat-id        Chat-ID(s) ermitteln (vorher dem Bot schreiben)
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="portwatcher")
    p.add_argument("--version", action="version", version=f"PortWatcher {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("intro")
    web = sub.add_parser("web")
    web.add_argument("--host", default=os.environ.get("PORTWATCHER_HOST", "127.0.0.1"))
    web.add_argument("--port", type=int, default=int(os.environ.get("PORTWATCHER_PORT", "8501")))
    sub.add_parser("worker")
    r = sub.add_parser("run")
    r.add_argument("--all", action="store_true", help="auch Ticker geschlossener Börsen prüfen")
    r.add_argument("--no-send", action="store_true")
    rp = sub.add_parser("report")
    rp.add_argument("--no-send", action="store_true")
    imp = sub.add_parser("import-flatex")
    imp.add_argument("file")
    res = sub.add_parser("resolve")
    res.add_argument("isin")
    sub.add_parser("telegram-test")
    sub.add_parser("telegram-chat-id")
    args = p.parse_args(argv)

    if args.cmd == "intro":
        from .banner import print_banner
        print_banner()
        return 0

    if args.cmd == "web":
        import uvicorn
        uvicorn.run("portwatcher.web:app", host=args.host, port=args.port, log_level="info")
        return 0

    if args.cmd == "worker":
        from .worker import run_worker
        run_worker()
        return 0

    if args.cmd == "telegram-chat-id":
        from .alerts.telegram import get_chat_ids
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            print("TELEGRAM_BOT_TOKEN fehlt in .env")
            return 1
        ids = get_chat_ids(token)
        if not ids:
            print("Keine Chats gefunden – schreib dem Bot zuerst eine Nachricht.")
        for cid, name in ids:
            print(f"TELEGRAM_CHAT_ID={cid}    # {name}")
        return 0

    from .app import App
    app = App()

    if args.cmd == "run":
        result = app.run_cycle(only_open=not args.all, send=not args.no_send)
        for a in result.alerts:
            print(f"[{a.severity}] {a.title}\n    {a.message.replace(chr(10), chr(10) + '    ')}")
        print(f"\n{len(result.checked)} geprüft, {len(result.alerts)} neue Alerts.")
        return 0

    if args.cmd == "report":
        print(app.daily_report(send=not args.no_send))
        return 0

    if args.cmd == "import-flatex":
        from .portfolio.flatex import parse_depotbestand
        from .portfolio.model import write_import
        result = parse_depotbestand(args.file)
        print("Spaltenzuordnung:", result.column_mapping)
        for w in result.warnings:
            print("Hinweis:", w)
        positions, unresolved = write_import(app.settings, result, app.resolver)
        for pos in positions:
            print(f"  {pos['isin']}  {str(pos['ticker'] or '???'):10s} {pos['quantity']:>10g} Stk  "
                  f"Einstand {pos['cost_price'] or '–'} {pos['cost_currency']}  {pos['name']}")
        if unresolved:
            print("\nNicht aufgelöst – bitte in config/portfolio.yaml unter overrides einen ticker setzen:")
            for isin in unresolved:
                print(f"  - isin: {isin}\n    ticker: ???")
        print(f"\n{len(positions)} Positionen gespeichert in {app.settings.import_path}")
        return 0

    if args.cmd == "resolve":
        for c in app.resolver.candidates(args.isin):
            print(f"{c['symbol']:12s} {str(c['exchange']):6s} {str(c['quote_type']):10s} {c['name']}")
        return 0

    if args.cmd == "telegram-test":
        ok = app.notifier.send("✅ <b>PortWatcher</b> ist verbunden.")
        print("gesendet" if ok else "Fehler – Token/Chat-ID prüfen")
        return 0 if ok else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
