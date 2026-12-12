"""App settings you can change from the dashboard (saved in HOME/settings.json).
They override config.yaml / .env so you never need to edit files by hand."""
from __future__ import annotations

import json
import os

from .paths import HOME

FILE = HOME / "settings.json"
KEYS = ("mode", "alpaca_api_key", "alpaca_secret_key", "paper_orders", "github_token", "auto_update", "replay_speed", "replay_days",
        "reset_demo", "reset_replay", "reset_live",
        "discord_webhook", "alerts_enabled", "alert_trades", "alert_opens", "alert_market", "alert_warnings",
        "alert_app", "alert_replay",
        # real money: LIVE keys are stored apart from the paper keys above and never shown in full
        "real_broker", "real_api_key", "real_secret_key", "real_limits", "real_confirmed_day")


def load() -> dict:
    try:
        return json.loads(FILE.read_text())
    except Exception:
        return {}


def save(changes: dict) -> dict:
    s = load()
    for k, v in changes.items():
        if k in KEYS:
            s[k] = v
    FILE.write_text(json.dumps(s, indent=2))
    try:
        os.chmod(FILE, 0o600)
    except OSError:
        pass
    return s


def public(s: dict) -> dict:
    """Safe to show in the browser: secrets are masked."""
    def mask(v):
        return ("•" * 6 + v[-4:]) if v else ""
    return {"mode": s.get("mode"), "auto_update": s.get("auto_update", True),
            "replay_speed": s.get("replay_speed", 2.0), "replay_days": s.get("replay_days", 5),
            "alpaca_api_key": mask(s.get("alpaca_api_key", "")), "alpaca_secret_key": mask(s.get("alpaca_secret_key", "")),
            "paper_orders": s.get("paper_orders", True),
            "github_token": mask(s.get("github_token", "")),
            "discord_webhook": mask(s.get("discord_webhook", "")),
            "real_broker": s.get("real_broker", "alpaca"),
            "real_api_key": mask(s.get("real_api_key", "")), "real_secret_key": mask(s.get("real_secret_key", "")),
            **{k: s.get(k, v) for k, v in _alert_defaults().items()}}


def _alert_defaults() -> dict:
    from .alerts import DEFAULTS
    return DEFAULTS
