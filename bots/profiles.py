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


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write(d: dict):
    FILE.write_text(json.dumps(d, indent=2))


def listing() -> dict:
    d = _load()
    return {"profiles": [{"name": n, **p} for n, p in sorted((d.get("profiles") or {}).items(), key=lambda x: x[0].lower())],
            "replay_auto": d.get("replay_auto") or ""}


def get(name: str) -> dict | None:
    return (_load().get("profiles") or {}).get(name)


def clean_name(name: str) -> str:
    name = " ".join(str(name or "").split())[:MAX_NAME]
    if not name:
        raise ValueError("Give the setup a name")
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
    d = _load()
    (d.get("profiles") or {}).pop(name, None)
    if d.get("replay_auto") == name:
        d["replay_auto"] = ""
    _write(d)
    return listing()


def set_replay_auto(name: str) -> dict:
    d = _load()
    if name and name not in (d.get("profiles") or {}):
        raise ValueError("No saved setup with that name")
    d["replay_auto"] = name or ""
    _write(d)
    return listing()


def replay_auto() -> dict | None:
    d = _load()
    n = d.get("replay_auto")
    return ((d.get("profiles") or {}).get(n), n) if n and n in (d.get("profiles") or {}) else (None, "")
