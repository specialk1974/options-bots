"""Order execution.

SimBroker          - the default. Paper trades against your made-up starting balance,
                     filling at the real bid/ask (buys at the ask, sells at the bid).
AlpacaPaperBroker  - does the same bookkeeping, and also sends every order to your
                     Alpaca *paper* account so you can see them in Alpaca's dashboard.

Real-money brokers live in bots/live_brokers.py and only run after the confirm step
in the dashboard's Real-money panel (see bots/live_guard.py for the hard limits).
"""
from __future__ import annotations

import logging

from .models import OptionQuote, Position

log = logging.getLogger("broker")


class SimBroker:
    name = "sim"

    def __init__(self, fee_per_contract: float = 0.0):
        self.fee = fee_per_contract

    def open_price(self, legs: list[tuple[OptionQuote, str]]) -> float:
        """Long option: debit (ask). Credit spread: credit (short bid - long ask)."""
        if len(legs) == 1:
            return legs[0][0].ask
        short = next(q for q, s in legs if s == "short")
        long_ = next(q for q, s in legs if s == "long")
        return round(short.bid - long_.ask, 2)

    def close_price(self, pos: Position, quotes: dict[str, OptionQuote]) -> float | None:
        """Long option: what you'd get (bid). Spread: what it costs to buy back."""
        try:
            if pos.kind == "long_option":
                return quotes[pos.legs[0].symbol].bid
            short = next(l for l in pos.legs if l.side == "short")
            long_ = next(l for l in pos.legs if l.side == "long")
            return max(0.0, round(quotes[short.symbol].ask - quotes[long_.symbol].bid, 2))
        except KeyError:
            return None

    def fees(self, pos: Position) -> float:
        return self.fee * pos.qty * len(pos.legs) * 2  # open + close

    def submit_open(self, pos: Position) -> None:
        pass

    def submit_close(self, pos: Position) -> None:
        pass


class AlpacaPaperBroker(SimBroker):
    name = "alpaca_paper"

    def __init__(self, api_key: str, secret_key: str, fee_per_contract: float = 0.0):
        super().__init__(fee_per_contract)
        from alpaca.trading.client import TradingClient
        self.client = TradingClient(api_key, secret_key, paper=True)  # paper=True: never real money

    def _send(self, pos: Position, opening: bool):
        from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest, OptionLegRequest

        def side(leg_side: str):
            buy = (leg_side == "long") == opening
            return OrderSide.BUY if buy else OrderSide.SELL

        try:
            if len(pos.legs) == 1:
                leg = pos.legs[0]
                req = MarketOrderRequest(symbol=leg.symbol, qty=pos.qty, side=side(leg.side),
                                         time_in_force=TimeInForce.DAY)
            else:
                req = MarketOrderRequest(qty=pos.qty, order_class=OrderClass.MLEG, time_in_force=TimeInForce.DAY,
                                         legs=[OptionLegRequest(symbol=l.symbol, ratio_qty=1, side=side(l.side))
                                               for l in pos.legs])
            o = self.client.submit_order(req)
            log.info("Alpaca paper order %s sent (%s)", o.id, "open" if opening else "close")
            pos.meta.setdefault("alpaca_orders", []).append(str(o.id))
        except Exception as e:
            log.error("Alpaca paper order failed: %s", e)
            pos.meta["alpaca_error"] = str(e)

    def submit_open(self, pos: Position) -> None:
        self._send(pos, opening=True)

    def submit_close(self, pos: Position) -> None:
        self._send(pos, opening=False)
