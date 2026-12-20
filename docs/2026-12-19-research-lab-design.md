# Algo trading research lab — design (version 1)

Date: 19 December 2026 · Owner: Taral · Status: approved by Taral on 19 December 2026

## 1. Why this exists

Taral wants a systematic trading system on his Zerodha account that makes money. He is starting with no strategy and no trading experience. Most retail F&O traders lose money, and most backtests that look good are wrong, so the first thing he needs is not a bot. It is a tool that tells him the truth about a strategy idea quickly, including when the idea does not work.

Version 1 is that tool: a research lab that downloads Zerodha's price history, tests strategies honestly, and compares every result with simply holding the Nifty. Paper trading and live trading come later. The design must not block them.

**Success, as agreed:** a strategy earns real money only if, after all costs and taxes, it beats holding a Nifty index fund over the same period, with drawdowns Taral can live with. A strategy that makes less than the index has cost him money, even if it made a profit.

## 2. Goals, non-goals, anti-goals

### Goals for version 1
1. **Data.** Download daily price history from Kite Connect for a small set of instruments, store it locally and update it incrementally.
2. **Honest backtests.** Signals use only data up to the close; orders fill at the next day's open; a gap through a stop fills at the open, not at the stop; full Indian costs on every trade.
3. **Benchmark first.** Every report puts the strategy next to buy-and-hold Nifty over the same dates: return after costs and estimated tax, worst drawdown, worst month, share of losing months, average win against average loss, number of trades, time in the market.
4. **Count every try.** Each run is recorded in a trial register (strategy, settings, code version, data range, results). A report says how many variants of that strategy have been tried, so a "winner" can be judged against the number of attempts.
5. **Locked hold-out data.** The most recent years are held back. The lab refuses to run on them unless told to, and records each time they are opened.
6. **One strategy interface.** The same strategy code will run in backtest, paper trading and live trading, so it is never written twice.
7. **Reports that teach.** Each number in a report has a one-line plain-language explanation.
8. **Two starting strategies**, fixed in advance with standard settings and no tuning (section 6).

### Not in version 1
- Placing orders, paper trading, a server, or anything that runs during market hours.
- Futures and options. Intraday or hourly strategies.
- Strategies that pick individual stocks (see section 3, survivorship).
- Machine learning. A web dashboard (a report file per run is enough).
- Any data from scraping NSE, Yahoo or other websites.

