from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from ..models import Leg, OptionQuote, Position
from ..util import ema, parse_hhmm, rsi, vwap


@dataclass
class Signal:
    direction: str  # "bull" or "bear"
    reason: str


@dataclass
class OrderPlan:
    kind: str                 # "long_option" or "credit_spread"
    direction: str
    legs: list[tuple[OptionQuote, str]]   # (quote, "long"/"short")
    description: str


class Context:
    """Everything a strategy looks at on one tick."""

    def __init__(self, now: datetime, symbol: str, bars: list[dict], price: float, data, params: dict):
        self.now = now
        self.symbol = symbol
        self.bars = bars
        self.price = price
        self.data = data
        self.p = params
        self.closes = [b["c"] for b in bars]
        self._cache: dict = {}

    def ema(self, n: int) -> list[float]:
        return self._cache.setdefault(("ema", n), ema(self.closes, n))

    def rsi(self, n: int = 14) -> list[float]:
        return self._cache.setdefault(("rsi", n), rsi(self.closes, n))

    def vwap(self) -> list[float]:
        return self._cache.setdefault("vwap", vwap(self.bars))

    def trend(self, n: int = 50, lookback: int = 10) -> int:
        """Bigger-picture trend: +1 up, -1 down, 0 unclear (price vs a slow EMA and its slope)."""
        if len(self.closes) < n + lookback:
            return 0
        e = self.ema(n)
        c = self.closes[-1]
        if c > e[-1] and e[-1] > e[-lookback]:
            return 1
        if c < e[-1] and e[-1] < e[-lookback]:
            return -1
        return 0

    def ema_gap(self, fast: int, slow: int) -> float:
        """Distance between two EMAs as a fraction of price (small = choppy market)."""
        if not self.closes:
            return 0.0
        return abs(self.ema(fast)[-1] - self.ema(slow)[-1]) / self.closes[-1]

    def volume_surge(self, n: int = 20) -> float:
        if len(self.bars) < n + 1:
            return 1.0
        avg = sum(b["v"] for b in self.bars[-n - 1:-1]) / n
        return self.bars[-1]["v"] / avg if avg else 1.0

    def lunch(self) -> bool:
        t = self.now.time()
        return self.p.get("skip_lunch", False) and parse_hhmm("11:30") <= t < parse_hhmm("13:00")


# Settings every strategy understands. Both features start OFF, so nothing changes until you turn
# them on (in config.yaml, or by applying a setup from the Backtest Lab).
COMMON_DEFAULTS = {
    # Trailing stop. Once a trade is up trail_after_pct, it closes if it gives back trail_giveback_pct
    # from its best point (e.g. peaks at +40%, closes at +28% with a 0.12 give-back). While trailing
    # is on there is no fixed profit target, so a winner can keep running. None = off.
    "trail_after_pct": None,
    "trail_giveback_pct": 0.12,
    # Trade size. "fixed" = the strategy's own size_pct / risk_pct of the bot's money.
    # "risk" = size each trade so that hitting the stop loss costs about risk_per_trade_pct of the bot's
    # money, and trade smaller (x shrink_factor) after shrink_after_losses losses in a row.
    "sizing": "fixed",
    "risk_per_trade_pct": 0.03,
    "shrink_after_losses": 2,
    "shrink_factor": 0.5,
}


