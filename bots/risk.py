"""Kill switch and daily loss cap.

Both are fully coded but start DISABLED (see config.yaml -> risk). While disabled they
never block a trade. Turn them on in config.yaml or with the toggles on the dashboard.

- Kill switch: when enabled, the big red button on the dashboard closes every open
  position and stops all new entries until you press Reset.
- Daily loss cap: when enabled, if the account's P&L for the day falls to -max_loss
  (or one bot's falls to -per_bot_max_loss) entries stop, and optionally positions close.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RiskState:
    kill_switch_enabled: bool = False
    kill_switch_engaged: bool = False
    loss_cap_enabled: bool = False
    max_daily_loss: float = 1000.0
    per_bot_max_daily_loss: float = 400.0
    flatten_on_cap: bool = True
    cap_hit_today: bool = False


class RiskManager:
    def __init__(self, cfg: dict, saved: dict | None = None):
        ks = cfg.get("kill_switch", {})
        cap = cfg.get("daily_loss_cap", {})
        self.s = RiskState(
            kill_switch_enabled=bool(ks.get("enabled", False)),
            loss_cap_enabled=bool(cap.get("enabled", False)),
            max_daily_loss=float(cap.get("max_loss", 1000)),
            per_bot_max_daily_loss=float(cap.get("per_bot_max_loss", 400)),
            flatten_on_cap=bool(cap.get("close_positions_when_hit", True)),
        )
        for k, v in (saved or {}).items():  # dashboard changes survive restarts
            if hasattr(self.s, k) and k != "cap_hit_today":
                setattr(self.s, k, v)

    def new_day(self):
        self.s.cap_hit_today = False

    # kill switch -------------------------------------------------------
    def engage_kill_switch(self) -> bool:
        if not self.s.kill_switch_enabled:
            return False
        self.s.kill_switch_engaged = True
        return True

    def reset_kill_switch(self):
        self.s.kill_switch_engaged = False

    # checks ----------------------------------------------------------------
    def must_flatten_all(self) -> str | None:
        if self.s.kill_switch_enabled and self.s.kill_switch_engaged:
            return "kill switch"
        if self.s.loss_cap_enabled and self.s.cap_hit_today and self.s.flatten_on_cap:
            return "daily loss cap"
        return None

    def update_account(self, day_pnl: float) -> bool:
        """Returns True the moment the account-wide cap is first hit."""
        if self.s.loss_cap_enabled and not self.s.cap_hit_today and day_pnl <= -abs(self.s.max_daily_loss):
            self.s.cap_hit_today = True
            return True
        return False

    def can_open(self, bot_day_pnl: float) -> tuple[bool, str]:
        if self.s.kill_switch_enabled and self.s.kill_switch_engaged:
            return False, "Kill switch engaged"
        if self.s.loss_cap_enabled:
            if self.s.cap_hit_today:
                return False, "Daily loss cap hit"
            if bot_day_pnl <= -abs(self.s.per_bot_max_daily_loss):
                return False, "Bot's daily loss cap hit"
        return True, ""

    def bot_over_cap(self, bot_day_pnl: float) -> bool:
        return (self.s.loss_cap_enabled and self.s.flatten_on_cap
                and bot_day_pnl <= -abs(self.s.per_bot_max_daily_loss))