### What would make this a failure even if the code works
- A backtest that looks good because of look-ahead, survivorship, missing costs, or quietly choosing the best of many tries.
- Real money at risk before a strategy has passed the backtest, the hold-out test and paper trading.
- A tool so easy to tweak that it invites endless parameter fiddling (Taleb's backtester trap).
- Any data source that breaks its provider's terms.

## 3. Constraints

- **Data source: Zerodha Kite Connect, paid plan (₹500 a month).** Historical data needs this plan. Daily candles go back to about 1990 for most NSE instruments. Each request can cover at most 2,000 days of daily candles, and the API allows 3 requests a second, so downloads are chunked and rate-limited.
- **Kite adjusts its history for corporate actions:** splits, bonuses, rights issues, spin-offs and dividends above 2%. Ordinary dividends are not adjusted, there is no unadjusted series and no corporate-actions API, and adjustments can lag by a few days. The lab therefore checks for suspicious overnight jumps and flags them instead of trusting the data blindly.
- **No history for instruments that no longer trade.** Delisted stocks cannot be downloaded, so any stock list built from today's index members carries survivorship bias. On 19 December 2026 Taral chose to keep version 1 to index-level strategies for this reason. The alternatives were adding stocks with results labelled as an upper limit, or buying a second data source that includes delisted stocks; the second is deferred to phase 4.
- **Login:** Kite needs a manual login once a day. Version 1 only needs a valid session to download data; the downloader uses that day's session.
- **SEBI algo rules** (fixed IP, order-rate limits) apply only to placing orders, so they matter from phase 3.
- **Taral works during market hours** (assumed). Version 1 strategies decide after the close on daily bars, which suits running unattended later.
- **Costs and taxes** live in one configuration file (STT, exchange charges, SEBI fee, stamp duty, GST, DP charges, slippage, capital-gains rates). They must be checked against Zerodha's charges page and current tax rules before the first real run.
- **Language and platform:** Python 3.12, running on Taral's own computer. Later phases move to a cloud server in Mumbai.

## 4. Approaches considered

| | How | Gains | Costs |
|---|---|---|---|
| **A. Build our own lab (chosen)** | A small Python project built around these rules, borrowing good ideas from market-lab (cost model, next-open fills) and QuantInsti's testing habits, but not their code | Every number is understood; no scraping; honest-testing rules built in from the start; sized for a beginner's first strategies | A few weeks of building before the first real result |
| B. Fork market-lab | Start from its 10,000 lines | Fastest start; backtester and Indian costs exist; MIT licence | Data from Yahoo and NSE scraping; survivorship and selection problems built into its core; mostly intraday dashboards not needed; no order code |
| C. Open-source framework plus a Kite connection | Use a mature backtesting engine | Tested engine; fast for running many tests | Learning the framework before learning trading; Kite connection still to write; strategies may need rewriting for live; makes mass testing easy, which is the trap to avoid |

Taral chose A on 19 December 2026. The reason: the goal is real money and the biggest danger is a backtest that lies. A small lab built around honest testing protects against that better than a large inherited codebase or an unfamiliar framework, and as an engineer he can build and understand it quickly.

## 5. How it works

### Pieces

- **Data.** A Kite connection (using the official `kiteconnect` Python client and the standard browser login), a downloader that fetches in chunks, respects rate limits and can resume, and local storage: one Parquet file per instrument, queried with DuckDB. A validation step checks for missing trading days, zero volume and overnight moves larger than a set threshold, and reports what it found.
- **Strategy interface.** A strategy receives the price history up to and including today's close and the current portfolio, and returns the positions it wants. It can never see later data, because the engine only gives it data up to that day. Each strategy declares its settings with fixed defaults.
- **Engine.** Steps through trading days. Orders decided at a day's close fill at the next day's open. Stops are checked against each day's range; if the open is already past the stop, the fill is at the open. Money not invested earns a configurable cash rate (a liquid-fund stand-in), which matters when comparing a part-time-invested strategy with buy-and-hold.
- **Costs.** Indian delivery-trade cost model: brokerage, STT, exchange charges, SEBI fee, stamp duty, GST, DP charge and slippage, all from the configuration file.
- **Risk.** Position sizing and exposure limits. Version 1 uses the simplest rule: fully invested when the strategy says "in", in cash when it says "out", so the comparison with buy-and-hold is fair. The same module will later enforce daily loss limits and a kill switch in live trading.
- **Metrics and report.** One self-contained HTML file per run:
  - headline comparison with buy-and-hold
  - equity curve and drawdown chart
  - year-by-year table
  - trade statistics (win rate, average win against average loss, expected profit per trade, largest losses)
  - costs paid and estimated tax
  - how many variants have been tried
  - a plain-language line under each number
- **Trial register.** A small SQLite database. Every run records strategy, settings, code version, data range, whether hold-out data was used, and its results.
- **Hold-out lock.** Data from 1 January 2023 onwards is held back. The engine stops at 31 December 2022 unless run with an explicit unlock flag and a written reason; each unlock is recorded in the trial register.
- **Command line.** `lab data update`, `lab backtest <strategy>`, `lab report <run>`, `lab trials`.

### Instruments for version 1
- **NIFTY 50 index:** the signal series and the main test series.
- **NIFTYBEES (Nifty 50 ETF):** a cross-check that trades in something you can actually buy, for the years it has existed.
- **NIFTY BANK and NIFTY NEXT 50 indices:** the same rules run untouched, as a check that a result is not specific to one index.

An index cannot be bought directly, so backtests on index prices charge ETF trading costs plus a yearly ETF expense drag (in configuration). Index candles have no volume, so the volume check applies to the ETF only.

The benchmark must include dividends, otherwise buy-and-hold looks worse than it really was. The builder must find a dividend-inclusive series (a total-return index or an ETF series that reflects dividends) or apply a documented dividend-yield adjustment, and state which in every report.

## 6. Starting strategies (fixed in advance)

Both are long-or-cash strategies on the index, with few trades (so low costs) and the "cut losses short, let winners run" shape that Livermore described and Taleb prefers. Their settings are standard and chosen before any test; changing a setting creates a new variant in the trial register.

1. **Trend filter.** Hold the index while its close is above its 200-day average; otherwise hold cash. Checked at each close; trades at the next open.
2. **Breakout.** Buy when the close makes a new 55-day high. Sell when the close makes a new 20-day low, or when the price falls 2 × the 20-day average true range below the entry, whichever comes first.

The likely honest outcome is a lower return than buy-and-hold with much smaller drawdowns, as QuantInsti's MACD tests found. The report must show this plainly instead of hiding it.

## 7. Later phases (outline only; each gets its own design)

- **Phase 2, paper trading.** The same strategy code runs after each close on live Kite data. It writes its intended orders and a prediction to a journal (Livermore's notebook), simulates fills at the next day's actual open, and runs for at least eight weeks before results are compared with the backtest.
- **Phase 3, live trading.** A cloud server in Mumbai with a fixed IP registered with Zerodha, a morning login page, and orders placed for the next open after Taral approves them each evening. Hard limits on capital, position size and daily loss, plus a kill switch. A handful of orders a day, far below SEBI's rate limits. Needs Taral's capital and loss-tolerance numbers.
- **Phase 4, stock strategies.** Stock momentum and rotation, once there is a way to get index membership as it was on each past date and prices for stocks that have since delisted.

## 8. Left to the builder

These are the builder's choices, made sensibly and recorded:
- Library choices: pandas or polars, pyarrow, DuckDB, typer for the command line, plotly for charts.
- Module layout and storage schema.
- A synthetic-data generator so the whole lab can be built and tested before the Kite subscription starts.
- Tests: hand-calculated cases for fills, stops, gaps and costs, and a known-answer backtest on synthetic data.
- Default backtest capital (₹10 lakh) and default cash rate, both in configuration and shown in each report.

## 9. Open items

- **Capital and loss tolerance:** needed before phase 3, not version 1.
- **Unattended running:** assumed; confirm before phase 2.
- **Costs and tax rates:** verify against current Zerodha charges and tax rules before the first real run.
- **Dividend-inclusive benchmark source:** to be settled during the build.
