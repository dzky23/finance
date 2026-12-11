"""Einstellungen im Cockpit: Vergleichsindex, Telegram, Sprache der Alerts, Zeitplan, Schwellen.

Alles landet in data/settings.json (siehe usersettings.py) und gilt sofort – der Worker
übernimmt Intervall und Report-Uhrzeit spätestens nach einer Minute.
"""
from __future__ import annotations

import logging
import re
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import usersettings
from .alerts.telegram import get_chat_ids, get_me
from .benchmarks import BY_KEY, Benchmark, as_config, current, payload, presets_payload

log = logging.getLogger(__name__)

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TOKEN_RE = re.compile(r"^\d{5,12}:[A-Za-z0-9_-]{30,50}$")

# Schwellen im Cockpit: Name -> Pfad in der Konfiguration, erlaubter Bereich
THRESHOLDS: dict[str, tuple[tuple[str, ...], float, float]] = {
    "daily_move": (("alerts", "daily_move", "threshold_pct"), 0.5, 50),
    "portfolio_move": (("alerts", "daily_move", "portfolio_threshold_pct"), 0.2, 50),
    "drawdown": (("alerts", "portfolio", "max_drawdown_pct"), 1, 80),
    "position_weight": (("alerts", "portfolio", "max_position_weight_pct"), 1, 100),
    "sector_weight": (("alerts", "portfolio", "max_sector_weight_pct"), 1, 100),
    "stop_warn": (("alerts", "stops", "warn_distance_pct"), 0.1, 20),
}


class BenchmarkIn(BaseModel):
    key: str | None = None
    ticker: str | None = None
    name: str | None = Field(default=None, max_length=60)


class SettingsIn(BaseModel):
    alert_lang: Literal["de", "en"] | None = None
    check_interval: int | None = Field(default=None, ge=5, le=240)
    report_time: str | None = None
    daily_report: bool | None = None
    thresholds: dict[str, float] | None = None
    benchmark: BenchmarkIn | None = None


class TokenIn(BaseModel):
    token: str = Field(max_length=80)


class ChatIn(BaseModel):
    chat_id: str = Field(max_length=32)


def _get(cfg: dict, path: tuple[str, ...]):
    for p in path:
        cfg = cfg[p]
    return cfg


def _nest(path: tuple[str, ...], value) -> dict:
    out: dict = value
    for p in reversed(path):
        out = {p: out}
    return out


def _mask(chat_id: str | None) -> str | None:
    if not chat_id:
        return None
    return chat_id if len(chat_id) <= 4 else "…" + chat_id[-4:]


