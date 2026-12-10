"""Real-money brokers.

Nothing in this file runs unless you switch the app to Real money in the dashboard and
type the confirm phrase (see bots/live_guard.py and the "Real-money trading" panel).

Every real-money broker:
  - is a subclass of RealMoneyBroker,
  - sends LIMIT orders at the price the bot saw, waits a few seconds for the fill and
    reports the real fill price back so the app's numbers match your statement,
  - raises OrderRejected when an order doesn't fill or the broker refuses it, so the app
    never books a trade that didn't happen (and keeps a position it couldn't close).

Adding another broker (for example Interactive Brokers if Alpaca won't open a live
options account for you):
  1. write a class like AlpacaLiveBroker below that fills in the methods marked
     "broker-specific",
  2. add it to REAL_BROKERS at the bottom,
  3. it then shows up in the dashboard's broker list. The safety limits in
     bots/live_guard.py work the same for every broker.
"""
from __future__ import annotations

import logging
import time

from .broker import SimBroker
from .models import Position

log = logging.getLogger("real-broker")


class OrderRejected(Exception):
    """The order was refused, or didn't fill in time and was cancelled."""


class RealMoneyBroker(SimBroker):
    """Base class. open_price / close_price / fees come from SimBroker (quote based)."""
    name = "real"
    label = "Real-money broker"
    real_money = True
    fill_timeout = 10.0      # seconds to wait for a limit order before cancelling it
    poll_every = 0.5

    def __init__(self, fee_per_contract: float = 0.0):
        super().__init__(fee_per_contract)

    # ------------------------------------------------------------ broker-specific
    def account(self) -> dict:
        """{"id", "status", "equity", "last_equity", "buying_power", "options_level",
        "daytrade_count", "pattern_day_trader", "trading_blocked"}"""
        raise NotImplementedError

    def positions(self) -> dict[str, int]:
        """Option positions held at the broker: {OCC symbol: signed qty}."""
        raise NotImplementedError

    def _place(self, pos: Position, opening: bool, limit: float | None) -> str:
        """Send the order (limit when limit is given, else market). Returns the order id."""
        raise NotImplementedError

    def _status(self, order_id: str) -> tuple[str, int, float | None]:
        """(state, filled_qty, average fill price per share). state: filled, partial, open, dead."""
        raise NotImplementedError

    def _cancel(self, order_id: str) -> None:
        raise NotImplementedError

    def cancel_all(self) -> None:
        """Cancel every open order the bots sent (kill switch)."""
        for oid in list(self._pending):
            try:
                self._cancel(oid)
            except Exception as e:
                log.warning("cancel %s failed: %s", oid, e)
            self._pending.discard(oid)

    # ------------------------------------------------------------ shared logic
    _pending: set

    def _wait(self, oid: str, timeout: float) -> tuple[str, int, float | None]:
        end = time.monotonic() + timeout
        st = ("open", 0, None)
        while True:
            st = self._status(oid)
            if st[0] in ("filled", "dead") or time.monotonic() >= end:
                return st
            time.sleep(self.poll_every)

    def _run(self, pos: Position, opening: bool, limit: float | None, timeout: float) -> tuple[int, float | None]:
        if not hasattr(self, "_pending"):
            self._pending = set()
        try:
            oid = self._place(pos, opening, limit)
        except Exception as e:
            raise OrderRejected(f"broker refused the order: {e}") from e
        self._pending.add(oid)
        pos.meta.setdefault("orders", []).append(oid)
        state, filled, avg = self._wait(oid, timeout)
        if state != "filled":
            try:
                self._cancel(oid)
            except Exception as e:
                log.warning("cancel %s failed: %s", oid, e)
            state, filled, avg = self._status(oid)  # it may have filled while we cancelled
        self._pending.discard(oid)
        return filled, (abs(avg) if avg is not None else None)

    def submit_open(self, pos: Position) -> float | None:
        """Limit order at the bot's price. Returns the fill price; a partial fill shrinks pos.qty."""
        want = pos.qty
        filled, avg = self._run(pos, True, self._limit(pos, opening=True), self.fill_timeout)
        if filled <= 0:
            raise OrderRejected(f"no fill at ${pos.entry_price:.2f} within {self.fill_timeout:.0f}s, order cancelled")
        if filled < want:
            pos.qty = filled
            pos.max_loss = pos.max_loss * filled / want
            pos.meta["partial_fill"] = f"{filled} of {want}"
        return avg

    def submit_close(self, pos: Position) -> float | None:
        """Limit order at the bid/ask first; whatever is left goes out at market so the bot gets out."""
        want = pos.qty
        filled, avg = self._run(pos, False, self._limit(pos, opening=False), self.fill_timeout)
        if filled < want:
            left = want - filled
            part = Position(**{**pos.__dict__, "qty": left, "meta": pos.meta})
            f2, avg2 = self._run(part, False, None, self.fill_timeout)
            if f2 < left:
                pos.qty = left - f2  # what is still open stays tracked, and the app tries again next check
                raise OrderRejected(f"only closed {filled + f2} of {want} contracts, will keep trying")
            if avg is None or filled == 0:
                avg = avg2
            elif avg2 is not None:
                avg = (avg * filled + avg2 * f2) / want
        return avg

    @staticmethod
    def _limit(pos: Position, opening: bool) -> float:
        """Per-share limit. Long: pay up to the ask / sell at the bid. Spread: positive = debit, negative = credit."""
        px = round(pos.entry_price if opening else pos.mark, 2)
        if pos.kind == "long_option":
            return max(0.01, px)
        return -px if opening else px  # open a credit spread for a credit, buy it back for a debit


