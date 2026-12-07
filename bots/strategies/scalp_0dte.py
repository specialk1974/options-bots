"""0DTE scalp: same-day options on quick moves. Two setups:
1) opening-range breakout (break of the first N minutes' high/low, with VWAP agreeing)
2) trend pullback (trend up + RSI dips below 40 then turns up; mirror for puts).
Small profit targets, tight stops, short holding time."""
from __future__ import annotations

from .base import Context, OrderPlan, Signal, Strategy


class Scalp0DTE(Strategy):
    name = "scalp_0dte"
    label = "0DTE Scalp"
    defaults = {
        "dte": 0, "opening_range_minutes": 15, "ema_fast": 9, "ema_slow": 21, "rsi_len": 7,
        "pullback_rsi_low": 35, "pullback_rsi_high": 65,
        "otm_steps": 0, "take_profit_pct": 0.20, "stop_loss_pct": 0.12,
        "max_hold_minutes": 20, "size_pct": 0.10, "max_contracts": 10,
        "max_trades_per_day": 6, "cooldown_minutes": 5, "max_spread_pct": 0.12,
        "entry_start": "09:45", "entry_end": "15:00",
    }

    def entry(self, ctx: Context):
        p = ctx.p
        n = p["opening_range_minutes"]
        if len(ctx.bars) < max(n + 1, p["ema_slow"] + 2):
            return None
        orb = ctx.bars[:n]
        hi, lo = max(b["h"] for b in orb), min(b["l"] for b in orb)
        c, prev = ctx.closes[-1], ctx.closes[-2]
        vw = ctx.vwap()[-1]
        if prev <= hi < c and c > vw:
            return Signal("bull", f"broke opening-range high {hi:.2f}")
        if prev >= lo > c and c < vw:
            return Signal("bear", f"broke opening-range low {lo:.2f}")
        f, s = ctx.ema(p["ema_fast"])[-1], ctx.ema(p["ema_slow"])[-1]
        r = ctx.rsi(p["rsi_len"])
        if f > s and c > vw and r[-2] < p["pullback_rsi_low"] <= r[-1]:
            return Signal("bull", f"pullback in uptrend, RSI turned up {r[-1]:.0f}")
        if f < s and c < vw and r[-2] > p["pullback_rsi_high"] >= r[-1]:
            return Signal("bear", f"bounce in downtrend, RSI turned down {r[-1]:.0f}")
        return None

    def plan(self, ctx: Context, sig: Signal):
        right = "C" if sig.direction == "bull" else "P"
        q = self.pick_long(ctx, right, ctx.p["otm_steps"])
        if not q:
            return None
        word = "call" if right == "C" else "put"
        return OrderPlan("long_option", sig.direction, [(q, "long")],
                         f"Long {ctx.symbol} {q.strike:g} {word} exp {q.expiry:%b %d}")