def add_settings_routes(api: FastAPI, core, svc, tr, clean_ticker) -> None:

    def saved(patch: dict) -> None:
        usersettings.update(core.settings.data_dir, patch)
        core.reload()
        svc.invalidate()

    def view(t) -> dict:
        s = core.settings
        cfg = s.cfg
        return {
            "benchmark": payload(current(cfg), t),
            "benchmarks": presets_payload(t),
            "alert_lang": s.lang, "alert_lang_locked": s.env_lang,
            "check_interval": int(cfg["schedule"]["check_interval_minutes"]),
            "report_time": cfg["schedule"]["daily_report_time"],
            "daily_report": bool(cfg["telegram"].get("daily_report", True)),
            "thresholds": {k: float(_get(cfg, path)) for k, (path, _, _) in THRESHOLDS.items()},
            "limits": {k: [lo, hi] for k, (_, lo, hi) in THRESHOLDS.items()},
            "telegram": {"configured": bool(core.notifier.configured), "from_env": s.env_telegram,
                         "has_token": bool(s.telegram_token), "chat": _mask(s.telegram_chat_id),
                         "bot": (s.user.get("telegram") or {}).get("bot")},
            "data_source": s.data_source,
            "paths": {"data": str(s.data_dir), "config": str(s.config_dir)},
        }

    def benchmark_patch(body: BenchmarkIn, t) -> dict:
        if body.key and body.key != "custom":
            if body.key not in BY_KEY:
                raise HTTPException(400, t("e.bench_unknown"))
            bm = BY_KEY[body.key]
        elif body.ticker:
            tk = clean_ticker(body.ticker, t)
            if core.market.ohlcv(tk).empty:
                data = core.provider.history([tk], period="1y").get(tk)
                if data is None or data.empty:
                    raise HTTPException(404, t("e.bench_no_prices", t=tk))
            name = (body.name or "").strip() or core.market.meta(tk).get("name") or tk
            bm = Benchmark("custom", tk, name, "custom", "")
        else:
            raise HTTPException(400, t("e.bench_unknown"))
        core.refresh_data([bm.ticker])
        return as_config(bm)

    @api.get("/api/settings")
    def get_settings(request: Request) -> dict:
        return view(tr(request))

    @api.post("/api/settings")
    def post_settings(body: SettingsIn, request: Request) -> dict:
        t = tr(request)
        cfg: dict = {}
        if body.alert_lang:
            cfg.setdefault("general", {})["language"] = body.alert_lang
        if body.check_interval is not None:
            cfg.setdefault("schedule", {})["check_interval_minutes"] = body.check_interval
        if body.report_time is not None:
            if not TIME_RE.match(body.report_time):
                raise HTTPException(422, t("e.settings_time"))
            cfg.setdefault("schedule", {})["daily_report_time"] = body.report_time
        if body.daily_report is not None:
            cfg.setdefault("telegram", {})["daily_report"] = body.daily_report
        for name, value in (body.thresholds or {}).items():
            if name not in THRESHOLDS:
                raise HTTPException(422, t("e.settings_unknown", k=name))
            path, lo, hi = THRESHOLDS[name]
            if not lo <= value <= hi:
                raise HTTPException(422, t("e.settings_range", lo=lo, hi=hi))
            from .config import deep_merge
            cfg = deep_merge(cfg, _nest(path, round(float(value), 2)))
        if body.benchmark is not None:
            cfg["benchmark"] = benchmark_patch(body.benchmark, t)
        if cfg:
            saved({"config": cfg})
        return view(t)

    # ------------------------------------------------------------------ Telegram verbinden
    @api.post("/api/telegram/token")
    def telegram_token(body: TokenIn, request: Request) -> dict:
        t = tr(request)
        token = body.token.strip()
        if not TOKEN_RE.match(token):
            raise HTTPException(422, t("e.tg_token_format"))
        try:
            bot = get_me(token)
        except ConnectionError:
            raise HTTPException(502, t("e.tg_offline"))
        if not bot:
            raise HTTPException(422, t("e.tg_token_wrong"))
        saved({"telegram": {"token": token, "bot": bot, "chat_id": None}})
        return view(t)

    @api.post("/api/telegram/find-chat")
    def telegram_find_chat(request: Request) -> dict:
        t = tr(request)
        token = core.settings.telegram_token
        if not token:
            raise HTTPException(409, t("e.tg_no_token"))
        try:
            chats = get_chat_ids(token)
        except Exception:
            raise HTTPException(502, t("e.tg_offline"))
        if len(chats) == 1:
            saved({"telegram": {"chat_id": chats[0][0]}})
        return {"chats": [{"id": cid, "name": name} for cid, name in chats], "settings": view(t)}

    @api.post("/api/telegram/chat")
    def telegram_chat(body: ChatIn, request: Request) -> dict:
        t = tr(request)
        if not re.fullmatch(r"-?\d{3,20}", body.chat_id.strip()):
            raise HTTPException(422, t("e.tg_chat_format"))
        saved({"telegram": {"chat_id": body.chat_id.strip()}})
        return view(t)

    @api.delete("/api/telegram")
    def telegram_disconnect(request: Request) -> dict:
        saved({"telegram": None})
        return view(tr(request))
