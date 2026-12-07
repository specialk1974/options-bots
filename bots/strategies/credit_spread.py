"""Credit spreads: sell an out-of-the-money vertical in the direction of the trend.
Uptrend -> bull put spread, downtrend -> bear call spread. Take profit at a % of the
credit, stop when the loss reaches a multiple of the credit."""
from __future__ import annotations

from .base import Context, OrderPlan, Signal, Strategy


class CreditSpread(Strategy):
    name = "credit_spread"
    label = "Credit Spreads"
    defaults = {
        "dte": 1, "ema_fast": 9, "ema_slow": 21,
        "short_otm_pct": 0.005, "width": 2.0, "min_credit": 0.10,
        "take_profit_pct": 0.50, "stop_loss_pct": 1.00,
        "max_hold_minutes": None, "risk_pct": 0.10, "max_contracts": 10,
        "max_trades_per_day": 3, "cooldown_minutes": 20,
        "entry_start": "10:00", "entry_end": "14:30",
    }

    def entry(self, ctx: Context):
        p = ctx.p
        if len(ctx.closes) < p["ema_slow"] + 2:
            return None
        f, s = ctx.ema(p["ema_fast"])[-1], ctx.ema(p["ema_slow"])[-1]
        c, vw = ctx.closes[-1], ctx.vwap()[-1]
        if f > s and c > vw:
            return Signal("bull", "uptrend: EMAs up and above VWAP")
        if f < s and c < vw:
            return Signal("bear", "downtrend: EMAs down and below VWAP")
        return None

    def plan(self, ctx: Context, sig: Signal):
        pair = self.pick_credit_spread(ctx, sig.direction)
        if not pair:
            return None
        short, long_ = pair
        credit = short.bid - long_.ask
        if credit < ctx.p["min_credit"]:
            return None
        kind = "put" if sig.direction == "bull" else "call"
        return OrderPlan("credit_spread", sig.direction, [(short, "short"), (long_, "long")],
                         f"Sell {ctx.symbol} {short.strike:g}/{long_.strike:g} {kind} spread exp {short.expiry:%b %d}")
