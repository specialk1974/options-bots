"""Market data sources.

DemoData   - fake but realistic prices on a fast clock (1 market minute per second by
             default). Lets you watch the bots and dashboard work any time, no keys needed.
AlpacaData - real SPY/QQQ/IWM prices and real option quotes from Alpaca.
"""
from __future__ import annotations

import logging
import math
import random
import time as _time
from datetime import date, datetime, time, timedelta

from .models import OptionQuote
from .util import ET, bs_price, occ_symbol, parse_occ

log = logging.getLogger("data")

# Bid/ask gap of a modelled option quote, as a share of its price (never under 1 cent). Real SPY, QQQ
# and IWM options trade in 1-cent steps and near-the-money ones are usually 1-3 cents wide, so 1.5% of
# a $2 option (3 cents) is on the cautious side. It was 3% before v1.18, which charged every Replay and
# Backtest Lab trade about twice what the real market would.
OPTION_SPREAD_PCT = 0.015
# How hard practice prices trend. Real minute prices barely trend from one minute to the next; before
# v1.18 practice prices had strong built-in trends (0.5), which made every trend-following setup look
# far better on practice prices than it could ever do on real ones.
DEMO_TREND = 0.1
# Option prices are worked out in trading time: a year is 252 sessions of 390 minutes, and each night
# between sessions counts like this many minutes of trading (overnight moves are about a fifth of a
# day's). Before v1.19 calendar time was used with a volatility measured in trading time, which priced
# a same-day option at about 40% of what it really costs, so buying options looked far too cheap.
OVERNIGHT_MINUTES = 100
YEAR_MINUTES = 252 * 390


def trading_years(now: datetime, expiry: date) -> float:
    """Time left until an option expires at 4 PM on expiry, in years of trading time."""
    now = now.astimezone(ET)
    d = now.date()
    if d > expiry:
        return 0.0
    open_dt, close_dt = datetime.combine(d, MARKET_OPEN, ET), datetime.combine(d, MARKET_CLOSE, ET)
    mins = max(0.0, (close_dt - max(now, open_dt)).total_seconds() / 60) if d.weekday() < 5 else 0.0
    while d < expiry:
        d += timedelta(days=1)
        if d.weekday() < 5:
            mins += OVERNIGHT_MINUTES + 390
    return mins / YEAR_MINUTES

MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)


def _add_weekdays(d: date, n: int) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


