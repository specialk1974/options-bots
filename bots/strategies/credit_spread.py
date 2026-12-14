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
        "short_delta": 0.15,          # short strike ~85% chance to expire worthless (when deltas are available)
        "short_otm_pct": 0.008,       # otherwise: short strike ~0.8% away from the price
        "width": 2.0, "min_credit": 0.06,
        "take_profit_pct": 0.50, "stop_loss_pct": 1.50,
        "lock_after_pct": 0.35, "lock_at_pct": 0.15,
        "max_hold_minutes": None, "risk_pct": 0.10, "max_contracts": 10,
        "max_trades_per_day": 2, "cooldown_minutes": 30,
        "entry_start": "10:00", "entry_end": "14:30",
        # which side to sell (v1.20): "trend" = the original rules below; "ema" = side of EMA9 vs EMA21;
        # "vwap" = side of VWAP; "fade" = against a stretch from VWAP; "open" = the way the day has gone
        # since the first minute; "put" / "call" = always that side
        "signal": "trend", "min_bars": 60, "fade_dev": 0.002,
    }

    looking_for = "a steady trend to sell a spread against"

    def checks(self, ctx: Context, side: str):
        p = ctx.p
        bull = side == "bull"
        f, s = ctx.ema(p["ema_fast"])[-1], ctx.ema(p["ema_slow"])[-1]
        c, vw = ctx.closes[-1], ctx.vwap()[-1]
        r = ctx.rsi(14)[-1]
        lo, hi = (45, 75) if bull else (25, 55)
        return [
            ("60+ minutes of data", len(ctx.closes) >= 60),
            (f"EMA{p['ema_fast']} {'above' if bull else 'below'} EMA{p['ema_slow']}", f > s if bull else f < s),
            (f"price {'above' if bull else 'below'} VWAP {vw:.2f}", c > vw if bull else c < vw),
            (f"slow trend {'up' if bull else 'down'}", ctx.trend() == (1 if bull else -1)),
            (f"RSI {r:.0f} in {lo}-{hi}", lo <= r <= hi),
        ]

    def entry(self, ctx: Context):
        p = ctx.p
        if len(ctx.closes) < max(2, p.get("min_bars", 60)):
            return None
        f, s = ctx.ema(p["ema_fast"])[-1], ctx.ema(p["ema_slow"])[-1]
        c, vw = ctx.closes[-1], ctx.vwap()[-1]
        mode = p.get("signal", "trend")
        if mode == "ema":
            return Signal("bull", "EMAs pointing up") if f > s else Signal("bear", "EMAs pointing down")
        if mode == "vwap":
            return Signal("bull", "above VWAP") if c > vw else Signal("bear", "below VWAP")
        if mode == "fade":
            d = c / vw - 1
            if d > p.get("fade_dev", 0.002):
                return Signal("bear", f"stretched {d:.2%} above VWAP")
            if d < -p.get("fade_dev", 0.002):
                return Signal("bull", f"stretched {-d:.2%} below VWAP")
            return None
        if mode == "open":
            return Signal("bull", "up on the day") if c > ctx.closes[0] else Signal("bear", "down on the day")
        if mode == "put":
            return Signal("bull", "sells put spreads every time")
        if mode == "call":
            return Signal("bear", "sells call spreads every time")
        r = ctx.rsi(14)[-1]
        tr = ctx.trend()
        if f > s and c > vw and tr == 1 and 45 <= r <= 75:
            return Signal("bull", "uptrend: EMAs up, above VWAP and the slow trend")
        if f < s and c < vw and tr == -1 and 25 <= r <= 55:
            return Signal("bear", "downtrend: EMAs down, below VWAP and the slow trend")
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
