# Robustness checks (`lab check`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `lab check`, which runs six pass/fail robustness checks plus a worst-fall estimate on a strategy and records the result like a backtest.

**Architecture:** A new `lab.checks` package holds pure helpers (random schedules, nearby settings, worst-fall resampling) and one function per check. Each check reuses `run_backtest` or `run_engine` so costs, tax and fills match `lab backtest` exactly. `lab.record.check_and_record` records the main run as one trial, runs the checks, saves `checks.json` and adds a section to the run's report page.

**Tech Stack:** Python 3.12+, pandas, numpy, typer, pytest (no new dependencies).

**Spec:** docs/superpowers/specs/2026-12-21-robustness-checks-design.md

## Global Constraints

- Defaults: `random_runs = 1000`, `neighbour_step = 0.2`, `reshuffles = 2000`, `block_months = 6`, `seed = 7`, `base_share = 0.95`.
- Required share for random timing = 1 − (1 − base_share) / variants, where variants = distinct variants of this strategy in the trial register for this data source, counting this run. Random runs = max(random_runs, ceil(20 / (1 − required share))).
- Edge = strategy `cagr_after_tax` − buy-and-hold `cagr_after_tax` over the same days, shown in percentage points; a check item passes only when its edge is above zero. A missing edge (None) fails.
- Verdict is PASS only when all six checks pass. Any sub-run that raises `LabError` fails its check item with the message, never crashes `lab check`.
- `lab check` never opens the hold-out: no `--unlock-holdout` option, and `check_and_record` refuses a spec with `unlock_holdout=True`.
- Do not edit `config/lab.toml` in the repo: Taral's local copy has his own edits, and a changed file would block his `git pull`. `[checks]` and `test_from` are optional, with defaults; README tells him which lines to add.
- Must run on Windows: no POSIX-only calls, no multiprocessing.

## Review Focus

1. A strategy with no trades in the window: random timing must fail with "no trades", not crash. (Task 4)
2. A nearby setting that is invalid (for example an integer setting of 1 moving down to 0): skipped and listed, not a crash. (Task 2)
3. Another index configured with `test_from` but never downloaded: counted as "no data" and as no edge. (Task 4)
4. A window too short to split or to run a half: that half fails with "could not run", not a crash. (Task 4)
5. Trades too dense to place at random (for example stop exits on the entry day): random timing fails with a clear message. (Tasks 3 and 4)

---

### Task 1: Config for checks

**Files:**
- Modify: `src/lab/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `ChecksConfig` (frozen dataclass, fields and defaults as in Global Constraints); `LabConfig.checks: ChecksConfig` (last field, `field(default_factory=ChecksConfig)`); `InstrumentConfig.test_from: date | None = None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_checks_section_is_optional_with_defaults():
    cfg = load_config(CONFIG)
    c = cfg.checks
    assert (c.random_runs, c.neighbour_step, c.reshuffles, c.block_months, c.seed, c.base_share) == (1000, 0.2, 2000, 6, 7, 0.95)
    assert all(i.test_from is None for i in cfg.instruments)

def test_checks_section_and_test_from_are_read(tmp_path):
    p = tmp_path / "lab.toml"
    text = CONFIG.read_text().replace('symbol = "NSE:NIFTY BANK"\n', 'symbol = "NSE:NIFTY BANK"\ntest_from = 2011-01-03\n')
    p.write_text(text + "\n[checks]\nrandom_runs = 50\nbase_share = 0.9\n")
    cfg = load_config(p)
    assert cfg.checks.random_runs == 50 and cfg.checks.base_share == 0.9 and cfg.checks.seed == 7
    assert cfg.instrument("NSE:NIFTY BANK").test_from == date(2011, 1, 3)

@pytest.mark.parametrize("line, key", [("random_runs = 0", "random_runs"), ("base_share = 1.0", "base_share"),
                                       ("neighbour_step = 0", "neighbour_step"), ("randm_runs = 5", "randm_runs")])
def test_bad_checks_values_are_named(tmp_path, line, key):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text() + f"\n[checks]\n{line}\n")
    with pytest.raises(LabError, match=rf"checks\.{key}"):
        load_config(p)

