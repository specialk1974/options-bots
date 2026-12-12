"""Checks the Alpaca PAPER keys, so the app can say exactly why it isn't connected instead of
quietly running on practice prices. Only reads the paper account: never places an order."""
from __future__ import annotations

import os

from . import settings as app_settings


def paper_keys(s: dict | None = None) -> tuple[str, str]:
    s = app_settings.load() if s is None else s
    return ((s.get("alpaca_api_key") or os.environ.get("ALPACA_API_KEY", "")).strip(),
            (s.get("alpaca_secret_key") or os.environ.get("ALPACA_SECRET_KEY", "")).strip())


def live_keys_saved(s: dict | None = None) -> bool:
    s = app_settings.load() if s is None else s
    return bool((s.get("real_api_key") or os.environ.get("ALPACA_LIVE_API_KEY", ""))
                and (s.get("real_secret_key") or os.environ.get("ALPACA_LIVE_SECRET_KEY", "")))


def key_problem(key: str, secret: str, s: dict | None = None) -> str:
    """What's wrong with the saved paper keys, in plain words, or "" if nothing obvious."""
    if not key and not secret:
        if live_keys_saved(s):
            return ("No Alpaca PAPER keys are saved in App settings. Your keys are only in the Real-money panel, "
                    "and Live (paper) mode doesn't use those. Paste your paper key and secret in App settings.")
        return "No Alpaca paper keys are saved. Paste your paper key and secret in App settings."
    if not key:
        return "Your Alpaca paper secret is saved but the key (API Key ID) is missing. Paste it in App settings."
    if not secret:
        return "Your Alpaca paper key is saved but the secret is missing. Paste it in App settings."
    if key.upper().startswith("AK"):
        return ("The key in App settings looks like a LIVE account key (it starts with AK). Paper keys start with PK. "
                "Get them from app.alpaca.markets with Paper Trading selected, under API Keys.")
    return ""


def check_paper_account(key: str, secret: str) -> dict:
    """Logs in to the Alpaca paper account and reads it. {"ok": True, "account": {...}} or {"ok": False, "error": "..."}."""
    problem = key_problem(key, secret)
    if problem and (not key or not secret):
        return {"ok": False, "error": problem}
    try:
        from alpaca.trading.client import TradingClient
        a = TradingClient(key, secret, paper=True).get_account()
    except Exception as e:  # bad keys, no internet, Alpaca down
        why = str(e)
        low = why.lower()
        if "unauthorized" in low or "forbidden" in low or "401" in why or "403" in why:
            why = ("Alpaca turned these keys down for paper trading. " + (problem or
                   "Check you copied both the key and the secret from the Paper Trading page, and that they weren't regenerated since."))
        elif "max retries" in low or "connection" in low or "timed out" in low:
            why = "Couldn't reach Alpaca. Check your internet connection."
        return {"ok": False, "error": why[:300], "auth": "turned these keys down" in why}
    acct = {"number": str(getattr(a, "account_number", "") or ""), "status": str(getattr(getattr(a, "status", ""), "value", getattr(a, "status", "")) or ""),
            "equity": float(getattr(a, "equity", 0) or 0), "buying_power": float(getattr(a, "buying_power", 0) or 0),
            "options_level": getattr(a, "options_trading_level", None)}
    out = {"ok": True, "account": acct}
    lvl = acct["options_level"]
    if lvl is not None and int(lvl or 0) < 3:
        out["warning"] = (f"Connected, but this paper account is at options level {lvl}. The bots need level 2 to buy "
                          "calls and puts and level 3 for spreads. You can raise it in Alpaca's paper account settings.")
    return out
