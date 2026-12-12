"""Start the bots and the dashboard.

From source:   python run.py      (or double-click start_windows.bat / start_mac_linux.sh)
As an app:     double-click OptionsBots.exe

Options:  --demo / --live   override the mode (real-money mode can only be started from the dashboard)
          --reset           wipe trade history for the chosen mode and start fresh
          --no-browser      don't open any window (headless, for servers)
          --browser         open the dashboard in your web browser instead of its own window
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
from bots.alerts import Alerts
from bots.broker import AlpacaPaperBroker, SimBroker
from bots.live_brokers import make_real_broker
from bots.live_guard import LiveGuard, LiveLimits
from bots import alpaca_check
from bots.data import AlpacaData, DemoData, ReplayData, simulated_history
from bots.market_hours import MarketClock
from bots.sessions import SessionRecorder
from bots.engine import Engine
from bots.lab import Lab
from bots import profiles
from bots.paths import FROZEN, HOME, RES
from bots.risk import RiskManager
from bots.store import Store
from bots.updater import Updater
from bots.version import VERSION
from bots.util import ET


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
    shipped_text = (RES / "config.yaml").read_text()
    if not cfg_file.exists():
        cfg_file.write_text(shipped_text)
    cfg = yaml.safe_load(cfg_file.read_text())
    shipped = yaml.safe_load(shipped_text)
    if cfg_file.resolve() != (RES / "config.yaml").resolve() and cfg.get("config_version", 1) < shipped.get("config_version", 1):
        # New version with improved strategy settings: take the new file, keep your balance and safety settings.
        shutil.copy(cfg_file, cfg_file.with_name("config-before-update.yaml"))
        text = shipped_text.replace("starting_balance: 25000", f"starting_balance: {cfg.get('starting_balance', 25000)}")
        cfg_file.write_text(text)
        new = yaml.safe_load(text)
        new["risk"] = cfg.get("risk", new["risk"])
        if cfg.get("real_money"):
            new["real_money"] = cfg["real_money"]
        return new
    return cfg


def keys() -> tuple[str, str]:
    return alpaca_check.paper_keys()


def real_keys() -> tuple[str, str]:
    """LIVE (real-money) keys. Kept apart from the paper keys and never used for anything else."""
    s = app_settings.load()
    return (s.get("real_api_key") or os.environ.get("ALPACA_LIVE_API_KEY", ""),
            s.get("real_secret_key") or os.environ.get("ALPACA_LIVE_SECRET_KEY", ""))


def real_limits(cfg: dict) -> LiveLimits:
    return LiveLimits.build(cfg.get("real_money", {}), app_settings.load().get("real_limits"))


def build(cfg: dict, mode: str, reset: bool = False, simulated: bool = False) -> Engine:
    key, secret = keys()
    if mode == "real" and not all((key, secret)):
        key, secret = real_keys()  # no paper keys: read market data with the live keys
    symbols = [b["symbol"].upper() for b in cfg["bots"]]
    (HOME / "data").mkdir(exist_ok=True)
    db = HOME / "data" / f"{mode}.db"
    st = app_settings.load()
    if (reset or st.get(f"reset_{mode}")) and db.exists():
        # Only ever done when you ask for it (Start over button or --reset). A backup is kept.
        backups = HOME / "data" / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        from datetime import datetime as _dt
        shutil.copy(db, backups / f"{mode}-{_dt.now():%Y%m%d-%H%M%S}.db")
        db.unlink()
    if st.get(f"reset_{mode}"):
        app_settings.save({f"reset_{mode}": False})
    store = Store(str(db))
    new_replay = False
    if mode == "demo":
        fast = float(os.environ.get("OPTIONSBOTS_FAST_DEMO", "0") or 0)  # testing only
        data = DemoData(symbols, loop_seconds=5, fast=fast > 0, seconds_per_minute=fast)
    elif mode == "replay":
        from datetime import datetime as _dt
        pos = store.get("replay_pos")
        sim_before = store.get("replay_simulated")
        if pos and sim_before is not None and bool(sim_before) != bool(simulated):
            pos = None  # switched between simulated and real prices: start this replay at its first day
        data = ReplayData(symbols, key, secret, seconds_per_minute=float(st.get("replay_speed", 2.0)),
                          days=int(st.get("replay_days", 5)), stock_feed=cfg.get("live", {}).get("stock_feed", "iex"),
                          loader=simulated_history if simulated else None,
                          resume_at=_dt.fromisoformat(pos) if pos else None)
        store.set("replay_simulated", bool(simulated))
        new_replay = not pos
    else:  # live and real both use real prices
        lv = cfg.get("live", {})
        data = AlpacaData(symbols, key, secret, loop_seconds=float(lv.get("loop_seconds", 15)),
                          stock_feed=lv.get("stock_feed", "iex"), options_feed=lv.get("options_feed", "indicative"))
    fee = float(cfg.get("fee_per_contract", 0))
    guard = None
    if mode == "real":
        broker = make_real_broker(st.get("real_broker") or cfg.get("real_money", {}).get("broker", "alpaca"),
                                  *real_keys(), fee)
        guard = LiveGuard(real_limits(cfg), broker, st.get("real_confirmed_day"), data.now().date().isoformat())
        guard.refresh_account()
        if guard.account_error:
            raise RuntimeError(f"couldn't read your live account: {guard.account_error}")
    elif mode == "live" and (st.get("paper_orders", True) or cfg.get("broker") == "alpaca_paper"):
        broker = AlpacaPaperBroker(key, secret, fee)  # also sends every trade to your Alpaca paper account
    else:
        broker = SimBroker(fee)
    risk = RiskManager(cfg.get("risk", {}), store.get("risk"))
    eng = Engine(cfg, data, broker, store, risk)
    if new_replay:   # a new replay is starting: load the saved setup picked for that, if any
        prof, name = profiles.replay_auto()
        if prof:
            eng.apply_profile(name, prof)
    if guard:
        risk.s.kill_switch_enabled = True  # always on with real money
        risk.s.loss_cap_enabled = True
        eng.guard = guard
        if store.get("real_start_balance") is None and guard.account.get("equity") is not None:
            store.set("real_start_balance", guard.account["equity"])
        if store.get("real_start_balance") is not None:
            eng.cfg = {**cfg, "starting_balance": store.get("real_start_balance")}
    return eng


class RealControl:
    """What the dashboard's Real-money panel needs from here (keys and limits live in run.py)."""
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.keys = real_keys
        self.limits = lambda: real_limits(cfg)

    def check_account(self, broker_name: str) -> dict:
        """Read-only: connects with the live keys and reads the account. Places no orders."""
        b = make_real_broker(broker_name, *real_keys())
        return b.account()


