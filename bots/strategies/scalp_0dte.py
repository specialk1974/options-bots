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
        "pullback_rsi_low": 35, "pullback_rsi_high": 65, "min_volume_surge": 1.3,
        "need_trend": True,
        "otm_steps": -1, "take_profit_pct": 0.10, "stop_loss_pct": 0.20,
        "lock_after_pct": 0.06, "lock_at_pct": 0.015,
        "max_hold_minutes": 25, "size_pct": 0.10, "max_contracts": 10,
        "max_trades_per_day": 3, "max_losses_per_day": 2, "cooldown_minutes": 8, "max_spread_pct": 0.06,
        "entry_start": "09:45", "entry_end": "15:00", "skip_lunch": True,
    }

    looking_for = "opening-range breakout on volume, or a pullback in the trend"

    def checks(self, ctx: Context, side: str):
        p = ctx.p
        bull = side == "bull"
        n = p["opening_range_minutes"]
        c, vw = ctx.closes[-1], ctx.vwap()[-1]
        out = []
        if len(ctx.bars) > n:
            orb = ctx.bars[:n]
            lvl = max(b["h"] for b in orb) if bull else min(b["l"] for b in orb)
            out.append((f"break of opening-range {'high' if bull else 'low'} {lvl:.2f}", c > lvl if bull else c < lvl))
        else:
            out.append((f"opening range ({n} min) still forming", False))
        sv = ctx.volume_surge()
        r = ctx.rsi(p["rsi_len"])[-1]
        out += [
            (f"volume {sv:.1f}x avg (need {p['min_volume_surge']}x)", sv >= p["min_volume_surge"]),
            (f"price {'above' if bull else 'below'} VWAP {vw:.2f}", c > vw if bull else c < vw),
            (f"RSI {r:.0f} turning {'up from' if bull else 'down from'} {p['pullback_rsi_low'] if bull else p['pullback_rsi_high']}",
             (r >= p["pullback_rsi_low"]) if bull else (r <= p["pullback_rsi_high"])),
            (f"trend {'up' if bull else 'down'}", ctx.trend(30, 5) == (1 if bull else -1) or not p["need_trend"]),
            ("outside lunch hour", not ctx.lunch()),
        ]
        return out

    def entry(self, ctx: Context):
        p = ctx.p
        n = p["opening_range_minutes"]
        if len(ctx.bars) < max(n + 1, p["ema_slow"] + 2) or ctx.lunch():
            return None
        orb = ctx.bars[:n]
        hi, lo = max(b["h"] for b in orb), min(b["l"] for b in orb)
        c, prev = ctx.closes[-1], ctx.closes[-2]
        vw = ctx.vwap()[-1]
        tr = ctx.trend(30, 5) if p["need_trend"] else 0
        surge = ctx.volume_surge() >= p["min_volume_surge"]
        if prev <= hi < c and c > vw and surge and tr >= 0:
            return Signal("bull", f"broke opening-range high {hi:.2f} on strong volume")
        if prev >= lo > c and c < vw and surge and tr <= 0:
            return Signal("bear", f"broke opening-range low {lo:.2f} on strong volume")
        f, s = ctx.ema(p["ema_fast"])[-1], ctx.ema(p["ema_slow"])[-1]
        r = ctx.rsi(p["rsi_len"])
        if f > s and c > vw and r[-2] < p["pullback_rsi_low"] <= r[-1] and (tr == 1 or not p["need_trend"]):
            return Signal("bull", f"pullback in uptrend, RSI turned up {r[-1]:.0f}")
        if f < s and c < vw and r[-2] > p["pullback_rsi_high"] >= r[-1] and (tr == -1 or not p["need_trend"]):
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
