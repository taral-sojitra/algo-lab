# Algo lab — honest backtests for index strategies

A small research lab that downloads Zerodha daily candles, tests long-or-cash index strategies
honestly, and compares every result with simply holding the index, after costs and estimated tax.
It never places orders. Design: `docs/2026-12-19-research-lab-design.md`.

## Setup

macOS / Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate   # do this in every new terminal
pip install -e ".[dev]"
pytest -q                   # everything runs offline
```

Windows (Command Prompt; Python 3.12 or newer from python.org, with the `py` launcher):

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate       :: do this in every new terminal (PowerShell: .venv\Scripts\Activate.ps1)
pip install -e ".[dev]"
pytest -q
```

The `lab` command only exists while the virtual environment is active (or call `.venv/bin/lab`).

Real data needs a Kite Connect **Connect** plan (₹500 a month). Put your keys in environment
variables — never paste them into chats, emails or code, and never commit them:

```bash
export KITE_API_KEY=...          # macOS / Linux, e.g. in ~/.zshrc
export KITE_API_SECRET=...
```

On Windows run `setx KITE_API_KEY "..."` and `setx KITE_API_SECRET "..."`, then open a new terminal.

## Daily use

```bash
lab login                      # once a day; the session ends at 06:00 IST
lab data update                # download / update candles into data/kite, then check them
                               # (today's candle is only fetched after 16:00 IST, once it is final)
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

## When the data checks complain

`lab data validate` and every report list problems in the prices a run used:

- **jump** — the price opened more than 8% away from the previous close. That is either a real event
  (an election result, a crash) or a corporate action Kite has not adjusted. Check the date in the news.
- **long_gap / missing_day** — days with no candle. Either the market was shut (check the NSE holiday
  list) or the data has a hole.
- If you have checked a date and the data is right, add it to that instrument in `config/lab.toml` as
  `accepted_dates = [YYYY-MM-DD, ...]` and it stops being reported. The config file's fingerprint is
  recorded with every run, so this stays visible.
- **stale_opens / flat_bars** — many bars open exactly at the previous close, or have open = high = low = close.
  The opening prices are probably filled in rather than traded, so "fill at the next open" is not
  realistic there. Start the test later (`--start`) instead.
- **bad_ohlc / zero_volume** — broken candles; re-run `lab data update`, and avoid those years if they stay.

## Before trusting a real run

1. Set `interest_tax_rate` in `[tax]` to your own income-tax slab rate including cess (it starts at 31.2%).
2. Check the cost and tax rates in `config/lab.toml` against Zerodha's current charges and current tax
   rules, then set `verified = true` in `[costs]` and `[tax]`. Until then every report carries a warning.
3. Dividend yields and ETF expense ratios in the file are approximate too; check them.

A misspelt key in `config/lab.toml` is refused with an error rather than silently ignored.