def fresh_env() -> dict:
    """Environment for starting a new copy of the app. The packaged .exe must not reuse this
    copy's temporary files (they are deleted when this copy quits), or the new copy breaks."""
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env["OPTIONSBOTS_RESTARTED"] = "1"
    for k in list(env):
        if k.startswith("_PYI") or k == "_MEIPASS2":
            env.pop(k)
    return env


SESSION = None
ALERTS = None


def finish_session(reason: str = "closed"):
    if SESSION:
        SESSION.finish()
    if ALERTS:
        ALERTS.stopping(reason)


def restart(exit_only: bool = False, exe: str | None = None):
    """Start a fresh copy of the app (unless exit_only) and quit this one.
    exe: start a different copy of the app instead (used after moving it to the Desktop)."""
    logging.getLogger("app").info("restarting")
    finish_session("update" if exit_only else "restart")
    if not exit_only:
        cmd = [exe] if exe else ([sys.executable] if FROZEN else [sys.executable, str(RES / "run.py")])
        threading.Timer(1.0, lambda: subprocess.Popen(cmd, env=fresh_env())).start()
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
    ap.add_argument("--browser", action="store_true")
    args = ap.parse_args()

    handlers = [logging.FileHandler(HOME / "bots.log")]
    if sys.stderr:  # the windowed .exe has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s", handlers=handlers)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    load_env()
    cfg = load_config()
    host = cfg.get("dashboard", {}).get("host", "127.0.0.1")
    port = int(cfg.get("dashboard", {}).get("port", 8000))
    url = f"http://{host}:{port}"

    # Already running? Just open the dashboard.
    for _ in range(40):  # after a restart/update the old copy needs a moment to close
        if not port_in_use(host, port) or not os.environ.get("OPTIONSBOTS_RESTARTED"):
            break
        threading.Event().wait(0.25)
    if port_in_use(host, port):
        print("Options Bots is already running. Opening the dashboard.")
        if not args.no_browser:
            webbrowser.open(url)
        return

    s = app_settings.load()
    mode = "demo" if args.demo else "live" if args.live else (s.get("mode") or cfg.get("mode", "demo"))
    wanted = mode
    notice = ""
    simulated = False
    if mode == "replay" and not all(keys()):
        notice = ("Replay is using simulated prices on the sped-up clock because no Alpaca keys are saved. "
                  "Add your Alpaca paper keys in Settings to replay real market prices.")
        simulated = True
    elif mode == "real" and not all(real_keys()):
        notice = "Real-money mode needs your LIVE broker keys. Running practice prices instead (no real money)."
        mode = "demo"
    elif mode == "live":
        problem = alpaca_check.key_problem(*keys(), s)
        if not all(keys()):
            notice = f"NOT CONNECTED TO ALPACA: {problem} Until then the bots run on practice (made-up) prices."
            mode = "demo"
        else:
            chk = alpaca_check.check_paper_account(*keys())
            if not chk["ok"] and chk.get("auth"):
                notice = f"NOT CONNECTED TO ALPACA: {chk['error']} Until then the bots run on practice (made-up) prices."
                mode = "demo"
            elif not chk["ok"]:
                notice = f"Couldn't check your Alpaca paper account at startup ({chk['error']}) Trying live prices anyway."
            elif chk.get("warning"):
                notice = chk["warning"]
    try:
        engine = build(cfg, mode, args.reset, simulated)
    except (RuntimeError, SystemExit, Exception) as e:
        if mode == "demo" or simulated:
            raise
        logging.getLogger("app").error("could not start %s mode: %s", mode, e)
        why = str(e)
        if "Max retries" in why or "Connection" in why:
            why = "couldn't reach Alpaca. Check your internet connection and keys"
        if mode == "replay":
            notice = f"Couldn't download real prices ({why[:140]}). Replaying simulated prices on the sped-up clock instead."
            engine = build(cfg, "replay", False, simulated=True)
        else:
            notice = (f"Couldn't start {'real-money' if mode == 'real' else 'live'} mode ({why[:140]}). "
                      "Running practice prices instead" + (" (no real money)." if mode == "real" else "."))
            mode = "demo"
            engine = build(cfg, mode, args.reset)
    engine.mode = mode
    engine.notice = notice
    engine.notice_level = "bad" if notice and ((mode == "demo" and wanted != "demo") or simulated) else ("warn" if notice else "")
    engine.market_clock = MarketClock(*(keys() if all(keys()) or mode != "real" else real_keys()))
    global SESSION
    SESSION = SessionRecorder(engine, mode, notice)
    engine.session = SESSION
    try:
        SESSION.save()
    except Exception as e:
        logging.getLogger("app").warning("couldn't create session report: %s", e)

    global ALERTS
    ALERTS = Alerts(engine, mode)
    engine.alerts = ALERTS
    ALERTS.install_crash_hooks()
    ALERTS.started(notice)

    stop = threading.Event()
    threading.Thread(target=ALERTS.worker, args=(stop,), daemon=True, name="alerts").start()
    threading.Thread(target=ALERTS.loop, args=(stop,), daemon=True, name="alert-checks").start()
    threading.Thread(target=engine.run, args=(stop,), daemon=True, name="engine").start()

    def safe_to_restart() -> bool:
        return not any(b.position for b in engine.bots) or not engine.data.market_open()

    updater = Updater(token_fn=lambda: app_settings.load().get("github_token", ""),
                      enabled_fn=lambda: app_settings.load().get("auto_update", True),
                      safe_to_restart_fn=safe_to_restart, restart_fn=restart)
    threading.Thread(target=updater.loop, args=(stop,), daemon=True, name="updater").start()
    threading.Thread(target=SESSION.loop, args=(stop, 60), daemon=True, name="sessions").start()

    import uvicorn
    from dashboard.app import create_app

    server = uvicorn.Server(uvicorn.Config(create_app(engine, updater, restart, ALERTS, Lab(cfg, engine, keys),
                                                      real=RealControl(cfg)), host=host, port=port,
                                           log_level="warning", log_config=None))
    web = threading.Thread(target=server.run, daemon=True, name="web")
    web.start()
    for _ in range(100):
        if port_in_use(host, port):
            break
        threading.Event().wait(0.1)
    print(f"\n  Options Bots v{VERSION} ({mode} mode)\n  Dashboard: {url}\n")

    try:
        if args.no_browser:
            web.join()
        elif args.browser or not open_window(url):
            print("  Close this window (or press Ctrl+C) to stop the bots.\n")
            webbrowser.open(url)
            web.join()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        finish_session()
        os._exit(0)


def open_window(url: str) -> bool:
    """Show the dashboard in its own app window. Returns False if that isn't possible."""
    try:
        import webview
    except Exception:
        return False
    try:
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True
        except Exception:
            pass
        webview.create_window(f"Options Bots v{VERSION}", url, width=1500, height=960, min_size=(1000, 680),
                              background_color="#0C0F14", text_select=True)
        webview.start()
        return True
    except Exception as e:
        logging.getLogger("app").warning("app window failed (%s), using the browser", e)
        return False


if __name__ == "__main__":
    main()