def test_test_from_must_be_a_date(tmp_path):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text().replace('symbol = "NSE:NIFTY BANK"\n', 'symbol = "NSE:NIFTY BANK"\ntest_from = "2011"\n'))
    with pytest.raises(LabError, match="test_from"):
        load_config(p)
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_config.py -q`
Expected: the four new tests FAIL (`AttributeError: ... 'checks'` or no error raised).

- [ ] **Step 3: Implement in `src/lab/config.py`**

Add `ChecksConfig`; accept an optional `[checks]` section (absent → `ChecksConfig()`; unknown keys refused through `_section`). Validate: `random_runs`, `reshuffles`, `block_months` ≥ 1; `0 < neighbour_step < 1`; `0 < base_share < 1`; error text `config: checks.<key> must be ...`. Validate `test_from` like `accepted_dates` (must be a TOML date) with `config: <label>.test_from must be a date like 2011-01-03`.

- [ ] **Step 4: Run the config tests and the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/lab/config.py tests/test_config.py
git commit -m "Config: optional [checks] section and per-index test_from"
```

### Task 2: Nearby settings and worst-fall resampling (pure helpers)

**Files:**
- Create: `src/lab/checks/__init__.py` (empty), `src/lab/checks/neighbours.py`, `src/lab/checks/drawdown.py`
- Test: `tests/checks/__init__.py`, `tests/checks/test_neighbours.py`, `tests/checks/test_drawdown.py`

**Interfaces:**
- Produces: `neighbour_params(strategy: str, params: dict, step: float) -> tuple[list[tuple[str, dict]], list[str]]` returning (variants as (label, full params), skipped labels). Labels look like `"sma_days 160"`.
- Produces: `planned_worst_fall(equity: pd.Series, block_months: int, reshuffles: int, rng: np.random.Generator) -> float | None` (equity indexed by datetime; returns a negative fraction or 0.0; None when there are fewer than 2 × block_months monthly returns).

- [ ] **Step 1: Write the failing tests**

```python
def test_trend_filter_neighbours():
    variants, skipped = neighbour_params("trend_filter", {"sma_days": 200}, 0.2)
    assert variants == [("sma_days 160", {"sma_days": 160}), ("sma_days 240", {"sma_days": 240})] and skipped == []

def test_breakout_neighbours_move_one_setting_at_a_time():
    base = {"entry_days": 55, "exit_days": 20, "atr_days": 20, "atr_mult": 2.0}
    variants, _ = neighbour_params("breakout", base, 0.2)
    assert len(variants) == 8
    assert ("atr_mult 1.6", {**base, "atr_mult": 1.6}) in variants and ("entry_days 66", {**base, "entry_days": 66}) in variants

def test_rounding_back_to_the_original_moves_by_one_and_invalid_is_skipped():
    variants, skipped = neighbour_params("trend_filter", {"sma_days": 2}, 0.2)
    assert [v[1]["sma_days"] for v in variants] == [1, 3]
    variants, skipped = neighbour_params("trend_filter", {"sma_days": 1}, 0.2)
    assert [v[1]["sma_days"] for v in variants] == [2] and skipped == ["sma_days 0 (invalid)"]

def test_planned_fall_is_zero_for_steady_growth():
    eq = pd.Series(1.01 ** np.arange(40), index=pd.date_range("2010-01-31", periods=40, freq="ME"))
    assert planned_worst_fall(eq, 6, 200, np.random.default_rng(7)) == 0.0

def test_planned_fall_equals_the_only_possible_path():
    eq = pd.Series(0.99 ** np.arange(25), index=pd.date_range("2010-01-31", periods=25, freq="ME"))
    assert planned_worst_fall(eq, 6, 200, np.random.default_rng(7)) == pytest.approx(0.99 ** 24 - 1)

def test_planned_fall_needs_enough_months_and_is_repeatable():
    short = pd.Series([1.0, 1.1, 1.0], index=pd.date_range("2010-01-31", periods=3, freq="ME"))
    assert planned_worst_fall(short, 6, 200, np.random.default_rng(7)) is None
    eq = pd.Series(np.cumprod(1 + np.random.default_rng(1).normal(0.01, 0.06, 120)),
                   index=pd.date_range("2010-01-31", periods=120, freq="ME"))
    a = planned_worst_fall(eq, 6, 500, np.random.default_rng(7))
    assert a == planned_worst_fall(eq, 6, 500, np.random.default_rng(7)) and -1 < a < 0
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/checks -q`
Expected: FAIL with `ModuleNotFoundError: lab.checks`.

- [ ] **Step 3: Implement both helpers**

