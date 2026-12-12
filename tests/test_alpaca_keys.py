"""Paper-key checks. Nothing here talks to Alpaca: the client is faked."""
from __future__ import annotations

import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bots import alpaca_check  # noqa: E402


def test_missing_keys_with_live_keys_points_to_app_settings():
    msg = alpaca_check.key_problem("", "", {"real_api_key": "AKX", "real_secret_key": "s"})
    assert "Real-money panel" in msg


def test_half_saved_keys():
    assert "secret is missing" in alpaca_check.key_problem("PKABC", "", {})
    assert "key (API Key ID) is missing" in alpaca_check.key_problem("", "sec", {})


def test_live_key_in_paper_box():
    assert "LIVE account key" in alpaca_check.key_problem("AK123", "sec", {})
    assert alpaca_check.key_problem("PK123", "sec", {}) == ""


def _fake_client(monkeypatch, account=None, error=None):
    class Client:
        def __init__(self, key, secret, paper):
            assert paper is True  # never the live endpoint
        def get_account(self):
            if error:
                raise Exception(error)
            return account
    mod = types.ModuleType("alpaca.trading.client")
    mod.TradingClient = Client
    monkeypatch.setitem(sys.modules, "alpaca.trading.client", mod)


def test_check_ok_and_options_level_warning(monkeypatch):
    acct = types.SimpleNamespace(account_number="PA123", status="ACTIVE", equity="100000", buying_power="200000",
                                 options_trading_level=1)
    _fake_client(monkeypatch, account=acct)
    out = alpaca_check.check_paper_account("PK1", "s")
    assert out["ok"] and out["account"]["equity"] == 100000.0
    assert "options level 1" in out["warning"]


def test_check_bad_keys(monkeypatch):
    _fake_client(monkeypatch, error='{"code":40110000,"message":"request is not authorized"} unauthorized')
    out = alpaca_check.check_paper_account("PK1", "s")
    assert not out["ok"] and out["auth"] and "turned these keys down" in out["error"]


def test_check_missing_keys_never_calls_alpaca(monkeypatch):
    _fake_client(monkeypatch, error="should not be called")
    out = alpaca_check.check_paper_account("PK1", "")
    assert not out["ok"] and "secret is missing" in out["error"]
