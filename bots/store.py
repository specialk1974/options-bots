"""SQLite storage for closed trades, open positions, equity history and dashboard settings."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime

from .models import Position


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS trades(
              id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id TEXT, symbol TEXT, strategy TEXT,
              kind TEXT, direction TEXT, description TEXT, qty INTEGER, entry_price REAL,
              exit_price REAL, pnl REAL, opened_at TEXT, closed_at TEXT, exit_reason TEXT,
              entry_reason TEXT);
            CREATE TABLE IF NOT EXISTS equity(ts TEXT, equity REAL);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS open_positions(bot_id TEXT PRIMARY KEY, data TEXT);
            """)
            self.db.commit()

    # trades
    def add_trade(self, pos: Position, symbol: str, exit_price: float, pnl: float, closed_at: datetime, reason: str):
        with self.lock:
            self.db.execute(
                "INSERT INTO trades(bot_id,symbol,strategy,kind,direction,description,qty,entry_price,exit_price,"
                "pnl,opened_at,closed_at,exit_reason,entry_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pos.bot_id, symbol, pos.strategy, pos.kind, pos.direction, pos.description, pos.qty,
                 pos.entry_price, exit_price, pnl, pos.opened_at.isoformat(), closed_at.isoformat(), reason,
                 pos.meta.get("entry_reason", "")))
            self.db.commit()

    def trades(self, limit: int | None = None) -> list[dict]:
        q = "SELECT * FROM trades ORDER BY id DESC" + (f" LIMIT {int(limit)}" if limit else "")
        with self.lock:
            return [dict(r) for r in self.db.execute(q)]

    # equity
    def add_equity(self, ts: datetime, equity: float):
        with self.lock:
            self.db.execute("INSERT INTO equity VALUES(?,?)", (ts.isoformat(), equity))
            self.db.commit()

    def equity(self, max_points: int = 600) -> list[dict]:
        """Whole history, thinned out to at most max_points for the chart."""
        with self.lock:
            rows = [{"ts": r["ts"], "equity": r["equity"]} for r in self.db.execute("SELECT ts, equity FROM equity ORDER BY rowid")]
        if len(rows) <= max_points:
            return rows
        step = len(rows) / max_points
        out = [rows[int(i * step)] for i in range(max_points)]
        out[-1] = rows[-1]
        return out

    def equity_rowid(self) -> int:
        with self.lock:
            r = self.db.execute("SELECT MAX(rowid) AS m FROM equity").fetchone()
        return r["m"] or 0

    def equity_since(self, rowid: int) -> list[dict]:
        with self.lock:
            return [{"ts": r["ts"], "equity": r["equity"]}
                    for r in self.db.execute("SELECT ts, equity FROM equity WHERE rowid > ? ORDER BY rowid", (rowid,))]

    def last_equity_time(self) -> str | None:
        with self.lock:
            r = self.db.execute("SELECT ts FROM equity ORDER BY rowid DESC LIMIT 1").fetchone()
        return r["ts"] if r else None

    # settings
    def get(self, key: str, default=None):
        with self.lock:
            r = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def set(self, key: str, value):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))
            self.db.commit()

    # open positions (so a restart picks up where it left off)
    def save_position(self, pos: Position):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO open_positions VALUES(?,?)", (pos.bot_id, json.dumps(pos.to_dict())))
            self.db.commit()

    def delete_position(self, bot_id: str):
        with self.lock:
            self.db.execute("DELETE FROM open_positions WHERE bot_id=?", (bot_id,))
            self.db.commit()

    def positions(self) -> dict[str, Position]:
        with self.lock:
            rows = list(self.db.execute("SELECT * FROM open_positions"))
        return {r["bot_id"]: Position.from_dict(json.loads(r["data"])) for r in rows}