`neighbour_params`: for each setting in the strategy's dataclass fields (order as declared), down = v·(1−step), up = v·(1+step); integers round half up (`math.floor(x + 0.5)`), and if the rounded value equals v use v−1 / v+1; floats round to 6 decimals and print with `:g`. Validate each candidate with `get_strategy`; a `LabError` puts `"<name> <value> (invalid)"` in skipped.
`planned_worst_fall`: month-end values (`resample("ME").last()`), monthly returns; circular block bootstrap with blocks of `block_months` months, each resample as long as the original; worst fall of each path `cumprod(1+r)` including the starting 1.0; return the 5th percentile of the worst falls, clipped to at most 0.0.

- [ ] **Step 4: Run the tests and the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/lab/checks tests/checks
git commit -m "Checks: nearby settings and worst-fall resampling helpers"
```

### Task 3: Random timing (schedules, replay strategy, share rules)

**Files:**
- Create: `src/lab/strategy/schedule.py`, `src/lab/checks/random_timing.py`
- Test: `tests/checks/test_random_timing.py`

**Interfaces:**
- Consumes: `lab.engine.trade.Trade` (entry_date, exit_date); `run_engine`.
- Produces: `ScheduleStrategy(invested_decision_days: frozenset[date])` with `name = "random_schedule"`, `params -> {}`, `warmup_bars -> 1`, `decide` returning `Decision(1.0)` when the last history date is in the set, else `Decision(0.0)`. Not added to the registry.
- Produces: `holding_periods(trades: list[Trade], window_dates: list[date]) -> list[int]` (bars from entry fill to exit fill, at least 1; an "end" exit uses the last window bar).
- Produces: `random_schedules(n_bars: int, periods: list[int], count: int, rng: np.random.Generator) -> list[list[tuple[int, int]]]` (each a sorted list of (entry_bar, exit_bar) with 1 ≤ entry < exit ≤ n_bars − 1 and next entry ≥ previous exit + 1). Raises `ValueError("trades too dense to place at random")` when they cannot fit.
- Produces: `schedule_strategy(schedule: list[tuple[int, int]], window_dates: list[date]) -> ScheduleStrategy` (invested decision days are `window_dates[entry-1 : exit-1]` for each trade).
- Produces: `required_share(base_share: float, variants: int) -> float` and `runs_needed(random_runs: int, required: float) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
def test_share_rules():
    assert required_share(0.95, 1) == pytest.approx(0.95) and required_share(0.95, 5) == pytest.approx(0.99)
    assert runs_needed(1000, 0.95) == 1000 and runs_needed(1000, 0.99) == 2000

def test_schedules_keep_count_and_periods_and_never_overlap():
    rng = np.random.default_rng(7)
    for sched in random_schedules(300, [5, 40, 12, 1], 200, rng):
        assert sorted(b - a for a, b in sched) == [1, 5, 12, 40]
        assert all(1 <= a < b <= 299 for a, b in sched)
        assert all(nxt[0] >= prev[1] + 1 for prev, nxt in zip(sched, sched[1:]))

def test_schedules_are_repeatable_and_vary():
    a = random_schedules(300, [5, 40], 20, np.random.default_rng(7))
    assert a == random_schedules(300, [5, 40], 20, np.random.default_rng(7)) and len({tuple(s) for s in a}) > 1

def test_too_dense_raises():
    with pytest.raises(ValueError, match="too dense"):
        random_schedules(5, [3, 3], 1, np.random.default_rng(7))

def test_replayed_schedule_fills_on_the_planned_bars():
    data = make_synthetic(date(2020, 1, 1), date(2021, 12, 31), seed=3)
    dates = [d.date() for d in data["date"]][250:]
    settings = EngineSettings(1_000_000, 0.0, 0.0, 0.0, CostModel(zero_costs()))
    result = run_engine(data, schedule_strategy([(10, 30), (50, 51)], dates), dates[0], settings)
    assert [(t.entry_date, t.exit_date) for t in result.trades] == [(dates[10], dates[30]), (dates[50], dates[51])]
    assert holding_periods(result.trades, dates) == [20, 1]
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/checks/test_random_timing.py -q`
Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement**

Placement algorithm for `random_schedules` (not determined by the signature): shuffle the periods with `rng.permutation`; slack = (n_bars − 2) − sum(periods) − (len(periods) − 1); if slack < 0 raise the ValueError; split the slack into len(periods) + 1 random non-negative gaps (stars and bars: sorted `rng.choice(slack + k, k, replace=False)`); first entry = 1 + gap₀, each exit = entry + period, each next entry = previous exit + 1 + next gap.

- [ ] **Step 4: Run the tests and the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/lab/strategy/schedule.py src/lab/checks/random_timing.py tests/checks/test_random_timing.py
git commit -m "Checks: random trade schedules replayed through the real engine"
```

