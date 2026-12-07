from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from typing import Optional

from .util import parse_occ


@dataclass
class OptionQuote:
    symbol: str
    bid: float
    ask: float
    delta: Optional[float] = None

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def strike(self) -> float:
        return parse_occ(self.symbol)[3]

    @property
    def right(self) -> str:
        return parse_occ(self.symbol)[2]

    @property
    def expiry(self) -> date:
        return parse_occ(self.symbol)[1]


@dataclass
class Leg:
    symbol: str
    side: str  # "long" or "short"


@dataclass
class Position:
    bot_id: str
    strategy: str
    kind: str            # "long_option" or "credit_spread"
    direction: str       # "bull" or "bear"
    legs: list[Leg]
    qty: int
    entry_price: float   # long: debit paid per share; spread: credit received per share
    opened_at: datetime
    description: str
    max_loss: float      # dollars at risk (buying power reserved)
    mark: float = 0.0    # current cost/value to close, per share
    meta: dict = field(default_factory=dict)

    @property
    def unrealized(self) -> float:
        per = (self.mark - self.entry_price) if self.kind == "long_option" else (self.entry_price - self.mark)
        return per * 100 * self.qty

    @property
    def return_pct(self) -> float:
        if self.entry_price <= 0:
            return 0.0
        per = (self.mark - self.entry_price) if self.kind == "long_option" else (self.entry_price - self.mark)
        return per / self.entry_price

    def to_dict(self) -> dict:
        d = asdict(self)
        d["opened_at"] = self.opened_at.isoformat()
        return d

    @staticmethod
    def from_dict(d: dict) -> "Position":
        d = dict(d)
        d["legs"] = [Leg(**l) for l in d["legs"]]
        d["opened_at"] = datetime.fromisoformat(d["opened_at"])
        return Position(**d)
