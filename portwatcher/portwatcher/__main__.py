"""Kommandozeile / command line:  python -m portwatcher <command>

  intro                   Startbild und Version / banner and version
  desktop [--data DIR]    Programm: Cockpit + Prüfung + Symbol neben der Uhr / app: cockpit, checks, tray icon
  web [--port 8501]       Web-Oberfläche / web interface (cockpit)
  worker                  Hintergrunddienst / background service (checks + daily report)
  run [--all] [--no-send] Einmal prüfen / run one check (--all: closed exchanges too)
  report [--no-send]      Tagesreport / daily report
  import FILE [--depot N] Depot importieren / import holdings (Broker-Export, Portfolio Performance)
  resolve ISIN            ISIN -> Symbol-Kandidaten / symbol candidates
  telegram-test           Testnachricht / test message
  telegram-chat-id        Chat-ID ermitteln / find chat ID (message the bot first)

Sprache der Ausgaben / output language: general.language in config.yaml or PORTWATCHER_LANG.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

from . import __version__


def _lang() -> str:
    """Sprache für Hilfe und Ausgaben, ohne die ganze App zu laden."""
    try:
        from .config import load_settings
        return load_settings().lang
    except Exception:
        from .i18n import norm_lang
        return norm_lang(os.environ.get("PORTWATCHER_LANG"))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["desktop"]:                    # Programm ohne Installation: eigene Optionen
        from .desktop import main as desktop_main
        return desktop_main(argv[1:])
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    from .i18n import T
    t = T(_lang())
    p = argparse.ArgumentParser(prog="portwatcher", description=t("cli.help"))
    p.add_argument("--version", action="version", version=f"PortWatcher {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("intro", help=t("cli.h.intro"))
    sub.add_parser("desktop", help=t("cli.h.desktop"))
    web = sub.add_parser("web", help=t("cli.h.web"))
    web.add_argument("--host", default=os.environ.get("PORTWATCHER_HOST", "127.0.0.1"))
    web.add_argument("--port", type=int, default=int(os.environ.get("PORTWATCHER_PORT", "8501")))
    sub.add_parser("worker", help=t("cli.h.worker"))
    r = sub.add_parser("run", help=t("cli.h.run"))
    r.add_argument("--all", action="store_true", help=t("cli.h.all"))
    r.add_argument("--no-send", action="store_true", help=t("cli.h.no_send"))
    rp = sub.add_parser("report", help=t("cli.h.report"))
    rp.add_argument("--no-send", action="store_true", help=t("cli.h.no_send"))
    for name in ("import", "import-flatex"):
        imp = sub.add_parser(name, help=t("cli.h.import") if name == "import" else t("cli.h.import_flatex"))
        imp.add_argument("file")
        imp.add_argument("--depot", help=t("cli.h.depot"))
    res = sub.add_parser("resolve", help=t("cli.h.resolve"))
    res.add_argument("isin")
    sub.add_parser("telegram-test", help=t("cli.h.tg_test"))
    sub.add_parser("telegram-chat-id", help=t("cli.h.tg_chat"))
    args = p.parse_args(argv)

    if args.cmd == "intro":
        from .banner import print_banner
        print_banner(t.lang)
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
            print(t("cli.no_token"))
            return 1
        ids = get_chat_ids(token)
        if not ids:
            print(t("cli.no_chats"))
        for cid, name in ids:
            print(f"TELEGRAM_CHAT_ID={cid}    # {name}")
        return 0

    from .app import App
    app = App()

    if args.cmd == "run":
        result = app.run_cycle(only_open=not args.all, send=not args.no_send)
        for a in result.alerts:
            print(f"[{a.severity}] {a.title}\n    {a.message.replace(chr(10), chr(10) + '    ')}")
        print("\n" + t("cli.run_summary", checked=len(result.checked), new=len(result.alerts)))
        return 0

    if args.cmd == "report":
        print(app.daily_report(send=not args.no_send))
        return 0

    if args.cmd in ("import", "import-flatex"):
        from .portfolio.flatex import ImportProblem
        from .portfolio.imports import NeedsMapping, parse_file
        from .portfolio.model import depot_id, imports_dir, write_import
        try:
            result = parse_file(args.file, profiles=app.settings.data_dir / "import_profiles.json")
        except NeedsMapping as nm:
            print(t("imp.needs_mapping"), t("cli.map_in_cockpit"))
            print(t("cli.columns"), ", ".join(nm.columns))
            return 1
        except ImportProblem as exc:
            print(t(exc.key, **exc.params))
            return 1
        print(t("cli.detected", kind=t(f"imp.kind.{result.kind}"), broker=result.broker or "–"))
        if result.mapping:
            print(t("cli.mapping"), result.mapping)
        for w in result.warnings:
            print(t("cli.note"), t.item(w))
        depot = args.depot or result.broker or "Import"
        positions, unresolved = write_import(app.settings, result, app.resolver, depot=depot, broker=result.broker)
        for pos in positions:
            print(t("cli.position", isin=pos.get("isin") or "–", ticker=str(pos["ticker"] or "???"),
                    qty=f"{pos['quantity']:g}",
                    cost=t.price(pos["cost_price"]) if pos.get("cost_price") is not None else "–",
                    ccy=pos.get("cost_currency") or "", name=pos.get("name") or ""))
        if unresolved:
            print("\n" + t("cli.unresolved"))
            for key in unresolved:
                print(f"  - isin: {key}\n    ticker: ???")
        print("\n" + t("cli.saved", n=len(positions), path=imports_dir(app.settings) / f"{depot_id(depot)}.yaml"))
        return 0

    if args.cmd == "resolve":
        for c in app.resolver.candidates(args.isin):
            print(f"{c['symbol']:12s} {str(c['exchange']):6s} {str(c['quote_type']):10s} {c['name']}")
        return 0

    if args.cmd == "telegram-test":
        ok = app.notifier.send(t("a.telegram_test"))
        print(t("cli.sent") if ok else t("cli.send_failed"))
        return 0 if ok else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
