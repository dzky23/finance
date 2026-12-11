"""Laden der YAML-Konfiguration und Zusammenführen von Overrides."""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULTS: dict[str, Any] = {
    "general": {
        "language": "de",
        "base_currency": "EUR",
        "timezone": "Europe/Vienna",
        "data_source": "yfinance",
        "history_period": "2y",
    },
    "schedule": {
        "check_interval_minutes": 15,
        "post_close_grace_minutes": 20,
        "daily_report_time": "22:30",
        "daily_report_weekdays": ["mon", "tue", "wed", "thu", "fri"],
    },
    "benchmark": {"key": "msci_world", "ticker": "EUNL.DE", "name": "MSCI World"},
    "isin_resolution": {"prefer_home_market": True, "fallback_exchanges": ["GER", "VIE", "NMS", "NYQ", "FRA"]},
    "indicators": {
        "sma": [20, 50, 200],
        "ema": [20],
        "rsi_period": 14,
        "rsi_overbought": 70,
        "rsi_oversold": 30,
        "macd": [12, 26, 9],
        "bollinger": {"period": 20, "std": 2.0},
        "atr_period": 14,
        "support_resistance": {"swing_window": 5, "lookback_days": 250, "cluster_pct": 1.5, "min_touches": 2},
        "volume_confirm_factor": 1.5,
    },
    "scoring": {
        "weights": {"trend": 0.35, "momentum": 0.25, "volatility": 0.15, "levels": 0.25},
        "thresholds": [-0.5, -0.15, 0.15, 0.5],
    },
    "alerts": {
        "daily_move": {"enabled": True, "threshold_pct": 3.0, "portfolio_threshold_pct": 1.5},
        "price_levels": {"enabled": True},
        "technical_signals": {"enabled": True, "signals": [], "only_for": "all"},
        "score_change": {"enabled": True, "watchlist_entry_min": 4, "portfolio_exit_max": 2},
        "stops": {"enabled": True, "default": {"type": "atr", "multiple": 3.0}, "warn_distance_pct": 2.0},
        "portfolio": {
            "enabled": True,
            "max_drawdown_pct": 10,
            "max_position_weight_pct": 20,
            "position_limit_ignores_etfs": True,
            "max_sector_weight_pct": 40,
        },
    },
    "telegram": {"enabled": True, "daily_report": True},
}


def deep_merge(base: dict, override: dict | None) -> dict:
    """Rekursives Mergen: Werte aus override gewinnen, Dicts werden gemischt."""
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Settings:
    config_dir: Path
    data_dir: Path
    cfg: dict
    watchlist: list[dict] = field(default_factory=list)
    portfolio_manual: list[dict] = field(default_factory=list)
    portfolio_overrides: list[dict] = field(default_factory=list)
    telegram_token: str | None = None
    telegram_chat_id: str | None = None
    user: dict = field(default_factory=dict)          # Einstellungen aus dem Cockpit (data/settings.json)
    env_lang: bool = False                            # Sprache per PORTWATCHER_LANG festgelegt
    env_telegram: bool = False                        # Telegram per .env festgelegt

    @property
    def data_source(self) -> str:
        return os.environ.get("PORTWATCHER_DATA_SOURCE") or self.cfg["general"]["data_source"]

    @property
    def lang(self) -> str:
        """Sprache für Alerts, Telegram, Tagesreport und Kommandozeile (de | en)."""
        from .i18n import norm_lang
        return norm_lang(os.environ.get("PORTWATCHER_LANG") or self.cfg["general"].get("language"))

    @property
    def tz(self) -> str:
        return self.cfg["general"]["timezone"]

    @property
    def db_path(self) -> Path:
        return self.data_dir / "portwatcher.db"

    @property
    def import_path(self) -> Path:
        return self.data_dir / "portfolio_import.yaml"

    @property
    def isin_cache_path(self) -> Path:
        return self.data_dir / "isin_cache.yaml"

    def alert_cfg(self, ticker_overrides: dict | None = None) -> dict:
        """Alert-Konfiguration für eine Aktie: global + Overrides der Aktie."""
        return deep_merge(self.cfg["alerts"], ticker_overrides or {})


def load_settings(config_dir: str | Path | None = None, data_dir: str | Path | None = None) -> Settings:
    root = Path(__file__).resolve().parent.parent
    config_dir = Path(config_dir or os.environ.get("PORTWATCHER_CONFIG_DIR") or root / "config")
    data_dir = Path(data_dir or os.environ.get("PORTWATCHER_DATA_DIR") or root / "data")
    data_dir.mkdir(parents=True, exist_ok=True)

    from . import usersettings
    user = usersettings.load(data_dir)
    file_cfg = _read_yaml(config_dir / "config.yaml")
    # Alte config.yaml ohne "key": der Schlüssel aus den Vorgaben darf dann nicht stehen bleiben
    if isinstance(file_cfg.get("benchmark"), dict) and "key" not in file_cfg["benchmark"]:
        file_cfg["benchmark"] = {"key": None, **file_cfg["benchmark"]}
    cfg = deep_merge(deep_merge(DEFAULTS, file_cfg), user.get("config") or {})
    watch = _read_yaml(config_dir / "watchlist.yaml").get("watchlist") or []
    port = _read_yaml(config_dir / "portfolio.yaml")
    tg = user.get("telegram") or {}
    env_token, env_chat = os.environ.get("TELEGRAM_BOT_TOKEN") or None, os.environ.get("TELEGRAM_CHAT_ID") or None

    return Settings(
        config_dir=config_dir,
        data_dir=data_dir,
        cfg=cfg,
        watchlist=[w for w in watch if isinstance(w, dict)],
        portfolio_manual=[p for p in (port.get("positions") or []) if isinstance(p, dict)],
        portfolio_overrides=[o for o in (port.get("overrides") or []) if isinstance(o, dict)],
        telegram_token=env_token or tg.get("token") or None,
        telegram_chat_id=env_chat or (str(tg["chat_id"]) if tg.get("chat_id") else None),
        user=user,
        env_lang=bool(os.environ.get("PORTWATCHER_LANG")),
        env_telegram=bool(env_token),
    )
