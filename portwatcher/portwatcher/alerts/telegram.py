"""Telegram-Push (nur senden, keine Befehle).

Setup: In Telegram @BotFather -> /newbot -> Token in .env (TELEGRAM_BOT_TOKEN).
Dann dem Bot eine beliebige Nachricht schicken und
`python -m portwatcher telegram-chat-id` ausführen -> TELEGRAM_CHAT_ID in .env.
"""
from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger(__name__)
API = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 4000


class Notifier:
    configured = False

    def send(self, text: str) -> bool:  # pragma: no cover - Interface
        raise NotImplementedError


class LogNotifier(Notifier):
    """Fallback ohne Telegram-Konfiguration: schreibt ins Log."""

    def __init__(self):
        self.sent: list[str] = []

    def send(self, text: str) -> bool:
        self.sent.append(text)
        log.info("ALERT (kein Telegram konfiguriert):\n%s", text)
        return True


class TelegramNotifier(Notifier):
    configured = True

    def __init__(self, token: str, chat_id: str, timeout: int = 15):
        self.token = token
        self.chat_id = chat_id
        self.timeout = timeout

    def _post(self, text: str) -> bool:
        url = API.format(token=self.token, method="sendMessage")
        payload = {"chat_id": self.chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=self.timeout)
                if r.status_code == 429:  # Flood-Limit
                    wait = r.json().get("parameters", {}).get("retry_after", 5)
                    time.sleep(min(wait, 30))
                    continue
                if r.ok:
                    return True
                log.error("Telegram-Fehler %s: %s", r.status_code, r.text[:300])
                return False
            except requests.RequestException as exc:
                log.warning("Telegram nicht erreichbar (Versuch %d): %s", attempt + 1, exc)
                time.sleep(2 * (attempt + 1))
        return False

    def send(self, text: str) -> bool:
        ok = True
        for chunk in split_message(text):
            ok = self._post(chunk) and ok
        return ok


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    """Teilt an Zeilengrenzen, damit HTML-Tags nicht zerschnitten werden."""
    if len(text) <= limit:
        return [text]
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit and cur:
            chunks.append(cur)
            cur = ""
        cur += (("\n" if cur else "") + line)[:limit]
    if cur:
        chunks.append(cur)
    return chunks


def get_chat_ids(token: str) -> list[tuple[str, str]]:
    r = requests.get(API.format(token=token, method="getUpdates"), timeout=15)
    r.raise_for_status()
    out = {}
    for upd in r.json().get("result", []):
        chat = (upd.get("message") or upd.get("channel_post") or {}).get("chat") or {}
        if chat.get("id"):
            out[str(chat["id"])] = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
    return list(out.items())


def get_me(token: str) -> str | None:
    """Benutzername des Bots, None bei falschem Token."""
    try:
        r = requests.get(API.format(token=token, method="getMe"), timeout=15)
    except requests.RequestException as exc:
        raise ConnectionError(str(exc)) from exc
    if r.status_code in (401, 404):
        return None
    r.raise_for_status()
    return (r.json().get("result") or {}).get("username")


def make_notifier(token: str | None, chat_id: str | None, enabled: bool = True) -> Notifier:
    if enabled and token and chat_id:
        return TelegramNotifier(token, chat_id)
    return LogNotifier()
