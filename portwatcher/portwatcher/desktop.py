"""PortWatcher als Programm ohne Installation.

Ein Prozess für alles: Cockpit (Web-Oberfläche auf 127.0.0.1) und Hintergrundprüfung,
dazu ein Symbol neben der Uhr. Daten und Einstellungen liegen im Benutzerordner:

  Windows  %APPDATA%\\PortWatcher
  macOS    ~/Library/Application Support/PortWatcher
  Linux    ~/.local/share/portwatcher

Start:  python -m portwatcher desktop      (die fertigen Programme starten direkt hier)
        --data ORDNER   Daten woanders ablegen, z. B. auf einem USB-Stick
        --no-browser    Cockpit nicht automatisch öffnen (Autostart)
        --headless      ohne Symbol und Browser (Tests, Server)
"""
from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import shutil
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

APP_NAME = "PortWatcher"
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Ordner
# ---------------------------------------------------------------------------
def user_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "portwatcher"


def bundled(rel: str) -> Path:
    """Datei aus dem Programm – im gepackten Programm liegt alles unter sys._MEIPASS."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


def prepare(root: Path) -> tuple[Path, Path]:
    """Legt config/ und data/ an und kopiert beim ersten Start die Vorlagen."""
    config, data = root / "config", root / "data"
    config.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    for name in ("config.yaml", "watchlist.yaml", "portfolio.yaml"):
        src, dst = bundled("config") / name, config / name
        if src.exists() and not dst.exists():
            shutil.copyfile(src, dst)
    os.environ["PORTWATCHER_CONFIG_DIR"] = str(config)
    os.environ["PORTWATCHER_DATA_DIR"] = str(data)
    return config, data


def setup_logging(data: Path, console: bool) -> None:
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(
        data / "portwatcher.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")]
    if console and sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), handlers=handlers, force=True,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")


# ---------------------------------------------------------------------------
# Nur einmal starten
# ---------------------------------------------------------------------------
def _alive(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1.5) as r:
            return json.loads(r.read()).get("app") == "portwatcher"
    except Exception:
        return False


def running_instance(data: Path) -> int | None:
    lock = data / "desktop.json"
    try:
        port = int(json.loads(lock.read_text(encoding="utf-8"))["port"])
    except Exception:
        return None
    return port if _alive(port) else None


def free_port(preferred: int) -> int:
    for port in [preferred, *range(preferred + 1, preferred + 30)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------
# Autostart
# ---------------------------------------------------------------------------
def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--no-browser"]
    return [sys.executable, "-m", "portwatcher", "desktop", "--no-browser"]


def _autostart_file() -> Path | None:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / "at.portwatcher.app.plist"
    if sys.platform.startswith("linux"):
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "portwatcher.desktop"
    return None


def autostart_enabled() -> bool:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, APP_NAME)
            return True
        except OSError:
            return False
    f = _autostart_file()
    return bool(f and f.exists())


def set_autostart(on: bool) -> None:
    cmd = _command()
    if sys.platform == "win32":
        import subprocess
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except OSError:
                    pass
        return
    f = _autostart_file()
    if f is None:
        return
    if not on:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        args = "".join(f"<string>{a}</string>" for a in cmd)
        f.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                     '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>'
                     f'<key>Label</key><string>at.portwatcher.app</string><key>ProgramArguments</key><array>{args}</array>'
                     '<key>RunAtLoad</key><true/></dict></plist>\n', encoding="utf-8")
    else:
        import shlex
        f.write_text(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nExec={shlex.join(cmd)}\n"
                     "X-GNOME-Autostart-enabled=true\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------
class Desktop:
    def __init__(self, port: int, data: Path):
        from .app import App
        from .web import create_app
        from .worker import build_scheduler, initial_sync

        import uvicorn

        self.data = data
        self.core = App()
        self.port = port
        self.url = f"http://127.0.0.1:{port}/"
        self.stopping = threading.Event()
        api = create_app(self.core, warm=True)
        api.state.desktop = self                     # Cockpit zeigt dann "PortWatcher beenden"
        self.server = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=port, log_level="warning",
                                                    log_config=None, access_log=False))
        self.scheduler = build_scheduler(self.core, background=True)
        self._initial_sync = initial_sync

    def start(self) -> None:
        threading.Thread(target=self.server.run, name="web", daemon=True).start()
        for _ in range(200):
            if self.server.started:
                break
            time.sleep(0.05)
        if not self.server.started:
            raise RuntimeError("Web-Oberfläche startet nicht")
        (self.data / "desktop.json").write_text(json.dumps({"port": self.port, "pid": os.getpid()}), encoding="utf-8")
        self.scheduler.start()
        threading.Thread(target=self._initial_sync, args=(self.core,), name="sync", daemon=True).start()
        log.info("PortWatcher läuft auf %s – Daten in %s", self.url, self.data)

    def check_now(self) -> None:
        threading.Thread(target=lambda: self.core.run_cycle(only_open=False, send=True), daemon=True).start()

    def stop(self) -> None:
        if self.stopping.is_set():
            return
        self.stopping.set()
        log.info("PortWatcher wird beendet")
        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass
        self.server.should_exit = True
        (self.data / "desktop.json").unlink(missing_ok=True)


def run_tray(app: Desktop) -> bool:
    """Symbol neben der Uhr. False, wenn das System keins anzeigen kann (dann läuft es ohne weiter)."""
    try:
        import pystray
        from PIL import Image
    except Exception as exc:                          # z. B. Linux ohne Anzeige oder ohne Tray
        log.info("Kein Symbol neben der Uhr möglich (%s) – Beenden über das Cockpit (⋯ → PortWatcher beenden)", exc)
        return False
    from .i18n import T

    t = T(app.core.settings.lang)
    icon_path = bundled("portwatcher/static/icon-64.png")
    image = Image.open(icon_path) if icon_path.exists() else Image.new("RGBA", (64, 64), (17, 27, 38, 255))

    def quit_(icon, _item=None):
        app.stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(t("tray.open"), lambda *_: webbrowser.open(app.url), default=True),
        pystray.MenuItem(t("tray.check"), lambda *_: app.check_now()),
        pystray.MenuItem(t("tray.autostart"), lambda *_: set_autostart(not autostart_enabled()),
                         checked=lambda _item: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(t("tray.quit"), quit_),
    )
    icon = pystray.Icon("portwatcher", image, f"{APP_NAME} – {t('tray.running')}", menu)

    def watch():                                     # Beenden über das Cockpit schließt auch das Symbol
        app.stopping.wait()
        try:
            icon.stop()
        except Exception:
            pass

    threading.Thread(target=watch, daemon=True).start()
    try:
        icon.run()
    except Exception as exc:
        log.info("Symbol neben der Uhr nicht verfügbar (%s)", exc)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="portwatcher desktop", description="PortWatcher ohne Installation")
    p.add_argument("--data", help="Ordner für Daten und Einstellungen (Standard: Benutzerordner)")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORTWATCHER_PORT", "8501")))
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--headless", action="store_true", help="ohne Symbol und Browser")
    p.add_argument("--exit-after", type=float, default=0, help=argparse.SUPPRESS)   # für Tests in CI
    args = p.parse_args(argv)

    root = Path(args.data).expanduser().resolve() if args.data else user_dir()
    _, data = prepare(root)
    setup_logging(data, console=args.headless or not getattr(sys, "frozen", False))

    port = running_instance(data)
    if port:                                         # läuft schon: nur das Cockpit öffnen
        if not args.no_browser and not args.headless:
            webbrowser.open(f"http://127.0.0.1:{port}/")
        return 0

    app = Desktop(free_port(args.port), data)
    app.start()
    if not args.no_browser and not args.headless:
        webbrowser.open(app.url)
    try:
        if args.headless or not run_tray(app):
            deadline = time.time() + args.exit_after if args.exit_after else None
            while not app.stopping.is_set():
                if deadline and time.time() > deadline:
                    break
                app.stopping.wait(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        time.sleep(0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
