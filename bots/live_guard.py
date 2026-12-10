"""Hard safety limits for real-money trading.

The guard sits between the bots and the real-money broker. Every new trade must pass
ALL of these checks, whatever the strategy, the Backtest Lab or the sizing rules say:

  armed            - you typed the confirm phrase today (it runs out at the end of each
                     New York trading day, so the bots never start on real money by themselves)
  allowed bots     - only the bots you ticked may trade real money; the rest stay paused
  max contracts    - a bigger trade is cut down to this size
  max at risk      - the most one trade can lose (premium paid, or spread width minus credit)
  max open trades  - across all bots at once
  max daily loss   - counted from both the app's own numbers and the broker's account
                     value; when hit, everything is closed and trading stops for the day
  day-trade limit  - US brokers allow 3 day trades in 5 days on accounts under $25k
  options level    - credit spreads need a higher options approval than buying options

Closing a trade is never blocked.

The limits can only be changed together with the confirm phrase (POST /api/real/start),
never while real-money trading is running, and never above the CEILINGS below.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field, fields

log = logging.getLogger("live-guard")

CONFIRM_PHRASE = "TRADE REAL MONEY"

# Absolute ceilings: the dashboard and config.yaml can't go above these.
CEILINGS = {"max_contracts_per_trade": 10, "max_open_positions": 5, "max_daily_loss": 5000.0,
            "max_risk_per_trade": 2500.0, "max_day_trades_5d": 1000}


@dataclass
class LiveLimits:
    max_daily_loss: float = 100.0          # dollars, whole account, per day
    max_contracts_per_trade: int = 1
    max_open_positions: int = 1
    max_risk_per_trade: float = 200.0      # dollars one trade can lose at most
    max_day_trades_5d: int = 3             # 0 = off (only if your account is over $25k)
    bots: list = field(default_factory=list)  # bot ids allowed to trade real money

    @staticmethod
    def build(cfg: dict | None, saved: dict | None = None) -> "LiveLimits":
        lim = LiveLimits()
        for src in (cfg or {}, saved or {}):
            for f in fields(LiveLimits):
                if f.name in src and src[f.name] is not None:
                    setattr(lim, f.name, src[f.name])
        return lim.clean()

    def clean(self) -> "LiveLimits":
        """Coerce types and clamp everything to sane, positive values under the ceilings."""
        self.max_daily_loss = min(CEILINGS["max_daily_loss"], max(1.0, float(self.max_daily_loss)))
        self.max_contracts_per_trade = min(CEILINGS["max_contracts_per_trade"], max(1, int(self.max_contracts_per_trade)))
        self.max_open_positions = min(CEILINGS["max_open_positions"], max(1, int(self.max_open_positions)))
        self.max_risk_per_trade = min(CEILINGS["max_risk_per_trade"], max(1.0, float(self.max_risk_per_trade)))
        self.max_day_trades_5d = min(CEILINGS["max_day_trades_5d"], max(0, int(self.max_day_trades_5d)))
        self.bots = [str(b) for b in (self.bots or [])]
        return self

    def to_dict(self) -> dict:
        return asdict(self)


class LiveGuard:
    def __init__(self, limits: LiveLimits, broker, confirmed_day: str | None, today: str):
        self.limits = limits
        self.broker = broker
        self.confirmed_day = confirmed_day
        self.day = today
        self.halted_reason = ""          # set when the daily loss limit is hit (until tomorrow)
        self.account: dict = {}
        self.account_error = ""
        self.mismatch: list[str] = []    # differences between the app's positions and the broker's

    # ------------------------------------------------------------ arming
    @property
    def armed(self) -> bool:
        return self.confirmed_day == self.day and not self.halted_reason

    def new_day(self, today: str):
        if today != self.day:
            self.day = today
            self.halted_reason = ""

    def arm(self, today: str):
        self.day = today
        self.confirmed_day = today

    # ------------------------------------------------------------ account
    def refresh_account(self) -> dict:
        try:
            self.account = self.broker.account()
            self.account_error = ""
        except Exception as e:
            self.account_error = str(e)[:200]
            log.warning("couldn't read the broker account: %s", e)
        return self.account

    def broker_day_loss(self) -> float:
        a = self.account
        if a.get("equity") is None or a.get("last_equity") is None:
            return 0.0
        return max(0.0, a["last_equity"] - a["equity"])

    def check_daily_loss(self, app_day_pnl: float) -> str | None:
        """Returns a reason the first time the daily loss limit is hit."""
        if self.halted_reason:
            return None
        loss = max(-app_day_pnl, self.broker_day_loss())
        if loss >= self.limits.max_daily_loss:
            self.halted_reason = (f"daily loss limit hit (${loss:,.0f} lost, limit ${self.limits.max_daily_loss:,.0f}). "
                                  "Real-money trading is stopped until tomorrow")
            return self.halted_reason
        return None

    # ------------------------------------------------------------ checks
    def bot_allowed(self, bot_id: str) -> bool:
        return bot_id in self.limits.bots

    def cap_qty(self, qty: int, max_loss_each: float) -> int:
        q = min(qty, self.limits.max_contracts_per_trade)
        if max_loss_each > 0:
            q = min(q, int(self.limits.max_risk_per_trade // max_loss_each))
        return max(0, q)

    def check_open(self, pos, open_positions: int) -> str | None:
        """None if the trade may go ahead, else why not. Checked again right before the order."""
        L, a = self.limits, self.account
        if not self.armed:
            return self.halted_reason or "real-money trading isn't confirmed for today"
        if pos.bot_id not in L.bots:
            return "this bot isn't allowed to trade real money"
        if pos.qty < 1 or pos.qty > L.max_contracts_per_trade:
            return f"{pos.qty} contracts is over the limit of {L.max_contracts_per_trade}"
        if pos.max_loss > L.max_risk_per_trade + 0.005:
            return f"could lose ${pos.max_loss:,.0f}, over the ${L.max_risk_per_trade:,.0f} limit per trade"
        if open_positions >= L.max_open_positions:
            return f"already {open_positions} open trade(s), the limit is {L.max_open_positions}"
        if self.account_error and not a:
            return "can't reach the broker account"
        if a.get("trading_blocked"):
            return "the broker has blocked trading on this account"
        if a.get("buying_power") is not None and pos.max_loss > a["buying_power"]:
            return f"needs ${pos.max_loss:,.0f} but the account has ${a['buying_power']:,.0f} buying power"
        if L.max_day_trades_5d and a.get("daytrade_count", 0) >= L.max_day_trades_5d:
            return (f"{a['daytrade_count']} day trades in the last 5 days already "
                    f"(limit {L.max_day_trades_5d}, the US rule for accounts under $25k)")
        if pos.kind == "credit_spread" and a.get("options_level") is not None and a.get("options_level", 0) < 3:
            return f"credit spreads need options level 3, this account has level {a.get('options_level', 0)}"
        return None

    # ------------------------------------------------------------ reconciliation
    def reconcile(self, app_positions: dict[str, int]) -> list[str]:
        """Compare what the app thinks it holds with what the broker holds (option symbols only)."""
        try:
            held = self.broker.positions()
        except Exception as e:
            self.mismatch = [f"couldn't read broker positions: {e}"]
            return self.mismatch
        out = []
        for sym in sorted(set(held) | set(app_positions)):
            if held.get(sym, 0) != app_positions.get(sym, 0):
                out.append(f"{sym}: app {app_positions.get(sym, 0)}, broker {held.get(sym, 0)}")
        self.mismatch = out
        return out

    def info(self) -> dict:
        return {"armed": self.armed, "confirmed_day": self.confirmed_day, "today": self.day,
                "halted": self.halted_reason, "limits": self.limits.to_dict(), "account": self.account,
                "account_error": self.account_error, "mismatch": self.mismatch,
                "broker": getattr(self.broker, "label", getattr(self.broker, "name", ""))}
