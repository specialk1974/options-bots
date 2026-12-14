"""Backtest Lab: download past prices (cached on this PC), run setups in the background, and
apply a winning setup to a bot. See bots/backtest.py for how a single run works."""
from __future__ import annotations

import gzip
import json
import logging
import threading
import traceback
from datetime import date, datetime, time, timedelta

from . import backtest as BT
from .data import MARKET_OPEN, group_days, simulated_history
from .paths import HOME
from .strategies import STRATEGIES
from .util import ET

log = logging.getLogger("lab")
CACHE = HOME / "data" / "history"
PERIODS = (20, 60, 125, 250)   # trading days: about 1 month, 3 months, 6 months, 1 year


class Lab:
    def __init__(self, cfg: dict, engine, keys=lambda: ("", "")):
        self.cfg = cfg
        self.engine = engine
        self.keys = keys
        self.lock = threading.Lock()
        self.job: dict = {"state": "idle"}
        self._cancel = False

    # ---------------------------------------------------------------- prices
    def history(self, symbol: str, n_days: int, status=lambda m: None) -> tuple[list, str]:
        """Last n_days full trading days of minute bars: (days, "real" or "simulated")."""
        key, secret = self.keys()
        if not key or not secret:
            status("No Alpaca keys yet, so the lab is using simulated prices")
            return simulated_history([symbol], n_days), "simulated"
        feed = (self.cfg.get("live", {}) or {}).get("stock_feed", "iex")
        CACHE.mkdir(parents=True, exist_ok=True)
        f = CACHE / f"{symbol}-{feed}.json.gz"
        cached: dict = {}
        if f.exists():
            try:
                cached = json.loads(gzip.decompress(f.read_bytes()))
            except Exception:
                cached = {}
        today = datetime.now(ET).date()
        start = today - timedelta(days=int(n_days * 1.5) + 10)
        have = sorted(cached)
        if have and have[0] <= start.isoformat():
            fetch_from = date.fromisoformat(have[-1]) + timedelta(days=1)
        else:
            fetch_from = start
        if fetch_from < today:
            status(f"Downloading {symbol} prices from {fetch_from:%d %b %Y} (saved for next time)…")
            for d, bars in self._download(symbol, fetch_from, today, key, secret, feed).items():
                cached[d] = bars
            f.write_bytes(gzip.compress(json.dumps(cached).encode()))
        rows = {symbol: [{"t": datetime.fromtimestamp(b[0], ET), "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]}
                         for d in sorted(cached) if d >= start.isoformat() for b in cached[d]]}
        days = group_days(rows, [symbol], n_days)
        if not days:
            raise RuntimeError(f"No {symbol} price history came back from Alpaca")
        return days, "real"

    @staticmethod
    def _download(symbol: str, start: date, end: date, key: str, secret: str, feed: str) -> dict:
        from alpaca.data.enums import DataFeed
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame

        client = StockHistoricalDataClient(key, secret)
        bs = client.get_stock_bars(StockBarsRequest(
            symbol_or_symbols=symbol, timeframe=TimeFrame.Minute, feed=DataFeed(feed),
            start=datetime.combine(start, time(0, 0), ET), end=datetime.combine(end, time(0, 0), ET)))  # never today
        out: dict = {}
        for b in bs.data.get(symbol, []):
            t = b.timestamp.astimezone(ET)
            out.setdefault(t.date().isoformat(), []).append(
                [t.timestamp(), float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume)])
        return out

    # ---------------------------------------------------------------- what the form shows
    def setup_info(self, bot_id: str) -> dict:
        bot = self.engine.by_id[bot_id]
        return {"bot_id": bot_id, "strategy": bot.strategy_name,
                "settings": {name: BT.lab_view(bot.params(name)) for name in STRATEGIES},
                "applied": bot.lab_settings, "periods": PERIODS, "presets": BT.PRESETS}

    # ---------------------------------------------------------------- runs
    def start(self, bot_id: str, n_days: int, setups: list[dict], real_options: bool = False) -> dict:
        if bot_id not in self.engine.by_id:
            raise ValueError("no such bot")
        if not 1 <= len(setups) <= 3:
            raise ValueError("send one to three setups")
        n_days = max(5, min(int(n_days), 260))
        clean = []
        for i, s in enumerate(setups):
            if s.get("strategy") not in STRATEGIES:
                raise ValueError(f"unknown strategy {s.get('strategy')}")
            clean.append({"label": s.get("label") or "ABC"[i], "strategy": s["strategy"],
                          "settings": BT.clean_settings(s.get("settings") or {})})
        with self.lock:
            if self.job.get("state") == "running":
                raise RuntimeError("A backtest is already running")
            self._cancel = False
            bot = self.engine.by_id[bot_id]
            if real_options and not all(self.keys()):
                raise ValueError("Real option prices need your Alpaca keys (Settings)")
            self.job = {"state": "running", "bot_id": bot_id, "bot": bot.name, "symbol": bot.symbol, "days": n_days,
                        "real_options": bool(real_options),
                        "setups": clean, "progress": 0, "message": "Starting…", "results": [], "started": BT.now_label()}
        threading.Thread(target=self._run, daemon=True, name="backtest").start()
        return self.status()

    def cancel(self):
        self._cancel = True

    def status(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.job, default=str))

    def _set(self, **kw):
        with self.lock:
            self.job.update(kw)

    def _run(self):
        j = self.job
        try:
            days, source = self.history(j["symbol"], j["days"], status=lambda m: self._set(message=m))
            store = None
            if j.get("real_options") and source == "real":
                from .option_history import FIRST_DAY, OptionPriceStore, alpaca_fetcher
                days = [d for d in days if d[0] >= FIRST_DAY]
                if not days:
                    raise RuntimeError("Alpaca has real option prices from February 2024 on")
                store = OptionPriceStore(j["symbol"], alpaca_fetcher(*self.keys()), CACHE.parent / "options",
                                         status=lambda m: self._set(message=m))
            self._set(source=source, option_source="real" if store else "model", first_day=days[0][0].isoformat(), last_day=days[-1][0].isoformat(),
                      trading_days=len(days))
            saved_lab = self.engine.by_id[j["bot_id"]].lab_settings
            results = []
            n = len(j["setups"])
            for k, s in enumerate(j["setups"]):
                def prog(i, total, k=k, s=s):
                    self._set(progress=round(100 * (k + i / total) / n),
                              message=f"Setup {s['label']}: day {i + 1} of {total}")
                r = BT.run(self.cfg, j["bot_id"], s["strategy"], s["settings"], days, saved_lab,
                           progress=prog, cancelled=lambda: self._cancel, option_store=store)
                r.update(label=s["label"], strategy=s["strategy"], strategy_label=STRATEGIES[s["strategy"]].label)
                results.append(r)
                self._set(results=results)
            self._set(state="done", progress=100, message="Finished", finished=BT.now_label())
        except InterruptedError:
            self._set(state="cancelled", message="Stopped")
        except SystemExit as e:
            self._set(state="error", message=str(e))
        except Exception as e:
            log.error("backtest failed: %s\n%s", e, traceback.format_exc())
            self._set(state="error", message=f"Backtest failed: {e}")
