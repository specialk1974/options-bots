# Backtest lab (planned, not built yet)

This branch is set aside for the backtest lab. No lab code has been added yet, and
nothing here changes how the app runs or what gets released.

## What it will do

A screen in the dashboard where you pick a bot, change its settings (strategy,
profit target, stop loss, time limits), choose a date range of past months, and see
how those settings would have done before you use them live.

## Rough plan

1. **History download and cache.** Pull minute bars for SPY, QQQ and IWM from
   Alpaca for the chosen months and keep them on disk so a rerun is instant.
   Option prices will be estimated from the stock price with the existing
   Black-Scholes helper (`bots/util.py`), since Alpaca's free plan has little
   old option-quote history.
2. **Fast replay engine.** Reuse `ReplayData` (`bots/data.py`) and the existing
   strategies and risk rules, but step through bars as fast as possible instead
   of on a clock.
3. **Results.** Win rate, profit factor, average win vs average loss, biggest
   drawdown, and a P&L curve, using the same report format as Session reports.
4. **Compare runs.** Show the current settings and the changed settings side by
   side, with a button to copy the better settings into `config.yaml`.

## Not in scope yet

- Any change to live or paper trading behaviour.
- A release or version bump from this branch.
