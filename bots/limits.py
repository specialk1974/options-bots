"""Per-bot trading limits you can change from the dashboard (the ⚙ Settings button on each bot).

They sit on top of config.yaml and the Backtest Lab, change from the bot's next check
(an open trade keeps its rules) and are saved so they survive restarts.
"""
from __future__ import annotations

import re

# key: (type, low, high, label). Percent settings are stored as fractions (0.20 = 20%).
FIELDS = {
    "max_trades_per_day": (int, 1, 100, "Max trades per day"),
    "max_losses_per_day": (int, 0, 100, "Stop after this many losing trades in a day (0 = no limit)"),
    "cooldown_minutes": (int, 0, 240, "Wait between trades (minutes)"),
    "take_profit_pct": (float, 0.01, 5.0, "Take profit"),
    "stop_loss_pct": (float, 0.01, 5.0, "Stop loss"),
    "max_hold_minutes": (int, 0, 390, "Close after this many minutes (0 = no limit)"),
    "size_pct": (float, 0.01, 1.0, "Money per trade (% of the bot's money)"),
    "risk_pct": (float, 0.01, 1.0, "Max loss per trade (% of the bot's money)"),
    "max_contracts": (int, 1, 500, "Max contracts per trade"),
    "entry_start": (str, None, None, "First entry (NY time)"),
    "entry_end": (str, None, None, "Last entry (NY time)"),
}
# "Save for all bots" copies only these; take profit, stop loss and sizing mean different things per strategy.
SHARED = ("max_trades_per_day", "max_losses_per_day", "cooldown_minutes", "entry_start", "entry_end")
NONE_WHEN_ZERO = ("max_losses_per_day", "max_hold_minutes")
_HHMM = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")


def fields_for(params: dict) -> list[str]:
    """The settings that mean something for this strategy (credit spreads size by risk_pct, others by size_pct)."""
    keys = list(FIELDS)
    keys.remove("risk_pct" if "risk_pct" not in params else "size_pct")
    return keys


def clean(raw: dict) -> dict:
    out = {}
    for k, v in (raw or {}).items():
        if k not in FIELDS or v is None or v == "":
            continue
        typ, lo, hi, label = FIELDS[k]
        if typ is str:
            v = str(v).strip()
            if not _HHMM.match(v):
                raise ValueError(f"{label} must be a time like 09:45")
            h, m = v.split(":")
            out[k] = f"{int(h):02d}:{m}"
            continue
        try:
            v = typ(float(v))
        except (TypeError, ValueError):
            raise ValueError(f"{label} must be a number")
        out[k] = min(max(v, lo), hi)
    for k in NONE_WHEN_ZERO:
        if out.get(k) == 0:
            out[k] = None
    if out.get("entry_start") and out.get("entry_end") and out["entry_start"] >= out["entry_end"]:
        raise ValueError("First entry must be before last entry")
    return out


def view(params: dict) -> dict:
    """Current values for the form (None limits shown as 0)."""
    return {k: (params.get(k) if params.get(k) is not None else (0 if k in NONE_WHEN_ZERO else None))
            for k in fields_for(params)}


def show(k: str, v) -> str:
    """A value the way people read it, for the activity feed."""
    if v is None:
        return "no limit"
    if k.endswith("_pct"):
        return f"{v * 100:g}%"
    return str(v)
