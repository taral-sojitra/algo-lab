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
lab check trend_filter --start 2005-01-03   # the six robustness checks (a few minutes)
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

## Robustness checks (`lab check`)

`lab check <strategy>` takes the same `--symbol`, `--param`, `--start` and `--end` as `lab backtest`,
prints a scorecard and adds a "Robustness checks" section to the run's report. It never opens the
hold-out, and it is recorded as one try. "Edge" means yearly growth after costs and tax minus buy-and-hold's
over the same days. The verdict is PASS only if all six checks pass:

1. **Beats buy-and-hold** — the plain backtest.
2. **Beats random timing** — 1,000 fake strategies with the same number of trades and the same holding
   periods, placed at random dates. Yours must beat 95% of them, and the bar rises with every variant of
   the strategy you have tried (99% after 5), because trying many variants makes a lucky one likely.
3. **Costs doubled** — every charge and the slippage doubled; it must still beat buy-and-hold.
4. **Nearby settings** — each setting moved 20% down and up, one at a time; every one must still win.
5. **Both halves** — the test years split in two; it must win in both.
6. **Other indexes** — it must win on more than half of the other indexes that have a `test_from` date.

It also shows a **worst fall to plan for**: the strategy's and buy-and-hold's monthly returns resampled
2,000 times in 6-month blocks, and the fall that 95% of those histories stay above (never milder than
the worst fall that actually happened).

A check takes a few minutes. It gets slower as you try more variants of a strategy, because a higher bar
needs more random runs (2,000 after 5 variants, 4,000 after 10); progress is printed as it goes.

Add the first clean day of each index to `config/lab.toml` (used by check 6):

```toml
[[instruments]]
symbol = "NSE:NIFTY 50"
test_from = 2005-01-03        # add this line under each index's symbol
```

Suggested dates from the data checks so far: NIFTY 50 2005-01-03, NIFTY BANK 2011-01-03,
NIFTY NEXT 50 1998-01-01, NIFTY200MOMENTM30 2006-02-01. ETFs are never used by check 6.

Optional settings, shown with their defaults (add only the ones you change):

```toml
[checks]
random_runs = 1000      # raised automatically when more variants need a higher bar
neighbour_step = 0.2
reshuffles = 2000
block_months = 6
seed = 7                # same inputs, same scorecard
base_share = 0.95
```

## Strategy batch 1 and `lab screen`

Fifteen well-known strategies were written down with fixed settings on 21 December 2026, before any of them
was run on real data (docs/superpowers/specs/2026-12-21-strategy-batch-1-design.md). Don't change their
settings: a changed setting is a new try, and every try raises the bar for all strategies.

| Family | Strategies |
| --- | --- |
| Trend | `sma_cross` (50/200-day averages), `tsmom` (12-month momentum), `macd` |
| Mean reversion | `rsi2`, `bollinger`, `ibs`, `down_days`, `new_low` |
| Calendar | `turn_of_month`, `sell_in_may` |
| Candlesticks (hold 10 days) | `engulfing`, `hammer`, `morning_star`, `three_soldiers`, `inside_bar` |

```bash
lab screen                           # all 15 through checks 1, 3, 4, 5 and 6, from 2005-01-03 (several minutes)
lab check <survivor> --start 2005-01-03
```

`lab screen` prints one row per strategy and the survivors. Only survivors get the full `lab check`,
whose random-timing bar now counts every variant of every strategy tried (about 99.7% after this batch,
so expect 15-30 minutes per check). Candlestick and IBS strategies need real daily highs and lows, so
for them check 6 skips any index with more than 10% one-price days (NIFTY200MOMENTM30 before 2020).
If two or more strategies pass the full check, one combination is allowed: hold when at least half of
them would hold. Nothing else gets combined.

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
