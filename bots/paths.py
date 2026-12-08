"""Where things live.

RES  - files shipped with the program (read-only inside the .exe)
HOME - your own files: settings, keys, trade history, logs. Updates never touch these.
       In the .exe this is %LOCALAPPDATA%\\OptionsBots; from source it's the project folder.
       On a cloud server (Docker) it's set by OPTIONSBOTS_HOME, a folder that survives rebuilds.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
RES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
if os.environ.get("OPTIONSBOTS_HOME"):
    HOME = Path(os.environ["OPTIONSBOTS_HOME"])
elif FROZEN:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    HOME = Path(base) / "OptionsBots"
else:
    HOME = Path(__file__).resolve().parent.parent
HOME.mkdir(parents=True, exist_ok=True)
