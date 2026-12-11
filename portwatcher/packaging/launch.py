"""Einstieg der fertigen Programme (PyInstaller): startet PortWatcher mit Symbol neben der Uhr.

Ohne Konsolenfenster sähe niemand einen Absturz beim Start – deshalb landet er in
crash.log im Datenordner, unter Windows zusätzlich als Meldungsfenster.
"""
import sys
import traceback


def _report(exc_text: str) -> None:
    try:
        from portwatcher.desktop import user_dir
        path = user_dir() / "data" / "crash.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(exc_text, encoding="utf-8")
    except Exception:
        path = None
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f"PortWatcher konnte nicht starten / could not start.\n\n{path or ''}\n\n"
                                             + exc_text[-900:], "PortWatcher", 0x10)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        from portwatcher.desktop import main
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except BaseException:
        _report(traceback.format_exc())
        raise