class Strategy:
    name = "base"
    label = "Base"
    defaults: dict = {}

    # --- to implement ---
    def entry(self, ctx: Context) -> Optional[Signal]:
        raise NotImplementedError

    def plan(self, ctx: Context, sig: Signal) -> Optional[OrderPlan]:
        raise NotImplementedError

    # --- what the bot is watching, for the trading-room screens ---
    looking_for = "a setup"

    def checks(self, ctx: Context, side: str) -> list[tuple[str, bool]]:
        """The entry conditions for one side ("bull"/"bear"), each with whether it is met right now."""
        return []

    def scan(self, ctx: Context) -> dict:
        p = ctx.p
        if len(ctx.closes) < 3:
            return {"looking_for": self.looking_for, "side": None, "checks": [], "ready": 0}
        f, s = ctx.ema(p.get("ema_fast", 9))[-1], ctx.ema(p.get("ema_slow", 21))[-1]
        side = "bull" if f >= s else "bear"
        try:
            checks = [{"t": t, "ok": bool(ok)} for t, ok in self.checks(ctx, side)]
        except (IndexError, ZeroDivisionError, ValueError):
            checks = []
        ready = round(100 * sum(c["ok"] for c in checks) / len(checks)) if checks else 0
        return {"looking_for": self.looking_for, "side": side, "checks": checks, "ready": ready}

    # --- shared exits: trailing stop, profit target, stop loss, max hold time ---
    def exit(self, ctx: Context, pos: Position) -> Optional[str]:
        p = ctx.p
        r = pos.return_pct
        best = max(pos.meta.get("best", 0.0), r)
        pos.meta["best"] = best
        la = p.get("lock_after_pct")
        if la and best >= la and r <= p.get("lock_at_pct", 0.02):
            return f"locked in profit (peaked +{best:.0%})"
        ta = p.get("trail_after_pct")
        trailing = bool(ta) and ta > 0
        if trailing and best >= ta and r <= best - p.get("trail_giveback_pct", 0.12):
            return f"trailing stop +{r:.0%} (peaked +{best:.0%})"
        if trailing and pos.kind == "long_option":
            if r <= -p["stop_loss_pct"]:
                return f"stop loss {r:.0%}"
        elif trailing:
            if r >= 0.97:   # a spread can't make more than its credit: take it once almost all is kept
                return f"kept {r:.0%} of credit"
            if r <= -p["stop_loss_pct"]:
                return f"spread stop ({r:.0%} of credit)"
        elif pos.kind == "long_option":
            if r >= p["take_profit_pct"]:
                return f"profit target +{r:.0%}"
            if r <= -p["stop_loss_pct"]:
                return f"stop loss {r:.0%}"
        else:
            if r >= p["take_profit_pct"]:
                return f"kept {r:.0%} of credit"
            if r <= -p["stop_loss_pct"]:
                return f"spread stop ({r:.0%} of credit)"
        mh = p.get("max_hold_minutes")
        if mh and ctx.now - pos.opened_at >= timedelta(minutes=mh):
            return f"time stop ({mh} min)"
        return None

    # --- helpers for picking contracts ---
    @staticmethod
    def pick_long(ctx: Context, right: str, otm_steps: int) -> Optional[OptionQuote]:
        exp = ctx.data.expiry_for(ctx.symbol, ctx.p["dte"])
        px = ctx.price
        chain = ctx.data.option_chain(ctx.symbol, exp, right, px * 0.97, px * 1.03)
        chain = [q for q in chain if q.ask > 0 and q.bid > 0]
        if not chain:
            return None
        chain.sort(key=lambda q: q.strike)
        atm = min(range(len(chain)), key=lambda i: abs(chain[i].strike - px))
        i = atm + otm_steps if right == "C" else atm - otm_steps
        i = max(0, min(len(chain) - 1, i))
        q = chain[i]
        if (q.ask - q.bid) / max(q.mid, 0.01) > ctx.p.get("max_spread_pct", 0.15):
            return None  # bid/ask too wide, skip
        return q

    @staticmethod
    def pick_credit_spread(ctx: Context, direction: str) -> Optional[tuple[OptionQuote, OptionQuote]]:
        p = ctx.p
        right = "P" if direction == "bull" else "C"
        exp = ctx.data.expiry_for(ctx.symbol, p["dte"])
        px = ctx.price
        chain = ctx.data.option_chain(ctx.symbol, exp, right, px * 0.95, px * 1.05)
        by_strike = {round(q.strike, 2): q for q in chain if q.ask > 0}
        if not by_strike:
            return None
        td = p.get("short_delta")
        with_delta = [q for q in by_strike.values() if q.delta is not None]
        if td and len(with_delta) >= 3:
            otm = [q for q in with_delta if (q.strike < px if right == "P" else q.strike > px) and abs(q.delta) <= td + 0.05]
            if otm:
                short = min(otm, key=lambda q: abs(abs(q.delta) - td))
                kl = round(short.strike - p["width"], 2) if right == "P" else round(short.strike + p["width"], 2)
                if kl in by_strike:
                    return short, by_strike[kl]
        if right == "P":
            target = px * (1 - p["short_otm_pct"])
            shorts = [k for k in by_strike if k <= target]
            if not shorts:
                return None
            ks = max(shorts)
            kl = round(ks - p["width"], 2)
        else:
            target = px * (1 + p["short_otm_pct"])
            shorts = [k for k in by_strike if k >= target]
            if not shorts:
                return None
            ks = min(shorts)
            kl = round(ks + p["width"], 2)
        if kl not in by_strike:
            return None
        return by_strike[ks], by_strike[kl]


def in_window(now: datetime, start: str, end: str) -> bool:
    return parse_hhmm(start) <= now.time() < parse_hhmm(end)
