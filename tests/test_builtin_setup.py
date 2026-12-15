"""v1.20: the built-in "Real-price tested" setup loads cleanly and can't be deleted."""
import pytest

from bots import backtest as BT
from bots import profiles
from bots.strategies import STRATEGIES


def test_builtin_setup_is_listed_and_valid():
    names = [p["name"] for p in profiles.listing()["profiles"]]
    assert "Real-price tested (v1.20)" in names
    prof = profiles.get("Real-price tested (v1.20)")
    for bot_id, b in prof["bots"].items():
        assert b["strategy"] in STRATEGIES
        raw = b["lab_settings"][b["strategy"]]
        clean = BT.clean_settings(raw)
        assert set(clean) == {k for k, v in raw.items() if v is not None}, bot_id   # nothing dropped by the Lab's checks


def test_builtin_setup_cannot_be_deleted_or_overwritten():
    with pytest.raises(ValueError):
        profiles.delete("Real-price tested (v1.20)")
    with pytest.raises(ValueError):
        profiles.clean_name("Real-price tested (v1.20)")


def test_credit_spread_signal_modes():
    from datetime import datetime, timedelta
    from bots.strategies.base import Context
    from bots.util import ET
    t0 = datetime(2026, 9, 1, 9, 30, tzinfo=ET)
    bars = [{"t": t0 + timedelta(minutes=i), "o": 700 + i * .01, "h": 700 + i * .01, "l": 700 + i * .01, "c": 700 + i * .01, "v": 1000}
            for i in range(80)]
    s = STRATEGIES["credit_spread_0dte"]()
    for mode, want in (("call", "bear"), ("put", "bull"), ("vwap", "bull"), ("ema", "bull"), ("open", "bull")):
        p = dict(s.defaults, signal=mode, min_bars=15)
        sig = s.entry(Context(bars[-1]["t"], "SPY", bars, bars[-1]["c"], None, p))
        assert sig and sig.direction == want, mode
