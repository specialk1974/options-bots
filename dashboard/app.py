from __future__ import annotations

from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).parent / "static"


def create_app(engine, updater=None, restart=None, alerts=None, lab=None) -> FastAPI:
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

    @app.post("/api/settings")
    def set_settings(body: dict = Body(...)):
        clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in body.items()
                 if not (isinstance(v, str) and (v == "" or v.startswith("\u2022")))}
        if clean.get("mode") not in (None, "demo", "live", "replay"):
            raise HTTPException(400, "mode must be live, replay or demo")
        if "discord_webhook" in clean:
            from bots.alerts import valid_webhook
            if not valid_webhook(clean["discord_webhook"]):
                raise HTTPException(400, "That doesn't look like a Discord webhook link. It should start with https://discord.com/api/webhooks/")
        app_settings.save(clean)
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

    @app.get("/api/bots/{bot_id}/settings")
    def bot_settings(bot_id: str):
        bot_or_404(bot_id)
        return engine.bot_settings(bot_id)

    @app.post("/api/bots/{bot_id}/settings")
    def set_bot_settings(bot_id: str, body: dict = Body(...)):
        bot_or_404(bot_id)
        try:
            engine.set_bot_settings(bot_id, body.get("settings") or {}, bool(body.get("all_bots")))
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e))
        return engine.bot_settings(bot_id)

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
            return lab.start(body.get("bot_id", ""), int(body.get("days", 60)), body.get("setups") or [])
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