### Task 4: The six checks and the check report

**Files:**
- Modify: `src/lab/run.py` (extract `engine_settings`)
- Create: `src/lab/checks/run_checks.py`
- Test: `tests/checks/test_run_checks.py`

**Interfaces:**
- Consumes: Tasks 1–3; `run_backtest(spec, cfg, store, holdout_start)`; `RunOutcome`; `lab.results.report.pct`.
- Produces in `lab.run`: `engine_settings(cfg: LabConfig, inst: InstrumentConfig, costs: CostConfig | None = None) -> EngineSettings` (used by `run_backtest`; `costs` overrides `cfg.costs`).
- Produces in `lab.checks.run_checks`:
  - `CheckResult(number: int, name: str, passed: bool, detail: str)` (frozen).
  - `CheckReport(results: tuple[CheckResult, ...], planned_fall_strategy: float | None, planned_fall_benchmark: float | None, reshuffles: int)` with properties `verdict -> "PASS" | "FAIL"` (PASS only with six results all passed), `failed -> int`, and `to_dict() -> dict` (JSON-ready).
  - `edge(o: RunOutcome) -> float | None` (percentage points).
  - `doubled_costs(c: CostConfig) -> CostConfig` (every numeric field ×2, `verified` kept).
  - `split_halves(dates: list[date]) -> tuple[tuple[date, date], tuple[date, date]]` (equal trading-day counts; the first half gets the smaller one when odd).
  - `other_indexes(cfg: LabConfig, symbol: str) -> list[InstrumentConfig]` (kind "index", not `symbol`, with `test_from`).
  - One function per check, each returning `CheckResult`, named `check_beats_buy_and_hold(main)`, `check_random_timing(main, cfg, store, variants, rng, progress)`, `check_costs_doubled(main, cfg, store, holdout_start)`, `check_nearby_settings(main, cfg, store, holdout_start)`, `check_both_halves(main, cfg, store, holdout_start)`, `check_other_indexes(main, cfg, store, holdout_start)`.
  - `run_checks(main: RunOutcome, cfg: LabConfig, store, holdout_start: date, variants: int, progress: Callable[[str], None] = lambda _: None) -> CheckReport` (rng = `np.random.default_rng(cfg.checks.seed)`).
  - `scorecard_lines(report: CheckReport) -> list[str]` (the check lines, the worst-fall line and `Verdict: FAIL (k of 6 checks failed)` or `Verdict: PASS (all 6 checks passed)`).

Detail wording follows the spec's example: check 1 `"10.2% vs 13.3% a year"`; check 2 `"better than 41% of 1,000 random runs (needs 95%)"` (needs-share printed with up to one decimal, e.g. 99.8%); checks 3–6 edges as `+0.4` / `-3.4` points, nearby settings as `"sma_days 160: -2.9, 240: -3.4 points"` plus `"; starts later: ..."` and `"; skipped: ..."` when any; halves `"first half -1.1, second half -5.0 points"`; other indexes `"edge on 1 of 3 (NSE:NIFTY BANK -2.1, ...)"`, `"no data"` for a missing one, and `"no other index has test_from set in config/lab.toml"` when none.

- [ ] **Step 1: Write the failing tests** (synthetic store from `write_synthetic_store(cfg, store, date(2024, 12, 31))`; test config = repo config with `checks` replaced by `ChecksConfig(random_runs=40, reshuffles=200, base_share=0.5)` and `test_from=date(2017, 1, 2)` on NIFTY BANK and NIFTY NEXT 50; main = `run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)), cfg, store)`)

