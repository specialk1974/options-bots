"""Saved setups: save every bot's strategy + Lab settings under a name and load them again."""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bots import profiles  # noqa: E402
from bots.broker import SimBroker  # noqa: E402
from bots.data import DemoData  # noqa: E402
from bots.engine import Engine  # noqa: E402
from bots.risk import RiskManager  # noqa: E402
from bots.store import Store  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config.yaml").read_text())


def engine():
    return Engine(CFG, DemoData([b["symbol"] for b in CFG["bots"]]), SimBroker(), Store(":memory:"), RiskManager({}))


def test_save_load_and_replay_auto(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "FILE", tmp_path / "profiles.json")
    a = engine()
    a.apply_lab("spy", "momentum", {"max_trades_per_day": 8, "skip_lunch": False, "trail_after_pct": 0.15})
    a.set_strategy("qqq-momo", "scalp_0dte")
    profiles.save("  More   trades ", a)
    assert [p["name"] for p in profiles.listing()["profiles"] if not p.get("builtin")] == ["More trades"]

    b = engine()   # e.g. another mode with its own paper account and usual settings
    assert b.by_id["spy"].params()["max_trades_per_day"] == 3
    done = b.apply_profile("More trades", profiles.get("More trades"))
    assert len(done) == len(CFG["bots"])
    p = b.by_id["spy"].params()
    assert (p["max_trades_per_day"], p["skip_lunch"], p["trail_after_pct"]) == (8, False, 0.15)
    assert b.by_id["qqq-momo"].strategy_name == "scalp_0dte"
    assert b.store.get("bots")["spy"]["lab_settings"]["momentum"]["max_trades_per_day"] == 8

    assert profiles.replay_auto() == (None, "")
    profiles.set_replay_auto("More trades")
    assert profiles.replay_auto()[1] == "More trades"
    profiles.delete("More trades")
    assert profiles.replay_auto() == (None, "") and [p for p in profiles.listing()["profiles"] if not p.get("builtin")] == []
