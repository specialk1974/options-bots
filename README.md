# 1DTE Options Bots (paper trading)

Five Python bots that day trade options on SPY, IWM and QQQ, run by one coordinator
that shares a single account and a single set of safety rules, with a live dashboard.

| Bot | Ticker | Strategy (default) | Contracts |
|---|---|---|---|
| SPY Bot | SPY | Momentum | 1DTE |
| IWM Bot | IWM | Same-day Credit Spreads | 0DTE |
| QQQ Scalper | QQQ | 0DTE Scalp | 0DTE |
| QQQ Spreads | QQQ | Same-day Credit Spreads | 0DTE |
| QQQ Momentum | QQQ | Momentum | 1DTE |

**It trades paper money unless you deliberately switch on real money** (see
"Real-money trading" below). Paper trades run against a made-up balance
(`starting_balance` in `config.yaml`, $25,000 by default), filled at the real bid/ask.
Every bot closes everything by 3:55 PM ET.

## 1. Install (once)

You need Python 3.10 or newer (python.org). Then in a terminal, inside this folder:

```
python -m venv .venv
# Windows:      .venv\Scripts\activate
# Mac / Linux:  source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Try it in demo mode (no account needed)

```
python run.py --demo
```

The dashboard opens in its own window. Demo mode uses made-up practice prices on the
real New York clock, so the bots only trade while the real market is open
(9:30 AM to 4 PM New York, which is about 1:30 AM to 8 AM in Sydney).

## 3. Switch to real market data (still paper)

1. Make a free account at https://alpaca.markets, switch to **Paper Trading**, and
   create API keys.
2. Copy `.env.example` to `.env` and paste the two keys in.
3. Run during market hours:

```
python run.py --live
```

(or set `mode: live` in `config.yaml`). Free Alpaca data is used by default
(`iex` stock prices and `indicative` option quotes). If you pay for Alpaca's
data plan, set `stock_feed: sip` and `options_feed: opra` for exchange-grade quotes.

Optional: set `broker: alpaca_paper` to also send every order to your Alpaca paper
account, so you can see them on Alpaca's site too.

## Bot City and the trading rooms

The 3D city at the top of the dashboard has one tower per bot. Cars on the ring road,
the elevated trains and the highway speed up while bots are scanning or in a trade, and
a gold truck drives each win from the bot's tower to the Treasury (a red one for a loss).

**Click a tower** to step inside its trading room and watch that bot work:

- **Big centre screen**: the chart it trades, with the same EMAs and VWAP it uses, its
  entry line and the live P&L of its open trade.
- **Left screen (scanner)**: what it's looking for, each entry check ticked or crossed,
  how ready it is, and its own log of what it did and what it's waiting for.
- **Right screen**: what it has earned and its last trades.
- **The robot** types while scanning, leans in during a trade, celebrates a win, slumps
  after a loss and naps when the market is closed.

The room itself is decorated and shows how the bot is doing: a trophy shelf with a gold cup
for each win and gold bars for every $100 of all-time profit, an LED ticker of every bot's
P&L above the window, a market-wall TV with all the tickers, a server rack that blinks while
it works, a hologram of its ticker on the desk, and neon art, a poster and a rug in its own
colour. Use **Desk**, **Trophy shelf** and **Lounge** at the bottom left to look around.

Click a screen to read it up close, use the arrows to visit the next bot, and press Esc
or **Back to city** to leave.

## Which strategy works on real prices

v1.20 searched 20,000 credit spread, 10,000 0DTE Scalp and 10,000 Momentum setups on 180 days of real
SPY prices, then checked the best on 84 later SPY days and 70 IWM days they had never seen, also with
double trading costs and with no option premium assumed. Only **same-day credit spreads** held up. The
picks are in the built-in saved setup **Real-price tested (v1.20)** (Saved setups panel, Load): about
$90 to $135 a day for all five bots together at up to $300 lost per trade, with days as bad as -$900.

Option prices in Replay and the Lab are modelled from the real stock price. Tick **Real option prices**
in the Backtest Lab to replay trades on the prices options really traded at (Alpaca, since Feb 2024),
and run Live (paper) for a few weeks before trusting any setup with money.

## Switching a bot's strategy

Use the dropdown on the bot's card, or change `strategy:` in `config.yaml`. A trade
that's already open finishes under the rules it was opened with. The **Strategy
scoreboard** shows win rate, profit factor, P&L and score per strategy and ticker, so you can compare.

## Auto-switch (bots move to the best strategy by themselves)

On by default. Every time a bot closes a trade, the app looks at that bot's last 20
trades on its current strategy. If the win rate is under 45% or the profit factor
(money won / money lost) is under 1.0, the strategy is underperforming, and the bot
switches to the best-ranked strategy on the same ticker (scored on the last 30 trades any
bot made with it there, needing at least 10). Strategies are ranked by a score that weighs
profit and win rate together (see **Ranking** below), and the new one must also make at
least as much per trade as the current one. It keeps trading,
it doesn't pause. If no other strategy has a track record on that ticker yet, it tries
an untested one so it can learn. If every other strategy is doing worse, it stays put
and is checked again 20 trades later.

- A switch only happens between trades, never in the middle of one.
- Trade history is never deleted. After a switch the new strategy is judged only on
  its own trades from that point on.
- Each bot card shows its review progress (e.g. "12/20 trades · 42% won") and, after a
  switch, why it happened with a link back to its usual strategy.
- The **Auto-switch strategies** panel has the on/off switch, every threshold, and a
  log of every switch. Settings are also in `config.yaml` under `auto_switch`.
- Session reports list every automatic switch.

## The strategies

- **Momentum**: buys a call when the 9 EMA crosses above the 21 EMA with price above
  VWAP and RSI confirming (puts on the mirror image). Exits at +35%, -20%, a trend
  flip, or after 90 minutes.
- **0DTE Scalp**: same-day options. Enters on a break of the first 15 minutes' range,
  or a pullback in a trend. Exits at +20%, -12%, or after 20 minutes.
- **Credit Spreads**: sells an out-of-the-money put spread in an uptrend or call
  spread in a downtrend (short strike ~0.5% away, $2 wide). Buys it back at 50% of
  the credit, or when the loss equals the credit.

All numbers are in `config.yaml` under `strategy_defaults`.

## Safety switches (built, currently OFF)

- **Kill switch**: once enabled, the red button closes every open trade and stops
  all bots until you press Reset.
- **Daily loss cap**: once enabled, stops new trades (and closes open ones) when the
  account loses `max_loss` in a day, or one bot loses `per_bot_max_loss`.

Turn them on in `config.yaml` (`risk:`) or with the toggles at the bottom of the
dashboard.

## Real-money trading (off unless you start it)

Prove the bots on paper first. When you're ready, the **Real-money trading** panel on
the dashboard walks through it:

1. **Live account keys.** Paste your broker's LIVE key and secret. They're stored apart
   from the paper keys (paper keys starting with `PK` are refused here). **Check account**
   reads the account (no orders) and shows its value, options level and day-trade count.
2. **Hard limits.** Max loss per day, max contracts per trade, max open trades, max loss
   on one trade, max day trades per 5 days, and which bots may trade real money. They
   start tiny (1 contract, 1 open trade, $100 a day) and can never go above the ceilings
   in `bots/live_guard.py`.
3. **Confirm.** Tick the box and type `TRADE REAL MONEY`. The confirm only lasts for that
   New York trading day; each new day, and after a kill switch, the bots wait until you
   confirm again.

While real money is on: orders are limit orders at the bot's price (cancelled if they
don't fill in 10 seconds; closes fall back to a market order), the app books the real
fill price, the kill switch is always available (closes everything and cancels open
orders), hitting the daily loss limit (app or broker numbers, whichever is worse) closes
everything and stops trading until tomorrow, and the app warns if the broker's positions
don't match its own. Real-money trades are kept in their own history (`data/real.db`).
**Back to paper** is refused while real trades are open.

Only Alpaca is built in. To add another broker (for example Interactive Brokers), write a
class in `bots/live_brokers.py` like `AlpacaLiveBroker` and add it to `REAL_BROKERS`.

## Ranking (profit and win rate together)

Every bot and every strategy gets a score out of 100:

- **Profit factor** (money won / money lost): 50 points, full marks at 2.5 or more
- **Win rate**: 30 points
- **Average win vs average loss**: 20 points, full marks when the average win is twice the average loss

So a strategy that wins 70% of the time but still loses money scores low, and so does one
that makes money from a few lucky trades. Each bot card shows its rank (e.g. "#2 of 5 ·
score 61/100"), the Strategy scoreboard is sorted by score, and auto-switch uses it.

## Trailing stops and risk-based sizing (off until you turn them on)

- **Trailing stop**: once a trade is up a set amount (e.g. +15%), it closes if it gives
  back a set amount from its best point (e.g. 8%). There's no fixed profit target while
  it's on, so winners can keep running. The stop loss still applies.
- **Size by risk**: each trade is sized so that hitting its stop loss costs about a set %
  of the bot's money (3% by default), and after 2 losses in a row trades are cut to half
  size (never below 1 contract) until a winner comes along.

Turn them on per bot from the Backtest Lab (Apply), or in `config.yaml` (see the comments
above `strategy_defaults`).

## Saved setups

The **Saved setups** panel on the dashboard keeps named snapshots of how every bot is set up:
its strategy and any Backtest Lab settings you applied. Live, Replay, Practice and Real money each
keep their own current settings, but saved setups are shared by all of them.

- Type a name and click **Save current setup**.
- Click **Load** (twice, to confirm) on any saved setup to put every bot on it from its next trade.
- Pick one under **Load on every new replay** and it loads by itself whenever a new replay
  starts. A replay that carries on after a restart keeps whatever you had. Nothing loads by
  itself in real-money mode.

## Backtest Lab

The **🧪 Backtest Lab** tab at the top tests settings on past prices before you use them:

1. Pick a bot and how far back to test (1, 3, 6 or 12 months).
2. Setup A starts as the bot's current settings. Setup B starts the same with the trailing
   stop and risk sizing turned on. Tick **Add setup C** for a third one (it starts with only
   the trailing stop on, so you can see what each feature does on its own). Change anything: strategy, profit target, stop loss,
   time limit, trades a day, wait between trades, losses allowed a day, lunch break, trend filter,
   breakout volume, trailing stop, trade size.
   **Load "More trades"** (on setup B or C) fills in a ready-made setup that trades more often at
   the same size per trade: 8 trades a day, a 3-5 minute wait between trades, no lunch break,
   a looser entry filter and a trailing stop. It's offered for Momentum and 0DTE Scalp only
   (more credit-spread trades just lost more in testing). It changes nothing until you test it
   and click Apply. Expect a lower win rate; judge it by **Profit per trading day** and the
   biggest drop instead.
3. Click **Run backtest**. All setups trade the same days, minute by minute, with the
   bot's real strategy code, on their own practice account (your paper account isn't touched).
4. Compare score, profit, win rate, profit factor, average win and loss, biggest drop,
   green and red days, and a day-by-day chart. Better numbers are green.
5. Click **Apply setup B to …** (click twice to confirm) to use it from the bot's next
   trade, or **Put … back on its usual settings** to undo.

Stock prices are real minute bars from Alpaca once your keys are saved in App settings
(downloaded once, then kept in `data/history` so later runs are quick); without keys it
uses simulated prices and says so. Option prices are worked out from the stock price with
a standard pricing model (the free data plan keeps no history of option quotes), so use
the lab to compare settings, not as a promise of profit.

## Session reports

One report per replay, covering all of its days (5, or however many you picked), and one
report per trading day in live and practice mode. Closing and reopening the app, or
switching between replay and live prices, carries on the same report instead of starting
a new empty one. A replay gets a new report when it starts again from day one (Start over,
or switching between simulated and real prices). Reports are in the `sessions` folder.
Each row has a **Download** button that saves just that one report as a .zip
(summary.md, session.json and trades.csv); **Download all reports** still gets them all. The **Show** buttons above the list
filter it to Simulated (practice prices), Replay, Live (paper) or Real money reports.

## Other commands

- `python run.py --reset`  wipe the trade history for the current mode and start over
- Trade history lives in `data/demo.db` and `data/live.db`; a log is in `bots.log`.

## Files

```
run.py                 starts everything
config.yaml            all settings
bots/engine.py         the coordinator that runs the 5 bots
bots/strategies/       momentum.py, scalp_0dte.py, credit_spread.py
bots/risk.py           kill switch + daily loss cap
bots/autoswitch.py     ranking score and auto-switch rules
bots/sizing.py         fixed or risk-based trade size
bots/backtest.py       runs one bot over past days (Backtest Lab)
bots/lab.py            price history download/cache and lab runs
bots/broker.py         paper fills (and optional Alpaca paper orders)
bots/live_brokers.py   real-money brokers (Alpaca live; add others here)
bots/live_guard.py     real-money hard limits and the confirm step
bots/data.py           demo data and Alpaca market data
dashboard/             the web dashboard
```

These strategies are simple, rule-based starting points, not proven money makers.
Paper trade for weeks and judge by the scoreboard before ever considering real money.
