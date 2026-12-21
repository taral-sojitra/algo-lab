# Strategy batch 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the 15 pre-registered strategies, a lab-wide random-timing bar, range-aware other-index checks and a `lab screen` command.

**Architecture:** Each new strategy is a frozen dataclass in `lab.strategy`, registered in `STRATEGIES`, with the spec's defaults and validation. Shared maths lives in `lab.strategy.indicators`; the "hold k days" exit lives in `lab.strategy.patterns`. `lab screen` reuses `run_and_record` and the existing check functions (all but random timing).

**Tech Stack:** Python 3.12+, numpy, pandas, typer, pytest. No new dependencies.

**Spec:** docs/superpowers/specs/2026-12-21-strategy-batch-1-design.md (also the pre-registration; its rules and defaults are binding)

## Global Constraints

- Defaults exactly as in the spec's tables. A strategy's `params` are its dataclass fields; changing one is a new variant.
- Exposure is 1.0 or 0.0 only; decisions use bars up to and including today; fills at the next open (existing engine).
- Each strategy's `warmup_bars` covers every bar its rule reads.
- Indicator maths reads a bounded tail of history (never the whole series every day), so 18 years of daily bars run in well under a second per backtest.
- Batch order and names: `sma_cross, tsmom, macd, rsi2, bollinger, ibs, down_days, new_low, turn_of_month, sell_in_may, engulfing, hammer, morning_star, three_soldiers, inside_bar`.
- Range strategies (`uses_range = True`): ibs, engulfing, hammer, morning_star, three_soldiers, inside_bar.
- Lab-wide bar: variants = distinct variant keys of all strategies for the data source, counting this run.
- Flat-bar exclusion in check 6: share of bars with open = high = low = close above 0.10 in that index's test window, range strategies only.
- Do not edit `config/lab.toml`. Must run on Windows.

## Review Focus

1. Invalid nearby settings for the new strategies (sma_cross fast ≥ slow, sell_in_may month 13, ibs entry ≥ exit, bollinger k ≤ 0): skipped by `lab check`, not a crash. (Tasks 2–4)
2. A hold-k-days strategy entered on a stop-free bar whose entry date is not found in history (data gap): must not crash or hold forever. (Task 5)
3. Candlestick rules on flat bars (H = L): no division by zero, no signal. (Tasks 3 and 5)
4. `lab screen` with a strategy whose main run raises `LabError` (for example too little history): that row shows the error and the screen continues. (Task 6)
5. All other indexes excluded as "one price a day": check 6 fails with a clear message. (Task 6)

---

### Task 1: Lab-wide bar

**Files:** Modify `src/lab/results/trials.py`, `src/lab/record.py`, `src/lab/checks/run_checks.py`, `src/lab/cli.py`; Test `tests/results/test_trials.py` (or the existing trials test file), `tests/test_record.py`

**Interfaces:**
- Produces: `TrialRegister.count_all_variants(data_source: str) -> int`; `RecordedRun.variants_total: int` (new last field); `CheckReport.variants_total: int = 0` (new last field, written by `to_dict` as `"variants_total"`).
- `check_and_record` passes `rec.variants_total` to `run_checks`; `lab check` prints `Random-timing bar counts N variants of all strategies tried` before the verdict's variants line.

- [ ] **Step 1: Failing tests**

```python
def test_count_all_variants_spans_strategies(tmp_path):
    reg = TrialRegister(tmp_path / "t.sqlite")
    for i, (strategy, params) in enumerate([("trend_filter", {"sma_days": 200}), ("trend_filter", {"sma_days": 150}),
                                            ("breakout", {}), ("trend_filter", {"sma_days": 200})]):
        reg.record(record(run_id=f"r{i}", strategy=strategy, params=params))     # existing test helper style
    assert reg.count_all_variants("synthetic") == 3 and reg.count_variants("trend_filter", "synthetic") == 2

def test_check_bar_counts_all_strategies(tmp_path):           # tests/test_record.py, small_project as before
    paths, cfg = small_project(tmp_path)
    run_and_record(RunSpec("breakout", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)), cfg, paths, datetime(2026, 12, 21, 9))
    r = check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)),
                         cfg, paths, datetime(2026, 12, 21, 10))
    assert r.recorded.variants == 1 and r.recorded.variants_total == 2
    assert "needs 75%" in r.checks.results[1].detail and r.checks.variants_total == 2    # base 0.5, 2 variants
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/results tests/test_record.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement as in Interfaces (`SELECT COUNT(DISTINCT variant_key) FROM runs WHERE data_source = ?`).
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit `"Random-timing bar counts every strategy tried"`.

### Task 2: Indicators and trend strategies

**Files:** Create `src/lab/strategy/indicators.py`, `src/lab/strategy/trend.py`; Modify `src/lab/strategy/registry.py`; Test `tests/strategy/test_indicators.py`, `tests/strategy/test_trend.py`

**Interfaces:**
- `sma(values: np.ndarray, n: int) -> float` (mean of the last n); `ema(values: np.ndarray, span: int) -> np.ndarray` (alpha 2/(span+1), seeded with the first value); `rsi(values: np.ndarray, period: int) -> float` (Wilder smoothing, seeded with the simple average of the first `period` changes; 100 when there are no losses, 50 when no gains and no losses).
- `SmaCross(fast: int = 50, slow: int = 200)` (validation: fast < slow), `Tsmom(lookback: int = 252)`, `Macd(fast: int = 12, slow: int = 26, signal: int = 9)` (fast < slow). Names `sma_cross`, `tsmom`, `macd`. MACD reads the last `10 × (slow + signal)` closes; that is its `warmup_bars`.

- [ ] **Step 1: Failing tests**

```python
def test_indicators():
    v = np.arange(1.0, 11.0)
    assert sma(v, 3) == 9.0 and ema(np.array([1.0, 1.0, 1.0]), 5)[-1] == 1.0
    assert rsi(np.array([1.0, 2, 3, 4]), 2) == 100.0 and rsi(np.array([4.0, 3, 2, 1]), 2) == 0.0
    assert rsi(np.array([5.0, 5, 5]), 2) == 50.0

