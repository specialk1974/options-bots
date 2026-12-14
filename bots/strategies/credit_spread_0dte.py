"""Same-day credit spreads: the Credit Spreads strategy, but on options that expire today.

Sell a bull put spread in an uptrend (a bear call spread in a downtrend) about 15 delta away, take it
off at half the credit or when the loss reaches 1.5x the credit, and close everything by 3:55 PM.
It earns from time running out on the options it sold, which is fastest on their last day.

Why this one: tested on a year of real SPY minute prices and 70 days of IWM with correctly priced
options (v1.19), it made money in every quarter, also with double the bid/ask cost and with no extra
option premium assumed. Buying options on signals lost money in the same tests. The catch: it wins
small and often, and a sudden big move against it costs several days of wins. Option prices in the
Lab are modelled from the stock price, so prove it on Live (paper) with real quotes before real money."""
from __future__ import annotations

from .credit_spread import CreditSpread


class CreditSpread0DTE(CreditSpread):
    name = "credit_spread_0dte"
    label = "Same-day Credit Spreads"
    defaults = dict(CreditSpread.defaults, dte=0, entry_start="10:00", entry_end="14:30")
