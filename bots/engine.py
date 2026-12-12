"""The coordinator: runs all five bots on one clock, shares one risk manager and one
account, and keeps the numbers the dashboard shows."""
from __future__ import annotations

import logging
import math
import re
import threading
import traceback
from collections import deque
from datetime import datetime, timedelta

from . import autoswitch as AS
from .models import Leg, Position
from .risk import RiskManager
from .store import Store
from .strategies import STRATEGIES
from .strategies.base import COMMON_DEFAULTS, Context, in_window
from . import sizing as SZ
from .util import parse_hhmm, parse_occ

log = logging.getLogger("engine")


class Bot:
    def __init__(self, cfg: dict, strategy_defaults: dict, saved: dict):
        self.id = cfg["id"]
        self.name = cfg.get("name", self.id)
        self.symbol = cfg["symbol"].upper()
        self.allocation = float(cfg["allocation"])
        self.default_strategy = cfg["strategy"]
        self.strategy_name = saved.get("strategy", cfg["strategy"])
        self.paused = saved.get("paused", not cfg.get("enabled", True))
        self.strategy_since = saved.get("strategy_since")  # when it was put on its current strategy (None = always)
        self.last_switch = saved.get("last_switch")        # the most recent automatic switch, for the dashboard
        self.reviewed_at = saved.get("reviewed_at", 0)     # trades on this strategy when it was last kept despite failing
        self.overrides = cfg.get("overrides", {}) or {}
        self.lab_settings = saved.get("lab_settings", {}) or {}   # {strategy: {setting: value}} from the Backtest Lab
        self.strategy_defaults = strategy_defaults
        self.position: Position | None = None
        self.status = "Starting"
        self.last_action = ""
        self.trades_today = 0
        self.last_exit: datetime | None = None
        self.losses_today = 0
        self._strats = {}
        self.thoughts: deque = deque(maxlen=40)   # the bot's running log for the trading room
        self._seen = ("", "", "")

    def strategy(self, name: str | None = None):
        name = name or self.strategy_name
        if name not in self._strats:
            self._strats[name] = STRATEGIES[name]()
        return self._strats[name]

    def params(self, name: str | None = None) -> dict:
        name = name or self.strategy_name
        p = dict(COMMON_DEFAULTS)
        p.update(STRATEGIES[name].defaults)
        p.update(self.strategy_defaults.get(name, {}) or {})
        p.update(self.overrides.get(name, {}) or {})
        p.update(self.lab_settings.get(name, {}) or {})  # applied from the Backtest Lab
        return p


