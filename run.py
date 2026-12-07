"""Start the bots and the dashboard.

From source:   python run.py      (or double-click start_windows.bat / start_mac_linux.sh)
As an app:     double-click OptionsBots.exe

Options:  --demo / --live   override the mode
          --reset           wipe trade history for the chosen mode and start fresh
          --no-browser      don't open the dashboard automatically
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser

import yaml

from bots import settings as app_settings
from bots.broker import AlpacaPaperBroker, SimBroker
from bots.data import AlpacaData, DemoData
from bots.engine import Engine
from bots.paths import FROZEN, HOME, RES
from bots.risk import RiskManager
from bots.store import Store
from bots.updater import Updater
from bots.version import VERSION


def load_env():
    f = HOME / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_config() -> dict:
    cfg_file = HOME / "config.yaml"
    if not cfg_file.exists():
        shutil.copy(RES / "config.yaml", cfg_file)
    return yaml.safe_load(cfg_file.read_text())


def keys() -> tuple[str, str]:
    s = app_settings.load()
    return (s.get("alpaca_api_key") or os.environ.get("ALPACA_API_KEY", ""),
            s.get("alpaca_secret_key") or os.environ.get("ALPACA_SECRET_KEY", ""))


def build(cfg: dict, mode: str, reset: bool = False) -> Engine:
    key, secret = keys()
    symbols = [b["symbol"].upper() for b in cfg["bots"]]
    (HOME / "data").mkdir(exist_ok=True)
    db = HOME / "data" / f"{mode}.db"
    if reset and db.exists():
        db.unlink()
    store = Store(str(db))
    if mode == "demo":
        from datetime import datetime
        last = store.last_equity_time()
        data = DemoData(symbols, seconds_per_minute=float(cfg.get("demo", {}).get("seconds_per_minute", 1.0)),
                        resume_after=datetime.fromisoformat(last) if last else None)
    else:
        lv = cfg.get("live", {})
        data = AlpacaData(symbols, key, secret, loop_seconds=float(lv.get("loop_seconds", 15)),
                          stock_feed=lv.get("stock_feed", "iex"), options_feed=lv.get("options_feed", "indicative"))
    fee = float(cfg.get("fee_per_contract", 0))
    if cfg.get("broker") == "alpaca_paper" and mode == "live":
        broker = AlpacaPaperBroker(key, secret, fee)
    else:
        broker = SimBroker(fee)
    risk = RiskManager(cfg.get("risk", {}), store.get("risk"))
    return Engine(cfg, data, broker, store, risk)


def restart(exit_only: bool = False):
    """Start a fresh copy of the app (unless exit_only) and quit this one."""
    logging.getLogger("app").info("restarting")
    if not exit_only:
        cmd = [sys.executable, "--no-browser"] if FROZEN else [sys.executable, str(RES / "run.py"), "--no-browser"]
        kw = {"creationflags": 0x00000010} if sys.platform == "win32" else {}  # new console window on Windows
        threading.Timer(1.0, lambda: subprocess.Popen(cmd, **kw)).start()
        threading.Timer(1.5, lambda: os._exit(0)).start()
    else:
        threading.Timer(0.5, lambda: os._exit(0)).start()


def port_in_use(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--demo", action="store_true")
    g.add_argument("--live", action="store_true")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(HOME / "bots.log")])
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    load_env()
    cfg = load_config()
    host = cfg.get("dashboard", {}).get("host", "127.0.0.1")
    port = int(cfg.get("dashboard", {}).get("port", 8000))
    url = f"http://{host}:{port}"

    # Already running? Just open the dashboard.
    if port_in_use(host, port):
        print("Options Bots is already running. Opening the dashboard.")
        webbrowser.open(url)
        return

    s = app_settings.load()
    mode = "demo" if args.demo else "live" if args.live else (s.get("mode") or cfg.get("mode", "demo"))
    if mode == "live" and not all(keys()):
        print("Live mode needs Alpaca paper keys. Starting in demo mode: add your keys in Settings on the dashboard.")
        mode = "demo"
    engine = build(cfg, mode, args.reset)
    engine.mode = mode

    stop = threading.Event()
    threading.Thread(target=engine.run, args=(stop,), daemon=True, name="engine").start()

    def safe_to_restart() -> bool:
        return not any(b.position for b in engine.bots) or not engine.data.market_open()

    updater = Updater(token_fn=lambda: app_settings.load().get("github_token", ""),
                      enabled_fn=lambda: app_settings.load().get("auto_update", True),
                      safe_to_restart_fn=safe_to_restart, restart_fn=restart)
    threading.Thread(target=updater.loop, args=(stop,), daemon=True, name="updater").start()

    import uvicorn
    from dashboard.app import create_app

    print(f"\n  Options Bots v{VERSION} ({mode} mode)\n  Dashboard: {url}\n  Close this window to stop the bots.\n")
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(create_app(engine, updater, restart), host=host, port=port, log_level="warning", log_config=None)
    finally:
        stop.set()


if __name__ == "__main__":
    main()
