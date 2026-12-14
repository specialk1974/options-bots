"""Live price refresh outside market hours. Alpaca is faked: nothing here goes online."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bots.data import AlpacaData  # noqa: E402
from bots.util import ET  # noqa: E402


class FakeStock:
    def __init__(self, bars_error=None):
        self.bars_calls = 0
        self.bars_error = bars_error

    def get_stock_bars(self, req):
        self.bars_calls += 1
        if self.bars_error:
            raise Exception(self.bars_error)
        bar = SimpleNamespace(timestamp=datetime(2026, 12, 14, 9, 31, tzinfo=ET), open=1, high=2, low=0.5, close=1.5, volume=10)
        return SimpleNamespace(data={"SPY": [bar]})

    def get_stock_latest_trade(self, req):
        return {"SPY": SimpleNamespace(price=600.25)}


def make(now, **kw):
    d = AlpacaData(["SPY"], "PKTEST", "secret")
    d.stock = FakeStock(**kw)
    d.now = lambda: now
    return d


def test_overnight_skips_bars_and_still_gets_price():
    d = make(datetime(2026, 12, 14, 4, 45, tzinfo=ET))
    d.step(sleep=False)
    assert d.stock.bars_calls == 0
    assert d.bars("SPY") == []
    assert d.last_price("SPY") == 600.25


def test_during_session_downloads_bars():
    d = make(datetime(2026, 12, 14, 10, 0, tzinfo=ET))
    d.step(sleep=False)
    assert d.stock.bars_calls == 1
    assert len(d.bars("SPY")) == 1


def test_delayed_feed_just_after_open_is_not_an_error():
    d = make(datetime(2026, 12, 14, 9, 35, tzinfo=ET), bars_error='{"message":"end should not be before start"}')
    d.step(sleep=False)
    assert d.bars("SPY") == []
    assert d.last_price("SPY") == 600.25


def test_only_key_problems_blame_the_keys():
    d = make(datetime(2026, 12, 14, 10, 0, tzinfo=ET), bars_error="timed out")
    with pytest.raises(RuntimeError) as e:
        d.step(sleep=False)
    assert "API keys" not in str(e.value)
    d = make(datetime(2026, 12, 14, 10, 0, tzinfo=ET), bars_error='{"code":40110000,"message":"forbidden."}')
    with pytest.raises(RuntimeError) as e:
        d.step(sleep=False)
    assert "API keys" in str(e.value)