```python
def test_run_checks_returns_six_numbered_checks_and_is_repeatable(cfg, store, main):
    r1 = run_checks(main, cfg, store, date(2023, 1, 1), variants=1)
    assert [c.number for c in r1.results] == [1, 2, 3, 4, 5, 6] and all(c.detail for c in r1.results)
    assert r1.verdict == ("PASS" if all(c.passed for c in r1.results) else "FAIL")
    assert r1 == run_checks(main, cfg, store, date(2023, 1, 1), variants=1)
    assert json.loads(json.dumps(r1.to_dict()))["results"][0]["name"] == "Beats buy-and-hold"

def test_verdict_needs_all_six():
    ok = tuple(CheckResult(i, "x", True, "d") for i in range(1, 7))
    assert CheckReport(ok, None, None, 0).verdict == "PASS"
    assert CheckReport(ok[:5], None, None, 0).verdict == "FAIL"
    assert CheckReport(ok[:5] + (CheckResult(6, "x", False, "d"),), None, None, 0).failed == 1

def test_doubled_costs_and_halves_and_other_indexes(cfg):
    d = doubled_costs(etf_costs())
    assert d.stamp_duty_buy_rate == 0.0003 and d.dp_charge_per_sell_inr == 30.68 and d.slippage_bps == 10 and d.verified is False
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(5)]
    assert split_halves(days) == ((days[0], days[1]), (days[2], days[4]))
    assert [i.symbol for i in other_indexes(cfg, "NSE:NIFTY 50")] == ["NSE:NIFTY BANK", "NSE:NIFTY NEXT 50"]

def test_random_timing_needs_variants_aware_share(cfg, store, main):
    c = check_random_timing(main, cfg, store, variants=5, rng=np.random.default_rng(7), progress=lambda _: None)
    assert "needs 90%" in c.detail and "200 random runs" in c.detail     # base 0.5, 5 variants -> 0.9 -> 200 runs

def test_no_trades_fails_random_timing(cfg, main):
    empty = dataclasses.replace(main, strategy=dataclasses.replace(main.strategy, trades=[]))
    c = check_random_timing(empty, cfg, None, 1, np.random.default_rng(7), lambda _: None)
    assert not c.passed and "no trades" in c.detail

def test_dense_trades_fail_random_timing_with_message(cfg, store, main, monkeypatch):
    monkeypatch.setattr("lab.checks.run_checks.holding_periods", lambda trades, dates: [len(dates)] * 2)
    c = check_random_timing(main, cfg, store, 1, np.random.default_rng(7), lambda _: None)
    assert not c.passed and "too dense" in c.detail

def test_missing_other_index_data_counts_as_no_edge(cfg, store, main, tmp_path):
    empty_store = Store(tmp_path / "empty"); empty_store.write("NSE:NIFTY 50", store.read("NSE:NIFTY 50"))
    c = check_other_indexes(main, cfg, empty_store, date(2023, 1, 1))
    assert not c.passed and c.detail.count("no data") == 2

def test_short_window_halves_fail_without_crashing(cfg, store):
    short = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic",
                                 start=date(2022, 12, 28), end=date(2022, 12, 30)), cfg, store)   # 3 bars: halves of 1 and 2
    c = check_both_halves(short, cfg, store, date(2023, 1, 1))
    assert not c.passed and "could not run" in c.detail
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/checks/test_run_checks.py -q`
Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement `engine_settings` in `lab.run`, then `lab.checks.run_checks`**

