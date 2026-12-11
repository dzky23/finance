"""Startbild für Kommandozeile und Worker-Log."""
from __future__ import annotations

import os
import sys

from . import __version__

LOGO = """\
██████╗  ██████╗ ██████╗ ████████╗██╗    ██╗ █████╗ ████████╗ ██████╗██╗  ██╗███████╗██████╗
██╔══██╗██╔═══██╗██╔══██╗╚══██╔══╝██║    ██║██╔══██╗╚══██╔══╝██╔════╝██║  ██║██╔════╝██╔══██╗
██████╔╝██║   ██║██████╔╝   ██║   ██║ █╗ ██║███████║   ██║   ██║     ███████║█████╗  ██████╔╝
██╔═══╝ ██║   ██║██╔══██╗   ██║   ██║███╗██║██╔══██║   ██║   ██║     ██╔══██║██╔══╝  ██╔══██╗
██║     ╚██████╔╝██║  ██║   ██║   ╚███╔███╔╝██║  ██║   ██║   ╚██████╗██║  ██║███████╗██║  ██║
╚═╝      ╚═════╝ ╚═╝  ╚═╝   ╚═╝    ╚══╝╚══╝ ╚═╝  ╚═╝   ╚═╝    ╚═════╝╚═╝  ╚═╝╚══════╝╚═╝  ╚═╝"""
SPARK = "▁▁▂▂▂▃▄▅▄▄▃▃▄▃▃▃▄▃▄▄▅▇▇▇▆▇▇▆▆▅▄▄▅▄▅▄▅▇▇█"
LAMPS = [("Drawdown", False), ("Klumpen", True), ("Trend", True), ("Score", False), ("Stops", False)]
TAGLINE = f"PortWatcher {__version__}  ·  quiet until it matters"


def banner(color: bool = False) -> str:
    """Logo, Kursverlauf, Kontrollleuchten und Zeile mit Version."""
    blue, amber, dim, reset = ("\033[38;5;75m", "\033[38;5;214m", "\033[2m", "\033[0m") if color else ("",) * 4
    lamps = "  ".join(f"{amber}◉{reset} {name}" if lit else f"{dim}○ {name}{reset}" for name, lit in LAMPS)
    width = max(len(line) for line in LOGO.splitlines())
    return "\n".join([
        LOGO,
        f"{blue}{SPARK}{reset}   {lamps}",
        " " * (width - len(TAGLINE)) + f"{dim}{TAGLINE}{reset}",
    ])


def print_banner() -> None:
    color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    print(banner(color))
