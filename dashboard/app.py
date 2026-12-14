from __future__ import annotations

from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).parent / "static"


def create_app(engine, updater=None, restart=None, alerts=None, lab=None, real=None) -> FastAPI:
    from bots import settings as app_settings
    from bots.version import VERSION

    app = FastAPI(title="Options Bots")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def bot_or_404(bot_id: str):
        if bot_id not in engine.by_id:
            raise HTTPException(404, "no such bot")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/state")
    def state():
        snap = engine.snapshot()
        snap["version"] = VERSION
        snap["mode"] = getattr(engine, "mode", "demo")
        snap["update"] = updater.info() if updater else None
        from bots.paths import HOME
        snap["data_dir"] = str(HOME)
        return snap

    @app.get("/api/settings")
    def get_settings():
        return app_settings.public(app_settings.load())

    @app.post("/api/alpaca/test")
    def alpaca_test(body: dict = Body(default={})):
        """Read-only: logs in to your Alpaca PAPER account with the keys typed in (or the saved ones)."""
        from bots import alpaca_check
        k, sec = alpaca_check.paper_keys()
        typed_k, typed_s = (body.get("key") or "").strip(), (body.get("secret") or "").strip()
        k, sec = typed_k or k, typed_s or sec
        out = alpaca_check.check_paper_account(k, sec)
        if out["ok"]:
            hint = alpaca_check.key_problem(k, sec)
            if hint:
                out["warning"] = (out.get("warning", "") + " " + hint).strip()
        out["running_on"] = "practice prices" if engine.data.is_demo else "real prices"
        out["needs_restart"] = bool(out["ok"] and engine.data.is_demo)
        return out

    @app.post("/api/settings")
    def set_settings(body: dict = Body(...)):
        clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in body.items()
                 if not (isinstance(v, str) and (v == "" or v.startswith("\u2022")))}
        for k in ("real_limits", "real_confirmed_day"):  # only through /api/real/start, with the confirm phrase
            clean.pop(k, None)
        if clean.get("mode") not in (None, "demo", "live", "replay"):
            raise HTTPException(400, "mode must be live, replay or demo (real money is started from the Real-money panel)")
        if getattr(engine, "mode", "") == "real" and clean.get("mode") not in (None, "real"):
            if any(b.position for b in engine.bots):
                raise HTTPException(400, "Real-money trades are still open. Close them (or use the kill switch) before leaving real-money mode.")
            clean["real_confirmed_day"] = None
        if clean.get("real_broker") is not None:
            from bots.live_brokers import REAL_BROKERS
            if clean["real_broker"] not in REAL_BROKERS:
                raise HTTPException(400, "unknown broker")
        if "discord_webhook" in clean:
            from bots.alerts import valid_webhook
            if not valid_webhook(clean["discord_webhook"]):
                raise HTTPException(400, "That doesn't look like a Discord webhook link. It should start with https://discord.com/api/webhooks/")
        if "real_confirmed_day" in clean:
            app_settings.save({"real_confirmed_day": None})
            clean.pop("real_confirmed_day")
        app_settings.save(clean)
        return {"ok": True}

    # ---------------------------------------------------------------- saved setups
    from bots import profiles

    @app.get("/api/profiles")
    def profiles_list():
        return profiles.listing()

    @app.post("/api/profiles/save")
    def profiles_save(body: dict = Body(...)):
        try:
            return profiles.save(body.get("name", ""), engine)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/profiles/apply")
    def profiles_apply(body: dict = Body(...)):
        prof = profiles.get(body.get("name", ""))
        if not prof:
            raise HTTPException(404, "No saved setup with that name")
        return {"applied": engine.apply_profile(body["name"], prof)}

    @app.post("/api/profiles/delete")
    def profiles_delete(body: dict = Body(...)):
        try:
            return profiles.delete(body.get("name", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/profiles/replay-auto")
    def profiles_replay_auto(body: dict = Body(...)):
        try:
            return profiles.set_replay_auto(body.get("name", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))

    # ---------------------------------------------------------------- real money
    def et_today() -> str:
        from datetime import datetime
        from bots.util import ET
        return datetime.now(ET).date().isoformat()

    def need_real():
        if not real:
            raise HTTPException(400, "Real-money trading isn't available in this copy")

    @app.get("/api/real")
    def real_info():
        from bots.live_brokers import REAL_BROKERS
        from bots.live_guard import CEILINGS, CONFIRM_PHRASE
        st = app_settings.load()
        guard = getattr(engine, "guard", None)
        return {"active": getattr(engine, "mode", "") == "real", "available": bool(real),
                "brokers": [{"name": k, "label": v.label} for k, v in REAL_BROKERS.items()],
                "broker": st.get("real_broker", "alpaca"),
                "keys_saved": bool(real and all(real.keys())),
                "limits": real.limits().to_dict() if real else None, "ceilings": CEILINGS,
                "confirm_phrase": CONFIRM_PHRASE, "guard": guard.info() if guard else None,
                "bots": [{"id": b.id, "name": b.name, "strategy": b.strategy_name} for b in engine.bots]}

    @app.post("/api/real/check")
    def real_check(body: dict = Body(default={})):
        """Reads the live account (no orders) so you can see the keys work and what it's approved for."""
        need_real()
        if not all(real.keys()):
            raise HTTPException(400, "Save your LIVE broker key and secret first")
        try:
            return real.check_account(body.get("broker") or app_settings.load().get("real_broker", "alpaca"))
        except Exception as e:
            raise HTTPException(400, f"Couldn't read the live account: {str(e)[:200]}")

    def _confirmed(body: dict):
        from bots.live_guard import CONFIRM_PHRASE
        if (body.get("confirm") or "").strip() != CONFIRM_PHRASE:
            raise HTTPException(400, f"Type {CONFIRM_PHRASE} exactly to confirm")
        if not body.get("understood"):
            raise HTTPException(400, "Tick the box to confirm you understand this trades real money")

    @app.post("/api/real/start")
    def real_start(body: dict = Body(...)):
        """The confirm step: saves the limits, switches the app to real money for today and restarts."""
        from bots.live_guard import LiveLimits
        need_real()
        _confirmed(body)
        if not all(real.keys()):
            raise HTTPException(400, "Save your LIVE broker key and secret first")
        lim = dict(body.get("limits") or {})
        lim["bots"] = [b for b in (body.get("bots") or []) if b in engine.by_id]
        if not lim["bots"]:
            raise HTTPException(400, "Pick at least one bot to trade real money (start with one)")
        try:
            limits = LiveLimits.build(real.cfg.get("real_money", {}), lim)
        except (TypeError, ValueError) as e:
            raise HTTPException(400, f"bad limit: {e}")
        broker = body.get("broker") or app_settings.load().get("real_broker", "alpaca")
        try:
            acct = real.check_account(broker)
        except Exception as e:
            raise HTTPException(400, f"Couldn't read the live account, nothing was changed: {str(e)[:200]}")
        if acct.get("trading_blocked"):
            raise HTTPException(400, "The broker has blocked trading on this account")
        app_settings.save({"real_broker": broker, "real_limits": limits.to_dict(),
                           "real_confirmed_day": et_today(), "mode": "real"})
        engine.note(None, "REAL-MONEY trading confirmed for today. Limits: " + ", ".join(
            f"{k}={v}" for k, v in limits.to_dict().items()) + ". Restarting.", "warn")
        if restart:
            restart()
        return {"ok": True, "limits": limits.to_dict()}

    @app.post("/api/real/arm")
    def real_arm(body: dict = Body(...)):
        """Each new trading day needs the phrase again before the bots trade real money."""
        need_real()
        _confirmed(body)
        guard = getattr(engine, "guard", None)
        if not guard:
            raise HTTPException(400, "The app isn't in real-money mode")
        if guard.halted_reason:
            raise HTTPException(400, f"Can't restart today: {guard.halted_reason}")
        if engine.risk.s.kill_switch_engaged:
            raise HTTPException(400, "Reset the kill switch first")
        today = et_today()
        with engine.lock:
            guard.arm(today)
        app_settings.save({"real_confirmed_day": today})
        engine.note(None, "REAL-MONEY trading confirmed for today.", "warn")
        return {"ok": True}

    @app.post("/api/real/stop")
    def real_stop():
        """Back to paper trading (live prices). Refused while real trades are open."""
        if getattr(engine, "mode", "") != "real":
            return {"ok": True}
        if any(b.position for b in engine.bots):
            raise HTTPException(400, "Real-money trades are still open. Close them (or use the kill switch) first.")
        app_settings.save({"mode": "live", "real_confirmed_day": None})
        engine.note(None, "Leaving real-money mode. Restarting on paper.", "warn")
        if restart:
            restart()
        return {"ok": True}

    @app.get("/api/alerts")
    def alerts_info():
        return alerts.info() if alerts else {"configured": False}

    @app.post("/api/alerts/test")
    def alerts_test(body: dict = Body(default={})):
        if not alerts:
            raise HTTPException(400, "Alerts aren't available in this copy")
        url = body.get("webhook", "")
        if isinstance(url, str) and url.startswith("\u2022"):
            url = ""
        try:
            alerts.test(url)
        except Exception as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.get("/api/sessions")
    def sessions():
        from bots import sessions as S
        cur = None
        if getattr(engine, "session", None):
            r = engine.session.save()
            cur = r["session"]
        return {"current": cur, "folder": str(S.ROOT), "sessions": S.list_sessions()}

    @app.get("/api/sessions/{name}/summary")
    def session_summary(name: str):
        from bots import sessions as S
        f = (S.ROOT / name / "summary.md")
        if "/" in name or ".." in name or not f.exists():
            raise HTTPException(404, "no such session")
        return {"markdown": f.read_text(encoding="utf-8")}

    @app.get("/api/sessions/{name}/download")
    def session_download(name: str):
        from fastapi.responses import Response
        from bots import sessions as S
        cur = getattr(engine, "session", None)
        if cur and S.session_dir(name) == cur.dir:
            cur.save()  # the running report: grab the latest numbers first
        data = S.export_one_zip(name)
        if data is None:
            raise HTTPException(404, "no such session")
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="report-{safe}.zip"'})

    @app.get("/api/sessions/export")
    def sessions_export():
        from fastapi.responses import Response
        from bots import sessions as S
        if getattr(engine, "session", None):
            engine.session.save()
        return Response(S.export_zip(), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="options-bots-sessions.zip"'})

    @app.post("/api/sessions/open-folder")
    def sessions_open_folder():
        import os, subprocess, sys
        from bots import sessions as S
        S.ROOT.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(str(S.ROOT))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(S.ROOT)])
            else:
                subprocess.Popen(["xdg-open", str(S.ROOT)])
        except Exception as e:
            raise HTTPException(500, f"couldn't open the folder: {e}")
        return {"ok": True, "folder": str(S.ROOT)}

    @app.post("/api/update/check")
    def check_update():
        import threading
        if not updater:
            return {}
        if updater.state not in ("checking", "downloading", "installing"):
            def run():
                updater.check()
                updater.try_install()
            threading.Thread(target=run, daemon=True, name="update-check").start()
            updater.state, updater.status = "checking", "Checking for updates…"
        return updater.info()

    @app.post("/api/update/install")
    def install_update():
        if not updater or not updater.try_install(force=True):
            raise HTTPException(400, "No downloaded update to install yet. Click Check for updates first.")
        return {"ok": True}

    @app.post("/api/app/move-to-desktop")
    def move_app_to_desktop():
        from bots.updater import move_to_desktop
        try:
            dest = move_to_desktop()
        except Exception as e:
            raise HTTPException(500, f"couldn't copy the app to your Desktop: {e}")
        if restart:
            restart(exe=dest)
        return {"ok": True, "path": dest}

    @app.post("/api/account/reset")
    def account_reset(body: dict = Body(...)):
        mode = body.get("mode") or getattr(engine, "mode", "demo")
        if mode not in ("demo", "live", "replay"):
            raise HTTPException(400, "mode must be live, replay or demo")
        if body.get("confirm") != "START OVER":
            raise HTTPException(400, "not confirmed")
        app_settings.save({f"reset_{mode}": True})
        if restart:
            restart()
        return {"ok": True}

    @app.post("/api/restart")
    def do_restart():
        if restart:
            restart()
        return {"ok": True}

    @app.get("/api/trades")
    def trades(limit: int = 100):
        return engine.store.trades(limit)

    @app.get("/api/equity")
    def equity():
        return engine.store.equity()

    @app.post("/api/bots/{bot_id}/strategy")
    def strategy(bot_id: str, body: dict = Body(...)):
        bot_or_404(bot_id)
        try:
            engine.set_strategy(bot_id, body["strategy"])
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/bots/{bot_id}/pause")
    def pause(bot_id: str, body: dict = Body(...)):
        bot_or_404(bot_id)
        engine.set_paused(bot_id, bool(body.get("paused", True)))
        return {"ok": True}

    @app.post("/api/bots/{bot_id}/close")
    def close(bot_id: str):
        bot_or_404(bot_id)
        engine.manual_close(bot_id)
        return {"ok": True}

    @app.post("/api/kill")
    def kill():
        if not engine.kill():
            raise HTTPException(400, "Kill switch is turned off. Turn it on first.")
        return {"ok": True}

    @app.post("/api/kill/reset")
    def kill_reset():
        engine.risk.reset_kill_switch()
        if getattr(engine, "guard", None):
            engine.guard.confirmed_day = None  # real money: confirm again before the bots trade
            app_settings.save({"real_confirmed_day": None})
        engine.save_risk()
        engine.note(None, "Kill switch reset. Bots may trade again.")
        return {"ok": True}

    @app.post("/api/autoswitch")
    def autoswitch(body: dict = Body(...)):
        try:
            engine.update_auto_switch(body)
        except (TypeError, ValueError) as e:
            raise HTTPException(400, f"bad value: {e}")
        return {"ok": True, "settings": engine.auto.to_dict()}

    @app.get("/api/autoswitch/log")
    def autoswitch_log():
        return engine.store.get("auto_switch_log", []) or []

    # ---------------------------------------------------------------- Backtest Lab
    def need_lab():
        if not lab:
            raise HTTPException(400, "The Backtest Lab isn't available in this copy")

    @app.get("/api/lab/setup/{bot_id}")
    def lab_setup(bot_id: str):
        need_lab()
        bot_or_404(bot_id)
        return lab.setup_info(bot_id)

    @app.post("/api/lab/run")
    def lab_run(body: dict = Body(...)):
        need_lab()
        try:
            return lab.start(body.get("bot_id", ""), int(body.get("days", 60)), body.get("setups") or [],
                             real_options=bool(body.get("real_options")))
        except (TypeError, ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))

    @app.get("/api/lab/status")
    def lab_status():
        need_lab()
        return lab.status()

    @app.post("/api/lab/cancel")
    def lab_cancel():
        need_lab()
        lab.cancel()
        return {"ok": True}

    @app.post("/api/lab/apply")
    def lab_apply(body: dict = Body(...)):
        bot_or_404(body.get("bot_id", ""))
        try:
            engine.apply_lab(body["bot_id"], body.get("strategy", ""), body.get("settings") or {})
        except (KeyError, TypeError, ValueError) as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/risk")
    def risk(body: dict = Body(...)):
        engine.update_risk(body)
        return {"ok": True}

    return app
