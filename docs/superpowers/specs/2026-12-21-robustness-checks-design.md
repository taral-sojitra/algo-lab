# Robustness checks (`lab check`): design

Approved by Taral on 21 December 2026. Extends the research lab design (docs/2026-12-19-research-lab-design.md).

## Why

The lab already refuses to call a strategy good unless it beats buy-and-hold after costs and tax, keeps 2023–2026 locked, and counts every try. That still leaves room to be fooled by a result that came from lucky timing, from cheap cost assumptions, from one lucky setting, from one lucky stretch of years or from one index. Taral reviewed Algo Operator's "Verdict" tool, which tests for these things but is built for forex and intraday trading. These checks bring its useful ideas into the lab, adapted to daily, long-only Kite data, before any new strategy idea is tested.

## Goals

- One command, `lab check <strategy> [--symbol] [--param name=value ...] [--start] [--end]`, runs every check and prints a scorecard with PASS or FAIL per check and an overall verdict.
- The verdict is PASS only when every check passes. Anything not run counts as not passed.
- The bar for beating random timing rises with the number of variants of that strategy already tried.
- It also shows the worst fall to plan for, as information.
- It takes a few minutes on Taral's Windows computer for 18 years of daily data.

## Non-goals

- No short selling, no new strategies, no walk-forward optimisation.
- No change to what `lab backtest` prints or records.
- No "retest" middle verdict.
- No parallel processing for now.

## Anti-goals

- A check that can be passed by trying again and again.
- A check that quietly skips and still lets the verdict read PASS.
- Opening the hold-out: `lab check` has no `--unlock-holdout` option, and every window ends before the pinned hold-out start.

## Constraints

- Same engine, costs, tax, cash interest, dividends and data checks as `lab backtest` (lab.run, lab.engine.backtest).
- Daily data only; long-only; one instrument at a time.
- One engine run takes about 0.1–0.25 s on 18 years of data here, so about 1,000 extra runs is the budget.

## Approaches considered

| Approach | Trade-off | Chosen |
| --- | --- | --- |
| One `lab check` command running all checks | One place, all-or-nothing verdict; a few minutes per call | Yes |
| Run the checks inside every `lab backtest` | Every quick backtest would take minutes | No |
| One command per check | Easy to skip the uncomfortable checks, which defeats the point | No |

## How it works

"Edge" everywhere means the strategy's yearly growth after costs and tax minus buy-and-hold's, over the same days on the same instrument, in percentage points. A check's edge must be above zero to pass.

1. **Beats buy-and-hold.** The plain run, exactly as `lab backtest` computes it.
2. **Beats random timing.** Build random schedules with the same number of trades and the same holding periods (in trading days) as the strategy's trades, in a random order, placed at random non-overlapping dates inside the test window. Run each through the full engine. The strategy's after-tax final value must beat a required share of them. Required share = 1 − 0.05 / (number of distinct variants of this strategy in the trial register for this data source, counting this one): 95% for 1 variant, 99% for 5. The number of random runs is `[checks] random_runs` (default 1,000), raised automatically so at least 20 random runs sit beyond the required share. A strategy with no trades fails this check.
3. **Costs doubled.** Every rate and fixed charge in `[costs]`, and the slippage, doubled for both the strategy and buy-and-hold. The edge must stay above zero.
4. **Nearby settings.** Each numeric setting moved by `[checks] neighbour_step` (default 20%) down and up, one at a time. Whole-number settings are rounded; if rounding gives back the original value, move by 1. Settings that would become invalid are skipped and listed. Every nearby variant must keep an edge above zero. A variant that needs more warm-up history than exists before the start date starts later, and the scorecard says so. Nearby variants are not recorded as separate tries, because all of them must pass, so they cannot manufacture a winner.
5. **Both halves.** Split the test window into two halves with equal numbers of trading days. Run the strategy and buy-and-hold on each half separately, using earlier bars for warm-up. The edge must be above zero in both halves.
6. **Other indexes.** Run the same strategy and settings on every other `[[instruments]]` entry with `kind = "index"` and a `test_from` date, from that date (or the strategy's earliest possible start, if later) to the same end. The strategy must have an edge above zero on more than half of them. With no other index configured, this check fails and says to add one.
7. **Worst fall to plan for (information only).** Take the strategy's and buy-and-hold's month-end values over the window, resample the monthly returns in blocks of `[checks] block_months` (default 6) months, `[checks] reshuffles` times (default 2,000), and report the worst fall that 95% of the resamples stay above.

Randomness uses `[checks] seed` (default 7), so the same inputs give the same scorecard.

### Config

- New optional `[checks]` section: `random_runs = 1000`, `neighbour_step = 0.2`, `reshuffles = 2000`, `block_months = 6`, `seed = 7`, `base_share = 0.95`. Missing keys fall back to these defaults; unknown keys are refused as elsewhere.
- New optional per-instrument key `test_from = YYYY-MM-DD`: the first clean year for that index. Taral's current values: NIFTY 50 2005-01-03, NIFTY BANK 2011-01-03, NIFTY NEXT 50 1998-01-01, NIFTY200MOMENTM30 2006-02-01. NIFTYBEES has none (its opening prices are unusable).

### Output

The scorecard is printed, for example:

```
Checks for trend_filter (sma_days=200) on NSE:NIFTY 50, 2005-01-03 to 2022-12-30
 1 Beats buy-and-hold       FAIL  10.2% vs 13.3% a year
 2 Beats random timing      FAIL  better than 41% of 1,000 random runs (needs 95%)
 3 Costs doubled            FAIL  -3.4 points a year
 4 Nearby settings          FAIL  sma_days 160: -2.9, 240: -3.4 points
 5 Both halves              FAIL  first half -1.1, second half -5.0 points
 6 Other indexes            FAIL  edge on 1 of 3
   Worst fall to plan for:    strategy -38%, buy-and-hold -66% (95% of 2,000 resamples)
Verdict: FAIL (6 of 6 checks failed). 1 variant of trend_filter tried.
```

(Numbers illustrative.) The run is recorded as one try in the trial register, saved like a backtest run, with the check results in `checks.json` in the run folder and a "Robustness checks" section in its report page.

## Left to the builder

- How the random schedules map onto engine decisions (for example a strategy class that replays a precomputed schedule), as long as costs, tax and fills are identical to a real strategy's.
- Speed tricks that leave results unchanged.
- Exact scorecard wording, within the example's shape.
