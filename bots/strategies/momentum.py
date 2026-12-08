"""Momentum: buy a call when the fast EMA crosses above the slow EMA with price above
VWAP (puts on the mirror image). Exit on profit target, stop, or the trend flipping."""
from __future__ import annotations

from .base import Context, OrderPlan, Signal, Strategy


class Momentum(Strategy):
    name = "momentum"
    label = "Momentum"
    defaults = {
        "dte": 1, "ema_fast": 9, "ema_slow": 21, "rsi_len": 14,
        "rsi_bull_min": 55, "rsi_bull_max": 70, "rsi_bear_min": 30, "rsi_bear_max": 45,
        "min_ema_gap": 0.0003,        # skip choppy markets where the EMAs are tangled
        "need_trend": True,           # only trade in the direction of the bigger trend
        "otm_steps": 0, "take_profit_pct": 0.20, "stop_loss_pct": 0.25,
        "lock_after_pct": 0.10, "lock_at_pct": 0.03,   # once up 10%, never let it turn into a loss
        "max_hold_minutes": 60, "size_pct": 0.15, "max_contracts": 10,
        "max_trades_per_day": 3, "cooldown_minutes": 15, "max_spread_pct": 0.12,
        "entry_start": "09:50", "entry_end": "15:00", "skip_lunch": True,
    }

    looking_for = "fresh EMA cross with the trend, VWAP and RSI agreeing"

    def checks(self, ctx: Context, side: str):
        p = ctx.p
        bull = side == "bull"
        f, s = ctx.ema(p["ema_fast"]), ctx.ema(p["ema_slow"])
        r = ctx.rsi(p["rsi_len"])[-1]
        c, vw = ctx.closes[-1], ctx.vwap()[-1]
        enough = len(ctx.closes) >= p["ema_slow"] + 4
        cross = enough and any((f[-k - 1] <= s[-k - 1]) if bull else (f[-k - 1] >= s[-k - 1]) for k in range(1, 4))
        lo, hi = (p["rsi_bull_min"], p["rsi_bull_max"]) if bull else (p["rsi_bear_min"], p["rsi_bear_max"])
        tr = ctx.trend()
        return [
            (f"EMA{p['ema_fast']}/{p['ema_slow']} apart, not choppy", ctx.ema_gap(p["ema_fast"], p["ema_slow"]) >= p["min_ema_gap"]),
            (f"fresh cross {'up' if bull else 'down'} in last 3 bars", cross),
            (f"price {'above' if bull else 'below'} VWAP {vw:.2f}", c > vw if bull else c < vw),
            (f"RSI {r:.0f} in {lo}-{hi}", lo <= r <= hi),
            (f"slow trend {'up' if bull else 'down'}", (tr == (1 if bull else -1)) or not p["need_trend"]),
            ("outside lunch hour", not ctx.lunch()),
        ]

    def entry(self, ctx: Context):
        p = ctx.p
        if len(ctx.closes) < p["ema_slow"] + 2 or ctx.lunch():
            return None
        f, s = ctx.ema(p["ema_fast"]), ctx.ema(p["ema_slow"])
        r = ctx.rsi(p["rsi_len"])[-1]
        vw = ctx.vwap()[-1]
        c = ctx.closes[-1]
        if ctx.ema_gap(p["ema_fast"], p["ema_slow"]) < p["min_ema_gap"]:
            return None
        tr = ctx.trend()
        recent_up = any(f[-k - 1] <= s[-k - 1] for k in range(1, 4)) and f[-1] > s[-1]
        recent_dn = any(f[-k - 1] >= s[-k - 1] for k in range(1, 4)) and f[-1] < s[-1]
        if recent_up and c > vw and p["rsi_bull_min"] <= r <= p["rsi_bull_max"] and (tr == 1 or not p["need_trend"]):
            return Signal("bull", f"EMA{p['ema_fast']} crossed above EMA{p['ema_slow']}, uptrend, above VWAP, RSI {r:.0f}")
        if recent_dn and c < vw and p["rsi_bear_min"] <= r <= p["rsi_bear_max"] and (tr == -1 or not p["need_trend"]):
            return Signal("bear", f"EMA{p['ema_fast']} crossed below EMA{p['ema_slow']}, downtrend, below VWAP, RSI {r:.0f}")
        return None

    def plan(self, ctx: Context, sig: Signal):
        right = "C" if sig.direction == "bull" else "P"
        q = self.pick_long(ctx, right, ctx.p["otm_steps"])
        if not q:
            return None
        word = "call" if right == "C" else "put"
        return OrderPlan("long_option", sig.direction, [(q, "long")],
                         f"Long {ctx.symbol} {q.strike:g} {word} exp {q.expiry:%b %d}")

    def exit(self, ctx: Context, pos):
        why = super().exit(ctx, pos)
        if why:
            return why
        p = ctx.p
        if len(ctx.closes) > p["ema_slow"]:
            f, s = ctx.ema(p["ema_fast"])[-1], ctx.ema(p["ema_slow"])[-1]
            if pos.direction == "bull" and f < s:
                return "trend flipped down"
            if pos.direction == "bear" and f > s:
                return "trend flipped up"
        return None
