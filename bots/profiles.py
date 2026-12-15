"""Saved setups: a named snapshot of every bot's strategy and Backtest Lab settings.

Kept in HOME/profiles.json, so the same list is there in Live, Replay, Practice and Real money
(each mode still keeps its own paper account and its own current settings). Applying one is
always a click, except that one setup can be picked to load by itself whenever a NEW replay
starts. Nothing is ever applied by itself in real-money mode.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime

from .paths import HOME

FILE = HOME / "profiles.json"
MAX_NAME = 40

# Ready-made setups that ship with the app (they can be loaded but not deleted or overwritten).
# "Real-price tested" comes from the v1.20 overnight search: 20,000 credit spread, 10,000 0DTE Scalp and
# 10,000 Momentum setups tuned on 180 real SPY days, then checked on the next 84 SPY days and 70 IWM days
# they had never seen, also with double trading costs and with no option premium assumed. Only same-day
# credit spreads held up, so every bot sells them, each with its own timing so they don't all trade the
# same moment. risk_pct 0.06 = at most about $300 lost on one trade for a $5,000 bot.
def _cs(**kw):
    return {"strategy": "credit_spread_0dte", "lab_settings": {"credit_spread_0dte": dict(risk_pct=0.06, **kw)}}


BUILT_IN = {
    "Real-price tested (v1.20)": {
        "saved": "built in", "from_mode": "", "builtin": True,
        "bots": {
            "spy": {"name": "SPY Bot", **_cs(signal="call", short_delta=0.5, width=2.0, take_profit_pct=0.9, stop_loss_pct=2.0,
                                             lock_after_pct=0.5, lock_at_pct=0.25, entry_start="14:00", entry_end="15:30",
                                             max_trades_per_day=16, cooldown_minutes=15, min_credit=0.03, min_bars=60)},
            "iwm": {"name": "IWM Bot", **_cs(signal="vwap", short_delta=0.25, width=3.0, take_profit_pct=0.5, stop_loss_pct=50.0,
                                             entry_start="10:00", entry_end="14:30", max_trades_per_day=16, cooldown_minutes=0,
                                             min_credit=0.06, min_bars=30)},
            "qqq-spreads": {"name": "QQQ Spreads", **_cs(signal="trend", short_delta=0.35, width=2.0, take_profit_pct=0.9,
                                                         stop_loss_pct=50.0, lock_after_pct=0.5, lock_at_pct=0.25,
                                                         entry_start="10:30", entry_end="15:30", max_trades_per_day=16,
                                                         cooldown_minutes=30, min_credit=0.06, min_bars=15)},
            "qqq-scalp": {"name": "QQQ Scalper", **_cs(signal="call", short_delta=0.5, width=2.0, take_profit_pct=0.99,
                                                       stop_loss_pct=1.0, lock_after_pct=0.5, lock_at_pct=0.25,
                                                       entry_start="14:00", entry_end="15:30", max_trades_per_day=2,
                                                       cooldown_minutes=0, min_credit=0.03, min_bars=15)},
            "qqq-momo": {"name": "QQQ Momentum", **_cs(signal="ema", short_delta=0.4, width=2.0, take_profit_pct=0.9,
                                                       stop_loss_pct=3.0, entry_start="10:30", entry_end="14:30",
                                                       max_trades_per_day=2, cooldown_minutes=15, min_credit=0.03, min_bars=60)},
        },
    },
}


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write(d: dict):
    FILE.write_text(json.dumps(d, indent=2))


def _all(d: dict) -> dict:
    return {**(d.get("profiles") or {}), **BUILT_IN}


def listing() -> dict:
    d = _load()
    built = [{"name": n, **p} for n, p in BUILT_IN.items()]
    own = [{"name": n, **p} for n, p in sorted((d.get("profiles") or {}).items(), key=lambda x: x[0].lower()) if n not in BUILT_IN]
    return {"profiles": built + own, "replay_auto": d.get("replay_auto") or ""}


def get(name: str) -> dict | None:
    return _all(_load()).get(name)


def clean_name(name: str) -> str:
    name = " ".join(str(name or "").split())[:MAX_NAME]
    if not name:
        raise ValueError("Give the setup a name")
    if name in BUILT_IN:
        raise ValueError("That name belongs to a built-in setup; pick another")
    return name


def save(name: str, engine) -> dict:
    """Save how every bot is set up right now under this name (replaces one with the same name)."""
    name = clean_name(name)
    with engine.lock:
        bots = {b.id: {"name": b.name, "strategy": b.strategy_name, "lab_settings": copy.deepcopy(b.lab_settings)}
                for b in engine.bots}
    d = _load()
    d.setdefault("profiles", {})[name] = {"saved": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                          "from_mode": getattr(engine, "mode", ""), "bots": bots}
    _write(d)
    return listing()


def delete(name: str) -> dict:
    if name in BUILT_IN:
        raise ValueError("Built-in setups can't be deleted")
    d = _load()
    (d.get("profiles") or {}).pop(name, None)
    if d.get("replay_auto") == name:
        d["replay_auto"] = ""
    _write(d)
    return listing()


def set_replay_auto(name: str) -> dict:
    d = _load()
    if name and name not in _all(d):
        raise ValueError("No saved setup with that name")
    d["replay_auto"] = name or ""
    _write(d)
    return listing()


def replay_auto() -> dict | None:
    d = _load()
    n = d.get("replay_auto")
    allp = _all(d)
    return (allp.get(n), n) if n and n in allp else (None, "")
