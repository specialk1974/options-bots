from __future__ import annotations

from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).parent / "static"


def create_app(engine, updater=None, restart=None) -> FastAPI:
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
        app_settings.save(clean)
        return {"ok": True}

    @app.post("/api/update/check")
    def check_update():
        if updater:
            updater.check()
            updater.try_install()
        return updater.info() if updater else {}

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
        engine.save_risk()
        engine.note(None, "Kill switch reset. Bots may trade again.")
        return {"ok": True}

    @app.post("/api/risk")
    def risk(body: dict = Body(...)):
        engine.update_risk(body)
        return {"ok": True}

    return app
