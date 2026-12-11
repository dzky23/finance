# PyInstaller-Bauplan für PortWatcher ohne Installation (Windows, macOS, Linux).
# Bauen:  pyinstaller packaging/portwatcher.spec --noconfirm     (aus dem Ordner portwatcher/)
# Ergebnis: dist/PortWatcher/ (Windows, Linux) bzw. dist/PortWatcher.app (macOS)
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "packaging" / "icon.png")       # PyInstaller wandelt PNG mit Pillow in .ico/.icns

datas = [
    (str(ROOT / "portwatcher" / "static"), "portwatcher/static"),
    (str(ROOT / "config"), "config"),
]
datas += collect_data_files("curl_cffi")
datas += copy_metadata("yfinance") + copy_metadata("apscheduler")
hidden = (collect_submodules("uvicorn") + collect_submodules("apscheduler") + collect_submodules("pystray")
          + ["portwatcher.web", "portwatcher.web_settings", "portwatcher.worker", "multipart", "python_multipart"])

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hidden,
    # nicht gebraucht: Wissenschafts-Pakete (falls im Build-Python vorhanden), Entwicklerwerkzeuge,
    # uvicorns Neuladen und uvloop (websockets braucht yfinance)
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "playwright", "PyQt5", "PySide6", "notebook",
              "scipy", "sklearn", "numba", "pyarrow", "sqlalchemy", "python_calamine", "black", "mypy",
              "watchfiles", "uvloop"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PortWatcher",
    console=False,                                # kein Konsolenfenster; Log liegt im Datenordner
    icon=ICON,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PortWatcher", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="PortWatcher.app",
        icon=ICON,
        bundle_identifier="at.portwatcher.app",
        info_plist={
            "LSUIElement": True,                  # nur Symbol in der Menüleiste, kein Dock-Symbol
            "CFBundleShortVersionString": "0.4.0",
            "NSHumanReadableCopyright": "PortWatcher – Alpha für Tester",
        },
    )
