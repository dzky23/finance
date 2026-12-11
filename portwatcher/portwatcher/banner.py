"""Startbild für Kommandozeile und Worker-Log."""
from __future__ import annotations

import os
import sys

from . import __version__
from .i18n import T

LOGO = """\
██████╗  ██████╗ ██████╗ ████████╗██╗    ██╗ █████╗ ████████╗ ██████╗██╗  ██╗███████╗██████╗
██╔══██╗██╔═══██╗██╔══██╗╚══██╔══╝██║    ██║██╔══██╗╚══██╔══╝██╔════╝██║  ██║██╔════╝██╔══██╗
██████╔╝██║   ██║██████╔╝   ██║   ██║ █╗ ██║███████║   ██║   ██║     ███████║█████╗  ██████╔╝
██╔═══╝ ██║   ██║██╔══██╗   ██║   ██║███╗██║██╔══██║   ██║   ██║     ██╔══██║██╔══╝  ██╔══██╗
██║     ╚██████╔╝██║  ██║   ██║   ╚███╔███╔╝██║  ██║   ██║   ╚██████╗██║  ██║███████╗██║  ██║
╚═╝      ╚═════╝ ╚═╝  ╚═╝   ╚═╝    ╚══╝╚══╝ ╚═╝  ╚═╝   ╚═╝    ╚═════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝"""
SPARK = "▁▁▂▂▂▃▄▅▄▄▃▃▄▃▃▃▄▃▄▄▅▇▇▇▆▇▇▆▆▅▄▄▅▄▅▄▅▇▇█"
LAMPS = [("drawdown", False), ("concentration", True), ("trend", True), ("score", False), ("stop", False)]
TAGLINE = f"PortWatcher {__version__}  ·  quiet until it matters"


def banner(color: bool = False, lang: str = "de") -> str:
    """Logo, Kursverlauf, Kontrollleuchten (in der gewählten Sprache) und Zeile mit Version."""
    t = T(lang)
    blue, amber, dim, reset = ("\033[38;5;75m", "\033[38;5;214m", "\033[2m", "\033[0m") if color else ("",) * 4
    names = [(t(f"lamp.{key}"), lit) for key, lit in LAMPS]
    lamps = "  ".join(f"{amber}◉{reset} {name}" if lit else f"{dim}○ {name}{reset}" for name, lit in names)
    width = max(len(line) for line in LOGO.splitlines())
    plain = sum(len(n) + 2 for n, _ in names) + 2 * (len(names) - 1)   # sichtbare Länge der Leuchten
    spark = SPARK[-max(8, width - 3 - plain):]                          # Kursverlauf kürzen, damit nichts übersteht
    return "\n".join([
        LOGO,
        f"{blue}{spark}{reset}   {lamps}",
        " " * (width - len(TAGLINE)) + f"{dim}{TAGLINE}{reset}",
    ])


def print_banner(lang: str = "de") -> None:
    color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    print(banner(color, lang))
