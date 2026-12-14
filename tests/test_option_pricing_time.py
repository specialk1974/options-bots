"""v1.19: options are priced in trading time, implied volatility never peeks at later days,
and the same-day credit spread strategy is available."""
from datetime import date, datetime, timedelta

from bots.data import YEAR_MINUTES, ReplayData, trading_years
from bots.strategies import STRATEGIES
from bots.util import ET, bs_price


def test_same_day_option_costs_what_the_market_charges():
    t = trading_years(datetime(2026, 9, 10, 10, 0, tzinfo=ET), date(2026, 9, 10))
    assert abs(t * YEAR_MINUTES - 360) < 1e-6          # 6 trading hours left
    price, _ = bs_price(770, 770, t, 0.04, 0.12, "C")
    assert 1.8 < price < 3.0                            # real SPY ATM same-day calls cost about $2-3 here


def test_friday_to_monday_counts_one_night_and_one_session():
    t = trading_years(datetime(2026, 9, 11, 15, 0, tzinfo=ET), date(2026, 9, 14))
    assert round(t * YEAR_MINUTES) == 60 + 100 + 390


def test_expired_has_no_time_left():
    assert trading_years(datetime(2026, 9, 11, 10, 0, tzinfo=ET), date(2026, 9, 10)) == 0.0


def _day(d, start, step):
    t0 = datetime.combine(d, datetime.min.time(), ET).replace(hour=9, minute=30)
    px, out = start, []
    for i in range(390):
        px *= 1 + step * (1 if i % 2 else -1)
        out.append({"t": t0 + timedelta(minutes=i), "o": px, "h": px, "l": px, "c": px, "v": 1000})
    return out


def test_implied_vol_uses_only_earlier_days():
    calm = [(date(2026, 9, 1) + timedelta(days=i), {"SPY": _day(date(2026, 9, 1) + timedelta(days=i), 700, 0.0002)})
            for i in range(3)]
    wild = (date(2026, 9, 4), {"SPY": _day(date(2026, 9, 4), 700, 0.003)})
    r = ReplayData(["SPY"], loader=lambda s, n: calm + [wild], seconds_per_minute=0)
    ivs = r.ivs["SPY"]
    assert ivs[3] == ivs[2] or abs(ivs[3] - ivs[2]) < 0.02   # the wild day doesn't raise its own option prices
    assert ivs[3] < 0.2


def test_same_day_credit_spread_strategy():
    s = STRATEGIES["credit_spread_0dte"]
    assert s.defaults["dte"] == 0 and s.label == "Same-day Credit Spreads"
