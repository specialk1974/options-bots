"""Auto-switch: when a bot's strategy keeps losing, move the bot to the strategy that is doing
best on its ticker, and keep it trading.

How it decides (checked every time one of the bot's trades closes):

1. Review: look at the bot's last `review_trades` trades on its CURRENT strategy (only trades
   since it was put on that strategy). It is underperforming if its win rate is below
   `min_win_rate` or its profit factor (money won / money lost) is below `min_profit_factor`.
2. Pick the best: score every other strategy on the bot's ticker using the last `compare_trades`
   trades any bot made with it there. The best is the one that makes the most per trade on
   average. It must beat the current strategy, and needs at least `min_compare_trades` trades.
3. Nothing proven yet? It tries a strategy that hasn't been tested on this ticker so it can
   collect results. If every other strategy is doing worse, the bot stays put and is reviewed
   again after another `review_trades` trades.

Trade history is never deleted. A switch only happens between trades, never mid-trade.
"""
from __future__ import annotations

from dataclasses import dataclass, fields


@dataclass
class AutoSwitchSettings:
    enabled: bool = True
    review_trades: int = 20          # judge a strategy on this many of the bot's trades
    min_win_rate: float = 45.0       # % - below this it's underperforming
    min_profit_factor: float = 1.0   # money won / money lost - below 1.0 means it loses money
    compare_trades: int = 30         # how many recent trades to score each other strategy on
    min_compare_trades: int = 10     # a strategy needs this many trades on the ticker to count as proven

    @classmethod
    def build(cls, cfg: dict | None, saved: dict | None) -> "AutoSwitchSettings":
        s = cls()
        for src in (cfg or {}, saved or {}):  # dashboard changes win over config.yaml
            s.update(src)
        return s

    def update(self, changes: dict) -> dict:
        done = {}
        for f in fields(self):
            if f.name in changes and changes[f.name] is not None:
                v = changes[f.name]
                if f.type in ("bool", bool):
                    v = bool(v) if not isinstance(v, str) else v.lower() in ("1", "true", "yes", "on")
                elif f.type in ("int", int):
                    v = max(1, int(float(v)))
                else:
                    v = max(0.0, float(v))
                setattr(self, f.name, v)
                done[f.name] = v
        if self.min_compare_trades > self.compare_trades:
            self.compare_trades = self.min_compare_trades
        return done

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def stats(trades: list[dict]) -> dict:
    n = len(trades)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    won, lost = sum(wins), -sum(losses)
    pf = (won / lost) if lost > 0 else (float("inf") if won > 0 else 0.0)
    return {"trades": n, "win_rate": round(100 * len(wins) / n, 1) if n else None,
            "profit_factor": pf, "pnl": round(won - lost, 2), "per_trade": (won - lost) / n if n else 0.0}


def fmt_pf(pf: float) -> str:
    return "no losses" if pf == float("inf") else f"{pf:.2f}"


def current_run(trades: list[dict], bot_id: str, strategy: str, since: str | None) -> list[dict]:
    """The bot's trades on its current strategy since it was put on it, newest first."""
    return [t for t in trades if t["bot_id"] == bot_id and t["strategy"] == strategy
            and (since is None or t["opened_at"] >= since)]


def review(s: AutoSwitchSettings, run: list[dict]) -> tuple[bool, dict, str]:
    """(underperforming?, stats of the last review_trades trades, why)"""
    window = run[: s.review_trades]
    st = stats(window)
    if len(window) < s.review_trades:
        return False, st, ""
    bad = []
    if st["win_rate"] < s.min_win_rate:
        bad.append(f"win rate {st['win_rate']:.0f}% (needs {s.min_win_rate:.0f}%)")
    if st["profit_factor"] < s.min_profit_factor:
        bad.append(f"profit factor {fmt_pf(st['profit_factor'])} (needs {s.min_profit_factor:.2f})")
    return bool(bad), st, " and ".join(bad)


def pick_best(s: AutoSwitchSettings, trades: list[dict], symbol: str, current: str, current_stats: dict,
              all_strategies: list[str]) -> tuple[str | None, dict | None, str]:
    """Best strategy to switch to on this ticker: (name, its stats, how it was chosen) or (None, None, why not)."""
    scored, untested = [], []
    for name in all_strategies:
        if name == current:
            continue
        recent = [t for t in trades if t["symbol"] == symbol and t["strategy"] == name][: s.compare_trades]
        if len(recent) < s.min_compare_trades:
            untested.append((len(recent), name))
            continue
        scored.append((stats(recent), name))
    better = [(st, n) for st, n in scored if st["per_trade"] > current_stats["per_trade"]]
    if better:
        better.sort(key=lambda x: (x[0]["per_trade"], min(x[0]["profit_factor"], 1e9)), reverse=True)
        st, name = better[0]
        return name, st, "best"
    if untested:
        untested.sort()  # least-tested first, so it gathers results
        n, name = untested[0]
        return name, {"trades": n}, "untested"
    return None, None, "every other strategy on this ticker is doing worse"
