"""v1.18: modelled option costs, practice-price trends, and how trailing stops show in session reports."""
from bots import data as D
from bots.sessions import exit_kind


def test_trailing_stop_is_its_own_exit_kind():
    assert exit_kind("trailing stop +107% (peaked +117%)") == "trailing stop"
    assert exit_kind("stop loss -21%") == "stop loss"
    assert exit_kind("time stop (25 min)") == "time limit"
    assert exit_kind("locked in profit (peaked +9%)") == "locked-in profit"


def test_modelled_spread_is_near_real_penny_markets():
    d = D.DemoData(["SPY"], fast=True, seed=1)
    d.step(sleep=False)
    exp = d.expiry_for("SPY", 0)
    px = d.last_price("SPY")
    chain = d.option_chain("SPY", exp, "C", px - 2, px + 2)
    for q in chain:
        if q.mid > 0.5:
            assert q.ask - q.bid <= max(0.011, q.mid * D.OPTION_SPREAD_PCT + 0.011)


def test_practice_prices_have_only_mild_trends():
    assert D.DEMO_TREND <= 0.15
