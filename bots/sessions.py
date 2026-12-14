"""Session recorder.

A report covers a whole run, not each time the app is opened:

- Replay: one report per replay, from its first day to its last (5 days, or however many
  you picked). Closing and reopening the app carries on the same report, because the
  replay itself carries on. A new report starts when the replay starts again from day one
  (Start over, or switching between simulated and real prices).
- Live and practice: one report per trading day (New York date), however many times the
  app is opened that day.

Each report records the mode and version, the strategy settings each bot used, every trade
it closed, and the account value minute by minute. It is saved in HOME/sessions/<name>/:

    summary.md    easy-to-read report
    session.json  every number (send this to Claude when asking for strategy updates)
    trades.csv    one row per trade (opens in Excel)

The files are rewritten every minute and when the app closes, so nothing is lost if it
crashes.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import threading
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .paths import HOME
from .util import ET
from .version import VERSION

log = logging.getLogger("sessions")
ROOT = HOME / "sessions"

EXIT_KINDS = [
    ("profit target", r"profit target|kept \d+% of credit"),
    ("locked-in profit", r"locked in profit"),
    ("trailing stop", r"trailing"),
    ("stop loss", r"stop"),
    ("time limit", r"time stop"),
    ("trend flipped", r"trend flipped"),
    ("end of day", r"end of day"),
    ("kill switch / loss cap", r"kill switch|loss cap"),
    ("closed by you", r"closed by you"),
    ("expired", r"expired"),
]


def exit_kind(reason: str) -> str:
    r = (reason or "").lower()
    if "time stop" in r:
        return "time limit"
    for name, pat in EXIT_KINDS:
        if re.search(pat, r):
            return name
    return "other"


def _minutes(a: str, b: str) -> float:
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60
    except Exception:
        return 0.0


def stats(trades: list[dict]) -> dict:
    n = len(trades)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    gross_win, gross_loss = sum(wins), -sum(losses)
    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(100 * len(wins) / n, 1) if n else None,
        "pnl": round(sum(t["pnl"] for t in trades), 2),
        "avg_win": round(gross_win / len(wins), 2) if wins else 0,
        "avg_loss": round(-gross_loss / len(losses), 2) if losses else 0,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else (None if not wins else "no losses"),
        "expectancy_per_trade": round(sum(t["pnl"] for t in trades) / n, 2) if n else None,
        "best_trade": round(max((t["pnl"] for t in trades), default=0), 2),
        "worst_trade": round(min((t["pnl"] for t in trades), default=0), 2),
        "avg_hold_minutes": round(sum(_minutes(t["opened_at"], t["closed_at"]) for t in trades) / n, 1) if n else None,
    }


def max_drawdown(curve: list[float]) -> tuple[float, float]:
    peak, dd, ddp = None, 0.0, 0.0
    for v in curve:
        peak = v if peak is None or v > peak else peak
        if peak - v > dd:
            dd, ddp = peak - v, (peak - v) / peak * 100 if peak else 0
    return round(dd, 2), round(ddp, 2)


RUN_KEY = "report_run"   # saved in the mode's database, so a run survives the app closing


class SessionRecorder:
    def __init__(self, engine, mode: str, notice: str = ""):
        self.engine = engine
        self.mode = mode
        self.notice = notice
        self.launched = datetime.now().astimezone()
        sim = getattr(engine.data, "simulated", False)
        self.label = {"live": "live", "replay": "replay-sim" if sim else "replay", "demo": "practice"}.get(mode, mode)
        self.lock = threading.Lock()
        self.ended = None
        self.is_replay = bool(getattr(engine.data, "is_replay", False))
        prev = engine.store.get(RUN_KEY)
        if prev and self._same_run(prev):
            self.run = prev
        elif prev is None and self.is_replay and getattr(engine.data, "resumed", False):
            # First start after updating, part-way through a replay: cover the replay from its start.
            self.run = self._new_run(from_start=True)
        else:
            self.run = self._new_run()
        self.run["launches"].append({"opened": self.launched.isoformat(timespec="seconds"), "closed": None,
                                     "version": VERSION, "notice": notice})
        self._remember()

    # ---- which run are we in? -------------------------------------------
    def _day_key(self) -> str:
        if self.is_replay:
            return ""
        try:
            return self.engine.data.now().astimezone(ET).date().isoformat()
        except Exception:
            return datetime.now(ET).date().isoformat()

    def _same_run(self, prev: dict) -> bool:
        if prev.get("mode") != self.mode or prev.get("label") != self.label:
            return False
        if self.is_replay:
            # Same replay carrying on (Start over wipes the database, and switching between
            # simulated and real prices changes the label, so both start a new report).
            return True
        return prev.get("day") == self._day_key()

    def _new_run(self, from_start: bool = False) -> dict:
        e = self.engine
        started = self.launched
        if from_start:
            start_trade_id, start_row, start_equity = 0, 0, e.starting_balance()
        else:
            start_trade_id = max((t["id"] for t in e.store.trades(1)), default=0)
            start_row, start_equity = e.store.equity_rowid(), e.equity()
        day = self._day_key()
        folder = f"{day}_{self.label}" if day else f"{started:%Y-%m-%d_%H%M%S}_{self.label}"
        return {"mode": self.mode, "label": self.label, "day": day, "folder": folder,
                "started": started.isoformat(timespec="seconds"), "start_trade_id": start_trade_id,
                "start_equity_row": start_row, "start_equity": round(start_equity, 2), "launches": []}

    def _remember(self):
        try:
            self.engine.store.set(RUN_KEY, self.run)
        except Exception as ex:
            log.warning("couldn't remember report run: %s", ex)

    def _roll_day_if_needed(self):
        """Live and practice: if the app stays open past midnight New York time, start the next day's report."""
        if self.is_replay or self.ended or self.run.get("day") == self._day_key():
            return
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        self.run["launches"][-1]["closed"] = now
        self._write(final=True)
        self.run = self._new_run()
        self.run["launches"].append({"opened": now, "closed": None, "version": VERSION, "notice": self.notice})
        self._remember()

    @property
    def dir(self) -> Path:
        return ROOT / self.run["folder"]

    @property
    def start_trade_id(self) -> int:
        return self.run["start_trade_id"]

    @property
    def start_equity_row(self) -> int:
        return self.run["start_equity_row"]

    @property
    def start_equity(self) -> float:
        return self.run["start_equity"]

    def trades(self) -> list[dict]:
        return sorted((t for t in self.engine.store.trades() if t["id"] > self.start_trade_id), key=lambda t: t["id"])

    def report(self) -> dict:
        e = self.engine
        trades = self.trades()
        names = {b.id: b.name for b in e.bots}
        by_bot = defaultdict(list)
        by_strat = defaultdict(list)
        by_exit = defaultdict(list)
        by_hour = defaultdict(list)
        by_dir = defaultdict(list)
        for t in trades:
            by_bot[t["bot_id"]].append(t)
            by_strat[f"{t['strategy']} on {t['symbol']}"].append(t)
            by_exit[exit_kind(t["exit_reason"])].append(t)
            by_hour[t["opened_at"][11:13] + ":00"].append(t)
            by_dir["calls / bullish" if t["direction"] == "bull" else "puts / bearish"].append(t)
        curve = [r["equity"] for r in e.store.equity_since(self.start_equity_row)]
        dd, ddp = max_drawdown([self.start_equity] + curve)
        end_equity = e.equity()
        market_times = [t["opened_at"] for t in trades] + [t["closed_at"] for t in trades]
        data = e.data
        launches = self.run["launches"]
        return {
            "session": self.dir.name,
            "app_version": VERSION,
            "mode": self.mode,
            "prices": ("simulated" if getattr(data, "simulated", False) or self.mode == "demo" else "real"),
            "notice": self.notice,
            "run": {"covers": "whole replay" if self.is_replay else "trading day",
                    "day": self.run.get("day") or None,
                    "times_app_opened": len(launches),
                    "versions": sorted({x["version"] for x in launches}),
                    "app_opened": launches},
            "started": self.run["started"],
            "ended": (self.ended or datetime.now().astimezone()).isoformat(timespec="seconds"),
            "still_running": self.ended is None,
            "market_time_covered": {"from": min(market_times) if market_times else None,
                                     "to": max(market_times) if market_times else None},
            "replay": data.progress() if getattr(data, "is_replay", False) else None,
            "account": {"start": round(self.start_equity, 2), "end": round(end_equity, 2),
                        "change": round(end_equity - self.start_equity, 2),
                        "change_pct": round(100 * (end_equity - self.start_equity) / self.start_equity, 2) if self.start_equity else 0,
                        "max_drawdown": dd, "max_drawdown_pct": ddp,
                        "open_positions_now": sum(1 for b in e.bots if b.position)},
            "overall": stats(trades),
            "by_bot": {names.get(k, k): {**stats(v), "strategy_at_end": next((b.strategy_name for b in e.bots if b.id == k), "")}
                       for k, v in by_bot.items()},
            "by_strategy": {k: stats(v) for k, v in by_strat.items()},
            "by_exit_reason": {k: {"count": len(v), "pnl": round(sum(t["pnl"] for t in v), 2)} for k, v in by_exit.items()},
            "by_entry_hour_new_york": {k: stats(v) for k, v in sorted(by_hour.items())},
            "by_direction": {k: stats(v) for k, v in by_dir.items()},
            "auto_switches": [x for x in (e.store.get("auto_switch_log", []) or [])
                              if x.get("ts", "") >= (min(market_times) if market_times else "9999")][::-1],
            "settings": {
                "starting_balance": e.starting_balance(),
                "risk": {k: getattr(e.risk.s, k) for k in ("kill_switch_enabled", "loss_cap_enabled", "max_daily_loss", "per_bot_max_daily_loss")},
                "auto_switch": e.auto.to_dict() if getattr(e, "auto", None) else None,
                "bots": [{"name": b.name, "symbol": b.symbol, "strategy": b.strategy_name, "allocation": b.allocation,
                          "paused": b.paused, "params": b.params()} for b in e.bots],
            },
            "trades": [{**t, "bot": names.get(t["bot_id"], t["bot_id"]), "exit_kind": exit_kind(t["exit_reason"]),
                        "hold_minutes": round(_minutes(t["opened_at"], t["closed_at"]), 1)} for t in trades],
        }

    def summary_md(self, r: dict) -> str:
        o, a = r["overall"], r["account"]
        money = lambda v: ("-" if v < 0 else "+") + f"${abs(v):,.2f}" if isinstance(v, (int, float)) else str(v)
        pct = lambda v: "–" if v is None else f"{v}%"
        run = r.get("run") or {}
        rp = r.get("replay")
        title = ("Replay report" if run.get("covers") == "whole replay"
                 else f"Trading day report: {run['day']}" if run.get("day") else "Session report")
        lines = [
            f"# {title} ({r['session']})",
            "",
            f"- **Mode:** {r['mode']} ({r['prices']} prices), app v{', v'.join(run.get('versions') or [r['app_version']])}",
        ]
        if rp:
            lines.append(f"- **Replay:** " + (f"finished, all {rp['days']} days played" if rp["finished"]
                                                 else f"day {rp['day']} of {rp['days']} ({rp['date']})"))
        lines += [
            f"- **Ran:** {r['started']} to {r['ended']}" + (" (still running)" if r["still_running"] else ""),
            f"- **App opened:** {run.get('times_app_opened', 1)} time(s) during this "
            + ("replay" if run.get("covers") == "whole replay" else "day") + ", all counted together",
            f"- **Market time covered:** {r['market_time_covered']['from'] or '–'} to {r['market_time_covered']['to'] or '–'}",
        ]
        if r["notice"]:
            lines.append(f"- **Note:** {r['notice']}")
        lines += [
            "",
            "## Headline",
            "",
            "| Account start | Account end | Change | Max drawdown | Trades | Win rate | Profit factor | Avg per trade |",
            "|---|---|---|---|---|---|---|---|",
            f"| ${a['start']:,.2f} | ${a['end']:,.2f} | {money(a['change'])} ({a['change_pct']}%) | ${a['max_drawdown']:,.2f} ({a['max_drawdown_pct']}%) "
            f"| {o['trades']} | {pct(o['win_rate'])} | {o['profit_factor'] if o['profit_factor'] is not None else '–'} "
            f"| {money(o['expectancy_per_trade']) if o['expectancy_per_trade'] is not None else '–'} |",
            "",
            "## By bot",
            "",
            "| Bot | Strategy | Trades | Win rate | P&L | Avg win | Avg loss | Profit factor |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for name, s in sorted(r["by_bot"].items(), key=lambda kv: -kv[1]["pnl"]):
            lines.append(f"| {name} | {s['strategy_at_end']} | {s['trades']} | {pct(s['win_rate'])} | {money(s['pnl'])} | "
                         f"{money(s['avg_win'])} | {money(s['avg_loss'])} | {s['profit_factor'] if s['profit_factor'] is not None else '–'} |")
        lines += ["", "## By strategy", "", "| Strategy | Trades | Win rate | P&L | Avg hold (min) |", "|---|---|---|---|---|"]
        for k, s in sorted(r["by_strategy"].items(), key=lambda kv: -kv[1]["pnl"]):
            lines.append(f"| {k} | {s['trades']} | {pct(s['win_rate'])} | {money(s['pnl'])} | {s['avg_hold_minutes'] or '–'} |")
        lines += ["", "## Why trades closed", "", "| Reason | Trades | P&L |", "|---|---|---|"]
        for k, s in sorted(r["by_exit_reason"].items(), key=lambda kv: -kv[1]["count"]):
            lines.append(f"| {k} | {s['count']} | {money(s['pnl'])} |")
        lines += ["", "## By entry hour (New York time)", "", "| Hour | Trades | Win rate | P&L |", "|---|---|---|---|"]
        for k, s in r["by_entry_hour_new_york"].items():
            lines.append(f"| {k} | {s['trades']} | {pct(s['win_rate'])} | {money(s['pnl'])} |")
        lines += ["", "## Calls vs puts", "", "| Direction | Trades | Win rate | P&L |", "|---|---|---|---|"]
        for k, s in r["by_direction"].items():
            lines.append(f"| {k} | {s['trades']} | {pct(s['win_rate'])} | {money(s['pnl'])} |")
        if r.get("auto_switches"):
            lines += ["", "## Automatic strategy switches", "", "| When | Bot | From | To | Why | Picked because |", "|---|---|---|---|---|---|"]
            for x in r["auto_switches"]:
                lines.append(f"| {x['ts'][:16]} | {x['bot']} | {x['from']} | {x['to']} | {x['why']} | {x['pick']} |")
        lines += ["", "_Full numbers, settings and every trade are in session.json and trades.csv in this folder._", ""]
        return "\n".join(lines)

    def _write(self, final: bool = False) -> dict:
        with self.engine.lock:
            r = self.report()
        if final:
            r["still_running"] = False
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "session.json").write_text(json.dumps(r, indent=2, default=str))
        (self.dir / "summary.md").write_text(self.summary_md(r), encoding="utf-8")
        cols = ["id", "bot", "symbol", "strategy", "kind", "direction", "description", "qty", "entry_price", "exit_price",
                "pnl", "opened_at", "closed_at", "hold_minutes", "exit_kind", "exit_reason", "entry_reason"]
        with open(self.dir / "trades.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(r["trades"])
        return r

    def save(self) -> dict:
        with self.lock:
            self._roll_day_if_needed()
            return self._write()

    def finish(self):
        if self.ended is None:
            self.ended = datetime.now().astimezone()
            self.run["launches"][-1]["closed"] = self.ended.isoformat(timespec="seconds")
            self._remember()
            try:
                with self.lock:
                    self._write()
                log.info("session saved to %s", self.dir)
            except Exception as e:
                log.error("could not save session: %s", e)

    def loop(self, stop: threading.Event, every_seconds: int = 120):
        while not stop.wait(every_seconds):
            try:
                self.save()
            except Exception as e:
                log.error("session autosave failed: %s", e)


def list_sessions(limit: int = 50) -> list[dict]:
    out = []
    if not ROOT.exists():
        return out
    for d in sorted(ROOT.iterdir(), reverse=True):
        if len(out) >= limit:
            break
        f = d / "session.json"
        if not f.exists():
            continue
        try:
            r = json.loads(f.read_text())
        except Exception:
            continue
        if "run" not in r and not (r.get("overall") or {}).get("trades"):
            continue  # old one-per-app-start report with no trades in it (still on disk, just not listed)
        run = r.get("run") or {}
        out.append({"session": r["session"], "mode": r["mode"], "prices": r["prices"], "version": r["app_version"],
                    "covers": run.get("covers"), "day": run.get("day"), "opened": run.get("times_app_opened"),
                    "replay": r.get("replay"),
                    "started": r["started"], "ended": r["ended"], "running": r.get("still_running"),
                    "account": r["account"], "overall": r["overall"],
                    "by_bot": {k: {"win_rate": v["win_rate"], "pnl": v["pnl"], "trades": v["trades"]} for k, v in r["by_bot"].items()}})
    return out


def session_dir(name: str) -> Path | None:
    """The folder for one report, or None if the name isn't a real report folder."""
    if not name or any(c in name for c in "/\\:") or ".." in name:
        return None
    d = ROOT / name
    return d if (d / "summary.md").exists() or (d / "session.json").exists() else None


def export_one_zip(name: str) -> bytes | None:
    """Just one report (summary.md, session.json, trades.csv) as a zip."""
    d = session_dir(name)
    if d is None:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in d.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(ROOT))
    return buf.getvalue()


def export_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if ROOT.exists():
            for p in ROOT.rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(ROOT.parent))
    return buf.getvalue()
