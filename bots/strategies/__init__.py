from .credit_spread import CreditSpread
from .credit_spread_0dte import CreditSpread0DTE
from .momentum import Momentum
from .scalp_0dte import Scalp0DTE

STRATEGIES = {s.name: s for s in (Scalp0DTE, CreditSpread, CreditSpread0DTE, Momentum)}
