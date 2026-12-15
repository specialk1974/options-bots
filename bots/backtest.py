"""Backtest one bot on past trading days, as fast as the computer can go.

It runs the real engine, strategies, exits and sizing on a private in-memory paper account, so
the result is what the bot itself would have done. Nothing touches your real paper account.

Stock prices are real minute bars (from Alpaca) when your keys are set, otherwise simulated days.
Option prices are worked out from the stock price with a standard pricing model (Black-Scholes),
the same way Replay mode does, because the free data plan has no history of option quotes. Treat
results as a comparison between settings, not as an exact forecast of profit.
"""
from __future__ import annotations

import copy
from collections import Counter
from datetime import datetime

from . import autoswitch as AS
from .broker import SimBroker
from .data import ReplayData
from .engine import Engine
from .risk import RiskManager
from .store import Store
from .strategies import STRATEGIES

# The settings the Backtest Lab lets you change, with their limits. Everything else comes from
# config.yaml / the strategy's built-in defaults.
FIELDS = {
    "take_profit_pct": (float, 0.01, 5.0),
    "stop_loss_pct": (float, 0.01, 50.0),       # credit spreads: 50 = effectively no stop
    "max_hold_minutes": (int, 0, 390),          # 0 = no time limit
    "max_trades_per_day": (int, 1, 20),
    "cooldown_minutes": (int, 0, 120),          # wait this long after a trade closes before the next one
    "max_losses_per_day": (int, 0, 20),         # stop for the day after this many losers (0 = no limit)
    "skip_lunch": (bool, None, None),           # sit out 11:30 AM - 1 PM ET
    "need_trend": (bool, None, None),           # only trade with the bigger trend
    "min_volume_surge": (float, 1.0, 5.0),      # 0DTE scalp: breakout volume vs the 20-minute average
    "trail_after_pct": (float, 0.0, 5.0),       # 0 = trailing stop off
    "trail_giveback_pct": (float, 0.01, 2.0),
    "sizing": (str, ("fixed", "risk"), None),
    "risk_per_trade_pct": (float, 0.001, 0.2),
    "shrink_after_losses": (int, 0, 20),        # 0 = never shrink
    "shrink_factor": (float, 0.1, 1.0),
    # credit spreads (v1.20)
    "signal": (str, ("trend", "ema", "vwap", "fade", "open", "put", "call"), None),
    "short_delta": (float, 0.02, 0.6),
    "width": (float, 0.5, 20.0),
    "min_credit": (float, 0.0, 5.0),
    "risk_pct": (float, 0.005, 0.5),
    "min_bars": (int, 2, 390),
    "fade_dev": (float, 0.0, 0.05),
    "lock_after_pct": (float, 0.0, 5.0),        # 0 = off
    "lock_at_pct": (float, -1.0, 5.0),
    "entry_start": ("hhmm", None, None),
    "entry_end": ("hhmm", None, None),
}


