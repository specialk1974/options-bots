"""Real-money safety tests. They use a fake broker: nothing here talks to a real account."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bots.broker import SimBroker  # noqa: E402
from bots.data import DemoData  # noqa: E402
from bots.engine import Engine  # noqa: E402
from bots.live_brokers import AlpacaLiveBroker, OrderRejected, RealMoneyBroker, make_real_broker  # noqa: E402
from bots.live_guard import CEILINGS, LiveGuard, LiveLimits  # noqa: E402
from bots.models import OptionQuote  # noqa: E402
from bots.risk import RiskManager  # noqa: E402
from bots.store import Store  # noqa: E402
from bots.strategies.base import OrderPlan  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config.yaml").read_text())


class FakeBroker(RealMoneyBroker):
    """Fills, part-fills or ignores orders on command."""
    name, label = "fake", "Fake"
    fill_timeout, poll_every = 0.01, 0.0

    def __init__(self, fill="all", price=None):
        super().__init__()
        self.fill, self.price = fill, price
        self.orders, self.cancelled = {}, []
        self.acct = {"id": "…1234", "status": "ACTIVE", "equity": 2000.0, "last_equity": 2000.0, "buying_power": 2000.0,
                     "options_level": 2, "daytrade_count": 0, "pattern_day_trader": False, "trading_blocked": False}
        self.held = {}

    def account(self):
        return dict(self.acct)

    def positions(self):
        return dict(self.held)

    def _place(self, pos, opening, limit):
        oid = f"o{len(self.orders) + 1}"
        f = pos.qty if self.fill == "all" else (1 if self.fill == "one" else 0)
        if self.fill == "market_only":
            f = pos.qty if limit is None else 0
        px = self.price if self.price is not None else (abs(limit) if limit is not None else pos.mark)
        self.orders[oid] = {"qty": pos.qty, "filled": f, "avg": px if f else None, "limit": limit, "opening": opening}
        return oid

    def _status(self, oid):
        o = self.orders[oid]
        if o["filled"] == o["qty"]:
            return "filled", o["filled"], o["avg"]
        return ("dead" if oid in self.cancelled else "open"), o["filled"], o["avg"]

    def _cancel(self, oid):
        self.cancelled.append(oid)


def q(sym, bid, ask):
    return OptionQuote(sym, bid, ask)


def long_plan(ask=1.00):
    return OrderPlan("long_option", "bull", [(q("SPY261211C00600000", ask - 0.02, ask), "long")], "SPY 600C")


def spread_plan():
    return OrderPlan("credit_spread", "bull", [(q("IWM261211P00230000", 0.50, 0.52), "short"),
                                               (q("IWM261211P00229000", 0.20, 0.22), "long")], "IWM 230/229 put spread")


def make_engine(tmp_path, broker=None, limits=None, armed=True):
    data = DemoData(["SPY", "QQQ", "IWM"], seed=1)
    store = Store(str(tmp_path / "real.db"))
    broker = broker or FakeBroker()
    today = data.now().date().isoformat()
    guard = LiveGuard(limits or LiveLimits(bots=["spy", "iwm"]), broker, today if armed else None, today)
    guard.refresh_account()
    eng = Engine(CFG, data, broker, store, RiskManager(CFG.get("risk", {})))
    eng.guard = guard
    return eng


def open_trade(eng, bot_id="spy", plan=None):
    bot = eng.by_id[bot_id]
    eng.open(bot, plan or long_plan(), "test", bot.params(), eng.data.now())
    return bot


# --------------------------------------------------------------------------- limits
def test_limits_are_clamped_to_ceilings():
    L = LiveLimits.build({}, {"max_contracts_per_trade": 500, "max_open_positions": 99, "max_daily_loss": -5,
                              "max_risk_per_trade": 1e9, "max_day_trades_5d": -1})
    assert L.max_contracts_per_trade == CEILINGS["max_contracts_per_trade"]
    assert L.max_open_positions == CEILINGS["max_open_positions"]
    assert L.max_daily_loss == 1.0
    assert L.max_risk_per_trade == CEILINGS["max_risk_per_trade"]
    assert L.max_day_trades_5d == 0


def test_defaults_are_tiny():
    L = LiveLimits.build(CFG.get("real_money"))
    assert L.max_contracts_per_trade == 1 and L.max_open_positions == 1 and L.bots == []


# --------------------------------------------------------------------------- opening
def test_open_is_capped_and_uses_real_fill(tmp_path):
    eng = make_engine(tmp_path, FakeBroker(price=1.03))
    bot = open_trade(eng)
    assert bot.position is not None
    assert bot.position.qty == 1                       # sizing wanted more, limit is 1
    assert bot.position.entry_price == pytest.approx(1.03)  # booked at the broker's fill


def test_not_armed_blocks(tmp_path):
    eng = make_engine(tmp_path, armed=False)
    bot = open_trade(eng)
    assert bot.position is None and "confirmed" in bot.last_action


def test_bot_not_allowed_blocks(tmp_path):
    eng = make_engine(tmp_path)
    bot = open_trade(eng, "qqq-scalp")
    assert bot.position is None


def test_risk_per_trade_blocks(tmp_path):
    eng = make_engine(tmp_path, limits=LiveLimits(bots=["spy"], max_risk_per_trade=50))
    bot = open_trade(eng, plan=long_plan(ask=1.00))  # 1 contract = $100 at risk
    assert bot.position is None and "limit per trade" in bot.last_action


def test_max_open_positions(tmp_path):
    eng = make_engine(tmp_path, limits=LiveLimits(bots=["spy", "qqq-momo"], max_open_positions=1))
    open_trade(eng, "spy")
    second = open_trade(eng, "qqq-momo", OrderPlan("long_option", "bull", [(q("QQQ261211C00520000", 0.98, 1.0), "long")], "QQQ 520C"))
    assert second.position is None and "open trade" in second.last_action


def test_day_trade_limit(tmp_path):
    b = FakeBroker()
    b.acct["daytrade_count"] = 3
    eng = make_engine(tmp_path, b)
    assert open_trade(eng).position is None


def test_spread_needs_level_3(tmp_path):
    eng = make_engine(tmp_path, limits=LiveLimits(bots=["iwm"], max_risk_per_trade=500))
    bot = open_trade(eng, "iwm", spread_plan())
    assert bot.position is None and "level 3" in bot.last_action


def test_spread_limit_price_is_negative_credit(tmp_path):
    b = FakeBroker()
    b.acct["options_level"] = 3
    eng = make_engine(tmp_path, b, limits=LiveLimits(bots=["iwm"], max_risk_per_trade=500))
    bot = open_trade(eng, "iwm", spread_plan())
    assert bot.position is not None
    assert next(iter(b.orders.values()))["limit"] == pytest.approx(-0.28)


def test_unfilled_open_books_nothing(tmp_path):
    b = FakeBroker(fill="none")
    eng = make_engine(tmp_path, b)
    bot = open_trade(eng)
    assert bot.position is None and eng.store.positions() == {}
    assert b.cancelled  # the order was cancelled


def test_partial_open_fill(tmp_path):
    b = FakeBroker(fill="one")
    eng = make_engine(tmp_path, b, limits=LiveLimits(bots=["spy"], max_contracts_per_trade=3, max_risk_per_trade=1000))
    bot = open_trade(eng)
    assert bot.position.qty == 1


# --------------------------------------------------------------------------- closing
def test_close_falls_back_to_market(tmp_path):
    b = FakeBroker()
    eng = make_engine(tmp_path, b)
    bot = open_trade(eng)
    b.fill = "market_only"
    eng.close(bot, "test")
    assert bot.position is None
    assert [o["limit"] for o in b.orders.values()][-1] is None


def test_failed_close_keeps_position(tmp_path):
    b = FakeBroker()
    eng = make_engine(tmp_path, b)
    bot = open_trade(eng)
    b.fill = "none"
    eng.close(bot, "test")
    assert bot.position is not None and "spy" in eng.store.positions()
    assert eng.store.trades() == []


# --------------------------------------------------------------------------- daily loss / kill switch
def test_daily_loss_from_broker_halts(tmp_path):
    b = FakeBroker()
    eng = make_engine(tmp_path, b)
    b.acct.update(equity=1850.0, last_equity=2000.0)  # down $150, limit $100
    eng.guard.refresh_account()
    assert eng.guard.check_daily_loss(0.0)
    assert not eng.guard.armed
    assert open_trade(eng).position is None


def test_kill_switch_always_available_and_cancels(tmp_path):
    b = FakeBroker()
    eng = make_engine(tmp_path, b)
    eng.risk.s.kill_switch_enabled = False
    bot = open_trade(eng)
    b._pending.add("stray")
    assert eng.kill()
    assert bot.position is None and "stray" in b.cancelled
    eng.update_risk({"kill_switch_enabled": False})
    assert eng.risk.s.kill_switch_enabled  # can't be turned off with real money


def test_reconcile_reports_mismatch(tmp_path):
    b = FakeBroker()
    eng = make_engine(tmp_path, b)
    b.held = {"SPY261211C00600000": 2}
    assert eng.guard.reconcile({"SPY261211C00600000": 1})


# --------------------------------------------------------------------------- brokers / paper untouched
def test_alpaca_live_rejects_paper_key():
    with pytest.raises(ValueError, match="PAPER"):
        AlpacaLiveBroker("PK123", "secret")
    with pytest.raises(ValueError):
        make_real_broker("nope", "AK1", "s")


def test_paper_engine_unchanged(tmp_path):
    data = DemoData(["SPY", "QQQ", "IWM"], seed=1)
    eng = Engine(CFG, data, SimBroker(), Store(str(tmp_path / "demo.db")), RiskManager(CFG.get("risk", {})))
    bot = open_trade(eng)
    assert bot.position is not None and bot.position.qty > 1  # no real-money limits on paper
    eng.close(bot, "test")
    assert bot.position is None and len(eng.store.trades()) == 1


# --------------------------------------------------------------------------- dashboard API
class FakeReal:
    def __init__(self):
        self.cfg = CFG
        self.keys = lambda: ("AKlive", "secret")
        self.limits = lambda: LiveLimits.build(CFG.get("real_money"))

    def check_account(self, broker):
        return FakeBroker().account()


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from bots import settings as S
    monkeypatch.setattr(S, "FILE", tmp_path / "settings.json")
    data = DemoData(["SPY", "QQQ", "IWM"], seed=1)
    eng = Engine(CFG, data, SimBroker(), Store(str(tmp_path / "x.db")), RiskManager(CFG.get("risk", {})))
    eng.mode = "live"
    restarts = []
    from dashboard.app import create_app
    return TestClient(create_app(eng, restart=lambda **k: restarts.append(1), real=FakeReal())), restarts, S


def test_start_needs_phrase_box_and_bot(client):
    c, restarts, S = client
    assert c.post("/api/real/start", json={"confirm": "yes", "understood": True, "bots": ["spy"]}).status_code == 400
    assert c.post("/api/real/start", json={"confirm": "TRADE REAL MONEY", "bots": ["spy"]}).status_code == 400
    assert c.post("/api/real/start", json={"confirm": "TRADE REAL MONEY", "understood": True, "bots": []}).status_code == 400
    assert S.load().get("mode") != "real" and not restarts
    r = c.post("/api/real/start", json={"confirm": "TRADE REAL MONEY", "understood": True, "bots": ["spy"],
                                        "limits": {"max_contracts_per_trade": 99}})
    assert r.status_code == 200 and restarts
    s = S.load()
    assert s["mode"] == "real" and s["real_limits"]["max_contracts_per_trade"] == CEILINGS["max_contracts_per_trade"]
    assert s["real_confirmed_day"]


def test_settings_cannot_switch_on_real_or_limits(client):
    c, _, S = client
    assert c.post("/api/settings", json={"mode": "real"}).status_code == 400
    c.post("/api/settings", json={"real_limits": {"max_contracts_per_trade": 10}, "real_confirmed_day": "2099-01-01",
                                  "real_api_key": "AKabc", "alpaca_api_key": "PKpaper"})
    s = S.load()
    assert "real_limits" not in s and "real_confirmed_day" not in s
    assert s["real_api_key"] == "AKabc" and s["alpaca_api_key"] == "PKpaper"  # kept apart
    pub = c.get("/api/settings").json()
    assert "AKabc" not in str(pub)
