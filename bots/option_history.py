"""Real past option prices for the Backtest Lab (Alpaca option minute bars, which go back to Feb 2024).

Everywhere else the Lab works out option prices from the stock price with a pricing model, and the
answer to "does this strategy make money" depends a lot on how expensive real options were compared
with that model. This module answers it with the prices options actually traded at.

How a quote is made from the bars: the last trade price of the contract at or before that minute is
the middle of the quote, and the bid/ask gap around it is the Lab's usual OPTION_SPREAD_PCT. A
contract only counts as tradable for a new trade if it traded in the last few minutes. An open trade
is valued at its contract's last trade of the day so far (or the model price if it hasn't traded yet).
Downloads are saved on this PC, so each day is only fetched once.
"""
from __future__ import annotations

import gzip
import json
import logging
import math
from datetime import date, datetime, timedelta

from .data import (MARKET_CLOSE, MARKET_OPEN, OPTION_SPREAD_PCT, YEAR_MINUTES, ReplayData, _add_weekdays,
                   trading_years)
from .models import OptionQuote
from .util import ET, bs_price, occ_symbol, parse_occ

log = logging.getLogger("option_history")
FRESH_MINUTES = 5          # a contract must have traded this recently to be picked for a new trade
STRIKE_RANGE = 0.03        # fetch strikes within 3% of the day's opening price
FIRST_DAY = date(2024, 2, 1)


def alpaca_fetcher(key: str, secret: str):
    """fetch(symbols, day) -> {symbol: [(minute_start_epoch, close), ...]} from Alpaca's option bars."""
    from alpaca.data.historical.option import OptionHistoricalDataClient
    from alpaca.data.requests import OptionBarsRequest
    from alpaca.data.timeframe import TimeFrame

    client = OptionHistoricalDataClient(key, secret)

    def fetch(symbols: list[str], day: date) -> dict:
        out: dict = {}
        start = datetime.combine(day, MARKET_OPEN, ET)
        end = datetime.combine(day, MARKET_CLOSE, ET)
        for i in range(0, len(symbols), 100):
            res = client.get_option_bars(OptionBarsRequest(symbol_or_symbols=symbols[i:i + 100],
                                                           timeframe=TimeFrame.Minute, start=start, end=end))
            for s, bars in (res.data or {}).items():
                out[s] = [(b.timestamp.timestamp(), float(b.close)) for b in bars]
        return out
    return fetch


class OptionPriceStore:
    """Real option trade prices per day, downloaded once and saved under cache_dir."""

    def __init__(self, symbol: str, fetch, cache_dir, status=lambda m: None):
        self.symbol = symbol.upper()
        self.fetch = fetch
        self.cache = cache_dir
        self.status = status
        self.days: dict = {}       # (day, expiry) -> {occ: ([times], [closes])}

    def strikes(self, open_price: float) -> list[int]:
        return list(range(math.floor(open_price * (1 - STRIKE_RANGE)), math.ceil(open_price * (1 + STRIKE_RANGE)) + 1))

    def load(self, day: date, expiry: date, open_price: float) -> dict:
        k = (day, expiry)
        if k in self.days:
            return self.days[k]
        f = None
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            f = self.cache / f"{self.symbol}-{day.isoformat()}-exp{expiry.isoformat()}.json.gz"
        raw = None
        if f and f.exists():
            try:
                raw = json.loads(gzip.decompress(f.read_bytes()))
            except Exception:
                raw = None
        if raw is None:
            self.status(f"Downloading real {self.symbol} option prices for {day:%d %b %Y} (saved for next time)…")
            syms = [occ_symbol(self.symbol, expiry, r, k) for k in self.strikes(open_price) for r in "CP"]
            raw = self.fetch(syms, day)
            if f:
                f.write_bytes(gzip.compress(json.dumps(raw).encode()))
        data = {}
        for s, rows in raw.items():
            rows = sorted(rows)
            data[s] = ([r[0] for r in rows], [r[1] for r in rows])
        self.days[k] = data
        return data


class RealOptionsHistoryData(ReplayData):
    """Past days played back one minute per step, with real option prices where they exist."""
    is_replay = False

    def __init__(self, symbols: list[str], days: list, store: OptionPriceStore, dte: int):
        self.store = store
        self.dte = dte
        self.used = {"real": 0, "model": 0}
        super().__init__(symbols, days=len(days), loader=lambda _s, _n: days, seconds_per_minute=0)

    def _start_day(self):
        super()._start_day()
        sym = self.store.symbol
        first = self.src[sym][0]["o"] if self.src.get(sym) else self.price[sym]
        self._chain = self.store.load(self.day, _add_weekdays(self.day, self.dte), first)

    def _last(self, sym: str):
        """(price, minutes since that trade) of the contract's last trade before now, or None."""
        rows = self._chain.get(sym)
        if not rows:
            return None
        times, closes = rows
        now = self.clock.timestamp()
        # a minute bar starting at t is finished at t + 60
        lo, hi = 0, len(times)
        while lo < hi:
            mid = (lo + hi) // 2
            if times[mid] + 60 <= now:
                lo = mid + 1
            else:
                hi = mid
        if lo == 0:
            return None
        return closes[lo - 1], (now - times[lo - 1] - 60) / 60

    def _real_quote(self, sym: str, fresh_only: bool) -> OptionQuote | None:
        root, expiry, right, strike = parse_occ(sym)
        if expiry != _add_weekdays(self.day, self.dte):
            return None
        hit = self._last(sym)
        if not hit or (fresh_only and hit[1] > FRESH_MINUTES):
            return None
        mid = hit[0]
        spread = max(0.01, round(mid * OPTION_SPREAD_PCT, 2))
        bid = max(0.0, round(mid - spread / 2, 2))
        ask = round(max(mid + spread / 2, bid + 0.01), 2)
        return OptionQuote(sym, bid, ask, self._delta(root, strike, right, expiry, mid))

    def _delta(self, root, strike, right, expiry, price):
        """Delta from the volatility that makes the model match the real price."""
        S = self.price[root]
        T = max(trading_years(self.clock, expiry), 1 / YEAR_MINUTES)
        lo, hi = 0.01, 3.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if bs_price(S, strike, T, 0.04, mid, right)[0] < price:
                lo = mid
            else:
                hi = mid
        return bs_price(S, strike, T, 0.04, (lo + hi) / 2, right)[1]

    def option_chain(self, symbol: str, expiry: date, right: str, lo: float, hi: float) -> list[OptionQuote]:
        out = []
        k = math.ceil(lo)
        while k <= hi:
            q = self._real_quote(occ_symbol(symbol, expiry, right, k), fresh_only=True)
            if q:
                out.append(q)
            k += 1
        return out

    def option_quotes(self, symbols: list[str]) -> dict[str, OptionQuote]:
        out = {}
        for s in symbols:
            q = self._real_quote(s, fresh_only=False)
            if q:
                self.used["real"] += 1
            else:
                q = self._quote(s)
                self.used["model"] += 1
            out[s] = q
        return out
