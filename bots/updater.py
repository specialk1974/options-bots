"""Self-updater.

Checks GitHub Releases for a newer version. When running as the Windows .exe it
downloads the new OptionsBots.exe, waits until no bot is in a trade (or the market is
closed), swaps the file and restarts itself. Your settings and trade history are
stored separately (see paths.py) so they carry over.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .paths import FROZEN, HOME
from .version import UPDATE_REPO, VERSION

log = logging.getLogger("updater")
ASSET_NAME = "OptionsBots.exe"


def _ver(tag: str) -> tuple:
    parts = []
    for p in tag.lstrip("vV").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts)


class Updater:
    def __init__(self, token_fn, enabled_fn, safe_to_restart_fn, restart_fn, repo: str = UPDATE_REPO):
        self.repo = repo
        self.token_fn = token_fn
        self.enabled_fn = enabled_fn
        self.safe_fn = safe_to_restart_fn
        self.restart_fn = restart_fn
        self.status = "Updates not set up yet" if not repo else "Not checked yet"
        self.latest = None
        self.downloaded: Path | None = None
        self.lock = threading.Lock()

    def info(self) -> dict:
        return {"version": VERSION, "latest": self.latest, "status": self.status, "repo": self.repo,
                "can_self_update": FROZEN and sys.platform == "win32"}

    def _get(self, url: str, accept: str = "application/vnd.github+json"):
        req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "OptionsBots-updater",
                                                   "X-GitHub-Api-Version": "2022-11-28"})
        tok = self.token_fn()
        if tok:
            req.add_header("Authorization", f"Bearer {tok}")
        return urllib.request.urlopen(req, timeout=60)

    def check(self) -> None:
        if not self.repo:
            return
        with self.lock:
            try:
                with self._get(f"https://api.github.com/repos/{self.repo}/releases/latest") as r:
                    rel = json.load(r)
            except urllib.error.HTTPError as e:
                self.status = ("Can't see the update server. Check the GitHub token in Settings."
                               if e.code in (401, 403, 404) else f"Update check failed ({e.code})")
                return
            except Exception as e:
                self.status = f"Update check failed: {e}"
                return
            tag = rel.get("tag_name", "")
            self.latest = tag.lstrip("vV")
            if _ver(tag) <= _ver(VERSION):
                self.status = f"Up to date (v{VERSION})"
                return
            if not (FROZEN and sys.platform == "win32"):
                self.status = f"v{self.latest} is available (running from source: pull the new code to update)"
                return
            asset = next((a for a in rel.get("assets", []) if a["name"] == ASSET_NAME), None)
            if not asset:
                self.status = f"v{self.latest} released but its .exe isn't ready yet"
                return
            if not self.downloaded:
                exe = Path(sys.executable)
                new = exe.with_name("OptionsBots.new.exe")
                self.status = f"Downloading v{self.latest}…"
                try:
                    with self._get(asset["url"], accept="application/octet-stream") as r, open(new, "wb") as f:
                        while chunk := r.read(1 << 20):
                            f.write(chunk)
                except Exception as e:
                    self.status = f"Download failed: {e}"
                    return
                self.downloaded = new
            self.status = f"v{self.latest} ready. Installs when no bot is in a trade."

    def try_install(self) -> bool:
        if not self.downloaded or not self.safe_fn():
            return False
        exe = Path(sys.executable)
        bat = HOME / "apply_update.bat"
        bat.write_text(
            "@echo off\r\n"
            ":wait\r\n"
            "timeout /t 2 /nobreak >nul\r\n"
            f'move /y "{self.downloaded}" "{exe}" >nul 2>&1 || goto wait\r\n'
            f'start "" "{exe}"\r\n'
            'del "%~f0"\r\n')
        log.info("Installing update v%s and restarting", self.latest)
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        env = {k: v for k, v in os.environ.items() if not (k.startswith("_PYI") or k == "_MEIPASS2")}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        env["OPTIONSBOTS_RESTARTED"] = "1"
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=flags, close_fds=True, env=env)
        self.restart_fn(exit_only=True)
        return True

    def loop(self, stop: threading.Event, every_minutes: int = 60):
        time.sleep(10)
        last = 0.0
        while not stop.is_set():
            if self.repo and self.enabled_fn():
                if time.time() - last > every_minutes * 60:
                    last = time.time()
                    self.check()
                self.try_install()
            stop.wait(30)
