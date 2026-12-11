"""Einstellungen aus dem Cockpit, gespeichert in data/settings.json.

Sie haben Vorrang vor config/config.yaml, damit niemand YAML-Dateien bearbeiten muss.
Umgebungsvariablen (.env) haben weiterhin Vorrang vor beidem.

Aufbau: {"config": {Teilbaum von config.yaml}, "telegram": {"token": …, "chat_id": …}}
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from pathlib import Path

log = logging.getLogger(__name__)

FILENAME = "settings.json"
_lock = threading.Lock()


def path(data_dir: str | Path) -> Path:
    return Path(data_dir) / FILENAME


def load(data_dir: str | Path) -> dict:
    p = path(data_dir)
    if not p.exists():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError) as exc:
        log.warning("%s nicht lesbar (%s) – Einstellungen aus dem Cockpit werden ignoriert", p, exc)
        return {}


def _merge(base: dict, patch: dict) -> dict:
    """patch in base einmischen; None löscht einen Schlüssel."""
    for key, value in patch.items():
        if value is None:
            base.pop(key, None)
        elif isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
            if not base[key]:
                base.pop(key)
        elif isinstance(value, dict):
            base[key] = _merge({}, value)
        else:
            base[key] = value
    return base


def update(data_dir: str | Path, patch: dict) -> dict:
    """Ändert die gespeicherten Einstellungen atomar und liefert den neuen Stand."""
    with _lock:
        doc = _merge(load(data_dir), patch)
        p = path(data_dir)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=p.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        try:
            os.chmod(p, 0o600)            # enthält ggf. das Telegram-Token
        except OSError:
            pass
        return doc
