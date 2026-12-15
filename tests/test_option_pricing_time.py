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


def test_expected_move_uses_only_earlier_days():
    calm = [(date(2026, 9, 1) + timedelta(days=i), {"SPY": _day(date(2026, 9, 1) + timedelta(days=i), 700, 0.0002)})
            for i in range(3)]
    wild = (date(2026, 9, 4), {"SPY": _day(date(2026, 9, 4), 700, 0.003)})
    r = ReplayData(["SPY"], loader=lambda s, n: calm + [wild], seconds_per_minute=0)
    c = r.ivs["SPY"]
    assert abs(c[3]["cum"][0] - c[2]["cum"][0]) < 1e-9     # the wild day doesn't raise its own option prices
    assert c[3]["cum"][0] < 389 * 0.003 ** 2 / 10


def test_options_get_cheaper_through_the_day_and_match_the_moves():
    days = [(date(2026, 9, 1) + timedelta(days=i), {"SPY": _day(date(2026, 9, 1) + timedelta(days=i), 700, 0.001)})
            for i in range(4)]
    r = ReplayData(["SPY"], loader=lambda s, n: days, seconds_per_minute=0)
    r.day_i = 3
    r._start_day()
    prices = []
    for _ in range(3):
        for _ in range(120):
            r.step(sleep=False)
        q = r._quote(f"SPY{r.day:%y%m%d}C{int(round(r.price['SPY'])) * 1000:08d}")
        prices.append(q.ask)
    assert prices[0] > prices[1] > prices[2] > 0


def test_same_day_credit_spread_strategy():
    s = STRATEGIES["credit_spread_0dte"]
    assert s.defaults["dte"] == 0 and s.label == "Same-day Credit Spreads"