class Engine:
    def __init__(self, cfg: dict, data, broker, store: Store, risk: RiskManager):
        self.cfg = cfg
        self.data = data
        self.broker = broker
        self.store = store
        self.risk = risk
        self.lock = threading.RLock()
        self.flatten_time = parse_hhmm(cfg.get("flatten_time", "15:55"))
        saved = store.get("bots", {}) or {}
        sd = cfg.get("strategy_defaults", {}) or {}
        self.bots = [Bot(b, sd, saved.get(b["id"], {})) for b in cfg["bots"]]
        self.by_id = {b.id: b for b in self.bots}
        self._fix_duplicate_strategies(cfg)
        self.auto = AS.AutoSwitchSettings.build(cfg.get("auto_switch"), store.get("auto_switch"))
        for bot_id, pos in store.positions().items():
            if bot_id in self.by_id:
                self.by_id[bot_id].position = pos
        self.events: deque = deque(maxlen=150)
        self.day = None
        self.day_start_realized: dict[str, float] = {}
        self.last_equity_minute = None
        self.running = True
        self.error = ""
        self.alerts = None  # phone alerts (bots/alerts.py), set by run.py
        self.guard = None   # real-money safety limits (bots/live_guard.py), only in Real money mode
        self._account_checked = 0.0

    # ---------------------------------------------------------------- accounting
    def realized(self, bot_id: str | None = None) -> float:
        return sum(t["pnl"] for t in self.store.trades() if bot_id is None or t["bot_id"] == bot_id)

    def _trades_on(self, day) -> list[dict]:
        return [t for t in self.store.trades() if t["closed_at"][:10] == day.isoformat()]

    def bot_day_pnl(self, bot: Bot) -> float:
        r = sum(t["pnl"] for t in self._trades_on(self.data.now().date()) if t["bot_id"] == bot.id)
        return r + (bot.position.unrealized if bot.position else 0.0)

    def data_day_pnl(self) -> float:
        """Whole account's profit or loss today, open trades included."""
        return sum(self.bot_day_pnl(b) for b in self.bots)

    def _alert(self, fn: str, *args):
        if self.alerts:
            try:
                getattr(self.alerts, fn)(*args)
            except Exception as e:
                log.warning("alert failed: %s", e)

    def starting_balance(self) -> float:
        return float(self.cfg.get("starting_balance", sum(b.allocation for b in self.bots)))

    def equity(self) -> float:
        return self.starting_balance() + self.realized() + sum(b.position.unrealized for b in self.bots if b.position)

    def bot_buying_power(self, bot: Bot) -> float:
        return bot.allocation + self.realized(bot.id) - (bot.position.max_loss if bot.position else 0)

    def note(self, bot: Bot | None, msg: str, level: str = "info"):
        ts = self.data.now()
        self.events.appendleft({"ts": ts.isoformat(), "bot": bot.name if bot else "System", "msg": msg, "level": level})
        log.info("[%s] %s", bot.name if bot else "System", msg)
        if level == "warn":
            self._alert("warning", bot.name if bot else "Options Bots", msg)

    def save_bot_settings(self):
        self.store.set("bots", {b.id: {"strategy": b.strategy_name, "paused": b.paused, "strategy_since": b.strategy_since,
                                       "last_switch": b.last_switch, "reviewed_at": b.reviewed_at,
                                       "lab_settings": b.lab_settings} for b in self.bots})

    def save_risk(self):
        s = self.risk.s
        self.store.set("risk", {k: getattr(s, k) for k in ("kill_switch_enabled", "kill_switch_engaged",
                                                            "loss_cap_enabled", "max_daily_loss",
                                                            "per_bot_max_daily_loss", "flatten_on_cap")})

    # ---------------------------------------------------------------- main loop
    def run(self, stop: threading.Event):
        kind = "REPLAY of real prices" if getattr(self.data, "is_replay", False) else ("PRACTICE prices" if self.data.is_demo else "LIVE prices")
        self.note(None, f"Engine started: {kind}, "
                        f"broker={self.broker.name}, balance ${self.starting_balance():,.0f}")
        for msg in getattr(self, "_startup_notes", []):
            self.note(None, msg, "warn")
        while not stop.is_set():
            try:
                self.data.step()
                self.tick()
                self.error = ""
            except Exception as e:
                self.error = str(e)
                log.error("tick failed: %s\n%s", e, traceback.format_exc())

    def tick(self):
        now = self.data.now()
        with self.lock:
            if self.day != now.date():
                self.day = now.date()
                for b in self.bots:
                    b.trades_today = 0
                    b.losses_today = 0
                    b.last_exit = None
                self.risk.new_day()
                if self.guard:
                    self.guard.new_day(now.date().isoformat())
            market_open = self.data.market_open()
            # mark open positions
            syms = [l.symbol for b in self.bots if b.position for l in b.position.legs]
            quotes = self.data.option_quotes(syms) if syms else {}
            for b in self.bots:
                if b.position:
                    px = self.broker.close_price(b.position, quotes)
                    if px is not None:
                        b.position.mark = px
            # account-wide loss cap
            day_pnl = sum(self.bot_day_pnl(b) for b in self.bots)
            if self.risk.update_account(day_pnl):
                self.note(None, f"Daily loss cap hit (${day_pnl:,.0f}). New trades stopped.", "warn")
            if self.guard:
                self._guard_tick(day_pnl)
            for b in self.bots:
                try:
                    self._run_bot(b, now, market_open, quotes)
                except Exception as e:
                    b.status = "Error"
                    b.last_action = str(e)[:160]
                    log.error("%s failed: %s\n%s", b.name, e, traceback.format_exc())
                self._think(b, now)
            if getattr(self.data, "is_replay", False):
                self.store.set("replay_pos", now.isoformat())  # so a restart carries on from here
            minute = now.replace(second=0, microsecond=0)
            if market_open and minute != self.last_equity_minute:
                self.last_equity_minute = minute
                self.store.add_equity(now, round(self.equity(), 2))

    def _run_bot(self, bot: Bot, now: datetime, market_open: bool, quotes):
        pos = bot.position
        bars = self.data.bars(bot.symbol)
        price = self.data.last_price(bot.symbol)
        if pos and any(parse_occ(l.symbol)[1] < now.date() for l in pos.legs):
            # The app was off when this contract expired: settle it at its value at expiry.
            u = self.data.last_price(bot.symbol)
            val = 0.0
            for l in pos.legs:
                _, _, right, k = parse_occ(l.symbol)
                iv = max(0.0, u - k) if right == "C" else max(0.0, k - u)
                val += iv if l.side == "long" else -iv
            pos.mark = round(abs(val), 2) if pos.kind == "credit_spread" else round(val, 2)
            self.close(bot, "expired while the app was closed", settle_price=pos.mark)
            return
        if pos:
            p = bot.params(pos.strategy)
            ctx = Context(now, bot.symbol, bars, price, self.data, p)
            reason = self.risk.must_flatten_all()
            if not reason and self.guard and self.guard.halted_reason:
                reason = "real-money daily loss limit"
            if not reason and self.risk.bot_over_cap(self.bot_day_pnl(bot)):
                reason = "bot daily loss cap"
            if not reason and market_open and now.time() >= self.flatten_time:
                reason = "end of day"
            if not reason and market_open:
                reason = bot.strategy(pos.strategy).exit(ctx, pos)
            if reason and market_open:
                self.close(bot, reason)
            else:
                bot.status = "In trade"
            return

        if not market_open:
            bot.status = "Market closed"
            return
        if bot.paused:
            bot.status = "Paused"
            return
        if self.guard and not self.guard.bot_allowed(bot.id):
            bot.status = "Not trading real money"
            return
        if self.guard and not self.guard.armed:
            bot.status = "Stopped: daily loss limit" if self.guard.halted_reason else "Waiting for today's real-money confirm"
            return
        p = bot.params()
        ok, why = self.risk.can_open(self.bot_day_pnl(bot))
        if not ok:
            bot.status = why
            return
        if not in_window(now, p["entry_start"], p["entry_end"]):
            bot.status = "Outside entry window"
            return
        if bot.trades_today >= p["max_trades_per_day"]:
            bot.status = "Done for today (max trades)"
            return
        if p.get("max_losses_per_day") and bot.losses_today >= p["max_losses_per_day"]:
            bot.status = "Done for today (too many losses)"
            return
        if bot.last_exit and now - bot.last_exit < timedelta(minutes=p["cooldown_minutes"]):
            bot.status = "Cooling down"
            return
        bot.status = "Scanning"
        strat = bot.strategy()
        ctx = Context(now, bot.symbol, bars, price, self.data, p)
        sig = strat.entry(ctx)
        if not sig:
            return
        plan = strat.plan(ctx, sig)
        if not plan:
            bot.last_action = f"Signal ({sig.reason}) but no good contract found"
            return
        self.open(bot, plan, sig.reason, p, now)

    def _think(self, bot: Bot, now: datetime, msg: str = "", kind: str = "info"):
        """Add a line to the bot's own log when what it is doing changes."""
        ts = now.strftime("%H:%M")
        if msg:
            bot.thoughts.appendleft({"ts": ts, "msg": msg, "kind": kind})
            return
        status, action = bot.status, bot.last_action
        if action and action != bot._seen[1]:
            k = "open" if action.startswith("Opened") else ("win" if "+$" in action else "loss") if action.startswith("Closed") else "info"
            bot.thoughts.appendleft({"ts": ts, "msg": action, "kind": k})
        elif status != bot._seen[0] and status not in ("In trade",):
            bot.thoughts.appendleft({"ts": ts, "msg": status, "kind": "status"})
        bot._seen = (status, action, bot._seen[2])

    def _room_safe(self, bot: Bot) -> dict | None:
        try:
            return self.room(bot)
        except Exception as e:
            log.warning("room view for %s failed: %s", bot.name, e)
            return None

    def room(self, bot: Bot) -> dict:
        """What the trading-room screens show: the chart with the bot's indicators and its checklist."""
        bars = self.data.bars(bot.symbol)
        name = bot.position.strategy if bot.position else bot.strategy_name
        p = bot.params(name)
        ctx = Context(self.data.now(), bot.symbol, bars, self.data.last_price(bot.symbol), self.data, p)
        n = 120
        closes = ctx.closes
        fast, slow = p.get("ema_fast", 9), p.get("ema_slow", 21)
        chart = {"close": [round(x, 2) for x in closes[-n:]],
                 "ema_fast": [round(x, 2) for x in ctx.ema(fast)[-n:]],
                 "ema_slow": [round(x, 2) for x in ctx.ema(slow)[-n:]],
                 "vwap": [round(x, 2) for x in ctx.vwap()[-n:]],
                 "fast": fast, "slow": slow}
        scan = bot.strategy(name).scan(ctx) if closes else {"looking_for": "", "side": None, "checks": [], "ready": 0}
        if bot.status == "Scanning" and scan["checks"]:
            miss = next((c["t"] for c in scan["checks"] if not c["ok"]), "")
            if miss and re.sub(r"[\d.]+", "#", miss) != re.sub(r"[\d.]+", "#", bot._seen[2]):
                bot.thoughts.appendleft({"ts": self.data.now().strftime("%H:%M"), "msg": f"waiting for: {miss}", "kind": "scan"})
            bot._seen = (bot._seen[0], bot._seen[1], miss)
        return {"chart": chart, "scan": scan, "thoughts": list(bot.thoughts)[:14]}

    # ---------------------------------------------------------------- orders
    def open(self, bot: Bot, plan, reason: str, p: dict, now: datetime):
        price = self.broker.open_price(plan.legs)
        bp = self.bot_buying_power(bot)
        size = SZ.contracts(plan, price, p, bot.allocation, bot.allocation + self.realized(bot.id), bp,
                            SZ.loss_streak(self.store.trades(), bot.id))
        if size is None:
            return
        qty, max_loss_each, size_note = size
        if self.guard:
            capped = self.guard.cap_qty(qty, max_loss_each)
            if 0 < capped < qty:
                size_note = (size_note + "; " if size_note else "") + f"cut from {qty} to {capped} by the real-money limits"
            elif capped < 1 <= qty:
                bot.last_action = (f"Signal but 1 contract could lose ${max_loss_each:,.0f}, over the "
                                   f"${self.guard.limits.max_risk_per_trade:,.0f} real-money limit per trade")
                return
            qty = capped
        if qty < 1:
            bot.last_action = "Signal but " + (size_note or "not enough buying power for 1 contract")
            return
        pos = Position(bot_id=bot.id, strategy=bot.strategy_name, kind=plan.kind, direction=plan.direction,
                       legs=[Leg(q.symbol, side) for q, side in plan.legs], qty=qty, entry_price=price,
                       opened_at=now, description=plan.description, max_loss=max_loss_each * qty, mark=price,
                       meta={"entry_reason": reason, "underlying_at_entry": round(self.data.last_price(bot.symbol), 2),
                             **({"sizing": size_note} if size_note else {})})
        if self.guard:
            blocked = self.guard.check_open(pos, sum(1 for b in self.bots if b.position))
            if blocked:
                bot.last_action = f"Real-money trade blocked: {blocked}"
                self.note(bot, f"Trade not sent ({blocked})", "warn")
                return
        try:
            fill = self.broker.submit_open(pos)
        except Exception as e:  # a real-money order that was refused or didn't fill: nothing was opened
            bot.last_action = f"Order not filled: {e}"
            self.note(bot, f"OPEN order for {pos.description} not filled: {e}", "warn")
            return
        if fill is not None:
            pos.entry_price = pos.mark = price = round(fill, 4)
            pos.meta["filled_at"] = fill
        err = pos.meta.pop("alpaca_error", None)
        if err:  # paper mode: the app still tracks the trade, but your Alpaca paper account didn't get it
            self.note(bot, f"Alpaca paper order for {pos.description} failed: {err}", "warn")
        qty = pos.qty
        bot.position = pos
        bot.trades_today += 1
        bot.status = "In trade"
        self.store.save_position(pos)
        verb = f"@ ${price:.2f} debit" if plan.kind == "long_option" else f"for ${price:.2f} credit"
        bot.last_action = f"Opened {qty}x {plan.description} {verb}"
        self.note(bot, f"OPEN {qty}x {plan.description} {verb}. Why: {reason}")
        self._alert("trade_opened", bot, pos, reason)

    def close(self, bot: Bot, reason: str, settle_price: float | None = None):
        pos = bot.position
        if not pos:
            return
        if settle_price is not None:
            px = settle_price
        else:
            quotes = self.data.option_quotes([l.symbol for l in pos.legs])
            px = self.broker.close_price(pos, quotes)
        if px is None:
            px = pos.mark
        pos.mark = px
        if settle_price is None:
            try:
                fill = self.broker.submit_close(pos)
            except Exception as e:  # real money: the trade stays open and the bot tries again next check
                bot.last_action = f"Close order not filled ({reason}): {e}"
                self.note(bot, f"CLOSE order for {pos.description} not filled: {e}. Will try again.", "warn")
                self.store.save_position(pos)
                return
            if fill is not None:
                px = pos.mark = round(fill, 4)
            err = pos.meta.pop("alpaca_error", None)
            if err:
                self.note(bot, f"Alpaca paper CLOSE order for {pos.description} failed: {err}. "
                               "Check your Alpaca paper account for an open position.", "warn")
        pnl = round(pos.unrealized - self.broker.fees(pos), 2)
        now = self.data.now()
        self.store.add_trade(pos, bot.symbol, px, pnl, now, reason)
        self.store.delete_position(bot.id)
        bot.position = None
        bot.last_exit = now
        if pnl < 0:
            bot.losses_today += 1
        bot.status = "Scanning"
        bot.last_action = f"Closed {pos.description}: {'+' if pnl >= 0 else '-'}${abs(pnl):,.2f} ({reason})"
        self.note(bot, f"CLOSE {pos.description} {'+' if pnl >= 0 else '-'}${abs(pnl):,.2f}. Why: {reason}",
                  "win" if pnl >= 0 else "loss")
        self._alert("trade_closed", bot, pos, pnl, reason, px, now)
        try:
            self.auto_review(bot)
        except Exception as e:
            log.error("auto-switch review failed for %s: %s\n%s", bot.name, e, traceback.format_exc())

    # ---------------------------------------------------------------- auto-switch
    def auto_review(self, bot: Bot):
        """After a trade closes: if the bot's strategy is underperforming, switch it to the best one
        for its ticker and keep it running. See bots/autoswitch.py for the rules."""
        if not self.auto.enabled or bot.position:
            return
        trades = self.store.trades()
        run = AS.current_run(trades, bot.id, bot.strategy_name, bot.strategy_since)
        if len(run) < self.auto.review_trades or len(run) < bot.reviewed_at + self.auto.review_trades:
            return
        bad, cur, why = AS.review(self.auto, run)
        if not bad:
            return
        old = bot.strategy_name
        name, best, how = AS.pick_best(self.auto, trades, bot.symbol, old, cur, list(STRATEGIES))
        old_label = STRATEGIES[old].label
        if not name:
            bot.reviewed_at = len(run)
            self.save_bot_settings()
            self.note(bot, f"{old_label} is underperforming ({why} over its last {cur['trades']} trades) but {how}, "
                           f"so it stays on it. Checking again after {self.auto.review_trades} more trades.", "warn")
            return
        if how == "best":
            pick = (f"{STRATEGIES[name].label} ranks best on {bot.symbol} (score {best['score']:.0f}/100 vs {cur['score']:.0f}): {best['win_rate']:.0f}% win rate, "
                    f"profit factor {AS.fmt_pf(best['profit_factor'])}, {'+' if best['per_trade'] >= 0 else '-'}${abs(best['per_trade']):,.2f} a trade over {best['trades']} trades")
        else:
            pick = (f"no other strategy has a track record on {bot.symbol} yet, so it's trying "
                    f"{STRATEGIES[name].label} ({best['trades']} trades so far)")
        now = self.data.now()
        bot.strategy_name = name
        bot.strategy_since = now.isoformat()
        bot.reviewed_at = 0
        bot.last_switch = {"ts": now.isoformat(), "from": old, "to": name, "how": how,
                           "why": f"{why} over its last {cur['trades']} trades ({'+' if cur['pnl'] >= 0 else '-'}${abs(cur['pnl']):,.2f})",
                           "pick": pick}
        log_ = self.store.get("auto_switch_log", []) or []
        log_.insert(0, {"bot_id": bot.id, "bot": bot.name, **bot.last_switch})
        self.store.set("auto_switch_log", log_[:100])
        self.save_bot_settings()
        bot.last_action = f"Auto-switched {old_label} -> {STRATEGIES[name].label}"
        self.note(bot, f"AUTO-SWITCH {old_label} -> {STRATEGIES[name].label}. Why: {bot.last_switch['why']}. "
                       f"{pick[0].upper() + pick[1:]}. Still trading.", "warn")

    def update_auto_switch(self, changes: dict):
        with self.lock:
            done = self.auto.update(changes)
            self.store.set("auto_switch", self.auto.to_dict())
            if done:
                self.note(None, "Auto-switch settings changed: " + ", ".join(f"{k}={v}" for k, v in done.items()))
            for b in self.bots:  # apply the new rules straight away
                self.auto_review(b)

    def auto_progress(self, bot: Bot, trades: list[dict]) -> dict:
        run = AS.current_run(trades, bot.id, bot.strategy_name, bot.strategy_since)
        bad, st, why = AS.review(self.auto, run)
        window = AS.stats(run[: self.auto.review_trades])
        pf = window["profit_factor"]
        return {"trades": len(run), "needed": self.auto.review_trades + bot.reviewed_at,
                "win_rate": window["win_rate"], "profit_factor": None if pf == float("inf") else round(pf, 2),
                "failing": bad, "why": why, "last_switch": bot.last_switch}

    def _fix_duplicate_strategies(self, cfg: dict):
        """One-time repair (v1.7): a bot that was switched to the same strategy as another bot on the
        same ticker (e.g. QQQ Spreads running the 0DTE scalp next to QQQ Scalper) goes back to its own."""
        if self.store.get("fixed_dup_strategies"):
            return
        own = {b["id"]: b["strategy"] for b in cfg["bots"]}
        fixed = []
        for b in self.bots:
            twins = [o for o in self.bots if o is not b and o.symbol == b.symbol and o.strategy_name == b.strategy_name]
            if twins and b.strategy_name != own.get(b.id) and own.get(b.id) in STRATEGIES:
                fixed.append(f"{b.name}: {STRATEGIES[b.strategy_name].label} -> {STRATEGIES[own[b.id]].label}")
                b.strategy_name = own[b.id]
        if fixed:
            self.save_bot_settings()
            log.info("put bots back on their own strategy: %s", "; ".join(fixed))
            self._startup_notes = ["Put back on its own strategy (it was running the same one as another bot on the same ticker): " + x for x in fixed]
        self.store.set("fixed_dup_strategies", True)

    # ---------------------------------------------------------------- dashboard actions
    def set_strategy(self, bot_id: str, name: str):
        if name not in STRATEGIES:
            raise ValueError(f"unknown strategy {name}")
        with self.lock:
            bot = self.by_id[bot_id]
            old = bot.strategy_name
            if name != old:
                bot.strategy_name = name
                bot.strategy_since = self.data.now().isoformat()  # judged fresh from here
                bot.reviewed_at = 0
            self.save_bot_settings()
            self.note(bot, f"Strategy switched {STRATEGIES[old].label} -> {STRATEGIES[name].label}"
                           + (" (open trade keeps its original rules)" if bot.position else ""))

    def apply_lab(self, bot_id: str, strategy: str, settings: dict):
        """Use a setup from the Backtest Lab on this bot from its next trade (an open trade keeps its rules).
        Empty settings clears what was applied before, going back to config.yaml's settings."""
        from .backtest import clean_settings
        if strategy not in STRATEGIES:
            raise ValueError(f"unknown strategy {strategy}")
        clean = clean_settings(settings)
        with self.lock:
            bot = self.by_id[bot_id]
            if clean:
                bot.lab_settings[strategy] = clean
            else:
                bot.lab_settings.pop(strategy, None)
            self.save_bot_settings()
            if strategy != bot.strategy_name:
                self.set_strategy(bot_id, strategy)
            what = ", ".join(f"{k}={v}" for k, v in clean.items()) or "back to the usual settings"
            self.note(bot, f"Backtest Lab setup applied to {STRATEGIES[strategy].label}: {what}")

    def apply_profile(self, name: str, prof: dict) -> list[str]:
        """Put every bot in a saved setup on its saved strategy and Backtest Lab settings, from its
        next trade (open trades keep their rules). Bots not in the setup are left as they are."""
        from .backtest import clean_settings
        done = []
        with self.lock:
            for bot_id, saved in (prof.get("bots") or {}).items():
                bot = self.by_id.get(bot_id)
                if not bot or saved.get("strategy") not in STRATEGIES:
                    continue
                bot.lab_settings = {k: clean_settings(v) for k, v in (saved.get("lab_settings") or {}).items()
                                    if k in STRATEGIES and v}
                bot.lab_settings = {k: v for k, v in bot.lab_settings.items() if v}
                if saved["strategy"] != bot.strategy_name:
                    self.set_strategy(bot_id, saved["strategy"])
                done.append(bot.name)
            self.save_bot_settings()
            self.note(None, f"Saved setup \"{name}\" loaded: " + (", ".join(done) or "no matching bots"))
        return done

    def set_paused(self, bot_id: str, paused: bool):
        with self.lock:
            bot = self.by_id[bot_id]
            bot.paused = paused
            self.save_bot_settings()
            self.note(bot, "Paused (no new trades)" if paused else "Resumed")

    def manual_close(self, bot_id: str):
        with self.lock:
            bot = self.by_id[bot_id]
            if bot.position:
                self.close(bot, "closed by you")

    def _guard_tick(self, day_pnl: float):
        import time
        g = self.guard
        if time.monotonic() - self._account_checked > 30:
            self._account_checked = time.monotonic()
            g.refresh_account()
            mism = g.reconcile({l.symbol: (b.position.qty if l.side == "long" else -b.position.qty)
                                for b in self.bots if b.position for l in b.position.legs})
            if mism and mism != getattr(self, "_last_mismatch", None):
                self.note(None, "Broker positions don't match the app's: " + "; ".join(mism[:5]), "warn")
            self._last_mismatch = mism
        hit = g.check_daily_loss(day_pnl)
        if hit:
            self.note(None, f"REAL MONEY: {hit}. Closing every trade.", "warn")

    def kill(self) -> bool:
        with self.lock:
            if self.guard:
                self.risk.s.kill_switch_enabled = True  # always available with real money
            if not self.risk.engage_kill_switch():
                return False
            if hasattr(self.broker, "cancel_all"):
                try:
                    self.broker.cancel_all()
                except Exception as e:
                    log.error("cancelling open orders failed: %s", e)
            for b in self.bots:
                if b.position:
                    self.close(b, "kill switch")
            self.save_risk()
            self.note(None, "KILL SWITCH ENGAGED: all positions closed, no new trades.", "warn")
            return True

    def update_risk(self, changes: dict):
        with self.lock:
            for k, v in changes.items():
                if hasattr(self.risk.s, k) and k != "cap_hit_today":
                    setattr(self.risk.s, k, type(getattr(self.risk.s, k))(v))
            if self.guard:  # real money: the kill switch and loss cap can't be turned off
                self.risk.s.kill_switch_enabled = True
                self.risk.s.loss_cap_enabled = True
            if not self.risk.s.kill_switch_enabled:
                self.risk.s.kill_switch_engaged = False
            self.save_risk()
            self.note(None, "Risk settings changed: " + ", ".join(f"{k}={v}" for k, v in changes.items()))

    # ---------------------------------------------------------------- snapshot for UI
    def snapshot(self) -> dict:
        with self.lock:
            now = self.data.now()
            trades = self.store.trades()
            today = now.date().isoformat()
            bots = []
            for b in self.bots:
                bt = [t for t in trades if t["bot_id"] == b.id]
                wins = [t for t in bt if t["pnl"] > 0]
                strat_bt = [t for t in bt if t["strategy"] == b.strategy_name]
                day_r = sum(t["pnl"] for t in bt if t["closed_at"][:10] == today)
                unreal = b.position.unrealized if b.position else 0.0
                pos = None
                if b.position:
                    ps = b.position
                    pos = {"description": ps.description, "qty": ps.qty, "kind": ps.kind, "direction": ps.direction,
                           "entry": ps.entry_price, "mark": ps.mark, "unrealized": round(ps.unrealized, 2),
                           "return_pct": round(ps.return_pct * 100, 1), "opened_at": ps.opened_at.isoformat(),
                           "reason": ps.meta.get("entry_reason", ""),
                           "underlying_at_entry": ps.meta.get("underlying_at_entry")}
                bots.append({
                    "id": b.id, "name": b.name, "symbol": b.symbol, "price": round(self.data.last_price(b.symbol), 2),
                    "strategy": b.strategy_name, "strategy_label": STRATEGIES[b.strategy_name].label,
                    "default_strategy": b.default_strategy,
                    "dte": b.params()["dte"], "allocation": b.allocation, "paused": b.paused, "status": b.status,
                    "last_action": b.last_action, "position": pos,
                    "day_pnl": round(day_r + unreal, 2), "total_pnl": round(sum(t["pnl"] for t in bt) + unreal, 2),
                    "trades": len(bt), "wins": len(wins),
                    "win_rate": round(100 * len(wins) / len(bt), 1) if bt else None,
                    "strategy_trades": len(strat_bt),
                    "strategy_win_rate": round(100 * sum(1 for t in strat_bt if t["pnl"] > 0) / len(strat_bt), 1) if strat_bt else None,
                    "trades_today": b.trades_today,
                    "auto": self.auto_progress(b, trades),
                    "last_trade": ({"id": bt[0]["id"], "pnl": bt[0]["pnl"]} if bt else None),
                    "recent": [{"pnl": t["pnl"], "desc": t["description"], "qty": t["qty"], "dir": t["direction"],
                                "closed_at": t["closed_at"], "reason": t["exit_reason"]}
                               for t in bt[:5]],
                    "room": self._room_safe(b),
                })
            # Strategy scoreboard and bot ranking: both scored on profit and win rate together (see autoswitch.score)
            groups: dict = {}
            for t in trades:
                groups.setdefault((t["strategy"], t["symbol"]), []).append(t)
            leaderboard = []
            for (name, sym), ts in groups.items():
                st = AS.stats(ts)
                leaderboard.append({"strategy": STRATEGIES[name].label if name in STRATEGIES else name, "symbol": sym,
                                    "trades": st["trades"], "win_rate": st["win_rate"], "pnl": st["pnl"],
                                    "avg_win": st["avg_win"], "avg_loss": st["avg_loss"],
                                    "profit_factor": None if st["profit_factor"] == float("inf") else round(st["profit_factor"], 2),
                                    "score": st["score"], "per_trade": st["per_trade"]})
            leaderboard = AS.rank(leaderboard)
            ranked = AS.rank([{"id": b["id"], **AS.stats([t for t in trades if t["bot_id"] == b["id"]])} for b in bots])
            by_rank = {r["id"]: r for r in ranked}
            for b in bots:
                r = by_rank[b["id"]]
                b["rank"] = {"rank": r["rank"] if r["trades"] else None, "of": len(bots), "score": r["score"],
                             "profit_factor": None if r["profit_factor"] == float("inf") else round(r["profit_factor"], 2),
                             "avg_win": r["avg_win"], "avg_loss": r["avg_loss"]}
            day_pnl = sum(b["day_pnl"] for b in bots)
            all_wins = sum(b["wins"] for b in bots)
            return {
                "now": now.isoformat(), "market_open": self.data.market_open(), "demo": self.data.is_demo,
                "replay": self.data.progress() if getattr(self.data, "is_replay", False) else None,
                "us_market": self.market_clock.status() if getattr(self, "market_clock", None) else None,
                "notice": getattr(self, "notice", ""), "notice_level": getattr(self, "notice_level", ""),
                "next_open": (lambda x: x.isoformat() if x else None)(self.data.next_open_close()[0]),
                "next_close": (lambda x: x.isoformat() if x else None)(self.data.next_open_close()[1]),
                "broker": self.broker.name, "starting_balance": self.starting_balance(),
                "equity": round(self.equity(), 2), "day_pnl": round(day_pnl, 2),
                "total_pnl": round(self.equity() - self.starting_balance(), 2),
                "trades": len(trades), "win_rate": round(100 * all_wins / len(trades), 1) if trades else None,
                "open_positions": sum(1 for b in self.bots if b.position),
                "risk": dict(vars(self.risk.s)), "real_money": self.guard.info() if self.guard else None, "auto_switch": self.auto.to_dict(), "bots": bots, "leaderboard": leaderboard,
                "strategies": [{"name": k, "label": v.label} for k, v in STRATEGIES.items()],
                "events": list(self.events)[:60], "error": self.error,
                "prices": {sym: [round(b["c"], 2) for b in self.data.bars(sym)[-180:]]
                           for sym in sorted({b.symbol for b in self.bots})},
            }
