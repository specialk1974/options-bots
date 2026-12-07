"""Momentum: buy a call when the fast EMA crosses above the slow EMA with price above
VWAP (puts on the mirror image). Exit on profit target, stop, or the trend flipping."""
from __future__ import annotations

from .base import Context, OrderPlan, Signal, Strategy


class Momentum(Strategy):
    name = "momentum"
    label = "Momentum"
    defaults = {
        "dte": 1, "ema_fast": 9, "ema_slow": 21, "rsi_len": 14,
        "rsi_bull_min": 52, "rsi_bull_max": 72, "rsi_bear_min": 28, "rsi_bear_max": 48,
        "otm_steps": 0, "take_profit_pct": 0.35, "stop_loss_pct": 0.20,
        "max_hold_minutes": 90, "size_pct": 0.15, "max_contracts": 10,
        "max_trades_per_day": 4, "cooldown_minutes": 10, "max_spread_pct": 0.15,
        "entry_start": "09:45", "entry_end": "15:15",
    }

    def entry(self, ctx: Context):
        p = ctx.p
        if len(ctx.closes) < p["ema_slow"] + 2:
            return None
        f, s = ctx.ema(p["ema_fast"]), ctx.ema(p["ema_slow"])
        r = ctx.rsi(p["rsi_len"])[-1]
        vw = ctx.vwap()[-1]
        c = ctx.closes[-1]
        crossed_up = f[-2] <= s[-2] and f[-1] > s[-1]
        crossed_dn = f[-2] >= s[-2] and f[-1] < s[-1]
        if crossed_up and c > vw and p["rsi_bull_min"] <= r <= p["rsi_bull_max"]:
            return Signal("bull", f"EMA{p['ema_fast']} crossed above EMA{p['ema_slow']}, above VWAP, RSI {r:.0f}")
        if crossed_dn and c < vw and p["rsi_bear_min"] <= r <= p["rsi_bear_max"]:
            return Signal("bear", f"EMA{p['ema_fast']} crossed below EMA{p['ema_slow']}, below VWAP, RSI {r:.0f}")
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
