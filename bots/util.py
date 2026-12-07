"""Small helpers: time zone, OCC option symbols, Black-Scholes, indicators."""
from __future__ import annotations

import math
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


# ---------- OCC option symbols, e.g. SPY251219C00600000 ----------

def occ_symbol(root: str, expiry: date, right: str, strike: float) -> str:
    return f"{root}{expiry:%y%m%d}{right}{int(round(strike * 1000)):08d}"


def parse_occ(sym: str) -> tuple[str, date, str, float]:
    tail = sym[-15:]
    root = sym[:-15]
    expiry = datetime.strptime(tail[:6], "%y%m%d").date()
    right = tail[6]
    strike = int(tail[7:]) / 1000.0
    return root, expiry, right, strike


# ---------- Black-Scholes (used only by demo market data) ----------

def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(S: float, K: float, T: float, r: float, sigma: float, right: str) -> tuple[float, float]:
    """Return (price, delta)."""
    if T <= 0 or sigma <= 0:
        intrinsic = max(0.0, S - K) if right == "C" else max(0.0, K - S)
        delta = (1.0 if S > K else 0.0) if right == "C" else (-1.0 if S < K else 0.0)
        return intrinsic, delta
    sq = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / sq
    d2 = d1 - sq
    if right == "C":
        return S * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2), _ncdf(d1)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1), _ncdf(d1) - 1.0


# ---------- indicators ----------

def ema(values: list[float], n: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (n + 1)
    out, e = [], values[0]
    for v in values:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(closes: list[float], n: int = 14) -> list[float]:
    if len(closes) < 2:
        return [50.0] * len(closes)
    out = [50.0]
    avg_g = avg_l = 0.0
    for i in range(1, len(closes)):
        ch = closes[i] - closes[i - 1]
        g, l = max(ch, 0.0), max(-ch, 0.0)
        if i <= n:
            avg_g += g / n
            avg_l += l / n
        else:
            avg_g = (avg_g * (n - 1) + g) / n
            avg_l = (avg_l * (n - 1) + l) / n
        if i < n:
            out.append(50.0)
        elif avg_l == 0:
            out.append(100.0)
        else:
            out.append(100.0 - 100.0 / (1.0 + avg_g / avg_l))
    return out


def vwap(bars: list[dict]) -> list[float]:
    out, pv, vv = [], 0.0, 0.0
    for b in bars:
        tp = (b["h"] + b["l"] + b["c"]) / 3.0
        v = max(b["v"], 1.0)
        pv += tp * v
        vv += v
        out.append(pv / vv)
    return out
