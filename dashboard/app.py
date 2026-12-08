from __future__ import annotations

from pathlib import Path

import base64
import os
import secrets

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).parent / "static"


def create_app(engine, updater=None, restart=None) -> FastAPI:
    from bots import settings as app_settings
    from bots.version import VERSION

    app = FastAPI(title="Options Bots")
    add_login(app, os.environ.get("OPTIONSBOTS_USER", "admin"), os.environ.get("OPTIONSBOTS_PASSWORD", ""))

    @app.get("/healthz")
    def healthz():
        return PlainTextResponse("ok")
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
        app_settings.save(clean)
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


def add_login(app: FastAPI, user: str, password: str):
    """Ask for a username and password before showing anything (used on a cloud server).
    Off when no password is set, which is the normal case on your own PC."""
    if not password:
        return
    want_user, want_pw = user.encode(), password.encode()

    @app.middleware("http")
    async def login(request: Request, call_next):
        if request.url.path == "/healthz":
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("basic "):
            try:
                u, _, p = base64.b64decode(auth[6:]).partition(b":")
                if secrets.compare_digest(u, want_user) & secrets.compare_digest(p, want_pw):
                    return await call_next(request)
            except Exception:
                pass
        return Response("Login required", status_code=401,
                        headers={"WWW-Authenticate": 'Basic realm="Options Bots", charset="UTF-8"'})
