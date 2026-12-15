"""Backtest Lab on real past option prices: quotes come from the option bars, and runs work end to end."""
from datetime import datetime, timedelta

import yaml

from bots import backtest as BT
from bots.data import simulated_history, trading_years
from bots.option_history import OptionPriceStore, RealOptionsHistoryData
from bots.util import ET, bs_price, parse_occ


def fake_fetch_for(days):
    """Pretend Alpaca: every contract trades every minute at the model price."""
    def fetch(symbols, day):
        bars = next(v for d, v in days if d == day)
        out = {}
        for s in symbols:
            root, expiry, right, k = parse_occ(s)
            rows = []
            for b in bars[root]:
                t = b["t"] + timedelta(minutes=1)
                T = max(trading_years(t, expiry), 1 / (252 * 390))
                rows.append((b["t"].timestamp(), round(bs_price(b["c"], k, T, 0.04, 0.15, right)[0], 2)))
            out[s] = rows
        return out
    return fetch


def test_quotes_come_from_the_option_bars(tmp_path):
    days = simulated_history(["SPY"], 2)
    store = OptionPriceStore("SPY", fake_fetch_for(days), tmp_path)
    data = RealOptionsHistoryData(["SPY"], days, store, dte=0)
    for _ in range(40):
        data.step(sleep=False)
    px = data.last_price("SPY")
    chain = data.option_chain("SPY", data.expiry_for("SPY", 0), "C", px * 0.99, px * 1.01)
    assert chain and all(q.ask > q.bid > 0 for q in chain)
    assert all(0 < q.delta < 1 for q in chain)
    assert list(tmp_path.glob("SPY-*.json.gz"))          # saved for next time


def test_contract_with_no_trades_is_not_picked_but_still_valued(tmp_path):
    days = simulated_history(["SPY"], 1)
    store = OptionPriceStore("SPY", lambda syms, day: {}, tmp_path)
    data = RealOptionsHistoryData(["SPY"], days, store, dte=0)
    for _ in range(40):
        data.step(sleep=False)
    px = data.last_price("SPY")
    exp = data.expiry_for("SPY", 0)
    assert data.option_chain("SPY", exp, "C", px * 0.99, px * 1.01) == []
    sym = f"SPY{exp:%y%m%d}C{int(round(px)) * 1000:08d}"
    q = data.option_quotes([sym])[sym]
    assert q.ask > 0 and data.used["model"] == 1


def test_backtest_runs_on_real_option_prices(tmp_path):
    cfg = yaml.safe_load(open("config.yaml"))
    days = simulated_history(["SPY"], 3)
    store = OptionPriceStore("SPY", fake_fetch_for(days), tmp_path)
    r = BT.run(cfg, "spy", "credit_spread_0dte", {}, days, option_store=store)
    assert "real_option_share" in r and r["days"] == 3