Random timing: window dates = the main strategy's equity dates; periods from `holding_periods`; count = `runs_needed`; call `progress(f"Random timing: {count:,} backtests ...")` once; each schedule runs through `run_engine(store.read(symbol), schedule_strategy(...), main.start, engine_settings(cfg, inst))`; share = fraction of random after-tax final values strictly below the strategy's. Costs doubled: `run_backtest` with `dataclasses.replace(cfg, costs=doubled_costs(cfg.costs))` and the main spec with `start=main.start`. Nearby settings: start = max(main start, the variant's earliest start from the stored data and its `warmup_bars`); note "starts later" when moved. Halves and other indexes call `run_backtest` with explicit start/end; any `LabError` makes that item fail as `could not run: <message>`. Worst fall: `planned_worst_fall` on the main strategy and benchmark equity (`equity` column, indexed by date).

- [ ] **Step 4: Run the tests and the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass, including the existing `tests/test_run.py` after the `engine_settings` extraction.

- [ ] **Step 5: Commit**

```bash
git add src/lab/run.py src/lab/checks/run_checks.py tests/checks/test_run_checks.py
git commit -m "Checks: six robustness checks and the check report"
```

### Task 5: Recording, report page, `lab check` command, README

**Files:**
- Modify: `src/lab/record.py`, `src/lab/results/artifacts.py`, `src/lab/results/report.py`, `src/lab/cli.py`, `README.md`
- Test: `tests/test_record.py`, `tests/test_cli.py`, `tests/results/test_report.py` (or the existing report test file)

**Interfaces:**
- Consumes: Task 4 (`run_checks`, `scorecard_lines`, `CheckReport.to_dict`).
- Produces: `RecordedCheck(recorded: RecordedRun, checks: CheckReport)` and `check_and_record(spec: RunSpec, cfg: LabConfig, paths: ProjectPaths, now: datetime, progress: Callable[[str], None] = lambda _: None) -> RecordedCheck` in `lab.record`; `StoredRun.checks: dict | None = None` (read from `checks.json` when present); a "Robustness checks" section in `build_report` when `checks` is present.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_record.py (project() writes the synthetic store; cfg gets the small ChecksConfig and test_from as in Task 4)
def test_check_and_record_counts_one_try_and_saves_checks(tmp_path):
    paths, cfg = small_project(tmp_path)
    r = check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", start=date(2017, 1, 2)),
                         cfg, paths, datetime(2026, 12, 21, 10))
    assert len(TrialRegister(paths.trials_db).list_runs()) == 1
    saved = json.loads((r.recorded.run_dir / "checks.json").read_text())
    assert saved["verdict"] == r.checks.verdict and len(saved["results"]) == 6
    assert "Robustness checks" in r.recorded.report_path.read_text()

def test_check_refuses_to_open_the_holdout(tmp_path):
    paths, cfg = small_project(tmp_path)
    with pytest.raises(LabError, match="hold-out"):
        check_and_record(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic", unlock_holdout=True,
                                 unlock_reason="checking everything"), cfg, paths, datetime(2026, 12, 21, 10))

# tests/test_cli.py (project fixture; append "[checks]\nrandom_runs = 40\nreshuffles = 200\nbase_share = 0.5\n"
# and test_from lines for NIFTY BANK and NIFTY NEXT 50 to the copied config first)
def test_check_command_prints_a_scorecard(project_with_checks):
    r = R.invoke(app, ["check", "trend_filter", "--synthetic", "--start", "2017-01-02"])
    assert r.exit_code == 0, r.output
    assert "Checks for trend_filter" in r.output and "Verdict: " in r.output and "Report: " in r.output
    assert sum(line.lstrip()[:1] in "123456" and ("PASS" in line or "FAIL" in line) for line in r.output.splitlines()) == 6
    assert "--unlock-holdout" not in R.invoke(app, ["check", "--help"]).output
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_record.py tests/test_cli.py -q`
Expected: the new tests FAIL (`ImportError` / `No such command 'check'`).

- [ ] **Step 3: Implement**

`check_and_record`: refuse `unlock_holdout` with `LabError("lab check never opens the hold-out ...")`; `rec = run_and_record(...)`; `run_checks(rec.outcome, cfg, Store(paths.candles_dir(spec.data_source)), rec.outcome.holdout_start, rec.variants, progress)`; write `checks.json` (`to_dict()` plus `"verdict"`); rebuild `report.html` with `build_report(load_run(rec.run_dir))`. CLI `check`: same options as `backtest` minus the hold-out ones; prints `Run <id>`, the synthetic/unverified banners, `Running about N backtests; this can take a few minutes.` (N = random runs + about 12), the header `Checks for <strategy> (<k=v, ...>) on <symbol>, <start> to <end>`, `scorecard_lines`, the existing `variants_line`, and `Report: <path>`; exit code 0 whatever the verdict. Report section: a table of number, check, PASS/FAIL, detail, then the worst-fall line and the verdict. README: what each check means in plain words, the `[checks]` keys and defaults, and the `test_from` lines to add by hand (NIFTY 50 2005-01-03, NIFTY BANK 2011-01-03, NIFTY NEXT 50 1998-01-01, NIFTY200MOMENTM30 2006-02-01).

- [ ] **Step 4: Run the full suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/lab/record.py src/lab/results/artifacts.py src/lab/results/report.py src/lab/cli.py README.md tests
git commit -m "lab check: record, report section and command"
```

## Final checks

- Run `lab check trend_filter --synthetic --start 2005-01-03` with the default `[checks]` values in a temporary copy of the project and note the wall time. Expected: finishes, prints six lines and a verdict, under 5 minutes here.
- Run `.venv/bin/python -m pytest -q`. Expected: all pass.
