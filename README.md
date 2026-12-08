# 1DTE Options Bots (paper trading)

Five Python bots that day trade options on SPY, IWM and QQQ, run by one coordinator
that shares a single account and a single set of safety rules, with a live dashboard.

| Bot | Ticker | Strategy (default) | Contracts |
|---|---|---|---|
| SPY Bot | SPY | Momentum | 1DTE |
| IWM Bot | IWM | Credit Spreads | 1DTE |
| QQQ Scalper | QQQ | 0DTE Scalp | 0DTE |
| QQQ Spreads | QQQ | Credit Spreads | 1DTE |
| QQQ Momentum | QQQ | Momentum | 1DTE |

**It never trades real money.** Trades are paper trades against a made-up balance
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

## Switching a bot's strategy

Use the dropdown on the bot's card, or change `strategy:` in `config.yaml`. A trade
that's already open finishes under the rules it was opened with. The **Strategy
scoreboard** shows win rate and P&L per strategy and ticker, so you can compare.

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

## Run it 24/7 on a cloud server

To keep the bots running when your PC sleeps or restarts, put them on a small cloud
server (about US$6 a month). The dashboard gets its own `https://` address with a
login. Step-by-step guide: [deploy/CLOUD.md](deploy/CLOUD.md).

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
bots/broker.py         paper fills (and optional Alpaca paper orders)
bots/data.py           demo data and Alpaca market data
dashboard/             the web dashboard
Dockerfile, docker-compose.yml, deploy/   cloud server setup (deploy/CLOUD.md)
```

These strategies are simple, rule-based starting points, not proven money makers.
Paper trade for weeks and judge by the scoreboard before ever considering real money.