class DemoData:
    """Practice prices. Runs on the real New York clock: bars only appear while the real
    market is open. (fast=True is only used for testing: one market minute per tick.)"""
    is_demo = True
    START_PRICES = {"SPY": 600.0, "QQQ": 520.0, "IWM": 230.0}

    def __init__(self, symbols: list[str], loop_seconds: float = 5.0, iv: float = 0.18, seed: int | None = None,
                 fast: bool = False, seconds_per_minute: float = 0.0):
        self.symbols = sorted(set(symbols))
        self.loop_seconds = loop_seconds
        self.fast = fast
        self.speed = seconds_per_minute
        self.iv = iv
        self.rng = random.Random(seed)
        if fast:
            self.clock = datetime.combine(_add_weekdays(datetime.now(ET).date(), 0), MARKET_OPEN, ET)
        else:
            self.clock = datetime.now(ET)
        self.price = {s: self.START_PRICES.get(s, 100.0) for s in self.symbols}
        self.drift = {s: 0.0 for s in self.symbols}
        self._bars: dict[str, list[dict]] = {s: [] for s in self.symbols}
        self._bar_day = None
        self.sigma_min = 0.20 / math.sqrt(252 * 390)
        self._first = True

    def iv_for(self, symbol: str) -> float:
        return self.iv

    # clock ------------------------------------------------------------
    def now(self) -> datetime:
        return self.clock

    def market_open(self) -> bool:
        t = self.clock.time()
        return self.clock.weekday() < 5 and MARKET_OPEN <= t < MARKET_CLOSE

    def next_open_close(self) -> tuple[datetime, datetime]:
        d = self.clock.date()
        if self.market_open():
            return datetime.combine(_add_weekdays(d, 1), MARKET_OPEN, ET), datetime.combine(d, MARKET_CLOSE, ET)
        if self.clock.weekday() < 5 and self.clock.time() < MARKET_OPEN:
            nd = d
        else:
            nd = _add_weekdays(d, 1)
        return datetime.combine(nd, MARKET_OPEN, ET), datetime.combine(nd, MARKET_CLOSE, ET)

    def _make_bar(self, s: str, ts: datetime):
        if self.rng.random() < 0.04:  # trend regime changes now and then
            self.drift[s] = self.rng.uniform(-DEMO_TREND, DEMO_TREND) * self.sigma_min
        o = self.price[s]
        r = self.drift[s] + self.sigma_min * self.rng.gauss(0, 1)
        c = o * math.exp(r)
        h = max(o, c) * (1 + abs(self.rng.gauss(0, 1)) * self.sigma_min * 0.4)
        l = min(o, c) * (1 - abs(self.rng.gauss(0, 1)) * self.sigma_min * 0.4)
        self._bars[s].append({"t": ts, "o": o, "h": h, "l": l, "c": c, "v": self.rng.randint(50_000, 300_000)})
        self.price[s] = c

    def step(self, sleep: bool = True) -> None:
        if self.fast:
            if sleep and self.speed > 0:
                _time.sleep(self.speed)
            if self.clock.time() >= MARKET_CLOSE:
                self.clock = datetime.combine(_add_weekdays(self.clock.date(), 1), MARKET_OPEN, ET)
                self._bars = {s: [] for s in self.symbols}
                return
            for s in self.symbols:
                self._make_bar(s, self.clock)
            self.clock += timedelta(minutes=1)
            return
        if sleep and not self._first:
            _time.sleep(self.loop_seconds)
        self._first = False
        self.clock = datetime.now(ET)
        if self._bar_day != self.clock.date():
            self._bar_day = self.clock.date()
            self._bars = {s: [] for s in self.symbols}
        if not self.market_open():
            return
        # add a bar for every finished minute since the open (fills in if the app started mid-day)
        open_dt = datetime.combine(self.clock.date(), MARKET_OPEN, ET)
        done = int((self.clock - open_dt).total_seconds() // 60)
        for s in self.symbols:
            while len(self._bars[s]) < done:
                self._make_bar(s, open_dt + timedelta(minutes=len(self._bars[s])))

    # prices -----------------------------------------------------------
    def bars(self, symbol: str) -> list[dict]:
        return self._bars.get(symbol, [])

    def last_price(self, symbol: str) -> float:
        return self.price[symbol]

    # options ----------------------------------------------------------
    def expiry_for(self, symbol: str, dte: int) -> date:
        return _add_weekdays(self.clock.date(), dte)

    def _quote(self, sym: str) -> OptionQuote:
        root, expiry, right, strike = parse_occ(sym)
        T = max(trading_years(self.clock, expiry), 1 / YEAR_MINUTES)
        S = self.price[root]
        skew = 1 + 0.6 * max(0.0, (S - strike) / S) * 10 if right == "P" else 1.0
        mid, delta = bs_price(S, strike, T, 0.04, self.iv_for(root) * skew, right)
        spread = max(0.01, round(mid * OPTION_SPREAD_PCT, 2))
        bid = max(0.0, round(mid - spread / 2, 2))
        ask = round(max(mid + spread / 2, bid + 0.01), 2)
        return OptionQuote(sym, bid, ask, delta)

    def option_chain(self, symbol: str, expiry: date, right: str, lo: float, hi: float) -> list[OptionQuote]:
        out = []
        k = math.ceil(lo)
        while k <= hi:
            out.append(self._quote(occ_symbol(symbol, expiry, right, k)))
            k += 1
        return out

    def option_quotes(self, symbols: list[str]) -> dict[str, OptionQuote]:
        return {s: self._quote(s) for s in symbols}


class AlpacaData:
    is_demo = False

    def __init__(self, symbols: list[str], api_key: str, secret_key: str, loop_seconds: float = 15,
                 stock_feed: str = "iex", options_feed: str = "indicative"):
        from alpaca.data.enums import DataFeed, OptionsFeed
        from alpaca.data.historical import OptionHistoricalDataClient, StockHistoricalDataClient
        from alpaca.trading.client import TradingClient

        if not api_key or not secret_key:
            raise SystemExit("Live mode needs Alpaca paper API keys. Put them in .env (see README).")
        self.symbols = sorted(set(symbols))
        self.loop_seconds = loop_seconds
        self.stock = StockHistoricalDataClient(api_key, secret_key)
        self.opt = OptionHistoricalDataClient(api_key, secret_key)
        self.trading = TradingClient(api_key, secret_key, paper=True)
        self.stock_feed = DataFeed(stock_feed)
        self.options_feed = OptionsFeed(options_feed)
        self._bars: dict[str, list[dict]] = {s: [] for s in self.symbols}
        self._last: dict[str, float] = {}
        self._clock_cache: tuple[float, bool] = (0.0, False)
        self._expiries: dict[tuple[str, date], list[date]] = {}
        self._first = True

    def now(self) -> datetime:
        return datetime.now(ET)

    def market_open(self) -> bool:
        ts, is_open = self._clock_cache
        if _time.time() - ts > 60:
            try:
                c = self.trading.get_clock()
                is_open = bool(c.is_open)
                self._next = (c.next_open.astimezone(ET), c.next_close.astimezone(ET))
            except Exception as e:  # network hiccup: keep the old answer
                log.warning("clock check failed: %s", e)
            self._clock_cache = (_time.time(), is_open)
        return is_open

    def next_open_close(self):
        self.market_open()
        return getattr(self, "_next", (None, None))

    def step(self, sleep: bool = True) -> None:
        if sleep and not self._first:
            _time.sleep(self.loop_seconds)
        self._first = False
        from alpaca.data.requests import StockBarsRequest, StockLatestTradeRequest
        from alpaca.data.timeframe import TimeFrame

        now = self.now()
        start = datetime.combine(now.date(), MARKET_OPEN, ET)
        try:
            if now <= start:
                # Before today's open (overnight, early morning, weekends) there are no bars for today yet.
                # Asking Alpaca for them anyway gives "end should not be before start", so just start the day empty.
                self._bars = {s: [] for s in self.symbols}
            else:
                try:
                    bs = self.stock.get_stock_bars(StockBarsRequest(
                        symbol_or_symbols=self.symbols, timeframe=TimeFrame.Minute, start=start,
                        feed=self.stock_feed))
                except Exception as e:
                    # Delayed feeds (e.g. SIP on a free plan) lag 15 minutes, so just after the open
                    # Alpaca's own end time can still be before 9:30. Nothing to show yet: not an error.
                    if "end should not be before start" not in str(e):
                        raise
                    bs = None
                for s in self.symbols if bs is not None else ():
                    rows = bs.data.get(s, [])
                    self._bars[s] = [{"t": b.timestamp.astimezone(ET), "o": b.open, "h": b.high, "l": b.low,
                                      "c": b.close, "v": b.volume} for b in rows]
            trades = self.stock.get_stock_latest_trade(StockLatestTradeRequest(
                symbol_or_symbols=self.symbols, feed=self.stock_feed))
            for s, t in trades.items():
                self._last[s] = float(t.price)
        except Exception as e:
            log.warning("price refresh failed: %s", e)
            msg = str(e)
            if any(w in msg.lower() for w in ("401", "403", "unauthorized", "forbidden")):
                raise RuntimeError(f"Alpaca price download failed. Check your API keys in Settings. ({msg[:120]})")
            raise RuntimeError(f"Alpaca price download failed, will keep retrying. ({msg[:120]})")

    def bars(self, symbol: str) -> list[dict]:
        return self._bars.get(symbol, [])

    def last_price(self, symbol: str) -> float:
        if symbol in self._last:
            return self._last[symbol]
        b = self._bars.get(symbol)
        return b[-1]["c"] if b else 0.0

    def expiry_for(self, symbol: str, dte: int) -> date:
        """The dte-th listed expiration from today (0 = nearest, 1 = next one, ...)."""
        from alpaca.trading.requests import GetOptionContractsRequest

        today = self.now().date()
        key = (symbol, today)
        if key not in self._expiries:
            px = self.last_price(symbol) or 0
            req = GetOptionContractsRequest(
                underlying_symbols=[symbol], expiration_date_gte=today,
                expiration_date_lte=today + timedelta(days=14),
                strike_price_gte=str(round(px * 0.99, 0)) if px else None,
                strike_price_lte=str(round(px * 1.01, 0)) if px else None,
                limit=1000)
            res = self.trading.get_option_contracts(req)
            exps = sorted({c.expiration_date for c in res.option_contracts or []})
            if not exps:
                raise RuntimeError(f"no option expirations found for {symbol}")
            self._expiries[key] = exps
        exps = self._expiries[key]
        return exps[min(dte, len(exps) - 1)]

    def option_chain(self, symbol: str, expiry: date, right: str, lo: float, hi: float) -> list[OptionQuote]:
        from alpaca.data.requests import OptionChainRequest
        from alpaca.trading.enums import ContractType

        res = self.opt.get_option_chain(OptionChainRequest(
            underlying_symbol=symbol, feed=self.options_feed,
            type=ContractType.CALL if right == "C" else ContractType.PUT,
            expiration_date=expiry, strike_price_gte=lo, strike_price_lte=hi))
        out = []
        for sym, snap in res.items():
            q = snap.latest_quote
            if q is None or not q.ask_price:
                continue
            delta = snap.greeks.delta if getattr(snap, "greeks", None) else None
            out.append(OptionQuote(sym, float(q.bid_price or 0), float(q.ask_price), delta))
        return sorted(out, key=lambda q: q.strike)

    def option_quotes(self, symbols: list[str]) -> dict[str, OptionQuote]:
        from alpaca.data.requests import OptionLatestQuoteRequest

        if not symbols:
            return {}
        res = self.opt.get_option_latest_quote(OptionLatestQuoteRequest(
            symbol_or_symbols=symbols, feed=self.options_feed))
        return {s: OptionQuote(s, float(q.bid_price or 0), float(q.ask_price or 0)) for s, q in res.items()}


class ReplayData(DemoData):
    """Real SPY/QQQ/IWM minute prices from recent trading days (from Alpaca), played back
    on a sped-up clock so you can test any time. Option prices are worked out from the real
    stock price with a standard pricing model, because Alpaca's free plan has no history of
    option quotes for every contract."""
    is_demo = False
    is_replay = True

    def __init__(self, symbols: list[str], api_key: str = "", secret_key: str = "", seconds_per_minute: float = 2.0,
                 days: int = 5, stock_feed: str = "iex", loader=None, resume_at: datetime | None = None):
        self.symbols = sorted(set(symbols))
        self.speed = seconds_per_minute
        self.fast = True
        self.rng = random.Random(1)
        self._key, self._secret, self._feed = api_key, secret_key, stock_feed
        self.simulated = loader is simulated_history
        self._since = resume_at.astimezone(ET).date() if resume_at else None
        if self._since:  # make sure the download reaches back to where we left off
            days = max(days, _weekdays_between(self._since, datetime.now(ET).date()) + 1)
        loaded = (loader or self._alpaca_loader)(self.symbols, days)
        if not loaded:
            raise RuntimeError("Couldn't download recent market history from Alpaca for the replay.")
        self.days = loaded                      # list of (date, {symbol: [bar, ...]})
        self.ivs = self._estimate_iv()
        self.iv = 0.18
        self.day_i = 0
        self.finished = False
        self.resumed = resume_at is not None    # carrying on a replay from an earlier run of the app
        if resume_at:
            self._resume(resume_at.astimezone(ET))
        else:
            self._start_day()

    def _resume(self, at: datetime):
        """Carry on from where the last run stopped."""
        later = [i for i, (d, _) in enumerate(self.days) if d >= at.date()]
        if not later:
            self.day_i = len(self.days) - 1
            self._start_day()
            self.finished = True
            return
        self.day_i = later[0]
        self._start_day()
        if self.days[self.day_i][0] == at.date():
            target = min(at, datetime.combine(at.date(), MARKET_CLOSE, ET))
            while self.clock < target:
                self.clock += timedelta(minutes=1)
                self._advance_bars()

    def _advance_bars(self):
        for s in self.symbols:
            src = self.src[s]
            while self.ptr[s] < len(src) and src[self.ptr[s]]["t"] < self.clock:
                b = src[self.ptr[s]]
                self._bars[s].append(b)
                self.price[s] = b["c"]
                self.ptr[s] += 1

    # ---- loading -------------------------------------------------------
    def _alpaca_loader(self, symbols, days):
        from alpaca.data.enums import DataFeed
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame

        if not self._key or not self._secret:
            raise SystemExit("Replay needs your Alpaca paper keys (Settings on the dashboard).")
        client = StockHistoricalDataClient(self._key, self._secret)
        today = datetime.now(ET).date()
        start = datetime.combine(today - timedelta(days=int(days * 1.6) + 6), MARKET_OPEN, ET)
        end = datetime.combine(today, time(0, 0), ET)       # whole days only, never today
        bs = client.get_stock_bars(StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Minute,
                                                    start=start, end=end, feed=DataFeed(self._feed)))
        rows = {s: [{"t": b.timestamp.astimezone(ET), "o": float(b.open), "h": float(b.high), "l": float(b.low),
                     "c": float(b.close), "v": float(b.volume)} for b in bs.data.get(s, [])] for s in symbols}
        return group_days(rows, symbols, days)

    # Options usually cost a bit more than the stock's own later movement justifies (the "volatility
    # premium"). How much more, for same-day options, is the big unknown in any backtest on modelled
    # prices: the Backtest Lab's "Real option prices" switch answers it with real trades.
    IV_PREMIUM = 1.10
    IV_LOOKBACK_DAYS = 10

    def _estimate_iv(self) -> dict:
        """How much each ticker is expected to move for the rest of each day, minute by minute.

        Built from the previous IV_LOOKBACK_DAYS days only (never the day itself or later ones, which
        the market couldn't know yet): the average squared one-minute move at each time of day, so the
        busy open and close count for more than the quiet lunch hour, plus the typical overnight move.
        Before v1.20 one flat volatility was used, worked out from minute prices with the overnight jumps
        mixed in, which made options during the day look about 50% dearer than the moves that followed."""
        out = {}
        for s in self.symbols:
            per_day = []
            for i in range(len(self.days)):
                prev = [dd[s] for _, dd in self.days[max(0, i - self.IV_LOOKBACK_DAYS):i] if dd[s]]
                per_day.append(_variance_curve(prev or [self.days[i][1][s][:60]]))
            out[s] = per_day
        return out

    def _curve(self, symbol: str):
        days = self.ivs.get(symbol)
        return days[min(self.day_i, len(days) - 1)] if days else None

    def iv_for(self, symbol: str) -> float:
        """One flat annual volatility, for anything that wants a single number."""
        c = self._curve(symbol)
        if not c:
            return 0.2
        return min(0.45, max(0.08, math.sqrt(c["cum"][0] * 252) * self.IV_PREMIUM))

    def _quote(self, sym: str) -> OptionQuote:
        root, expiry, right, strike = parse_occ(sym)
        c = self._curve(root)
        if not c:
            return super()._quote(sym)
        m = int((self.clock - datetime.combine(self.clock.date(), MARKET_OPEN, ET)).total_seconds() // 60)
        var = c["cum"][max(0, min(390, m))]
        d, nights = self.clock.date(), 0
        while d < expiry:
            d += timedelta(days=1)
            if d.weekday() < 5:
                nights += 1
        var += nights * (c["overnight"] + c["cum"][0])
        S = self.price[root]
        skew = 1 + 0.6 * max(0.0, (S - strike) / S) * 10 if right == "P" else 1.0
        sd = math.sqrt(max(var, 1e-10)) * self.IV_PREMIUM * skew
        mid, delta = bs_price(S, strike, 1.0, 0.0, sd, right)   # sd is the whole move left, so T = 1
        spread = max(0.01, round(mid * OPTION_SPREAD_PCT, 2))
        bid = max(0.0, round(mid - spread / 2, 2))
        ask = round(max(mid + spread / 2, bid + 0.01), 2)
        return OptionQuote(sym, bid, ask, delta)

    # ---- clock -----------------------------------------------------------
    def _start_day(self):
        d, data = self.days[self.day_i]
        self.day = d
        self.src = data
        self.ptr = {s: 0 for s in self.symbols}
        self.clock = datetime.combine(d, MARKET_OPEN, ET)
        self._bars = {s: [] for s in self.symbols}
        first = {s: (data[s][0]["o"] if data[s] else 100.0) for s in self.symbols}
        self.price = dict(first)

    def progress(self) -> dict:
        return {"day": self.day_i + 1, "days": len(self.days), "date": self.day.isoformat(),
                "finished": self.finished, "speed": self.speed, "simulated": self.simulated}

    def market_open(self) -> bool:
        return not self.finished and super().market_open()

    def next_open_close(self):
        if self.finished:
            return None, None
        if self.day_i + 1 < len(self.days):
            nxt = datetime.combine(self.days[self.day_i + 1][0], MARKET_OPEN, ET)
        else:
            nxt = None
        return nxt, datetime.combine(self.day, MARKET_CLOSE, ET)

    def step(self, sleep: bool = True) -> None:
        if sleep and self.speed > 0:
            _time.sleep(self.speed)
        if self.finished:
            return
        if self.clock.time() >= MARKET_CLOSE:
            if self.day_i + 1 >= len(self.days):
                self.finished = True
                return
            self.day_i += 1
            self._start_day()
            return
        self.clock += timedelta(minutes=1)
        self._advance_bars()

    def expiry_for(self, symbol: str, dte: int) -> date:
        return _add_weekdays(self.clock.date(), dte)


def _variance_curve(day_bars: list[list[dict]]) -> dict:
    """{"cum": expected squared move from each minute of the session to the close, "overnight": ...}
    from a few days of minute bars (see ReplayData._estimate_iv)."""
    acc, cnt = [0.0] * 390, [0] * 390
    for bars in day_bars:
        for k in range(1, len(bars)):
            t = bars[k]["t"]
            m = t.hour * 60 + t.minute - 570
            if 0 <= m < 390 and bars[k - 1]["c"] > 0:
                acc[m] += math.log(bars[k]["c"] / bars[k - 1]["c"]) ** 2
                cnt[m] += 1
    v = [acc[m] / cnt[m] if cnt[m] else 0.0 for m in range(390)]
    known = [x for x in v if x > 0]
    fill = sum(known) / len(known) if known else (0.2 ** 2) / YEAR_MINUTES
    v = [x if x > 0 else fill for x in v]
    sm = [sum(v[max(0, m - 2):m + 3]) / len(v[max(0, m - 2):m + 3]) for m in range(390)]
    cum = [0.0] * 391
    for m in range(389, -1, -1):
        cum[m] = cum[m + 1] + sm[m]
    gaps = [math.log(b[0]["o"] / a[-1]["c"]) ** 2 for a, b in zip(day_bars, day_bars[1:]) if a and b and a[-1]["c"] > 0]
    return {"cum": cum, "overnight": sum(gaps) / len(gaps) if gaps else cum[0] * 0.25}


def group_days(rows: dict, symbols: list[str], days: int):
    """Split minute bars into regular-session trading days that have data for every ticker."""
    by_day: dict = {}
    for s in symbols:
        for b in rows.get(s, []):
            t = b["t"].astimezone(ET)
            if not (MARKET_OPEN <= t.time() < MARKET_CLOSE):
                continue
            b = dict(b, t=t)
            by_day.setdefault(t.date(), {x: [] for x in symbols})[s].append(b)
    good = [(d, v) for d, v in sorted(by_day.items()) if all(len(v[s]) >= 200 for s in symbols)]
    return good[-days:]


def _weekdays_between(a: date, b: date) -> int:
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def simulated_history(symbols: list[str], days: int):
    """Made-up minute prices for the last few weekdays. Used by Replay when real history
    can't be downloaded (no Alpaca keys yet, or no internet), so Replay always has a
    sped-up clock to trade on. Each date always produces the same prices, so a replay
    can be resumed after the app restarts."""
    rows = {s: [] for s in symbols}
    day = datetime.now(ET).date() - timedelta(days=1)
    dates = []
    while len(dates) < days:
        if day.weekday() < 5:
            dates.append(day)
        day -= timedelta(days=1)
    for d in reversed(dates):
        seed = int(d.strftime("%Y%m%d"))
        gen = DemoData(symbols, fast=True, seconds_per_minute=0, seed=seed)
        r = random.Random(seed)
        gen.price = {s: DemoData.START_PRICES.get(s, 100.0) * (1 + r.uniform(-0.03, 0.03)) for s in symbols}
        gen.clock = datetime.combine(d, MARKET_OPEN, ET)
        gen._bars = {s: [] for s in symbols}
        for _ in range(390):
            gen.step(sleep=False)
        for s in symbols:
            rows[s] += gen._bars[s]
    return group_days(rows, symbols, days)