class AlpacaLiveBroker(RealMoneyBroker):
    name = "alpaca_live"
    label = "Alpaca (live account)"

    def __init__(self, api_key: str, secret_key: str, fee_per_contract: float = 0.0):
        super().__init__(fee_per_contract)
        if not api_key or not secret_key:
            raise ValueError("live Alpaca keys are missing")
        if api_key.upper().startswith("PK"):
            raise ValueError("that is a PAPER key (it starts with PK). Real-money mode needs your live account keys")
        from alpaca.trading.client import TradingClient
        self.client = TradingClient(api_key, secret_key, paper=False)  # REAL MONEY
        self._pending = set()

    def account(self) -> dict:
        a = self.client.get_account()
        f = lambda v: float(v) if v not in (None, "") else None
        acct = str(getattr(a, "account_number", "") or "")
        return {"id": ("…" + acct[-4:]) if acct else "", "status": str(getattr(a, "status", "")),
                "equity": f(a.equity), "last_equity": f(getattr(a, "last_equity", None)),
                "buying_power": f(getattr(a, "options_buying_power", None) or a.buying_power),
                "options_level": int(getattr(a, "options_trading_level", None) or getattr(a, "options_approved_level", None) or 0),
                "daytrade_count": int(getattr(a, "daytrade_count", 0) or 0),
                "pattern_day_trader": bool(getattr(a, "pattern_day_trader", False)),
                "trading_blocked": bool(getattr(a, "trading_blocked", False) or getattr(a, "account_blocked", False))}

    def positions(self) -> dict[str, int]:
        out = {}
        for p in self.client.get_all_positions():
            if str(getattr(p, "asset_class", "")).lower().endswith("option"):
                q = int(float(p.qty))
                out[p.symbol] = q if str(getattr(p, "side", "long")).lower().endswith("long") else -abs(q)
        return out

    def _place(self, pos: Position, opening: bool, limit: float | None) -> str:
        from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
        from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest, OptionLegRequest

        def side(leg_side: str):
            return OrderSide.BUY if (leg_side == "long") == opening else OrderSide.SELL

        common = {"qty": pos.qty, "time_in_force": TimeInForce.DAY}
        if len(pos.legs) == 1:
            common.update(symbol=pos.legs[0].symbol, side=side(pos.legs[0].side))
        else:
            common.update(order_class=OrderClass.MLEG,
                          legs=[OptionLegRequest(symbol=l.symbol, ratio_qty=1, side=side(l.side)) for l in pos.legs])
        req = LimitOrderRequest(limit_price=limit, **common) if limit is not None else MarketOrderRequest(**common)
        o = self.client.submit_order(req)
        log.info("REAL order %s sent (%s, %s)", o.id, "open" if opening else "close",
                 f"limit {limit}" if limit is not None else "market")
        return str(o.id)

    def _status(self, order_id: str) -> tuple[str, int, float | None]:
        o = self.client.get_order_by_id(order_id)
        st = str(getattr(o.status, "value", o.status)).lower()
        filled = int(float(o.filled_qty or 0))
        avg = float(o.filled_avg_price) if o.filled_avg_price not in (None, "") else None
        if st == "filled":
            return "filled", filled, avg
        if st in ("canceled", "cancelled", "expired", "rejected", "suspended", "done_for_day", "replaced"):
            return "dead", filled, avg
        return ("partial" if filled else "open"), filled, avg

    def _cancel(self, order_id: str) -> None:
        self.client.cancel_order_by_id(order_id)


# name -> class. Add another broker here and it appears in the dashboard.
REAL_BROKERS: dict[str, type[RealMoneyBroker]] = {
    "alpaca": AlpacaLiveBroker,
}


def make_real_broker(name: str, api_key: str, secret_key: str, fee_per_contract: float = 0.0) -> RealMoneyBroker:
    if name not in REAL_BROKERS:
        raise ValueError(f"unknown real-money broker {name!r}. Choose one of: {', '.join(REAL_BROKERS)}")
    return REAL_BROKERS[name](api_key, secret_key, fee_per_contract)