def clean_settings(raw: dict) -> dict:
    """Keep only the lab's settings, as the right type and within limits."""
    out = {}
    for k, v in (raw or {}).items():
        if k not in FIELDS or v is None or v == "":
            continue
        typ, lo, hi = FIELDS[k]
        if typ is bool:
            out[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
            continue
        if typ == "hhmm":
            v = str(v).strip()
            h, _, m = v.partition(":")
            if not (h.isdigit() and m.isdigit() and 9 <= int(h) <= 16 and 0 <= int(m) < 60):
                raise ValueError(f"{k} must be a New York time like 10:30")
            out[k] = f"{int(h):02d}:{int(m):02d}"
            continue
        if typ is str:
            if v not in lo:
                raise ValueError(f"{k} must be one of {', '.join(lo)}")
            out[k] = v
            continue
        v = typ(float(v))
        out[k] = min(max(v, lo), hi)
    if out.get("trail_after_pct") == 0:
        out["trail_after_pct"] = None
    if out.get("max_hold_minutes") == 0:
        out["max_hold_minutes"] = None
    if out.get("lock_after_pct") == 0:
        out["lock_after_pct"] = None
    return out


# Ready-made setups the lab can load into a form. Nothing uses them until you test one and click Apply.
# "More trades": same size per trade, but more trades a day. Shorter waits between trades, no lunch
# break, a looser entry filter, and a trailing stop so winners pay for the extra losers. Picked from
# backtests comparing profit per day and drawdown, not win rate (the win rate goes down).
# Credit spreads are left out: in every backtest more spread trades only lost more money.
PRESETS = {
    "more_trades": {
        "label": "More trades",
        "about": "Same size per trade, more trades a day: shorter cooldown, no lunch break, looser entry filter, "
                 "trailing stop. Expect a lower win rate; judge it by profit per day and the biggest drop.",
        "settings": {
            "momentum": {"max_trades_per_day": 8, "cooldown_minutes": 5, "skip_lunch": False, "need_trend": False,
                         "trail_after_pct": 0.15, "trail_giveback_pct": 0.08},
            "scalp_0dte": {"max_trades_per_day": 8, "cooldown_minutes": 3, "max_losses_per_day": 3,
                           "skip_lunch": False, "min_volume_surge": 1.15,
                           "trail_after_pct": 0.15, "trail_giveback_pct": 0.08},
        },
    },
}


def lab_view(params: dict) -> dict:
    """The lab's settings out of a bot's full settings, for filling in the form."""
    v = {k: params.get(k) for k in FIELDS}
    v["trail_after_pct"] = v["trail_after_pct"] or 0
    v["max_hold_minutes"] = v["max_hold_minutes"] or 0
    return v


class HistoryData(ReplayData):
    """Past days played back one minute per step with no waiting."""
    is_replay = False   # the engine shouldn't save a replay position for these runs

    def __init__(self, symbols: list[str], days: list):
        super().__init__(symbols, days=len(days), loader=lambda _s, _n: days, seconds_per_minute=0)


def run(cfg: dict, bot_id: str, strategy: str, settings: dict, days: list, saved_lab: dict | None = None,
        progress=None, cancelled=None, option_store=None) -> dict:
    """Backtest one bot with one setup. days = [(date, {symbol: [bar, ...]}), ...]."""
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy}")
    base = next(b for b in cfg["bots"] if b["id"] == bot_id)
    bot_cfg = copy.deepcopy(base)
    bot_cfg.update(strategy=strategy, enabled=True)
    ov = dict((bot_cfg.get("overrides") or {}).get(strategy, {}) or {})
    ov.update((saved_lab or {}).get(strategy, {}) or {})
    ov.update(settings)
    bot_cfg["overrides"] = {strategy: ov}
    alloc = float(bot_cfg["allocation"])
    c = dict(cfg, bots=[bot_cfg], auto_switch={"enabled": False}, starting_balance=alloc)
    store = Store(":memory:")
    store.add_equity = lambda *a, **k: None   # the lab keeps its own day-by-day curve
    store.set("fixed_dup_strategies", True)
    sym = bot_cfg["symbol"].upper()
    if option_store is not None:   # real past option prices instead of modelled ones
        from .option_history import RealOptionsHistoryData
        dte = int({**STRATEGIES[strategy].defaults, **((cfg.get("strategy_defaults") or {}).get(strategy) or {}), **ov}.get("dte", 0))
        data = RealOptionsHistoryData([sym], days, option_store, dte)
    else:
        data = HistoryData([sym], days)
    eng = Engine(c, data, SimBroker(float(cfg.get("fee_per_contract", 0))), store, RiskManager({}))
    eng.note = lambda *a, **k: None           # no activity feed for lab runs
    bot = eng.bots[0]
    daily = []
    day_i = -1
    while not data.finished:
        if cancelled and cancelled():
            raise InterruptedError("cancelled")
        if data.day_i != day_i:
            if day_i >= 0:
                daily.append(_day_row(eng, days[day_i][0]))
            day_i = data.day_i
            if progress:
                progress(day_i, len(days))
        data.step(sleep=False)
        eng.tick()
    if bot.position:   # shouldn't happen (bots flatten at 3:55 PM), but never leave one open
        eng.close(bot, "end of backtest")
    daily.append(_day_row(eng, days[day_i][0]))
    out = summarize(store.trades(), daily, alloc, eng.bots[0].params(strategy))
    if option_store is not None:
        u = data.used
        out["real_option_share"] = round(100 * u["real"] / max(1, u["real"] + u["model"]), 1)
    return out


def _day_row(eng: Engine, d) -> dict:
    return {"date": d.isoformat(), "equity": round(eng.equity(), 2),
            "pnl": round(sum(t["pnl"] for t in eng.store.trades() if t["closed_at"][:10] == d.isoformat()), 2)}


def summarize(trades: list[dict], daily: list[dict], start: float, params: dict) -> dict:
    st = AS.stats(trades)
    peak, dd, eq = start, 0.0, start
    for t in reversed(trades):                 # oldest first
        eq += t["pnl"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    days_traded = len(daily)
    green = sum(1 for d in daily if d["pnl"] > 0)
    red = sum(1 for d in daily if d["pnl"] < 0)
    pf = st["profit_factor"]
    return {
        "trades": st["trades"], "win_rate": st["win_rate"], "pnl": st["pnl"],
        "return_pct": round(100 * st["pnl"] / start, 2) if start else None,
        "profit_factor": None if pf == float("inf") else round(pf, 2),
        "avg_win": st["avg_win"], "avg_loss": st["avg_loss"], "per_trade": round(st["per_trade"], 2),
        "score": st["score"], "max_drawdown": round(dd, 2),
        "max_drawdown_pct": round(100 * dd / start, 2) if start else None,
        "days": days_traded, "green_days": green, "red_days": red,
        "best_day": max((d["pnl"] for d in daily), default=0), "worst_day": min((d["pnl"] for d in daily), default=0),
        "avg_contracts": round(sum(t["qty"] for t in trades) / len(trades), 1) if trades else 0,
        "exit_reasons": Counter(_reason_kind(t["exit_reason"]) for t in trades).most_common(),
        "daily": daily, "start": start,
        "recent_trades": [{k: t[k] for k in ("opened_at", "closed_at", "description", "qty", "entry_price",
                                             "exit_price", "pnl", "exit_reason")} for t in trades[:150]],
        "settings": lab_view(params),
    }


def _reason_kind(r: str) -> str:
    r = (r or "").lower()
    for key, label in (("trailing", "trailing stop"), ("locked", "locked in profit"), ("profit target", "profit target"),
                       ("kept", "profit target"), ("stop", "stop loss"), ("time stop", "time limit"),
                       ("trend flipped", "trend flipped"), ("end of day", "end of day")):
        if key in r:
            return "time limit" if "time stop" in r else label
    return r or "other"


def now_label() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
