# Algo lab — honest backtests for index strategies

A small research lab that downloads Zerodha daily candles, tests long-or-cash index strategies
honestly, and compares every result with simply holding the index, after costs and estimated tax.
It never places orders. Design: `docs/2026-12-19-research-lab-design.md`.

## Setup

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest            # everything runs offline
```

Real data needs a Kite Connect **Connect** plan (₹500 a month). Put your keys in environment
variables — never paste them into chats, emails or code, and never commit them:

```bash
export KITE_API_KEY=...
export KITE_API_SECRET=...
```

## Daily use

```bash
lab login                      # once a day; the session ends at 06:00 IST
lab data update                # download / update candles into data/kite, then check them
lab data validate              # list data problems (jumps, gaps, bad candles)
lab backtest trend_filter      # run a strategy against buy-and-hold on NSE:NIFTY 50
lab backtest breakout --symbol "NSE:NIFTY BANK"
lab trials                     # every run ever made, newest first
lab report <run_id>            # rebuild a run's HTML report
```

Before you have a Kite subscription, try everything on made-up prices:

```bash
lab data synthetic
lab backtest trend_filter --synthetic
```

Synthetic results carry a red banner. They prove the lab works; they say nothing about a strategy.

## Rules the lab enforces

- **Next-open fills.** A strategy decides at a day's close; its order fills at the next day's open.
  A gap through a stop fills at the open, not at the stop.
- **Benchmark first.** Every run is shown next to buy-and-hold over the same days, costs and tax.
- **Every try counts.** Each run is recorded in `runs/trials.sqlite`. Changing a setting
  (`--param sma_days=150`) creates a new variant, and the report says how many variants you tried.
- **Hold-out lock.** Data from 1 January 2023 on is held back. Use it only for a final check:
  `lab backtest trend_filter --unlock-holdout --reason "final check of the trend filter"`.
  Each unlock is recorded and shown on the report; a hold-out opened many times is no longer a hold-out.

## Before trusting a real run

The cost and tax rates in `config/lab.toml` must be checked against Zerodha's current charges and
current tax rules, then marked `verified = true` in `[costs]` and `[tax]`. Until then every report
carries a warning. Dividend yields and ETF expense ratios in the file are approximate too.
