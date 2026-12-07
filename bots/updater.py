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
import urllib.error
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


def running_from_temp() -> bool:
    """True when the .exe was opened straight from inside a zip (Windows runs it from a temp
    folder that gets deleted, so updates can't stick)."""
    if not FROZEN:
        return False
    p = str(Path(sys.executable)).lower()
    return "\\appdata\\local\\temp\\" in p or "\\temp\\rar$" in p or "\\7zo" in p


class Updater:
    def __init__(self, token_fn, enabled_fn, safe_to_restart_fn, restart_fn, repo: str = UPDATE_REPO):
        self.repo = repo
        self.token_fn = token_fn
        self.enabled_fn = enabled_fn
        self.safe_fn = safe_to_restart_fn
        self.restart_fn = restart_fn
        self.state = "idle"          # idle | no_token | checking | up_to_date | downloading | ready | error | source
        self.status = "Not checked yet"
        self.latest = None
        self.release_url = f"https://github.com/{repo}/releases/latest" if repo else ""
        self.downloaded: Path | None = None
        self.progress = 0
        self.last_checked = None
        self.lock = threading.Lock()

    def info(self) -> dict:
        return {"version": VERSION, "latest": self.latest, "status": self.status, "state": self.state,
                "repo": self.repo, "release_url": self.release_url, "progress": self.progress,
                "token_set": bool(self.token_fn()), "last_checked": self.last_checked,
                "can_self_update": FROZEN and sys.platform == "win32",
                "exe": sys.executable if FROZEN else "", "from_temp": running_from_temp()}

    def _get(self, url: str, accept: str = "application/vnd.github+json"):
        req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "OptionsBots-updater",
                                                   "X-GitHub-Api-Version": "2022-11-28"})
        tok = self.token_fn()
        if tok:
            # not forwarded when GitHub redirects the download to its file server
            req.add_unredirected_header("Authorization", f"Bearer {tok}")
        return urllib.request.urlopen(req, timeout=60)

    def _set(self, state: str, status: str):
        self.state, self.status = state, status
        (log.warning if state == "error" else log.info)("update: %s", status)

    def check(self) -> dict:
        if not self.repo:
            return self.info()
        with self.lock:
            self.last_checked = time.strftime("%Y-%m-%d %H:%M:%S")
            if not self.token_fn():
                self._set("no_token", "Auto-update is off: paste your GitHub update token below and click Save & restart.")
                return self.info()
            self._set("checking", "Checking for updates…")
            try:
                with self._get(f"https://api.github.com/repos/{self.repo}/releases/latest") as r:
                    rel = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    self._set("error", "GitHub rejected the update token (it may be mistyped or expired). Make a new one and paste it below.")
                elif e.code in (403, 404):
                    self._set("error", "The update token can't see the options-bots repo. When making it, choose 'Only select repositories' > options-bots and Contents: Read-only.")
                else:
                    self._set("error", f"Update check failed (GitHub error {e.code}). Will try again later.")
                return self.info()
            except Exception as e:
                self._set("error", f"Couldn't reach GitHub ({e}). Check your internet; will try again later.")
                return self.info()
            tag = rel.get("tag_name", "")
            self.latest = tag.lstrip("vV")
            self.release_url = rel.get("html_url", self.release_url)
            if _ver(tag) <= _ver(VERSION):
                self._set("up_to_date", f"Up to date (v{VERSION})")
                return self.info()
            if not (FROZEN and sys.platform == "win32"):
                self._set("source", f"v{self.latest} is available (running from source: pull the new code to update)")
                return self.info()
            asset = next((a for a in rel.get("assets", []) if a["name"] == ASSET_NAME), None)
            if not asset:
                self._set("error", f"v{self.latest} is released but its download isn't ready yet. Try again in a few minutes.")
                return self.info()
            if not self.downloaded or not self.downloaded.exists():
                exe = Path(sys.executable)
                new = exe.with_name("OptionsBots.new.exe")
                self._set("downloading", f"Downloading v{self.latest}…")
                total = asset.get("size") or 1
                try:
                    done = 0
                    with self._get(asset["url"], accept="application/octet-stream") as r, open(new, "wb") as f:
                        while chunk := r.read(1 << 20):
                            f.write(chunk)
                            done += len(chunk)
                            self.progress = int(100 * done / total)
                    if new.stat().st_size < total * 0.95:
                        raise IOError("download was incomplete")
                except PermissionError:
                    self._set("error", f"Can't save the update next to the app ({exe.parent}). Move OptionsBots.exe to your Desktop and try again.")
                    return self.info()
                except Exception as e:
                    self._set("error", f"Download failed ({e}). Will try again later.")
                    return self.info()
                self.downloaded = new
            self._set("ready", f"v{self.latest} is downloaded. It installs automatically when no bot is in a trade, or click Install now.")
            return self.info()

    def try_install(self, force: bool = False) -> bool:
        if not self.downloaded or not self.downloaded.exists():
            return False
        if not force and not self.safe_fn():
            return False
        exe = Path(sys.executable)
        bat = HOME / "apply_update.bat"
        logf = HOME / "update.log"
        bat.write_text(
            "@echo off\r\n"
            "set n=0\r\n"
            ":wait\r\n"
            "ping -n 2 127.0.0.1 >nul\r\n"
            "set /a n+=1\r\n"
            f'move /y "{self.downloaded}" "{exe}" >>"{logf}" 2>&1 && goto ok\r\n'
            "if %n% lss 60 goto wait\r\n"
            f'echo gave up replacing the app >>"{logf}"\r\n'
            ":ok\r\n"
            f'start "" "{exe}"\r\n'
            'del "%~f0"\r\n')
        log.info("Installing update v%s and restarting", self.latest)
        self._set("installing", f"Installing v{self.latest}. The app will close and reopen in a few seconds…")
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        env = {k: v for k, v in os.environ.items() if not (k.startswith("_PYI") or k == "_MEIPASS2")}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        env["OPTIONSBOTS_RESTARTED"] = "1"
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=flags, close_fds=True, env=env)
        self.restart_fn(exit_only=True)
        return True

    def loop(self, stop: threading.Event, every_minutes: int = 30):
        stop.wait(8)
        last = 0.0
        while not stop.is_set():
            if self.repo and self.enabled_fn():
                if time.time() - last > every_minutes * 60 and self.state != "downloading":
                    last = time.time()
                    self.check()
                self.try_install()
            stop.wait(30)


def move_to_desktop() -> str:
    """Copy the running .exe to the Desktop (so updates stick) and return the new path."""
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    for cand in (home / "OneDrive" / "Desktop", home / "Desktop"):
        if cand.exists():
            desk = cand
            break
    else:
        desk = home / "Desktop"
        desk.mkdir(parents=True, exist_ok=True)
    dest = desk / "OptionsBots.exe"
    import shutil
    shutil.copy2(sys.executable, dest)
    return str(dest)
