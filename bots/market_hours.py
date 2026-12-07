"""US stock market status from the REAL clock: pre-market, open, after-hours or closed.
Uses Alpaca's market clock when keys are set (knows holidays), otherwise weekday hours."""
from __future__ import annotations

import logging
import time as _time
from datetime import datetime, time, timedelta

from .util import ET

log = logging.getLogger("market")
OPEN, CLOSE, PRE, POST = time(9, 30), time(16, 0), time(4, 0), time(20, 0)


def _next_weekday_open(now: datetime) -> datetime:
    d = now.date()
    if now.weekday() < 5 and now.time() < OPEN:
        return datetime.combine(d, OPEN, ET)
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return datetime.combine(d, OPEN, ET)


class MarketClock:
    def __init__(self, api_key: str = "", secret_key: str = ""):
        self.client = None
        if api_key and secret_key:
            try:
                from alpaca.trading.client import TradingClient
                self.client = TradingClient(api_key, secret_key, paper=True)
            except Exception as e:
                log.warning("market clock: %s", e)
        self._cache = (0.0, None)

    def _alpaca(self):
        ts, val = self._cache
        if self.client and _time.time() - ts > 60:
            try:
                c = self.client.get_clock()
                val = (bool(c.is_open), c.next_open.astimezone(ET), c.next_close.astimezone(ET))
            except Exception as e:
                log.warning("market clock check failed: %s", e)
            self._cache = (_time.time(), val)
        return val

    def status(self, now: datetime | None = None) -> dict:
        now = (now or datetime.now(ET)).astimezone(ET)
        a = self._alpaca()
        if a:
            is_open, nxt_open, nxt_close = a
        else:
            wk = now.weekday() < 5
            is_open = wk and OPEN <= now.time() < CLOSE
            nxt_open = _next_weekday_open(now)
            nxt_close = datetime.combine(now.date(), CLOSE, ET) if is_open else datetime.combine(nxt_open.date(), CLOSE, ET)
        if is_open:
            state = "open"
        elif now.weekday() < 5 and nxt_open.date() == now.date() and now.time() >= PRE:
            state = "premarket"
        elif now.weekday() < 5 and CLOSE <= now.time() < POST and nxt_open.date() != now.date():
            state = "afterhours"
        else:
            state = "closed"
        return {"state": state, "open": is_open, "next_open": nxt_open.isoformat(), "next_close": nxt_close.isoformat(),
                "source": "alpaca" if a else "weekday hours"}
