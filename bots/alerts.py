"""Phone alerts through a Discord webhook.

Paste a Discord channel's webhook link into Settings > Phone alerts and the app posts there:
  - every closed trade (and, if you want, every opened trade)
  - when the real US market opens, and a summary of the day when it closes
  - warnings: daily loss cap hit, kill switch, strategy switched automatically, ...
  - the app starting, being closed, stopping unexpectedly (crash, power cut, PC restart),
    being stuck on an error, or missing market time because the PC was asleep

Messages are sent from a background thread so a slow or offline Discord never holds up trading.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from . import settings as app_settings
from .paths import HOME
from .util import ET
from .version import VERSION

log = logging.getLogger("alerts")

WEBHOOK_RE = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+/?$")
GREEN, RED, BLUE, AMBER, GREY = 0x22C55E, 0xEF4444, 0x3B82F6, 0xF59E0B, 0x6B7280
HEARTBEAT = HOME / "alerts_heartbeat.json"
MODE_NAME = {"live": "Live", "replay": "Replay", "demo": "Practice", "real": "REAL MONEY"}

# setting -> default
DEFAULTS = {"alerts_enabled": True, "alert_trades": True, "alert_opens": False, "alert_market": True,
            "alert_warnings": True, "alert_app": True, "alert_replay": False}


def valid_webhook(url: str) -> bool:
    return bool(WEBHOOK_RE.match((url or "").strip()))


def money(v: float, sign: bool = True) -> str:
    s = f"${abs(v):,.2f}"
    return (("+" if v >= 0 else "-") + s) if sign else s


def post(url: str, payload: dict, timeout: float = 10) -> None:
    """Send one message to a Discord webhook. Raises with a readable reason on failure."""
    body = json.dumps(payload).encode()
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json",
            # Discord's firewall rejects Python's default user agent
            "User-Agent": f"DiscordBot (https://github.com/specialk1974/options-bots, {VERSION})"})
        try:
            with urllib.request.urlopen(req, timeout=timeout):
                return
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:  # rate limited: wait as long as Discord asks
                try:
                    wait = float(json.loads(e.read() or b"{}").get("retry_after", 2))
                except Exception:
                    wait = 2.0
                time.sleep(min(wait, 30))
                continue
            if e.code in (401, 404):
                raise RuntimeError("Discord says this webhook doesn't exist (it may have been deleted). Make a new one and paste it in.")
            raise RuntimeError(f"Discord rejected the message (error {e.code}).")
        except urllib.error.URLError as e:
            if attempt < 2:
                time.sleep(2 + 3 * attempt)
                continue
            raise RuntimeError(f"Couldn't reach Discord ({e.reason}). Check your internet connection.")


class Alerts:
    def __init__(self, engine, mode: str):
        self.engine = engine
        self.mode = mode
        self.q: queue.Queue = queue.Queue(maxsize=200)
        self.last_error = ""
        self.last_sent = None
        self._market_open = None
        self._err_seen = ("", 0.0)
        self._err_sent = ("", 0.0)
        self._beat = time.time()
        self._stopped = False

    # ------------------------------------------------------------ settings
    def cfg(self) -> dict:
        s = app_settings.load()
        return {**DEFAULTS, **{k: s[k] for k in DEFAULTS if k in s}, "url": s.get("discord_webhook", "")}

    def wants(self, kind: str) -> bool:
        c = self.cfg()
        if not (c["alerts_enabled"] and c["url"]):
            return False
        if kind in ("trades", "opens") and self.mode == "replay" and not c["alert_replay"]:
            return False
        return bool(c.get(f"alert_{kind}", True))

    def info(self) -> dict:
        return {"configured": bool(self.cfg()["url"]), "last_error": self.last_error, "last_sent": self.last_sent}

    # ------------------------------------------------------------ sending
    def _payload(self, title: str, text: str = "", color: int = BLUE, fields: list | None = None) -> dict:
        e = {"title": title[:256], "color": color, "timestamp": datetime.now(timezone.utc).isoformat(),
             "footer": {"text": f"Options Bots v{VERSION} · {MODE_NAME.get(self.mode, self.mode)} mode"}}
        if text:
            e["description"] = text[:4000]
        if fields:
            e["fields"] = [{"name": n, "value": str(v)[:1024], "inline": True} for n, v in fields][:25]
        return {"username": "Options Bots", "embeds": [e]}

    def send(self, kind: str, title: str, text: str = "", color: int = BLUE, fields: list | None = None):
        if not self.wants(kind):
            return
        try:
            self.q.put_nowait(self._payload(title, text, color, fields))
        except queue.Full:
            log.warning("alert queue full, dropping: %s", title)

    def send_now(self, kind: str, title: str, text: str = "", color: int = BLUE, fields=None, timeout: float = 5) -> bool:
        """Send straight away (used while the app is closing or crashing)."""
        if not self.wants(kind):
            return False
        try:
            post(self.cfg()["url"], self._payload(title, text, color, fields), timeout=timeout)
            return True
        except Exception as e:
            log.warning("alert not sent: %s", e)
            return False

    def test(self, url: str | None = None) -> None:
        url = (url or "").strip() or self.cfg()["url"]
        if not url:
            raise RuntimeError("Paste your Discord webhook link first.")
        if not valid_webhook(url):
            raise RuntimeError("That doesn't look like a Discord webhook link. It should start with https://discord.com/api/webhooks/")
        e = self.engine
        post(url, self._payload("✅ Test alert", "Phone alerts are working. You'll get messages here when trades close, "
                                "the market opens and closes, and if the app stops.", GREEN,
                                [("Account value", money(e.equity(), False)), ("Today", money(e.data_day_pnl()))]))

    def worker(self, stop: threading.Event):
        while not stop.is_set():
            try:
                p = self.q.get(timeout=1)
            except queue.Empty:
                continue
            url = self.cfg()["url"]
            if not url:
                continue
            try:
                post(url, p)
                self.last_error = ""
                self.last_sent = time.strftime("%Y-%m-%d %H:%M:%S")
            except Exception as ex:
                self.last_error = str(ex)
                log.warning("alert not sent: %s", ex)

    # ------------------------------------------------------------ events from the engine
    def trade_opened(self, bot, pos, reason: str):
        verb = f"@ ${pos.entry_price:.2f} debit" if pos.kind == "long_option" else f"for ${pos.entry_price:.2f} credit"
        self.send("opens", f"📈 {bot.name} opened a trade", f"{pos.qty}x {pos.description} {verb}\n**Why:** {reason}", BLUE,
                  [("Most it can lose", money(pos.max_loss, False))])

    def trade_closed(self, bot, pos, pnl: float, reason: str, exit_price: float, now: datetime):
        e = self.engine
        try:
            mins = int((now - pos.opened_at).total_seconds() // 60)
        except Exception:
            mins = None
        self.send("trades", f"{'✅' if pnl >= 0 else '❌'} {bot.name} {money(pnl)}",
                  f"Closed {pos.qty}x {pos.description}\n**Why:** {reason}", GREEN if pnl >= 0 else RED,
                  [("In → out", f"${pos.entry_price:.2f} → ${exit_price:.2f}"),
                   ("Held", f"{mins // 60}h {mins % 60}m" if mins and mins >= 60 else f"{mins} min" if mins is not None else "?"),
                   ("Bot today", money(e.bot_day_pnl(bot))),
                   ("Account today", money(e.data_day_pnl())),
                   ("Account value", money(e.equity(), False))])

    def warning(self, who: str, msg: str):
        self.send("warnings", f"⚠️ {who}", msg, AMBER)

    # ------------------------------------------------------------ app life
    def started(self, notice: str = ""):
        prev = None
        try:
            prev = json.loads(HEARTBEAT.read_text())
        except Exception:
            pass
        self._write_beat(running=True)
        if prev and prev.get("running"):
            last = prev.get("last_seen", "unknown")
            self.send("app", "🚨 The app stopped unexpectedly",
                      f"Options Bots wasn't closed normally (crash, power cut, Windows update or PC restart). "
                      f"It was last running at **{_local(last)}**. It's running again now.", RED)
        why = {"update": f"Updated to v{VERSION}. "}.get(prev.get("stop_reason") if prev else "", "")
        self.send("app", "▶️ Options Bots started", (why + (notice or "")).strip(), GREY,
                  [("Mode", MODE_NAME.get(self.mode, self.mode)), ("Account value", money(self.engine.equity(), False)),
                   ("Open trades", sum(1 for b in self.engine.bots if b.position))])

    def stopping(self, reason: str = "closed"):
        """Called when the app closes normally. reason: closed | restart | update."""
        if self._stopped:
            return
        self._stopped = True
        self._write_beat(running=False, stop_reason=reason)
        if reason == "closed":
            open_n = sum(1 for b in self.engine.bots if b.position)
            self.send_now("app", "⏹️ Options Bots was closed",
                          "The bots are not trading until you open the app again."
                          + (f" **{open_n} trade(s) are still open** and will be managed when it reopens." if open_n else ""),
                          AMBER)
        elif reason == "update":
            self.send_now("app", "⬆️ Installing an update", "The app will reopen in a few seconds.", GREY)

    def crashed(self, where: str, exc: BaseException):
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-900:]
        self.send_now("app", "🚨 Options Bots crashed", f"Something went wrong in **{where}**:\n```{tb}```", RED, timeout=8)

    def _write_beat(self, running: bool, stop_reason: str = ""):
        try:
            HEARTBEAT.write_text(json.dumps({"running": running, "last_seen": datetime.now().astimezone().isoformat(timespec="seconds"),
                                             "pid": os.getpid(), "version": VERSION, "stop_reason": stop_reason}))
        except OSError:
            pass

    def install_crash_hooks(self):
        old_sys, old_thread = sys.excepthook, threading.excepthook

        def sys_hook(t, v, tb):
            if not issubclass(t, KeyboardInterrupt):
                self.crashed("the app", v)
            old_sys(t, v, tb)

        def thread_hook(args):
            if args.exc_type is not SystemExit:
                self.crashed(f"the {args.thread.name if args.thread else 'background'} task", args.exc_value)
            old_thread(args)

        sys.excepthook, threading.excepthook = sys_hook, thread_hook

    # ------------------------------------------------------------ watcher loop
    def loop(self, stop: threading.Event, every: float = 30):
        while not stop.wait(every):
            try:
                self._check(every)
            except Exception as e:
                log.warning("alert check failed: %s", e)

    def _check(self, every: float):
        now = time.time()
        gap = now - self._beat
        self._beat = now
        self._write_beat(running=True)
        # PC was asleep / app frozen while the market was open
        if gap > 10 * 60:
            missed = _market_minutes(datetime.fromtimestamp(now - gap, ET), datetime.fromtimestamp(now, ET))
            if missed >= 5:
                self.send("app", "😴 The app was paused", f"Nothing ran for **{int(gap // 60)} minutes** (the PC was probably asleep), "
                          f"including {missed} minutes of market time. Set Windows to never sleep while the bots run.", AMBER)
        # real US market open / close
        mc = getattr(self.engine, "market_clock", None)
        if mc:
            is_open = bool(mc.status()["open"])
            if self._market_open is not None and is_open != self._market_open:
                self.market_open() if is_open else self.market_closed()
            self._market_open = is_open
        # engine stuck on an error for more than a couple of checks
        err = self.engine.error
        if not err:
            self._err_seen = ("", 0.0)
        elif err != self._err_seen[0]:
            self._err_seen = (err, now)
        elif now - self._err_seen[1] >= 2 * every and (err != self._err_sent[0] or now - self._err_sent[1] > 3600):
            self._err_sent = (err, now)
            self.send("app", "🚨 The bots are stuck on an error", f"Every check is failing with:\n```{err[:900]}```\n"
                      "The app keeps retrying. If this doesn't clear, restart the app.", RED)

    def market_open(self):
        e = self.engine
        active = [b.name for b in e.bots if not b.paused]
        self.send("market", "🔔 US market is open",
                  f"{len(active)} of {len(e.bots)} bots are trading." + ("" if self.mode != "replay" else
                  " (The app is in Replay mode, so it's trading past prices, not today's.)"), BLUE,
                  [("Account value", money(e.equity(), False)), ("Paused", ", ".join(b.name for b in e.bots if b.paused) or "none")])

    def market_closed(self):
        e = self.engine
        if self.mode == "replay":
            self.send("market", "🔕 US market closed", "The app is in Replay mode, so there's no real trading day to sum up.", GREY)
            return
        day = e.data.now().date()
        trades = e._trades_on(day)
        wins = [t for t in trades if t["pnl"] > 0]
        pnl = sum(t["pnl"] for t in trades)
        lines = []
        for b in e.bots:
            bt = [t for t in trades if t["bot_id"] == b.id]
            if bt:
                w = sum(1 for t in bt if t["pnl"] > 0)
                lines.append(f"**{b.name}**: {money(sum(t['pnl'] for t in bt))} ({len(bt)} trade{'s' if len(bt) != 1 else ''}, {w} won)")
        self.send("market", f"🔕 US market closed · today {money(pnl)}",
                  "\n".join(lines) or "No trades today.", GREEN if pnl > 0 else RED if pnl < 0 else GREY,
                  [("Trades", len(trades)), ("Win rate", f"{100 * len(wins) / len(trades):.0f}%" if trades else "–"),
                   ("Account value", money(e.equity(), False)), ("All-time", money(e.equity() - e.starting_balance()))])


def _local(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%a %d %b, %I:%M %p")
    except Exception:
        return iso


def _market_minutes(a: datetime, b: datetime) -> int:
    """Rough count of regular-session minutes (weekdays 9:30 to 16:00 New York) between a and b."""
    n, t = 0, a
    while t < b and n < 10000:
        if t.weekday() < 5 and (9, 30) <= (t.hour, t.minute) < (16, 0):
            n += 5
        t += timedelta(minutes=5)
    return n
