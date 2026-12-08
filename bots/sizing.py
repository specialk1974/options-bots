"""How many contracts to trade.

fixed (default) - the strategy's own rule: spend up to size_pct of the bot's allocation on a long option,
                  or risk up to risk_pct of it on a credit spread (the most a spread can lose).
risk            - size by what the trade would lose if its stop loss is hit: that loss is kept to about
                  risk_per_trade_pct of the bot's money (its allocation plus what it has made or lost).
                  After shrink_after_losses losing trades in a row, trades are cut to shrink_factor of
                  that size (never below 1 contract) until a winner comes along.

Either way a trade never uses more than the bot's buying power or max_contracts.
"""
from __future__ import annotations

import math


def loss_streak(trades: list[dict], bot_id: str) -> int:
    """Losing trades in a row for this bot, most recent first (trades come newest first)."""
    n = 0
    for t in trades:
        if t["bot_id"] != bot_id:
            continue
        if t["pnl"] < 0:
            n += 1
        else:
            break
    return n


def contracts(plan, price: float, p: dict, allocation: float, bot_money: float, buying_power: float, streak: int = 0):
    """(qty, max loss per contract, note) or None when the trade can't be priced."""
    if plan.kind == "long_option":
        per_contract = price * 100
        if per_contract <= 0:
            return None
        max_loss_each = per_contract
        stop_loss_each = per_contract * min(1.0, p["stop_loss_pct"])
        fixed_budget = allocation * p["size_pct"] if p.get("sizing") != "risk" else None
        cost_each = per_contract
    else:
        width = abs(plan.legs[0][0].strike - plan.legs[1][0].strike)
        max_loss_each = (width - price) * 100
        if max_loss_each <= 0:
            return None
        stop_loss_each = min(max_loss_each, price * 100 * p["stop_loss_pct"])
        fixed_budget = allocation * p["risk_pct"] if p.get("sizing") != "risk" else None
        cost_each = max_loss_each
    note = ""
    if p.get("sizing") == "risk":
        risk = max(0.0, bot_money) * float(p.get("risk_per_trade_pct", 0.03))
        qty = math.floor(risk / stop_loss_each) if stop_loss_each > 0 else 0
        n_streak = int(p.get("shrink_after_losses") or 0)
        if qty >= 1 and n_streak and streak >= n_streak:
            # smaller after a losing run, but never down to nothing (it needs trades to win again)
            qty = max(1, math.floor(qty * float(p.get("shrink_factor", 0.5))))
            note = f"smaller size after {streak} losses in a row"
        qty = min(qty, math.floor(buying_power / cost_each))
        if qty < 1:
            note = f"1 contract would risk ${stop_loss_each:,.0f} at its stop, more than the ${risk:,.0f} allowed per trade"
    else:
        qty = math.floor(min(fixed_budget, buying_power) / cost_each)
    qty = min(qty, int(p["max_contracts"]))
    return qty, max_loss_each, note