def test_sma_cross_and_tsmom_and_macd_signals():
    up, down = series(range(1, 301)), series(range(300, 0, -1))
    for s in (SmaCross(), Tsmom(), Macd()):
        assert s.decide(up, FLAT) == Decision(1.0) and s.decide(down, FLAT) == Decision(0.0)
    assert SmaCross().warmup_bars == 200 and Tsmom().warmup_bars == 253 and Macd().warmup_bars == 350

def test_trend_validation_and_registry():
    with pytest.raises(LabError, match="fast"):
        SmaCross(fast=200, slow=200)
    assert get_strategy("macd", {"signal": "5"}).params == {"fast": 12, "slow": 26, "signal": 5}
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/strategy -q`. Expected: FAIL (`ImportError`).
- [ ] **Step 3:** Implement and register. MACD needs `history` of at least `warmup_bars` (the `up` series has 300 bars, so the test passes `series(range(1, 401))` if 300 is too short; adjust the test series length, not the rule).
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit `"Trend strategies: sma_cross, tsmom, macd"`.

### Task 3: Mean-reversion strategies

**Files:** Create `src/lab/strategy/mean_reversion.py`; Modify registry; Test `tests/strategy/test_mean_reversion.py`

**Interfaces:**
- `Rsi2(period=2, entry=10.0, trend=200, exit_sma=5)`, `Bollinger(n=20, k=2.0)`, `Ibs(entry=0.2, exit=0.8)` (`uses_range = True`; validation entry < exit ≤ 1), `DownDays(days=3)`, `NewLow(days=5)`. Names `rsi2, bollinger, ibs, down_days, new_low`. Each decides entry when flat (`portfolio.units == 0`) and exit when invested, as in the spec; otherwise keeps its current state.

- [ ] **Step 1: Failing tests** (closes built with `series`, OHLC with `ohlc`; FLAT and a holding portfolio)

```python
def test_rsi2_buys_a_dip_in_an_uptrend_and_sells_above_sma5():
    dip = list(range(100, 300)) + [290, 280]                  # uptrend, then two down days
    assert Rsi2().decide(series(dip), FLAT) == Decision(1.0)
    assert Rsi2().decide(series(list(range(300, 100, -1)) + [90, 80]), FLAT) == Decision(0.0)   # below SMA200
    assert Rsi2().decide(series(dip + [300]), HOLD) == Decision(0.0)                            # close above SMA5

def test_bollinger_and_down_days_and_new_low():
    flat_then_drop = [100.0] * 19 + [101, 99] * 5 + [80]
    assert Bollinger().decide(series(flat_then_drop), FLAT) == Decision(1.0)
    assert Bollinger().decide(series(flat_then_drop + [101]), HOLD) == Decision(0.0)
    assert DownDays().decide(series([10, 9, 8, 7]), FLAT) == Decision(1.0)
    assert DownDays().decide(series([10, 9, 8, 7, 8]), HOLD) == Decision(0.0)
    assert NewLow().decide(series([10, 9, 11, 12, 10, 8]), FLAT) == Decision(1.0)
    assert NewLow().decide(series([10, 9, 11, 12, 10, 8, 13]), HOLD) == Decision(0.0)

