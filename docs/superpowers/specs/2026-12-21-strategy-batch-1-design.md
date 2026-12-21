# Strategy batch 1: pre-registered list and screening (design)

Taral chose approach B on 21 December 2026. This document is also the **pre-registration**: the list, the rules and the settings below are fixed before any of them is run on real data. Nothing in it may be tuned after a result is seen. A changed setting is a new variant and counts as a new try.

## Why

Taral wants to test many known strategies (trend, mean reversion, calendar, candlestick patterns) and combine the ones that work. Testing many ideas at once almost guarantees that a few look good by luck, so the batch is fixed in advance, every try counts against one lab-wide bar, and only survivors of a cheap screen get the full `lab check`. The goal is an honest answer: maybe nothing survives.

## Goals

- Add the 15 new strategies below to the lab, each with the fixed default settings listed.
- The random-timing bar counts every variant of every strategy ever tried on that data source, not just variants of one strategy.
- A fast screen runs every batch strategy through the cheap checks (all but random timing) and prints one table.
- Survivors go through the full `lab check` with the raised bar.
- One combination rule, fixed now, is tested only if at least two strategies survive.
- Anything that passes goes to paper trading (phase 2); nothing goes to real money from this batch.

## Non-goals

- Strategies that need part-invested positions (volatility targeting) or several instruments at once (rotation, India VIX filter). They need engine work and a later batch.
- Chart patterns without an objective definition (head and shoulders, double bottom, flags).
- Intraday data, short selling, options.
- Tuning any setting after seeing results.

## Anti-goals

- A "winner" picked from many tries without the bar knowing how many tries there were.
- Combining strategies chosen because they looked good.
- Re-running with different settings until something passes.

## Constraints

- Same engine, costs, tax, data checks and hold-out lock as `lab backtest` and `lab check`. Daily bars, long-only, all-in or all-out (exposure 1 or 0), decisions at the close, fills at the next open.
- The 2023–2026 hold-out has already been opened, so a survivor's only clean test is forward paper trading.
- Test window: NIFTY 50 from 2005-01-03 to 2022-12-30; other indexes from their `test_from` dates.

## Approaches considered

| Approach | Trade-off | Chosen |
| --- | --- | --- |
| A: test everything, combine the winners | Fast to start; near-certain false winners | No |
| B: pre-registered batch, lab-wide bar, cheap screen, fixed combination rule | More rules; honest result | Yes |
| C: only 3–4 best-evidence ideas | Least work; narrower search | No |

## The pre-registered list

Definitions below use: C = close, O = open, H = high, L = low of a day; SMA(n) = average of the last n closes including today; "hold k days" means sell at the open k trading days after the buy fill. Strategies marked "range" use the day's high and low.

### Already tested (counted, not re-run)

| # | Name | Rule | Result |
| --- | --- | --- | --- |
| 1 | trend_filter | Hold while C > SMA(200) | Failed all six checks, 21 Dec 2026 |
| 2 | breakout | Buy at a 55-day closing high, sell at a 20-day closing low or a 2×ATR(20) stop | Lost to buy-and-hold in every backtest |

### Trend

| # | Name | Rule | Settings |
| --- | --- | --- | --- |
| 3 | sma_cross | Hold while SMA(fast) > SMA(slow) | fast 50, slow 200 |
| 4 | tsmom | Hold while today's close is above the close `lookback` days ago | lookback 252 |
| 5 | macd | Hold while MACD line (EMA(fast) − EMA(slow) of closes) > its EMA(signal) | fast 12, slow 26, signal 9 |

### Mean reversion

| # | Name | Rule | Settings |
| --- | --- | --- | --- |
| 6 | rsi2 | Buy when RSI(period) < entry and C > SMA(trend); sell when C > SMA(exit_sma) | period 2, entry 10, trend 200, exit_sma 5 |
| 7 | bollinger | Buy when C < SMA(n) − k × standard deviation(n); sell when C > SMA(n) | n 20, k 2.0 |
| 8 | ibs (range) | IBS = (C − L) / (H − L), 0.5 when H = L. Buy when IBS < entry; sell when IBS > exit | entry 0.2, exit 0.8 |
| 9 | down_days | Buy after `days` closes in a row each lower than the one before; sell at the first close above the previous close | days 3 |
| 10 | new_low | Buy at a close below the lowest close of the previous `days` days; sell at a close above the highest close of the previous `days` days | days 5 |

### Calendar

| # | Name | Rule | Settings |
| --- | --- | --- | --- |
| 11 | turn_of_month | Hold on the last `before` weekdays of each month and the first `after` weekdays of the next (weekdays, holidays ignored, so no knowledge of future holidays is needed) | before 2, after 3 |
| 12 | sell_in_may | Hold from November to April, cash from May to October | out_from_month 5, in_from_month 11 |

### Candlestick patterns (all hold a fixed number of days)

| # | Name | Rule | Settings |
| --- | --- | --- | --- |
| 13 | engulfing (range) | Yesterday down (C < O), today up, today's body covers yesterday's body (O ≤ yesterday's C and C ≥ yesterday's O); then hold | hold 10 |
| 14 | hammer (range) | After C below the close `trend` days earlier: lower shadow ≥ 2 × body, upper shadow ≤ body, body > 0; then hold | trend 5, hold 10 |
| 15 | morning_star (range) | Day 1 down with body ≥ half its range; day 2 body ≤ a third of day 1's body; day 3 up and closing above the middle of day 1's body; then hold | hold 10 |
| 16 | three_soldiers (range) | Three up days in a row, each closing higher than the one before and opening inside the previous day's body; then hold | hold 10 |
| 17 | inside_bar (range) | Yesterday's range inside the day before's (H lower, L higher); buy when today closes above the day before's high; then hold | hold 10 |

That is 17 strategies, 15 of them new. While a "hold" strategy is invested, new signals are ignored.

### The one combination (decided now)

If at least two strategies pass the full `lab check`, test one more strategy, `vote`: hold when at least half of the survivors would hold. It counts as a new try and must pass the full `lab check` itself. If fewer than two survive, no combination is tested.

## How it works

1. **Lab-wide bar.** The random-timing bar becomes 1 − 0.05 / (distinct variants of all strategies tried on this data source, counting this one). After this batch, that is about 17 or more, so the bar is about 99.7% and the random runs about 6,800 per full check. `lab check` and the report say how many variants were tried in total. This also makes `lab check` stricter from now on, on purpose.
2. **Screen.** A new command, `lab screen`, runs every batch strategy (3–17) at its registered settings on one symbol and window. Each counts as one try and is recorded like a backtest. It runs checks 1, 3, 4, 5 and 6 (everything but random timing) and prints a table with one row per strategy and PASS/FAIL per check. A strategy survives the screen only if all five pass.
3. **Full check.** Each survivor is then run through `lab check` at its registered settings.
4. **Unusable other indexes.** For check 6, another index whose test window has more than 10% flat bars (one price a day, like NIFTY200MOMENTM30 before August 2020) is excluded from that strategy's count and listed as "one price a day". This applies only to range strategies, which cannot work without real highs and lows. If no other index is usable, check 6 fails.
5. **After the batch.** Survivors and their checks are written into the research lab design doc. Paper trading is designed only for a strategy that passes.

## Left to the builder

- Code layout for the new strategies, as long as each is a frozen dataclass in the registry with the defaults above and a `warmup_bars` large enough for its rule.
- How `lab screen` lays out its table, within the shape above.
- How to mark which strategies are "range" strategies.
