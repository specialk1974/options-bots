"""Session recorder.

Every time the app runs, it records a "session": which mode and version, the strategy
settings each bot used, every trade it closed, and the account value minute by minute.
It saves an analysis in HOME/sessions/<start time>_<mode>/:

    summary.md    easy-to-read report
    session.json  every number (send this to Claude when asking for strategy updates)
    trades.csv    one row per trade (opens in Excel)

The files are rewritten every few minutes and when the app closes, so nothing is lost
if it crashes.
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
from .version import VERSION

log = logging.getLogger("sessions")
ROOT = HOME / "sessions"

EXIT_KINDS = [
    ("profit target", r"profit target|kept \d+% of credit"),
    ("locked-in profit", r"locked in profit"),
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


class SessionRecorder:
    def __init__(self, engine, mode: str, notice: str = ""):
        self.engine = engine
        self.mode = mode
        self.notice = notice
        self.started = datetime.now().astimezone()
        self.start_trade_id = max((t["id"] for t in engine.store.trades(1)), default=0)
        self.start_equity_row = engine.store.equity_rowid()
        self.start_equity = engine.equity()
        sim = getattr(engine.data, "simulated", False)
        self.label = {"live": "live", "replay": "replay-sim" if sim else "replay", "demo": "practice"}.get(mode, mode)
        self.dir = ROOT / f"{self.started:%Y-%m-%d_%H%M%S}_{self.label}"
        self.lock = threading.Lock()
        self.ended = None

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
        return {
            "session": self.dir.name,
            "app_version": VERSION,
            "mode": self.mode,
            "prices": ("simulated" if getattr(data, "simulated", False) or self.mode == "demo" else "real"),
            "notice": self.notice,
            "started": self.started.isoformat(timespec="seconds"),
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
        lines = [
            f"# Session report: {r['session']}",
            "",
            f"- **Mode:** {r['mode']} ({r['prices']} prices), app v{r['app_version']}",
            f"- **Ran:** {r['started']} to {r['ended']}" + (" (still running)" if r["still_running"] else ""),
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

    def save(self) -> dict:
        with self.lock:
            with self.engine.lock:
                r = self.report()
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

    def finish(self):
        if self.ended is None:
            self.ended = datetime.now().astimezone()
            try:
                self.save()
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
    for d in sorted(ROOT.iterdir(), reverse=True)[:limit]:
        f = d / "session.json"
        if not f.exists():
            continue
        try:
            r = json.loads(f.read_text())
        except Exception:
            continue
        out.append({"session": r["session"], "mode": r["mode"], "prices": r["prices"], "version": r["app_version"],
                    "started": r["started"], "ended": r["ended"], "running": r.get("still_running"),
                    "account": r["account"], "overall": r["overall"],
                    "by_bot": {k: {"win_rate": v["win_rate"], "pnl": v["pnl"], "trades": v["trades"]} for k, v in r["by_bot"].items()}})
    return out


def export_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if ROOT.exists():
            for p in ROOT.rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(ROOT.parent))
    return buf.getvalue()