def test_ibs_and_flat_bar_and_validation():
    assert Ibs().decide(ohlc([(100, 110, 90, 91)]), FLAT) == Decision(1.0)
    assert Ibs().decide(ohlc([(100, 110, 90, 109)]), HOLD) == Decision(0.0)
    assert Ibs().decide(ohlc([(100, 100, 100, 100)]), FLAT) == Decision(0.0)        # H = L -> IBS 0.5
    with pytest.raises(LabError):
        Ibs(entry=0.8, exit=0.2)
```

- [ ] **Step 2:** Run the tests. Expected: FAIL (`ImportError`).
- [ ] **Step 3:** Implement and register.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit `"Mean-reversion strategies: rsi2, bollinger, ibs, down_days, new_low"`.

### Task 4: Calendar strategies

**Files:** Create `src/lab/strategy/calendar.py`; Modify registry; Test `tests/strategy/test_calendar.py`

**Interfaces:**
- `TurnOfMonth(before=2, after=3)`, `SellInMay(out_from_month=5, in_from_month=11)` (validation: months 1–12, different). Both decide for the **next weekday** after today's date (Saturday and Sunday skipped, holidays ignored): exposure 1 if that weekday is in the hold window. `warmup_bars = 1`.

- [ ] **Step 1: Failing tests** (histories ending on chosen dates: `candles([(d, 1, 1, 1, 1)])`)

```python
def last(d): return candles([(d, 1, 1, 1, 1)])

def test_turn_of_month_window():
    tom = TurnOfMonth()
    assert tom.decide(last("2024-01-26"), FLAT) == Decision(0.0)    # next weekday Mon 29 Jan: 3rd-last weekday
    assert tom.decide(last("2024-01-29"), FLAT) == Decision(1.0)    # next weekday Tue 30 Jan: 2nd-last
    assert tom.decide(last("2024-02-02"), FLAT) == Decision(1.0)    # next weekday Mon 5 Feb: 3rd weekday
    assert tom.decide(last("2024-02-05"), FLAT) == Decision(0.0)    # next weekday Tue 6 Feb: 4th weekday

def test_sell_in_may_window_and_validation():
    s = SellInMay()
    assert s.decide(last("2024-04-30"), FLAT) == Decision(0.0) and s.decide(last("2024-10-31"), FLAT) == Decision(1.0)
    assert s.decide(last("2024-02-15"), FLAT) == Decision(1.0)
    with pytest.raises(LabError):
        SellInMay(in_from_month=13)
```

- [ ] **Step 2–5:** Run (FAIL), implement and register, run full suite (PASS), commit `"Calendar strategies: turn_of_month, sell_in_may"`.

### Task 5: Candlestick strategies

**Files:** Create `src/lab/strategy/patterns.py`; Modify registry; Test `tests/strategy/test_patterns.py`

**Interfaces:**
- `bars_held(history: pd.DataFrame, entry_date) -> int` (trading bars from the entry fill bar to today; when `entry_date` is missing from history, count bars after the last date before it).
- `Engulfing(hold=10)`, `Hammer(trend=5, hold=10)`, `MorningStar(hold=10)`, `ThreeSoldiers(hold=10)`, `InsideBar(hold=10)`, all `uses_range = True`. Invested: exposure 0 once `bars_held >= hold - 1` (so the sell fills at the open `hold` bars after the buy), else 1. Flat: exposure 1 on the spec's pattern, else 0. Bodies and shadows with H = L give no signal.

- [ ] **Step 1: Failing tests**

```python
def test_patterns_fire_on_their_shapes():
    assert Engulfing().decide(ohlc([(105, 106, 99, 100), (99, 107, 98, 106)]), FLAT) == Decision(1.0)
    hammer_day = [(100 - i, 101 - i, 99 - i, 100 - i) for i in range(6)] + [(95, 95.5, 90, 95.2)]
    assert Hammer().decide(ohlc(hammer_day), FLAT) == Decision(1.0)
    assert MorningStar().decide(ohlc([(110, 111, 99, 100), (99, 100, 97, 99.5), (100, 108, 99.5, 107)]), FLAT) == Decision(1.0)
    assert ThreeSoldiers().decide(ohlc([(100, 103, 99, 102), (101, 105, 100, 104), (103, 107, 102, 106)]), FLAT) == Decision(1.0)
    assert InsideBar().decide(ohlc([(100, 110, 90, 100), (100, 105, 95, 101), (101, 112, 100, 111)]), FLAT) == Decision(1.0)

def test_patterns_ignore_flat_bars_and_plain_days():
    flat = ohlc([(100, 100, 100, 100)] * 8)
    for s in (Engulfing(), Hammer(), MorningStar(), ThreeSoldiers(), InsideBar()):
        assert s.decide(flat, FLAT) == Decision(0.0)

def test_hold_exits_after_hold_bars_and_survives_a_missing_entry_date():
    h = ohlc([(100, 101, 99, 100)] * 20)
    dates = list(h["date"])
    held = lambda d: Portfolio(0, 5, 100, d.date())
    assert Engulfing().decide(h, held(dates[-9])) == Decision(1.0)       # 8 bars held
    assert Engulfing().decide(h, held(dates[-10])) == Decision(0.0)      # 9 bars held -> sell at next open (10th)
    gap = h.drop(index=10).reset_index(drop=True)
    assert Engulfing().decide(gap, held(dates[10])) == Decision(0.0)     # entry day missing: counted from the gap
```

- [ ] **Step 2–5:** Run (FAIL), implement and register, run full suite (PASS), commit `"Candlestick strategies with a fixed holding period"`.

### Task 6: Range-aware check 6, `lab screen`, README

**Files:** Modify `src/lab/checks/run_checks.py`, `src/lab/cli.py`, `README.md`; Create `src/lab/checks/screen.py`; Modify `src/lab/strategy/registry.py` (add `BATCH_1`); Test `tests/checks/test_screen.py`, `tests/checks/test_run_checks.py`, `tests/test_cli.py`

**Interfaces:**
- `BATCH_1: tuple[str, ...]` in `lab.strategy.registry` (order from Global Constraints).
- `flat_share(data: pd.DataFrame, start: date, end: date) -> float` in `lab.checks.run_checks`; `check_other_indexes` excludes an index when the strategy's class has `uses_range = True` and `flat_share > 0.10`, listing it as `"<symbol> one price a day"`; when no index is usable it fails with `"no other index has real daily highs and lows"`.
- `ScreenRow(strategy: str, run_id: str | None, results: tuple[CheckResult, ...], error: str | None)` with property `survived -> bool` (no error and all five passed).
- `screen(names: tuple[str, ...], symbol: str, data_source: str, start: date | None, end: date | None, cfg: LabConfig, paths: ProjectPaths, now: datetime, progress=lambda _: None) -> list[ScreenRow]` in `lab.checks.screen`: for each name, `run_and_record` at default settings, then checks 1, 3, 4, 5, 6; writes `screen.json` (the five results) in each run folder; a `LabError` fills `error` and the loop continues.
- CLI `lab screen [--symbol] [--start] [--end] [--synthetic]`: prints one row per strategy (`name  1 3 4 5 6  SURVIVES|out`, with PASS/FAIL letters per check), then `Survivors: a, b` or `Survivors: none`, and `Run each survivor with: lab check <name> --start <start>`.

- [ ] **Step 1: Failing tests**

```python
def test_flat_share_and_range_exclusion(cfg, store, main_ibs):        # main_ibs: Ibs on NIFTY 50 synthetic from 2017
    flat = store.read("NSE:NIFTY BANK").copy()
    flat[["open", "high", "low"]] = flat[["close"]].to_numpy().repeat(3, axis=1)
    s2 = Store(tmp_path_factory_dir); s2.write("NSE:NIFTY 50", store.read("NSE:NIFTY 50")); s2.write("NSE:NIFTY BANK", flat)
    s2.write("NSE:NIFTY NEXT 50", flat)
    assert flat_share(flat, date(2017, 1, 2), date(2022, 12, 30)) == 1.0
    c = check_other_indexes(main_ibs, cfg, s2, date(2023, 1, 1))
    assert not c.passed and "no other index has real daily highs and lows" in c.detail

def test_screen_records_every_strategy_and_survives_errors(tmp_path):
    paths, cfg = small_project(tmp_path)
    rows = screen(("tsmom", "turn_of_month"), "NSE:NIFTY 50", "synthetic", date(2017, 1, 2), None, cfg, paths, datetime(2026, 12, 21, 11))
    assert [r.strategy for r in rows] == ["tsmom", "turn_of_month"] and all(len(r.results) == 5 for r in rows)
    assert len(TrialRegister(paths.trials_db).list_runs()) == 2
    late = screen(("tsmom",), "NSE:NIFTY 50", "synthetic", date(2022, 12, 20), date(2022, 12, 30), cfg, paths, datetime(2026, 12, 21, 12))
    assert late[0].error is None or not late[0].survived

def test_screen_command(project_with_checks):
    r = R.invoke(app, ["screen", "--synthetic", "--start", "2017-01-02"])
    assert r.exit_code == 0, r.output and "Survivors:" in r.output
    assert sum(name in r.output for name in BATCH_1) == 15
```

- [ ] **Step 2–5:** Run (FAIL), implement, run full suite (PASS), README section "Strategy batch 1 and `lab screen`" (the list in plain words, the process: screen, then `lab check` for survivors, the lab-wide bar), commit `"lab screen and range-aware other-index check"`.

## Final checks

- `lab screen --synthetic --start 2005-01-03` in a temporary project with default `[checks]` finishes and prints 15 rows. Expected: under 10 minutes here.
- `.venv/bin/python -m pytest -q`: all pass.
