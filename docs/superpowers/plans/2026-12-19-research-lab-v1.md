# Algo Trading Research Lab v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A command-line research lab that downloads Zerodha daily candles, backtests long-or-cash index strategies honestly, compares every run with buy-and-hold after costs and estimated tax, and records every try.

**Architecture:** One Python package `lab` in four layers: `data` (Kite download, Parquet store, synthetic prices, validation), `strategy` (one interface plus two fixed strategies), `engine` (day loop, fills, stops, costs) and `results` (tax, metrics, trial register, artifacts, HTML report), with `run.py` tying them together and `cli.py` on top. Every rate and date comes from `config/lab.toml`. All tests run offline on hand-built or synthetic candles; Kite is only ever reached through `KiteSource`.

**Tech Stack:** Python 3.12, pandas, numpy, pyarrow, DuckDB, typer, plotly, kiteconnect, pytest.

**Spec:** `docs/2026-12-19-research-lab-design.md` (approved 19 Dec 2026; also the Claude Doc "Algo trading research lab — design (v1)").

## Global Constraints

- `requires-python = ">=3.12"`; runtime dependencies are only `pandas>=2.2`, `numpy>=1.26`, `pyarrow>=15`, `duckdb>=1.0`, `typer>=0.12`, `plotly>=5.20`, `kiteconnect>=5.0`; dev adds `pytest>=8`.
- No order placement anywhere. The only Kite calls are `login_url`, `generate_session`, `instruments` and `historical_data`.
- No scraping and no network access other than Kite Connect.
- Secrets come only from the environment variables `KITE_API_KEY` and `KITE_API_SECRET`. The access token is cached in `~/.lab/kite_session.json` (overridable with `LAB_SESSION_FILE`) with file mode `0o600`. Keys and tokens are never printed or logged.
- Every rate, date and amount comes from `config/lab.toml`; no module hard-codes one. Defaults: capital ₹10,00,000, hold-out start 2023-01-01.
- Decisions are made at a bar's close and fill at the next bar's open. A stop is active from the fill bar onwards. An open at or below the stop exits at the open (`stop_gap`); a low at or below the stop exits at the stop (`stop`).
- Exposure is only `0.0` (all cash) or `1.0` (fully invested) in v1. Units are fractional.
- Candle frames have exactly the columns `date, open, high, low, close, volume`. `date` is a tz-naive `datetime64[ns]` at midnight holding the IST trading date. Prices are `float64`; volume is `int64` (0 for indices). Rows are sorted ascending with unique dates.
- Real and synthetic data live in separate folders: `data/kite/` and `data/synthetic/`. Run artifacts go in `runs/`. Both `data/` and `runs/` are git-ignored.
- Every user-facing failure raises `lab.errors.LabError` with a message that says what to do next. The CLI prints it as `Error: <message>` and exits 1, with no traceback.

## Review Focus

1. **Kite re-adjusts past prices after a corporate action** (for example an ETF split). An incremental update must notice the mismatch in its overlap window and re-download the whole series, not splice adjusted and unadjusted prices together. Pinned by `test_readjusted_history_triggers_full_redownload` (Task 5).
2. **Kite timestamps are IST midnight and tz-aware.** Converting through UTC moves every candle to the previous day. Pinned by `test_ist_midnight_becomes_same_calendar_date` (Task 4).
3. **The session expires part-way through a multi-chunk download.** Chunks already fetched stay saved, the error says to run `lab login`, and the next update resumes. Pinned by `test_session_expiry_keeps_saved_chunks_and_resume_continues` (Task 5).
4. **A run with zero trades, or a window shorter than the warm-up.** Metrics show "no trades" (`None`), not NaN or ZeroDivisionError. A too-short window raises an error naming the earliest allowed start. Pinned by `test_zero_trades_give_none_not_nan` (Task 9) and `test_start_before_warmup_names_earliest_start` / `test_falling_market_runs_with_zero_trades` (Task 10).
5. **A symbol that was never downloaded, or synthetic data mistaken for real.** The error names the command that fetches the data, synthetic runs carry a banner, and the trial register records the data source. Pinned by `test_missing_symbol_tells_which_command` (Task 10) and `test_synthetic_banner_only_for_synthetic_data` (Task 12).

---

## File structure

```
algo-lab/
  pyproject.toml  README.md  .gitignore
  config/lab.toml                      all rates, dates, instruments
  src/lab/
    errors.py                          LabError, SourceError, TransientSourceError, SessionExpiredError
    config.py                          LabConfig and its parts, load_config
    paths.py                           ProjectPaths
    data/candles.py                    CANDLE_COLUMNS, empty_candles, check_candles
    data/store.py                      Store (Parquet per symbol, read through DuckDB)
    data/synthetic.py                  make_synthetic, write_synthetic_store
    data/validate.py                   Issue, validate, validate_store
    data/kite_session.py               parse_request_token, save_session, load_session, login
    data/kite_source.py                HistoricalSource, KiteSource, make_kite_client
    data/downloader.py                 RateLimiter, chunk_ranges, update_symbol, update_all
    strategy/base.py                   Portfolio, Decision, Strategy protocol
    strategy/trend_filter.py  strategy/breakout.py  strategy/buy_and_hold.py  strategy/registry.py
    engine/trade.py                    Trade
    engine/costs.py                    CostBreakdown, CostModel
    engine/risk.py                     check_exposure
    engine/backtest.py                 EngineSettings, EngineResult, run_engine
    results/tax.py                     financial_year, TaxEstimate, estimate_tax
    results/metrics.py                 Metrics, compute_metrics
    holdout.py                         holdout_window
    run.py                             RunSpec, RunOutcome, run_backtest
    results/trials.py                  TrialRecord, TrialRow, TrialRegister, variant_key, code_version, new_run_id
    results/artifacts.py               trial_record_from, save_run, StoredRun, load_run
    results/report.py                  EXPLANATIONS, build_report
    cli.py                             typer app `lab`
  tests/helpers.py                     candles(), FakeSource, etf_costs(), zero_costs(), CONFIG
  tests/...                            one test module per source module
```

---

### Task 1: Project skeleton and configuration

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `config/lab.toml`, `src/lab/__init__.py`, `src/lab/errors.py`, `src/lab/config.py`, `src/lab/paths.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `LabError(Exception)`; `SourceError(LabError)`; `TransientSourceError(SourceError)`; `SessionExpiredError(SourceError)`.
  - Frozen dataclasses:
    - `RunConfig(capital_inr: float, cash_rate_annual: float, holdout_start: date, min_unlock_reason_chars: int)`
    - `DataConfig(history_start: date, max_days_per_request: int, requests_per_second: float, overlap_days: int, readjust_tolerance: float, jump_threshold: float, max_gap_weekdays: int, reference_symbol: str)`
    - `CostConfig(verified: bool, brokerage_per_order_inr, stt_buy_rate, stt_sell_rate, exchange_txn_rate, sebi_fee_rate, stamp_duty_buy_rate, gst_rate, dp_charge_per_sell_inr, slippage_bps)`; every field except `verified` is a float.
    - `TaxConfig(verified: bool, stcg_rate, ltcg_rate, ltcg_exemption_inr_per_fy, cess_rate, long_term_after_days: int)`
    - `InstrumentConfig(symbol: str, kind: Literal["index", "etf"], expense_drag_annual: float, dividend_yield_annual: float)`
    - `LabConfig(run, data, costs, tax, instruments: tuple[InstrumentConfig, ...], source_path: Path, sha256: str)` with `.instrument(symbol) -> InstrumentConfig`.
  - `load_config(path: Path) -> LabConfig`.
  - `ProjectPaths(root: Path)` with:
    - `.config_file` → `root/config/lab.toml`
    - `.candles_dir(source: Literal["kite", "synthetic"])` → `root/data/<source>`
    - `.runs_dir` → `root/runs`
    - `.trials_db` → `root/runs/trials.sqlite`
    - `.session_file` → `$LAB_SESSION_FILE`, or `~/.lab/kite_session.json` when that is unset

- [ ] **Step 1: Create the skeleton.** `git init -b main` (set a local git identity if none is configured). In `pyproject.toml`, use the setuptools `src` layout, the dependencies from Global Constraints, the dev extra `[project.optional-dependencies] dev = ["pytest>=8"]`, the script `lab = "lab.cli:app"` and `[tool.pytest.ini_options] testpaths = ["tests"]`. `.gitignore` ignores `.venv/ data/ runs/ __pycache__/ *.egg-info/ .pytest_cache/`.

- [ ] **Step 2: Write `config/lab.toml` with these exact values.** Comments in the file mark which numbers are approximate and must be verified before the first real run.

```toml
[run]
capital_inr = 1000000
cash_rate_annual = 0.065            # liquid-fund stand-in, approximate
holdout_start = 2023-01-01
min_unlock_reason_chars = 10

[data]
history_start = 1995-01-01
max_days_per_request = 2000
requests_per_second = 3
overlap_days = 30
readjust_tolerance = 0.005
jump_threshold = 0.08
max_gap_weekdays = 4
reference_symbol = "NSE:NIFTY 50"

[costs]                             # Zerodha, ETF delivery (index backtests are charged as the ETF)
verified = false
brokerage_per_order_inr = 0.0
stt_buy_rate = 0.0
stt_sell_rate = 0.00001             # 0.001% sell side, Zerodha support "STT on ETFs"
exchange_txn_rate = 0.0000322       # NSE 0.00322%, zerodha.com/charges
sebi_fee_rate = 0.000001            # Rs 10 per crore
stamp_duty_buy_rate = 0.00015
gst_rate = 0.18                     # on brokerage + exchange + SEBI fee
dp_charge_per_sell_inr = 15.34
slippage_bps = 5

[tax]
verified = false
stcg_rate = 0.20
ltcg_rate = 0.125
ltcg_exemption_inr_per_fy = 125000
cess_rate = 0.04
long_term_after_days = 365

[[instruments]]
symbol = "NSE:NIFTY 50"
kind = "index"
expense_drag_annual = 0.0004        # approximate Nifty ETF expense ratio
dividend_yield_annual = 0.013       # approximate

[[instruments]]
symbol = "NSE:NIFTYBEES"
kind = "etf"
expense_drag_annual = 0.0           # ETF price is already net of expenses
dividend_yield_annual = 0.0

[[instruments]]
symbol = "NSE:NIFTY BANK"
kind = "index"
expense_drag_annual = 0.0015        # approximate
dividend_yield_annual = 0.008       # approximate

[[instruments]]
symbol = "NSE:NIFTY NEXT 50"
kind = "index"
expense_drag_annual = 0.0015        # approximate
dividend_yield_annual = 0.012       # approximate
```

- [ ] **Step 3: Write the failing tests**

```python
# tests/test_config.py
from datetime import date
from pathlib import Path
import pytest
from lab.config import load_config
from lab.errors import LabError
from lab.paths import ProjectPaths

CONFIG = Path(__file__).parents[1] / "config" / "lab.toml"

def test_default_config_loads_pinned_values():
    cfg = load_config(CONFIG)
    assert cfg.run.capital_inr == 1_000_000
    assert cfg.run.holdout_start == date(2023, 1, 1)
    assert cfg.data.max_days_per_request == 2000
    assert cfg.data.requests_per_second == 3
    assert cfg.costs.stt_sell_rate == 0.00001
    assert cfg.costs.verified is False
    assert cfg.tax.ltcg_exemption_inr_per_fy == 125_000
    assert [i.symbol for i in cfg.instruments] == [
        "NSE:NIFTY 50", "NSE:NIFTYBEES", "NSE:NIFTY BANK", "NSE:NIFTY NEXT 50"]
    assert len(cfg.sha256) == 64

def test_instrument_lookup_lists_known_symbols_on_miss():
    cfg = load_config(CONFIG)
    assert cfg.instrument("NSE:NIFTYBEES").kind == "etf"
    with pytest.raises(LabError, match="NSE:NIFTY 50"):
        cfg.instrument("NSE:RELIANCE")

def test_missing_key_is_named(tmp_path):
    p = tmp_path / "lab.toml"
    p.write_text(CONFIG.read_text().replace("capital_inr = 1000000\n", ""))
    with pytest.raises(LabError, match=r"run\.capital_inr"):
        load_config(p)

def test_missing_file_is_named(tmp_path):
    with pytest.raises(LabError, match="lab.toml"):
        load_config(tmp_path / "lab.toml")

def test_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_SESSION_FILE", str(tmp_path / "s.json"))
    p = ProjectPaths(tmp_path)
    assert p.candles_dir("synthetic") == tmp_path / "data" / "synthetic"
    assert p.trials_db == tmp_path / "runs" / "trials.sqlite"
    assert p.session_file == tmp_path / "s.json"
```

- [ ] **Step 4: Create the venv and run the tests to verify they fail.** Run `python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]" && .venv/bin/pytest tests/test_config.py -v`. Expected: FAIL with `ModuleNotFoundError: lab.config`.

- [ ] **Step 5: Implement `errors.py`, `config.py` and `paths.py`.** `load_config` reads the file with `tomllib`. Missing keys raise `LabError("config: missing run.capital_inr in <path>")` (dotted key name). `sha256` is the hex digest of the file bytes.

- [ ] **Step 6: Run the tests.** `.venv/bin/pytest -v`. Expected: 5 passed.

- [ ] **Step 7: Commit.** `git add -A && git commit -m "Project skeleton and configuration"`

---

### Task 2: Candle schema, store and synthetic prices

**Files:**
- Create: `src/lab/data/__init__.py`, `src/lab/data/candles.py`, `src/lab/data/store.py`, `src/lab/data/synthetic.py`, `tests/helpers.py`
- Test: `tests/data/test_candles.py`, `tests/data/test_store.py`, `tests/data/test_synthetic.py`

**Interfaces:**
- Consumes: `LabError`, `LabConfig` (Task 1).
- Produces:
  - `CANDLE_COLUMNS = ["date", "open", "high", "low", "close", "volume"]`
  - `empty_candles() -> pd.DataFrame`
  - `check_candles(df) -> pd.DataFrame`: returns a normalised copy (column order, dtypes, sorted). Raises `LabError` on a missing column ("missing column"), a duplicate date ("duplicate date") or a NaN price ("missing values").
  - `Store(root: Path)` with:
    - `.path_for(symbol) -> Path`: `root/<slug>.parquet`, where the slug is lower case with runs of other characters turned into `_`, so `"NSE:NIFTY 50"` becomes `nse_nifty_50`
    - `.read(symbol, start: date | None = None, end: date | None = None) -> DataFrame` (inclusive bounds, read through DuckDB, then passed through `check_candles` so `date` is `datetime64[ns]` again; returns `empty_candles()` if the file is absent)
    - `.write(symbol, df) -> None` (runs `check_candles`, replaces the whole file atomically via a temp file and `os.replace`)
    - `.last_date(symbol) -> date | None`
  - `make_synthetic(start: date, end: date, seed: int, start_price: float = 10_000.0, annual_drift: float = 0.10, annual_vol: float = 0.18, gap_prob: float = 0.01, gap_size: float = 0.04, volume: bool = False) -> DataFrame`
  - `write_synthetic_store(cfg: LabConfig, store: Store, end: date) -> list[str]`
  - `tests/helpers.py`:
    - `CONFIG` (path to `config/lab.toml`)
    - `candles(rows: list[tuple[str, float, float, float, float]], volume: int = 0) -> DataFrame`, where each row is `(date, open, high, low, close)`

- [ ] **Step 1: Write the failing tests**

```python
# tests/data/test_candles.py
import pandas as pd, pytest
from lab.data.candles import check_candles, CANDLE_COLUMNS
from lab.errors import LabError
from tests.helpers import candles

def test_check_orders_columns_and_sorts():
    df = candles([("2024-01-02", 1, 2, 0.5, 1.5), ("2024-01-01", 1, 2, 0.5, 1.2)])[::-1].iloc[:, ::-1]
    out = check_candles(df)
    assert list(out.columns) == CANDLE_COLUMNS
    assert out["date"].is_monotonic_increasing and out["volume"].dtype == "int64"

def test_duplicate_dates_rejected():
    with pytest.raises(LabError, match="duplicate date"):
        check_candles(candles([("2024-01-01", 1, 2, 0.5, 1), ("2024-01-01", 1, 2, 0.5, 1)]))

def test_nan_price_rejected():
    df = candles([("2024-01-01", 1, 2, 0.5, 1)]); df.loc[0, "close"] = float("nan")
    with pytest.raises(LabError, match="missing values"):
        check_candles(df)
```

```python
# tests/data/test_store.py
from datetime import date
import pandas as pd
from lab.data.store import Store
from lab.data.candles import check_candles
from tests.helpers import candles

DF = candles([("2024-01-01", 1, 2, 0.5, 1.5), ("2024-01-02", 1.5, 2, 1, 1.8)])

def test_round_trip_uses_slug(tmp_path):
    s = Store(tmp_path); s.write("NSE:NIFTY 50", DF)
    assert (tmp_path / "nse_nifty_50.parquet").exists()
    pd.testing.assert_frame_equal(s.read("NSE:NIFTY 50"), check_candles(DF))

def test_read_bounds_are_inclusive(tmp_path):
    s = Store(tmp_path); s.write("X", DF)
    assert len(s.read("X", start=date(2024, 1, 2))) == 1
    assert len(s.read("X", end=date(2024, 1, 1))) == 1

def test_absent_symbol_is_empty(tmp_path):
    s = Store(tmp_path)
    assert s.read("NSE:NIFTYBEES").empty and s.last_date("NSE:NIFTYBEES") is None

def test_write_leaves_no_temp_file_and_sets_last_date(tmp_path):
    s = Store(tmp_path); s.write("X", DF)
    assert [p.name for p in tmp_path.iterdir()] == ["x.parquet"]
    assert s.last_date("X") == date(2024, 1, 2)
```

```python
# tests/data/test_synthetic.py
from datetime import date
import pandas as pd
from lab.config import load_config
from lab.data.candles import check_candles
from lab.data.store import Store
from lab.data.synthetic import make_synthetic, write_synthetic_store
from tests.helpers import CONFIG

def test_deterministic_weekday_series_with_consistent_ohlc():
    a = make_synthetic(date(2020, 1, 1), date(2020, 12, 31), seed=7)
    assert a.equals(make_synthetic(date(2020, 1, 1), date(2020, 12, 31), seed=7))
    assert not a.equals(make_synthetic(date(2020, 1, 1), date(2020, 12, 31), seed=8))
    assert (a["date"].dt.dayofweek < 5).all() and len(a) == 262
    assert (a["low"] <= a[["open", "close"]].min(axis=1)).all()
    assert (a["high"] >= a[["open", "close"]].max(axis=1)).all()
    assert a["open"].iloc[0] == 10_000.0 and (a["volume"] == 0).all()
    check_candles(a)

def test_store_gets_every_configured_symbol_and_etf_has_volume(tmp_path):
    cfg = load_config(CONFIG); s = Store(tmp_path)
    assert write_synthetic_store(cfg, s, end=date(2024, 12, 31)) == [i.symbol for i in cfg.instruments]
    assert (s.read("NSE:NIFTYBEES")["volume"] > 0).all()
    assert s.read("NSE:NIFTY 50")["date"].iloc[0] == pd.Timestamp("1995-01-02")
```


- [ ] **Step 2: Run the tests to verify they fail.** `.venv/bin/pytest tests/data -v`. Expected: FAIL on import.

- [ ] **Step 3: Implement `candles.py`, `store.py`, `synthetic.py` and `tests/helpers.py`.**
  - `make_synthetic` draws daily log-returns from `N(drift/252, vol/√252)` with `numpy.random.default_rng(seed)`. With probability `gap_prob` the open jumps by ±`gap_size` from the previous close; otherwise it moves a small normal amount. High and low extend beyond `max/min(open, close)` by a non-negative random amount. Volume, when `volume=True`, is a random positive integer.
  - `write_synthetic_store` uses:
    - `seed = int(sha256(symbol.encode()).hexdigest()[:8], 16)`
    - `start = cfg.data.history_start`
    - `start_price = 100.0` for an ETF, otherwise `10_000.0`
    - `volume = (kind == "etf")`

- [ ] **Step 4: Run the tests.** `.venv/bin/pytest tests/data -v`. Expected: all pass.

- [ ] **Step 5: Commit.** `git commit -am "Candle store and synthetic prices"` (use `git add -A` first so new files are included).

---

### Task 3: Data validation

**Files:**
- Create: `src/lab/data/validate.py`
- Test: `tests/data/test_validate.py`

**Interfaces:**
- Consumes: `Store`, `LabConfig`, `make_synthetic`, `write_synthetic_store` (Tasks 1–2).
- Produces:
  - `Issue(kind: Literal["bad_ohlc", "jump", "zero_volume", "missing_day", "long_gap"], date: date, detail: str)`, a frozen dataclass.
  - `validate(df, *, has_volume: bool, jump_threshold: float, reference: DataFrame | None, max_gap_weekdays: int) -> list[Issue]`, with the issues sorted by date, then by the kind order in the `Literal`.
  - `validate_store(cfg: LabConfig, store: Store) -> dict[str, list[Issue]]`. The reference series is the stored `cfg.data.reference_symbol`, and is `None` when checking the reference itself. `has_volume` is true when `kind == "etf"`. Symbols with no stored data are skipped.
- Rules:
  - `bad_ohlc`: any price ≤ 0, or `low > min(open, close)`, or `high < max(open, close)`.
  - `jump`: `abs(open / previous close - 1) > jump_threshold`.
  - `zero_volume`: only checked when `has_volume` is true.
  - `missing_day`: a reference date between this series' first and last date that the series lacks.
  - `long_gap`: only when `reference is None`; raised when `numpy.busday_count(prev + 1 day, cur) > max_gap_weekdays`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/data/test_validate.py
from datetime import date
from lab.data.validate import validate, validate_store
from lab.data.store import Store
from lab.data.synthetic import write_synthetic_store
from lab.config import load_config
from tests.helpers import candles, CONFIG

def kinds(issues): return [(i.kind, i.date) for i in issues]
ARGS = dict(has_volume=False, jump_threshold=0.08, reference=None, max_gap_weekdays=4)

def test_bad_ohlc_and_nonpositive_prices():
    df = candles([("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 100, 106, 105, 100),
                  ("2024-01-03", 0.0, 101, 0.0, 100)])
    assert kinds(validate(df, **ARGS)) == [("bad_ohlc", date(2024, 1, 2)), ("bad_ohlc", date(2024, 1, 3)),
                                          ("jump", date(2024, 1, 3))]

def test_overnight_jump_threshold():
    df = candles([("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 109, 110, 108, 109),
                  ("2024-01-03", 116, 117, 115, 116)])
    assert kinds(validate(df, **ARGS)) == [("jump", date(2024, 1, 2))]   # +9% flagged, +6.4% not

def test_zero_volume_only_when_series_has_volume():
    df = candles([("2024-01-01", 100, 101, 99, 100)], volume=0)
    assert validate(df, **ARGS) == []
    assert kinds(validate(df, **{**ARGS, "has_volume": True})) == [("zero_volume", date(2024, 1, 1))]

def test_missing_day_against_reference_within_series_range():
    ref = candles([(d, 1, 1, 1, 1) for d in ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]])
    df = candles([(d, 1, 1, 1, 1) for d in ["2024-01-02", "2024-01-04"]])
    assert kinds(validate(df, **{**ARGS, "reference": ref})) == [("missing_day", date(2024, 1, 3))]

def test_long_gap_without_reference():
    df = candles([("2024-01-01", 1, 1, 1, 1), ("2024-01-15", 1, 1, 1, 1),   # 9 weekdays missing
                  ("2024-01-19", 1, 1, 1, 1), ("2024-01-22", 1, 1, 1, 1)])  # Fri -> Mon is fine
    assert kinds(validate(df, **ARGS)) == [("long_gap", date(2024, 1, 15))]

def test_validate_store_covers_every_stored_symbol(tmp_path):
    cfg = load_config(CONFIG); s = Store(tmp_path)
    write_synthetic_store(cfg, s, end=date(2001, 12, 31))
    out = validate_store(cfg, s)
    assert set(out) == {i.symbol for i in cfg.instruments}
    assert not [i for i in out["NSE:NIFTYBEES"] if i.kind in ("zero_volume", "missing_day")]
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/data/test_validate.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `validate.py`** to the rules above.
- [ ] **Step 4: Run them.** Expected: 6 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Data validation"`

---

### Task 4: Kite session and historical source

**Files:**
- Create: `src/lab/data/kite_session.py`, `src/lab/data/kite_source.py`
- Test: `tests/data/test_kite_session.py`, `tests/data/test_kite_source.py`

**Interfaces:**
- Consumes: errors (Task 1), `check_candles` and `empty_candles` (Task 2).
- Produces:
  - `IST = ZoneInfo("Asia/Kolkata")`
  - `parse_request_token(redirect_url: str) -> str`: accepts the full redirect URL or a bare token, and raises `LabError` when the URL has no token.
  - `save_session(path, access_token, now: datetime) -> None`: writes JSON `{"access_token", "saved_at"}`, creates the parent folder and sets mode `0o600`.
  - `load_session(path, now) -> str | None`: the token is valid until the first 06:00 IST strictly after `saved_at`.
  - `login(client, api_secret, redirect_url, path, now) -> str`: calls `client.generate_session(token, api_secret=api_secret)["access_token"]` and saves it.
  - `class HistoricalSource(Protocol): def fetch(self, symbol: str, start: date, end: date) -> DataFrame`
  - `KiteSource(client)` with:
    - `.resolve_token(symbol) -> int`: splits `"EXCHANGE:TRADINGSYMBOL"` and looks it up in `client.instruments(exchange)`, cached per exchange. An unknown symbol raises `LabError`.
    - `.fetch(symbol, start, end)`: calls `client.historical_data(token, start, end, "day")`.
  - `make_kite_client(env: Mapping[str, str], session_path: Path, now: datetime) -> KiteConnect`: raises `LabError` naming `KITE_API_KEY` if it is missing, or saying "run `lab login`" if there is no valid session.
- Error mapping inside `fetch`:
  - `kiteconnect.exceptions.TokenException` → `SessionExpiredError("Kite session expired or missing: run `lab login`")`
  - `NetworkException`, `DataException`, `requests.exceptions.ConnectionError` and `Timeout` → `TransientSourceError`
  - Anything else propagates.

- [ ] **Step 1: Write the failing tests**

```python
# tests/data/test_kite_session.py
from datetime import datetime
import json, stat, pytest
from lab.data.kite_session import IST, parse_request_token, save_session, load_session, login
from lab.errors import LabError

def at(d, h, m=0): return datetime(2024, 1, d, h, m, tzinfo=IST)

def test_parse_request_token():
    url = "https://127.0.0.1/?action=login&type=login&status=success&request_token=abc123"
    assert parse_request_token(url) == "abc123"
    assert parse_request_token("abc123") == "abc123"
    with pytest.raises(LabError):
        parse_request_token("https://127.0.0.1/?status=success")

def test_token_valid_until_next_6am_ist(tmp_path):
    p = tmp_path / "s.json"; save_session(p, "tok", at(2, 9))
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert load_session(p, at(3, 5, 59)) == "tok"
    assert load_session(p, at(3, 6)) is None
    save_session(p, "tok", at(2, 3))
    assert load_session(p, at(2, 6)) is None
    assert load_session(tmp_path / "none.json", at(2, 9)) is None

def test_login_saves_access_token(tmp_path):
    class Client:
        def generate_session(self, token, api_secret): return {"access_token": f"{token}-{api_secret}"}
    assert login(Client(), "sec", "x?request_token=rt", tmp_path / "s.json", at(2, 9)) == "rt-sec"
    assert json.loads((tmp_path / "s.json").read_text())["access_token"] == "rt-sec"
```

```python
# tests/data/test_kite_source.py
from datetime import date, datetime
import pandas as pd, pytest
from kiteconnect import exceptions as kx
from lab.data.kite_source import KiteSource, make_kite_client
from lab.data.kite_session import IST
from lab.errors import LabError, SessionExpiredError, TransientSourceError

class FakeClient:
    def __init__(self, rows=(), exc=None): self.rows, self.exc, self.calls = list(rows), exc, []
    def instruments(self, exchange):
        return [{"instrument_token": 256265, "tradingsymbol": "NIFTY 50", "exchange": "NSE"},
                {"instrument_token": 2707457, "tradingsymbol": "NIFTYBEES", "exchange": "NSE"}]
    def historical_data(self, token, from_date, to_date, interval, **kw):
        self.calls.append((token, from_date, to_date, interval))
        if self.exc: raise self.exc
        return self.rows

ROW = {"date": datetime(2024, 1, 2, 0, 0, tzinfo=IST), "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 0}

def test_ist_midnight_becomes_same_calendar_date():
    c = FakeClient([ROW]); df = KiteSource(c).fetch("NSE:NIFTY 50", date(2024, 1, 1), date(2024, 1, 5))
    assert df["date"].iloc[0] == pd.Timestamp("2024-01-02")
    assert c.calls == [(256265, date(2024, 1, 1), date(2024, 1, 5), "day")]

def test_empty_response_and_unknown_symbol():
    assert KiteSource(FakeClient()).fetch("NSE:NIFTYBEES", date(2024, 1, 1), date(2024, 1, 5)).empty
    with pytest.raises(LabError, match="NSE:RELIANCE"):
        KiteSource(FakeClient()).fetch("NSE:RELIANCE", date(2024, 1, 1), date(2024, 1, 5))

@pytest.mark.parametrize("exc,expected", [(kx.TokenException("x"), SessionExpiredError),
                                          (kx.NetworkException("x"), TransientSourceError)])
def test_kite_errors_are_translated(exc, expected):
    with pytest.raises(expected):
        KiteSource(FakeClient(exc=exc)).fetch("NSE:NIFTY 50", date(2024, 1, 1), date(2024, 1, 5))

def test_make_client_needs_key_and_session(tmp_path):
    now = datetime(2024, 1, 2, 9, tzinfo=IST)
    with pytest.raises(LabError, match="KITE_API_KEY"):
        make_kite_client({}, tmp_path / "s.json", now)
    with pytest.raises(LabError, match="lab login"):
        make_kite_client({"KITE_API_KEY": "k"}, tmp_path / "s.json", now)
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/data/test_kite_session.py tests/data/test_kite_source.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement both modules.** Convert dates with `pd.to_datetime(...).dt.tz_convert(IST).dt.tz_localize(None).dt.normalize()`. Never go through UTC.
- [ ] **Step 4: Run them.** Expected: all pass.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Kite session and historical source"`

---

### Task 5: Downloader

**Files:**
- Create: `src/lab/data/downloader.py`; extend `tests/helpers.py` with `FakeSource`
- Test: `tests/data/test_downloader.py`

**Interfaces:**
- Consumes: `HistoricalSource`, the error types, `Store`, `DataConfig`, `make_synthetic` (Tasks 1–4).
- Produces:
  - `RateLimiter(per_second: float, clock=time.monotonic, sleep=time.sleep)` with `.wait()`. It sleeps only enough to keep calls at least `1/per_second` seconds apart.
  - `chunk_ranges(start, end, max_days) -> list[tuple[date, date]]`: inclusive ranges of at most `max_days` calendar days.
  - `UpdateResult(symbol, rows_added: int, first: date | None, last: date | None, readjusted: bool)`
  - `update_symbol(source, store, symbol, *, history_start, today, data_cfg, limiter, sleep=time.sleep) -> UpdateResult`
  - `update_all(source, store, cfg, today, limiter, symbols: list[str] | None = None) -> list[UpdateResult]`
  - `tests/helpers.FakeSource(series: DataFrame, fail_on_call: dict[int, Exception] | None = None)` with `.calls: list[tuple[date, date]]`. It returns the rows of `series` within the inclusive range, and raises the mapped exception on that 1-based call number.
- Behaviour of `update_symbol`:
  1. The fetch starts at `history_start` when nothing is stored. Otherwise it starts at `last_date - overlap_days` days.
  2. Each chunk does `limiter.wait()`, then `fetch`. A `TransientSourceError` is retried up to 3 attempts in total, with `sleep(1.0)` and then `sleep(2.0)`; after the third failure it re-raises.
  3. On the first chunk of an incremental update, closes on shared dates are compared. If any `abs(new/old - 1) > readjust_tolerance`, the stored series is discarded and the download restarts from `history_start`, with `readjusted=True`.
  4. Fetched rows replace stored rows on the same date. The merged series is written after every chunk.
  5. A `SessionExpiredError` propagates after earlier chunks have been saved.

- [ ] **Step 1: Write the failing tests**

```python
# tests/data/test_downloader.py
from datetime import date
import pytest
from lab.config import load_config
from lab.data.downloader import RateLimiter, chunk_ranges, update_symbol
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.errors import SessionExpiredError, TransientSourceError
from tests.helpers import CONFIG, FakeSource

CFG = load_config(CONFIG).data
SERIES = make_synthetic(date(2000, 1, 1), date(2010, 12, 31), seed=1)
NOOP = RateLimiter(1e9, sleep=lambda s: None)

def run(src, store, today=date(2010, 12, 31), sleeps=None):
    return update_symbol(src, store, "X", history_start=date(2000, 1, 1), today=today, data_cfg=CFG,
                         limiter=NOOP, sleep=(sleeps.append if sleeps is not None else lambda s: None))

def test_chunk_ranges():
    assert chunk_ranges(date(2000, 1, 1), date(2010, 12, 31), 2000) == [
        (date(2000, 1, 1), date(2005, 6, 22)), (date(2005, 6, 23), date(2010, 12, 13)),
        (date(2010, 12, 14), date(2010, 12, 31))]

def test_fresh_download_stores_full_series_in_chunks(tmp_path):
    src, s = FakeSource(SERIES), Store(tmp_path)
    r = run(src, s)
    assert len(src.calls) == 3 and r.rows_added == len(SERIES) and not r.readjusted
    assert s.read("X").equals(SERIES)

def test_incremental_update_overlaps_and_adds_new_rows(tmp_path):
    s = Store(tmp_path); s.write("X", SERIES[SERIES["date"] <= "2010-06-30"])
    src = FakeSource(SERIES); r = run(src, s)
    assert src.calls[0][0] == date(2010, 5, 31)            # 2010-06-30 minus 30 days
    assert s.read("X").equals(SERIES) and r.rows_added == (SERIES["date"] > "2010-06-30").sum()

def test_readjusted_history_triggers_full_redownload(tmp_path):
    s = Store(tmp_path); old = SERIES[SERIES["date"] <= "2010-06-30"].copy()
    old[["open", "high", "low", "close"]] *= 1.1               # as stored before a split adjustment
    s.write("X", old)
    src = FakeSource(SERIES); r = run(src, s)
    assert r.readjusted and src.calls[1][0] == date(2000, 1, 1)
    assert s.read("X").equals(SERIES)

def test_session_expiry_keeps_saved_chunks_and_resume_continues(tmp_path):
    s = Store(tmp_path)
    with pytest.raises(SessionExpiredError):
        run(FakeSource(SERIES, fail_on_call={2: SessionExpiredError("run `lab login`")}), s)
    assert s.last_date("X") <= date(2005, 6, 22)
    run(FakeSource(SERIES), s)
    assert s.read("X").equals(SERIES)

def test_transient_errors_retry_with_backoff_then_give_up(tmp_path):
    sleeps = []
    run(FakeSource(SERIES, fail_on_call={1: TransientSourceError("net")}), Store(tmp_path / "a"), sleeps=sleeps)
    assert sleeps == [1.0] and Store(tmp_path / "a").read("X").equals(SERIES)
    boom = {1: TransientSourceError("net"), 2: TransientSourceError("net"), 3: TransientSourceError("net")}
    with pytest.raises(TransientSourceError):
        run(FakeSource(SERIES, fail_on_call=boom), Store(tmp_path / "b"))

def test_rate_limiter_spaces_calls():
    t, slept = [0.0], []
    def sleep(x): slept.append(x); t[0] += x
    lim = RateLimiter(3, clock=lambda: t[0], sleep=sleep)
    lim.wait(); lim.wait(); lim.wait()
    assert slept == pytest.approx([1 / 3, 1 / 3])
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/data/test_downloader.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `downloader.py` and `FakeSource`** following the behaviour above.
- [ ] **Step 4: Run them.** Expected: 7 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Chunked, resumable Kite downloader"`

---

### Task 6: Trades, costs and tax estimate

**Files:**
- Create: `src/lab/engine/__init__.py`, `src/lab/engine/trade.py`, `src/lab/engine/costs.py`, `src/lab/results/__init__.py`, `src/lab/results/tax.py`; extend `tests/helpers.py` with `etf_costs()` and `zero_costs()`
- Test: `tests/engine/test_costs.py`, `tests/results/test_tax.py`

**Interfaces:**
- Consumes: `CostConfig`, `TaxConfig` (Task 1).
- Produces:
  - `Trade`, a frozen dataclass:
    - fields: `entry_date, entry_price, entry_units, buy_costs, exit_date, exit_price, exit_units, sell_costs, slippage, exit_reason: Literal["signal", "stop", "stop_gap", "end"]`
    - properties: `cost_basis = entry_price*entry_units + buy_costs`; `proceeds = exit_price*exit_units - sell_costs`; `pnl = proceeds - cost_basis`; `holding_days = (exit_date - entry_date).days`
  - `CostBreakdown(brokerage, stt, exchange, sebi, stamp, gst, dp)` with a `.total` property.
  - `CostModel(cfg: CostConfig)` with:
    - `.buy(value) -> CostBreakdown`
    - `.sell(value) -> CostBreakdown`, where the DP charge applies only when `value > 0`
    - `.buy_fill(price) = price*(1 + bps/1e4)`
    - `.sell_fill(price) = price*(1 - bps/1e4)`
    - GST is `gst_rate * (brokerage + exchange + sebi)`.
  - `financial_year(d: date) -> str`, for example `"FY2024-25"` covering April to March.
  - `TaxEstimate(total: float, by_fy: dict[str, float])`
  - `estimate_tax(trades: Sequence[Trade], cfg: TaxConfig) -> TaxEstimate`
  - `tests/helpers`:
    - `etf_costs()` returns the `[costs]` values from Task 1.
    - `zero_costs()` returns every rate at 0 and `slippage_bps=0`.
- Tax rule:
  - Gains are grouped by the exit date's financial year, processed in order.
  - A gain is long term when `holding_days > long_term_after_days`.
  - Within a year, a short-term loss first offsets a long-term gain.
  - Carried short-term losses then offset short-term gains, then long-term gains.
  - Carried long-term losses offset long-term gains only.
  - Any remaining negative amounts carry forward. The 8-year limit is not modelled; record that in a docstring.
  - Tax for the year is `(st*stcg_rate + max(0, lt - exemption)*ltcg_rate) * (1 + cess_rate)`.
  - Years with trades but no tax appear in `by_fy` as `0.0`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/engine/test_costs.py
from datetime import date
from pytest import approx
from lab.engine.costs import CostModel
from lab.engine.trade import Trade
from tests.helpers import etf_costs

def test_etf_delivery_buy_costs_on_ten_lakh():
    b = CostModel(etf_costs()).buy(1_000_000)
    assert (b.stt, b.dp) == (0, 0)
    assert (b.exchange, b.sebi, b.stamp, b.gst) == (approx(32.2), approx(1.0), approx(150.0), approx(5.976))
    assert b.total == approx(189.176)

def test_etf_delivery_sell_costs_on_ten_lakh():
    s = CostModel(etf_costs()).sell(1_000_000)
    assert (s.stt, s.stamp, s.dp) == (approx(10.0), 0, approx(15.34))
    assert s.total == approx(64.516)
    assert CostModel(etf_costs()).sell(0).total == 0

def test_slippage_moves_fills_against_us():
    m = CostModel(etf_costs())
    assert m.buy_fill(102) == approx(102.051) and m.sell_fill(100) == approx(99.95)

def test_trade_pnl():
    t = Trade(date(2024, 1, 2), 100, 10, 1, date(2024, 3, 1), 110, 9.9, 2, 0, "signal")
    assert (t.cost_basis, t.proceeds, t.pnl, t.holding_days) == (1001, approx(1087), approx(86), 59)
```

```python
# tests/results/test_tax.py
from datetime import date, timedelta
from pytest import approx
from lab.config import load_config
from lab.engine.trade import Trade
from lab.results.tax import estimate_tax, financial_year
from tests.helpers import CONFIG

TAX = load_config(CONFIG).tax
def gain(entry: date, held: int, amount: float):
    return Trade(entry, 100, 1, 0, entry + timedelta(days=held), 100 + amount, 1, 0, 0, "signal")

def test_financial_year():
    assert financial_year(date(2024, 3, 31)) == "FY2023-24" and financial_year(date(2024, 4, 1)) == "FY2024-25"

def test_long_term_gain_above_exemption():
    t = estimate_tax([gain(date(2023, 5, 1), 400, 300_000)], TAX)   # exits 2024-06-04
    assert t.total == approx(22_750) and t.by_fy == {"FY2024-25": approx(22_750)}

def test_short_term_gains_net_within_year():
    t = estimate_tax([gain(date(2024, 5, 1), 30, 50_000), gain(date(2024, 6, 3), 30, -20_000)], TAX)
    assert t.total == approx(6_240)

def test_held_exactly_365_days_is_short_term():
    assert estimate_tax([gain(date(2023, 6, 1), 365, 10_000)], TAX).total == approx(2_080)

def test_short_term_loss_carries_forward_against_long_term_gain():
    t = estimate_tax([gain(date(2023, 6, 1), 61, -40_000),            # exits 2023-08-01, FY2023-24
                      gain(date(2023, 6, 1), 459, 200_000)], TAX)    # exits 2024-09-02, long term
    assert t.by_fy == {"FY2023-24": 0.0, "FY2024-25": approx(4_550)} and t.total == approx(4_550)

def test_no_trades_no_tax():
    assert estimate_tax([], TAX).total == 0 and estimate_tax([], TAX).by_fy == {}
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/engine/test_costs.py tests/results/test_tax.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `trade.py`, `costs.py`, `tax.py` and the two helper configs.**
- [ ] **Step 4: Run them.** Expected: 10 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Trades, Indian delivery costs and tax estimate"`

---

### Task 7: Strategy interface and the two fixed strategies

**Files:**
- Create: `src/lab/strategy/__init__.py`, `base.py`, `trend_filter.py`, `breakout.py`, `buy_and_hold.py`, `registry.py`
- Test: `tests/strategy/test_strategies.py`

**Interfaces:**
- Consumes: `LabError` (Task 1), `tests.helpers.candles` (Task 2).
- Produces:
  - `Portfolio(cash: float, units: float, entry_price: float | None, entry_date: date | None)`, frozen.
  - `Decision(target_exposure: float, stop_distance: float | None = None)`, frozen. `stop_distance` is in price units below the fill price and is used only when opening a position.
  - `Strategy` protocol:
    - `name: ClassVar[str]`
    - `params -> dict[str, int | float]`
    - `warmup_bars -> int`
    - `decide(history: DataFrame, portfolio: Portfolio) -> Decision`, where `history` holds every bar up to and including today
  - `TrendFilter(sma_days: int = 200)`, name `"trend_filter"`:
    - `warmup_bars = sma_days`
    - returns `1.0` when today's close is strictly above the mean of the last `sma_days` closes including today, otherwise `0.0`
  - `Breakout(entry_days: int = 55, exit_days: int = 20, atr_days: int = 20, atr_mult: float = 2.0)`, name `"breakout"`, with `warmup_bars = max(entry_days, exit_days, atr_days) + 1`:
    - **Flat:** if the close is strictly above the max of the previous `entry_days` closes, returns `Decision(1.0, atr_mult * ATR)`, where ATR is the simple mean of the last `atr_days` true ranges. Otherwise returns `Decision(0.0)`.
    - **Holding:** if the close is strictly below the min of the previous `exit_days` closes, returns `Decision(0.0)`. Otherwise returns `Decision(1.0)`.
    - True range is `max(h - l, |h - prev_c|, |l - prev_c|)`; on the first bar it is `h - l`.
  - `BuyAndHold()`, name `"buy_and_hold"`, with `warmup_bars = 1`; it always returns `Decision(1.0)`. It is used for the benchmark and is not in the registry.
  - `get_strategy(name: str, params: Mapping[str, str | int | float]) -> Strategy`:
    - `STRATEGIES = {"breakout": Breakout, "trend_filter": TrendFilter}`
    - values are cast to the type of the field's default
    - an unknown name raises `LabError` listing `breakout, trend_filter`
    - an unknown parameter raises `LabError` listing the valid ones

- [ ] **Step 1: Write the failing tests**

```python
# tests/strategy/test_strategies.py
import pandas as pd
import pytest
from pytest import approx
from lab.strategy.base import Decision, Portfolio
from lab.strategy.breakout import Breakout
from lab.strategy.trend_filter import TrendFilter
from lab.strategy.registry import get_strategy
from lab.errors import LabError
from tests.helpers import candles

FLAT = Portfolio(1000, 0, None, None)
HOLD = Portfolio(0, 5, 100, None)
def ohlc(rows):   # rows of (open, high, low, close) on consecutive days
    return candles([(str(d.date()), *r) for d, r in zip(pd.date_range("2020-01-01", periods=len(rows)), rows)])
def series(closes): return ohlc([(c, c, c, c) for c in closes])

def test_trend_filter_above_below_and_equal():
    tf = TrendFilter()
    assert (tf.warmup_bars, tf.params) == (200, {"sma_days": 200})
    assert tf.decide(series(range(1, 201)), FLAT) == Decision(1.0)
    assert tf.decide(series([*range(1, 200), 50]), FLAT) == Decision(0.0)
    assert tf.decide(series([100] * 200), FLAT) == Decision(0.0)

def breakout_history(last_close):
    return ohlc([(100, 101, 99, 100)] * 55 + [(100, 102, 99, last_close)])

def test_breakout_entry_sets_two_atr_stop():
    b = Breakout()
    assert b.warmup_bars == 56
    d = b.decide(breakout_history(101), FLAT)
    assert d.target_exposure == 1.0 and d.stop_distance == approx(4.1)   # ATR20 = (19*2 + 3)/20
    assert b.decide(breakout_history(100), FLAT) == Decision(0.0)

def test_breakout_exit_on_new_20_day_low_while_holding():
    b = Breakout()
    assert b.decide(breakout_history(99), HOLD) == Decision(0.0)
    assert b.decide(breakout_history(100), HOLD) == Decision(1.0)

def test_registry_casts_and_rejects():
    assert get_strategy("trend_filter", {"sma_days": "150"}) == TrendFilter(sma_days=150)
    assert get_strategy("breakout", {"atr_mult": "2.5"}).atr_mult == 2.5
    with pytest.raises(LabError, match="breakout, trend_filter"):
        get_strategy("macd", {})
    with pytest.raises(LabError, match="sma_days"):
        get_strategy("trend_filter", {"window": "10"})
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/strategy -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement the five modules.** Each strategy is a `@dataclass(frozen=True)` whose fields are its parameters, so `params` is `dataclasses.asdict(self)`.
- [ ] **Step 4: Run them.** Expected: 4 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Strategy interface, trend filter and breakout"`

---

### Task 8: Backtest engine

**Files:**
- Create: `src/lab/engine/risk.py`, `src/lab/engine/backtest.py`
- Test: `tests/engine/test_backtest.py`

**Interfaces:**
- Consumes: `Strategy`, `Portfolio`, `Decision` (Task 7); `CostModel`, `Trade` (Task 6); `candles`, `etf_costs`, `zero_costs` helpers.
- Produces:
  - `check_exposure(x: float) -> float`: raises `LabError("exposure must be 0 or 1 in version 1 ...")` for any other value.
  - `EngineSettings(capital, cash_rate_annual, expense_drag_annual, dividend_yield_annual, costs: CostModel)`, frozen.
  - `EngineResult`, frozen, with:
    - `equity: DataFrame` with columns `date, cash, units, close, equity`, one row per bar from `start`, marked to market
    - `trades: list[Trade]`, including a hypothetical `"end"` exit at the last close (`sell_fill(close)` plus sell costs) when a position is still open
    - `final_value: float`: cash after that exit, before tax
    - `costs_paid: float`, `slippage_paid: float`, `dividends: float`
  - `run_engine(candles, strategy, start: date, settings) -> EngineResult`
- Order of work on each bar `t` from `start`, with `days` = calendar days since the previous bar (no accruals on the start bar):
  1. `cash *= (1 + cash_rate)**(days/365)`.
  2. If holding: `cash += units * prev_close * dividend_yield * days/365`, added to `dividends`.
  3. If holding: `units *= (1 - expense_drag)**(days/365)`.
  4. Execute the pending decision at today's open:
     - **Buy all:** fill at `buy_fill(open)`; `value = cash - buy(cash).total`; `units = value/fill`; `cash -= value + buy(value).total`. Set the stop to `fill - stop_distance` if one was given.
     - **Sell all:** fill at `sell_fill(open)`, exit reason `"signal"`.
     - Holding with target 1, or flat with target 0: do nothing.
  5. If holding with a stop:
     - `open <= stop` → exit at `sell_fill(open)`, reason `"stop_gap"`
     - else `low <= stop` → exit at `sell_fill(stop)`, reason `"stop"`
  6. Record the equity row.
  7. If `t` is not the last bar, call `strategy.decide(candles.iloc[:t+1], Portfolio(...))` and pass the result through `check_exposure`.
- Slippage paid is `|fill - reference price| * units`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/engine/test_backtest.py
from dataclasses import dataclass, field
from datetime import date
from typing import ClassVar
import pandas as pd
import pytest
from pytest import approx
from lab.engine.backtest import EngineSettings, run_engine
from lab.engine.costs import CostModel
from lab.errors import LabError
from lab.strategy.base import Decision
from tests.helpers import candles, etf_costs, zero_costs

BARS = [("2024-01-01", 100, 101, 99, 100), ("2024-01-02", 102, 104, 101, 103),
        ("2024-01-03", 105, 106, 104, 105), ("2024-01-04", 104, 105, 95, 96),
        ("2024-01-05", 97, 98, 96, 97)]
D1, D2, D3, D4, D5 = (date(2024, 1, d) for d in range(1, 6))

@dataclass
class Scripted:
    plan: dict = field(default_factory=dict)          # date -> Decision
    default: Decision = Decision(0.0)
    name: ClassVar[str] = "scripted"
    warmup_bars: int = 1
    params: dict = field(default_factory=dict)
    seen: list = field(default_factory=list)
    def decide(self, history, portfolio):
        today = history["date"].iloc[-1].date(); self.seen.append((len(history), today))
        return self.plan.get(today, self.default)

def settings(capital=1000, costs=None, cash=0.0, drag=0.0, div=0.0):
    return EngineSettings(capital, cash, drag, div, CostModel(costs or zero_costs()))

def go(strat, bars=BARS, start=D1, **kw): return run_engine(candles(bars), strat, start, settings(**kw))

def test_decision_at_close_fills_next_open_and_open_position_ends_at_last_close():
    r = go(Scripted(default=Decision(1.0)))
    t = r.trades[0]
    assert (t.entry_date, t.entry_price, t.exit_reason, t.exit_price) == (D2, 102, "end", 97)
    assert r.final_value == approx(1000 / 102 * 97)

def test_sell_signal_exits_at_next_open():
    r = go(Scripted({D1: Decision(1.0), D2: Decision(1.0)}))
    assert (r.trades[0].exit_date, r.trades[0].exit_price, r.trades[0].exit_reason) == (D4, 104, "signal")

def test_stop_hit_intraday_exits_at_stop():
    r = go(Scripted({D1: Decision(1.0, 5.0)}, default=Decision(1.0)))
    assert (r.trades[0].exit_date, r.trades[0].exit_price, r.trades[0].exit_reason) == (D4, 97, "stop")

def test_gap_through_stop_exits_at_open():
    bars = BARS[:3] + [("2024-01-04", 94, 96, 93, 95), BARS[4]]
    r = go(Scripted({D1: Decision(1.0, 5.0)}, default=Decision(1.0)), bars=bars)
    assert (r.trades[0].exit_price, r.trades[0].exit_reason) == (94, "stop_gap")

def test_stop_is_active_on_the_fill_day():
    r = go(Scripted({D1: Decision(1.0, 1.0)}))
    assert (r.trades[0].entry_date, r.trades[0].exit_date, r.trades[0].exit_price) == (D2, D2, 101)

def test_cash_earns_interest_by_calendar_days():
    assert go(Scripted(), cash=0.10).final_value == approx(1000 * 1.1 ** (4 / 365))

def test_costs_and_slippage_on_entry():
    r = go(Scripted({D1: Decision(1.0)}), capital=1_000_000, costs=etf_costs())
    t = r.trades[0]
    assert t.entry_price == approx(102.051) and t.entry_units == approx(9797.1683178)
    assert t.buy_costs == approx(189.1402124)

def test_dividends_and_expense_drag_while_held():
    r = go(Scripted(default=Decision(1.0)), drag=0.0365, div=0.0365)
    assert r.dividends == approx(0.29800956) and r.final_value == approx(950.98781512)

def test_strategy_never_sees_future_bars():
    s = Scripted(default=Decision(1.0)); r1 = go(s)
    assert s.seen == [(1, D1), (2, D2), (3, D3), (4, D4)]
    changed = BARS[:3] + [("2024-01-04", 50, 51, 49, 50), ("2024-01-05", 60, 61, 59, 60)]
    r2 = go(Scripted(default=Decision(1.0)), bars=changed)
    assert r1.equity.iloc[:3].equals(r2.equity.iloc[:3])

def test_trading_starts_at_start_but_history_is_complete():
    s = Scripted(default=Decision(1.0)); r = go(s, start=D3)
    assert s.seen[0] == (3, D3) and r.equity["date"].iloc[0] == pd.Timestamp(D3)
    assert r.trades[0].entry_date == D4

def test_only_zero_or_full_exposure():
    with pytest.raises(LabError, match="exposure"):
        go(Scripted(default=Decision(0.5)))
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/engine/test_backtest.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `risk.py` and `backtest.py`** in the order of work above. The loop is a plain Python loop over `itertuples`; this is fast enough for about 8,000 daily bars.
- [ ] **Step 4: Run them.** Expected: 11 passed. Then run `.venv/bin/pytest`; the whole suite passes.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Backtest engine with next-open fills, stops and accruals"`

---

### Task 9: Metrics

**Files:**
- Create: `src/lab/results/metrics.py`
- Test: `tests/results/test_metrics.py`

**Interfaces:**
- Consumes: `EngineResult`, `Trade` (Tasks 6 and 8), `TaxEstimate` (Task 6).
- Produces:
  - `Metrics`, a frozen dataclass:
    - window and values: `start: date`, `end: date`, `initial: float`, `final_pre_tax: float`, `tax: float`, `final_after_tax: float`
    - returns and risk: `total_return_after_tax: float`, `cagr_after_tax: float | None`, `max_drawdown: float`, `worst_month: float | None`, `losing_months_share: float | None`, `volatility_annual: float | None`, `time_in_market: float`
    - trade statistics: `trades: int`, `win_rate`, `avg_win`, `avg_loss`, `expectancy` (each `float | None`), `largest_losses: tuple[float, ...]`
    - money paid and received: `costs_paid: float`, `slippage_paid: float`, `dividends: float`
    - `yearly_returns: dict[int, float]`
  - `compute_metrics(result: EngineResult, capital: float, tax: TaxEstimate) -> Metrics`
- Definitions:
  - `final_pre_tax = result.final_value`; `final_after_tax = final_pre_tax - tax.total`
  - `cagr_after_tax = (final_after_tax/capital) ** (365.25/days) - 1`, where `days` is the calendar span of the equity dates; it is `None` when `days == 0`
  - Monthly returns are the `pct_change` of month-end equity; the first month-end has no return. With fewer than 2 month-ends, the monthly fields are `None`.
  - Yearly returns use year-end equity, with the first year measured from the first equity value.
  - Volatility is the standard deviation of daily log returns × √252; it is `None` with fewer than 2 rows.
  - Trade statistics use `Trade.pnl`. A pnl > 0 is a win and < 0 is a loss. `largest_losses` holds up to 3, most negative first. With no trades the four statistics are `None` and `largest_losses == ()`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/results/test_metrics.py
from datetime import date
import pandas as pd
from pytest import approx
from lab.engine.backtest import EngineResult
from lab.engine.trade import Trade
from lab.results.metrics import compute_metrics
from lab.results.tax import TaxEstimate

def result(dates, equity, units=None, trades=(), final=None):
    df = pd.DataFrame({"date": pd.to_datetime(dates), "cash": 0.0, "units": units or [0.0] * len(dates),
                       "close": 1.0, "equity": equity})
    return EngineResult(df, list(trades), final if final is not None else equity[-1], 0.0, 0.0, 0.0)
def pnl_trade(p): return Trade(date(2024, 1, 2), 100, 1, 0, date(2024, 1, 9), 100 + p, 1, 0, 0, "signal")
NO_TAX = TaxEstimate(0.0, {})

def test_drawdown_return_and_time_in_market():
    m = compute_metrics(result(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"], [100, 110, 99, 120],
                               units=[0, 1, 1, 0]), 100, NO_TAX)
    assert m.max_drawdown == approx(-0.1) and m.total_return_after_tax == approx(0.2)
    assert m.time_in_market == 0.5

def test_cagr_after_tax_over_two_years():
    m = compute_metrics(result(["2022-01-01", "2024-01-01"], [100, 131]), 100, TaxEstimate(10.0, {}))
    assert m.final_after_tax == 121 and m.cagr_after_tax == approx(0.1000718, rel=1e-6)

def test_monthly_and_yearly_returns():
    m = compute_metrics(result(["2024-01-31", "2024-02-29", "2024-03-29"], [100, 90, 99]), 100, NO_TAX)
    assert m.worst_month == approx(-0.1) and m.losing_months_share == 0.5
    y = compute_metrics(result(["2023-06-30", "2023-12-29", "2024-12-31"], [100, 110, 99]), 100, NO_TAX)
    assert y.yearly_returns == {2023: approx(0.10), 2024: approx(-0.10)}

def test_trade_statistics():
    m = compute_metrics(result(["2024-01-01", "2024-01-10"], [100, 160],
                               trades=[pnl_trade(p) for p in (100, -50, 30, -20)]), 100, NO_TAX)
    assert (m.trades, m.win_rate, m.avg_win, m.avg_loss, m.expectancy) == (4, 0.5, 65, -35, 15)
    assert m.largest_losses == (-50, -20)

def test_zero_trades_give_none_not_nan():
    m = compute_metrics(result(["2024-01-01"], [100]), 100, NO_TAX)
    assert (m.trades, m.win_rate, m.avg_win, m.avg_loss, m.expectancy) == (0, None, None, None, None)
    assert m.largest_losses == () and m.volatility_annual is None and m.worst_month is None
    assert m.cagr_after_tax is None
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/results/test_metrics.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `compute_metrics`** to the definitions above.
- [ ] **Step 4: Run them.** Expected: 5 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Run metrics"`

---

### Task 10: Hold-out lock and run orchestration

**Files:**
- Create: `src/lab/holdout.py`, `src/lab/run.py`
- Test: `tests/test_holdout.py`, `tests/test_run.py`

**Interfaces:**
- Consumes: `LabConfig` (Task 1), `Store`, `make_synthetic` (Task 2), `get_strategy`, `BuyAndHold` (Task 7), `CostModel` (Task 6), `run_engine` and `EngineSettings` (Task 8), `estimate_tax` (Task 6), `compute_metrics` (Task 9).
- Produces:
  - `holdout_window(candles, *, holdout_start, start, end, unlock: bool, reason: str | None, min_reason_chars: int) -> DataFrame`:
    - Always keeps rows with `date <= end` when `end` is given.
    - When locked, also keeps only `date < holdout_start`. It raises `LabError` containing "hold-out" if `end >= holdout_start` or `start >= holdout_start`.
    - When unlocked, it raises `LabError` containing "reason" if `len((reason or "").strip()) < min_reason_chars`.
  - `RunSpec(strategy: str, params: dict, symbol: str, data_source: Literal["kite", "synthetic"], start: date | None = None, end: date | None = None, unlock_holdout: bool = False, unlock_reason: str | None = None)`, frozen.
  - `RunOutcome(spec, strategy_name, strategy_params: dict, start: date, end: date, strategy: EngineResult, benchmark: EngineResult, strategy_metrics: Metrics, benchmark_metrics: Metrics, dividend_method: str)`, frozen. `strategy_params` holds the resolved parameters, defaults included.
  - `run_backtest(spec, cfg, store) -> RunOutcome`. It works through these steps in order:
    1. Load the series. If it is empty, raise `LabError` naming the symbol and the command to run: `lab data synthetic` for synthetic data, `lab data update` for Kite.
    2. Apply `holdout_window`.
    3. Work out the earliest start, which is the date of the bar at index `warmup_bars - 1`. A start of `None` becomes the earliest start. A start before it raises `LabError("Earliest start for <name> on <symbol> is <YYYY-MM-DD> (needs <n> bars of history)")`.
    4. Check the window has at least 2 bars, or raise `LabError` containing "fewer than 2".
    5. Run the strategy and `BuyAndHold()` with the same candles, start and `EngineSettings`, built from `cfg.run` and the instrument's expense drag and dividend yield.
    6. Estimate tax for each set of trades, then compute metrics.
  - `dividend_method` is `"Estimated dividends of 1.30% a year added to strategy and benchmark while invested (not a total-return series)"`, using the instrument's yield to two decimals. When the yield is 0 it is `"No dividend adjustment (ETF price series)"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_holdout.py
from datetime import date
import pandas as pd
import pytest
from lab.holdout import holdout_window
from lab.errors import LabError
from tests.helpers import candles

DF = candles([(d, 1, 1, 1, 1) for d in ["2022-12-29", "2022-12-30", "2023-01-02", "2023-01-03"]])
LOCK = dict(holdout_start=date(2023, 1, 1), start=None, end=None, unlock=False, reason=None, min_reason_chars=10)

def test_locked_cuts_before_holdout():
    assert holdout_window(DF, **LOCK)["date"].max() == pd.Timestamp("2022-12-30")

@pytest.mark.parametrize("kw", [{"end": date(2023, 6, 30)}, {"start": date(2023, 1, 2)}])
def test_locked_refuses_windows_touching_holdout(kw):
    with pytest.raises(LabError, match="hold-out"):
        holdout_window(DF, **{**LOCK, **kw})

def test_unlock_needs_a_real_reason():
    with pytest.raises(LabError, match="reason"):
        holdout_window(DF, **{**LOCK, "unlock": True, "reason": "  test  "})
    out = holdout_window(DF, **{**LOCK, "unlock": True, "reason": "final check of trend filter"})
    assert out["date"].max() == pd.Timestamp("2023-01-03")

def test_end_cuts_inclusively():
    assert holdout_window(DF, **{**LOCK, "end": date(2022, 12, 29)})["date"].max() == pd.Timestamp("2022-12-29")
```

```python
# tests/test_run.py
from datetime import date
import pandas as pd, pytest
from pytest import approx
from lab.config import load_config
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.errors import LabError
from lab.run import RunSpec, run_backtest
from tests.helpers import CONFIG, candles

CFG = load_config(CONFIG)
N50 = "NSE:NIFTY 50"

@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path); s.write(N50, make_synthetic(date(2015, 1, 1), date(2024, 12, 31), seed=3)); return s

def spec(**kw): return RunSpec(**{"strategy": "trend_filter", "params": {}, "symbol": N50, "data_source": "synthetic", **kw})

def test_default_window_is_warmup_to_day_before_holdout(store):
    o = run_backtest(spec(), CFG, store)
    data = store.read(N50)
    assert o.start == data["date"].iloc[199].date() and o.end == date(2022, 12, 30)
    assert o.strategy.equity["date"].equals(o.benchmark.equity["date"])
    assert o.benchmark.trades[0].entry_date == data["date"].iloc[200].date()
    assert o.strategy_params == {"sma_days": 200}

def test_start_before_warmup_names_earliest_start(store):
    earliest = store.read(N50)["date"].iloc[199].date().isoformat()
    with pytest.raises(LabError, match=earliest):
        run_backtest(spec(start=date(2015, 1, 1)), CFG, store)

def test_window_too_short(store):
    first = store.read(N50)["date"].iloc[199].date()
    with pytest.raises(LabError, match="fewer than 2"):
        run_backtest(spec(start=first, end=first), CFG, store)

def test_missing_symbol_tells_which_command(tmp_path):
    with pytest.raises(LabError, match="lab data synthetic"):
        run_backtest(spec(), CFG, Store(tmp_path))
    with pytest.raises(LabError, match="lab data update"):
        run_backtest(spec(data_source="kite"), CFG, Store(tmp_path))

def test_tax_and_dividend_method(store):
    o = run_backtest(spec(), CFG, store)
    m = o.strategy_metrics
    assert m.final_after_tax == approx(o.strategy.final_value - m.tax)
    assert "1.30% a year" in o.dividend_method

def test_falling_market_runs_with_zero_trades(tmp_path):
    s = Store(tmp_path)
    s.write(N50, candles([(str(d.date()), 1000 - i, 1001 - i, 999 - i, 1000 - i)
                          for i, d in enumerate(pd.bdate_range("2020-01-01", periods=260))]))
    o = run_backtest(spec(), CFG, s)
    assert o.strategy_metrics.trades == 0 and o.strategy_metrics.win_rate is None
```


- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/test_holdout.py tests/test_run.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `holdout.py` and `run.py`.**
- [ ] **Step 4: Run them.** Expected: 11 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Hold-out lock and run orchestration"`

---

### Task 11: Trial register and run artifacts

**Files:**
- Create: `src/lab/results/trials.py`, `src/lab/results/artifacts.py`
- Test: `tests/results/test_trials.py`, `tests/results/test_artifacts.py`

**Interfaces:**
- Consumes: `RunOutcome`, `RunSpec`, `run_backtest` (Task 10), `LabConfig` (Task 1).
- Produces:
  - `variant_key(strategy: str, params: Mapping) -> str`: `f"{strategy}:{sha256(json.dumps(params, sort_keys=True)).hexdigest()[:12]}"`
  - `code_version(repo_root: Path) -> str`: `git rev-parse --short HEAD`, with `-dirty` appended if `git status --porcelain` is non-empty, or `"unknown"` outside a git repository.
  - `new_run_id(now: datetime, strategy: str, params: Mapping, runs_root: Path) -> str`: `f"{now:%Y%m%d-%H%M%S}-{strategy}-{sha6}"`, where `sha6` is the first 6 hex characters of the variant hash. If that folder already exists, `-2`, `-3`, … is appended.
  - `TrialRecord`, a frozen dataclass with `run_id, created_at: datetime, strategy, params: dict, symbol, data_source, data_start: date, data_end: date, code_version, holdout_unlocked: bool, unlock_reason: str | None, config_sha256, metrics: dict, report_path: str`.
  - `TrialRow`: the same fields plus `variant_key`, as read back.
  - `TrialRegister(db_path: Path)`:
    - creates the SQLite table `runs` on first use; one column per `TrialRecord` field plus `variant_key`, with JSON stored as text
    - `.record(rec) -> None`
    - `.count_variants(strategy) -> int`: distinct `variant_key`
    - `.count_runs(strategy) -> int`
    - `.count_unlocks(strategy) -> int`
    - `.list_runs(strategy: str | None = None, limit: int = 50) -> list[TrialRow]`, newest first
  - `trial_record_from(outcome, run_id, created_at, code_version, config_sha256, report_path) -> TrialRecord`, where `metrics` is the strategy metrics as JSON-safe values (dates as ISO strings).
  - `save_run(outcome, run_id, runs_root, *, variants_tried, runs_total, unlocks, code_version, cfg) -> Path`. It writes `runs/<run_id>/` with:
    - `result.json`: run id, spec, strategy name and params, window, both metrics, `dividend_method`, data source, `costs_verified`, `tax_verified`, capital, the counts, code version, config sha256 and hold-out unlock and reason
    - `equity.parquet`: columns `date, strategy, benchmark, strategy_units`
    - `strategy_trades.parquet` and `benchmark_trades.parquet`: one row per `Trade`, its fields plus `pnl`
  - `StoredRun(run_dir: Path, meta: dict, equity: DataFrame, strategy_trades: DataFrame, benchmark_trades: DataFrame)`
  - `load_run(run_dir) -> StoredRun`: raises `LabError` naming the run id if the folder is missing.

- [ ] **Step 1: Write the failing tests**

```python
# tests/results/test_trials.py
from datetime import date, datetime
from lab.results.trials import TrialRecord, TrialRegister, code_version, new_run_id, variant_key

def rec(run_id, params, unlocked=False, created=datetime(2026, 12, 19, 10, 15)):
    return TrialRecord(run_id, created, "trend_filter", params, "NSE:NIFTY 50", "synthetic", date(2015, 1, 1),
                       date(2022, 12, 30), "abc1234", unlocked, "final hold-out check" if unlocked else None,
                       "f" * 64, {"cagr_after_tax": 0.08}, f"runs/{run_id}/report.html")

def test_variant_key_ignores_key_order():
    assert variant_key("t", {"a": 1, "b": 2}) == variant_key("t", {"b": 2, "a": 1}) != variant_key("t", {"a": 2, "b": 2})

def test_counts_variants_runs_and_unlocks(tmp_path):
    reg = TrialRegister(tmp_path / "trials.sqlite")
    reg.record(rec("r1", {"sma_days": 200})); reg.record(rec("r2", {"sma_days": 200}))
    assert (reg.count_variants("trend_filter"), reg.count_runs("trend_filter")) == (1, 2)
    reg.record(rec("r3", {"sma_days": 150}, unlocked=True, created=datetime(2026, 12, 19, 11)))
    assert reg.count_variants("trend_filter") == 2 and reg.count_unlocks("trend_filter") == 1
    rows = reg.list_runs()
    assert rows[0].run_id == "r3" and rows[0].unlock_reason == "final hold-out check"

def test_run_id_format_and_collision(tmp_path):
    rid = new_run_id(datetime(2026, 12, 19, 10, 15), "trend_filter", {"sma_days": 200}, tmp_path)
    assert rid.startswith("20261219-101500-trend_filter-") and len(rid.rsplit("-", 1)[1]) == 6
    (tmp_path / rid).mkdir()
    assert new_run_id(datetime(2026, 12, 19, 10, 15), "trend_filter", {"sma_days": 200}, tmp_path) == rid + "-2"

def test_code_version_outside_git(tmp_path):
    assert code_version(tmp_path) == "unknown"
```

```python
# tests/results/test_artifacts.py
from datetime import date, datetime
import pytest
from lab.config import load_config
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.errors import LabError
from lab.results.artifacts import load_run, save_run, trial_record_from
from lab.run import RunSpec, run_backtest
from tests.helpers import CONFIG

def test_save_and_load_round_trip(tmp_path):
    cfg = load_config(CONFIG); s = Store(tmp_path / "data")
    s.write("NSE:NIFTY 50", make_synthetic(date(2018, 1, 1), date(2022, 12, 30), seed=5))
    o = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic"), cfg, s)
    d = save_run(o, "rid", tmp_path / "runs", variants_tried=2, runs_total=3, unlocks=0,
                 code_version="unknown", cfg=cfg)
    st = load_run(d)
    assert st.meta["variants_tried"] == 2 and st.meta["data_source"] == "synthetic"
    assert st.meta["costs_verified"] is False
    assert list(st.equity.columns) == ["date", "strategy", "benchmark", "strategy_units"]
    assert st.equity["strategy"].tolist() == pytest.approx(o.strategy.equity["equity"].tolist())
    rec = trial_record_from(o, "rid", datetime(2026, 12, 19), "unknown", cfg.sha256, str(d / "report.html"))
    assert rec.params == {"sma_days": 200} and isinstance(rec.metrics["start"], str)
    with pytest.raises(LabError, match="nope"):
        load_run(tmp_path / "runs" / "nope")
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/results/test_trials.py tests/results/test_artifacts.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `trials.py` and `artifacts.py`.**
- [ ] **Step 4: Run them.** Expected: 5 passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Trial register and run artifacts"`

---

### Task 12: HTML report

**Files:**
- Create: `src/lab/results/report.py`
- Test: `tests/results/test_report.py`

**Interfaces:**
- Consumes: `StoredRun`, `load_run`, `save_run` (Task 11); the fixtures of Task 11's artifact test.
- Produces:
  - `EXPLANATIONS: dict[str, str]`: one plain-language line (under 140 characters) for each of `final_after_tax, total_return_after_tax, cagr_after_tax, max_drawdown, worst_month, losing_months_share, volatility_annual, time_in_market, trades, win_rate, avg_win, avg_loss, expectancy, largest_losses, costs_paid, slippage_paid, tax, dividends`. For example, `max_drawdown` reads: "The biggest fall from a previous high: how much you would have watched disappear before it recovered." The lines contain none of `& < > " '`, so HTML escaping leaves them unchanged.
  - `build_report(stored: StoredRun) -> str`: a complete, self-contained HTML page. Plotly's library is inlined with `include_plotlyjs=True` on the first chart and `False` after that, so nothing loads from a CDN.
- Page content, in order:
  1. Banners:
     - "Synthetic data — these are not market prices" when `data_source == "synthetic"`
     - "Cost or tax rates not yet verified" when either verified flag is false
     - "Hold-out unlocked: <reason>" when unlocked
  2. The headline table, with strategy and buy-and-hold side by side for every metric. Each row shows its explanation beneath the numbers.
  3. "<n> variant(s) of <strategy> tried (<runs> runs, hold-out opened <unlocks> times)", worded as in Task 13, followed by one sentence saying that the more variants are tried, the more likely the best one is luck.
  4. The equity chart and the drawdown chart.
  5. The year-by-year table.
  6. Trade statistics; with no trades this section says "No trades in this window".
  7. Run details: window, symbol, data source, `dividend_method`, capital, cash rate, code version, config sha256 and the open-position note ("an open position is valued as if sold at the last close, after costs").
- Numbers are formatted as `₹12,34,567` (Indian grouping) and percentages with 1 decimal place.

- [ ] **Step 1: Write the failing tests**

```python
# tests/results/test_report.py
import json
from datetime import date
import pytest
from lab.config import load_config
from lab.data.store import Store
from lab.data.synthetic import make_synthetic
from lab.results.artifacts import load_run, save_run
from lab.results.report import EXPLANATIONS, build_report
from lab.run import RunSpec, run_backtest
from tests.helpers import CONFIG

@pytest.fixture
def stored(tmp_path):
    cfg = load_config(CONFIG); s = Store(tmp_path / "data")
    s.write("NSE:NIFTY 50", make_synthetic(date(2018, 1, 1), date(2022, 12, 30), seed=5))
    o = run_backtest(RunSpec("trend_filter", {}, "NSE:NIFTY 50", "synthetic"), cfg, s)
    return save_run(o, "rid", tmp_path / "runs", variants_tried=3, runs_total=4, unlocks=1,
                    code_version="unknown", cfg=cfg)

def test_every_metric_has_its_explanation(stored):
    html = build_report(load_run(stored))
    assert len(EXPLANATIONS) == 18 and all(0 < len(v) < 140 for v in EXPLANATIONS.values())
    assert all(text in html for text in EXPLANATIONS.values())
    assert "Buy and hold" in html and "3 variants of trend_filter tried" in html

def test_synthetic_banner_only_for_synthetic_data(stored):
    assert "Synthetic data" in build_report(load_run(stored))
    meta = json.loads((stored / "result.json").read_text()); meta["data_source"] = "kite"
    (stored / "result.json").write_text(json.dumps(meta))
    assert "Synthetic data" not in build_report(load_run(stored))

def test_unverified_rates_banner_and_self_contained(stored):
    html = build_report(load_run(stored))
    assert "not yet verified" in html and "cdn.plot.ly" not in html and "<script" in html
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/results/test_report.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `report.py`.** Use plain HTML with inline CSS; plotly is used only for the two charts.
- [ ] **Step 4: Run them.** Expected: 3 passed. Open one generated report and look at it before moving on.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "HTML run report"`

---

### Task 13: Command line, README and end-to-end check

**Files:**
- Create: `src/lab/cli.py`, `README.md`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces the typer `app`. The project root is the current directory, and the config file is `ProjectPaths(cwd).config_file`. Commands:
  - `lab login`: needs `KITE_API_KEY` and `KITE_API_SECRET`. It prints `client.login_url()`, prompts "Paste the address you were sent to after logging in", then calls `kite_session.login`. It prints "Logged in; session valid until 06:00 IST", never the token.
  - `lab data update [--symbol S]`: runs `make_kite_client`, `KiteSource` and `update_all` into `data/kite`, then `validate_store`. It prints one line per symbol (rows added, last date, "re-downloaded after an adjustment" when readjusted) and an issue count per kind.
  - `lab data synthetic [--end YYYY-MM-DD]` (default today): runs `write_synthetic_store` into `data/synthetic`.
  - `lab data validate [--synthetic]`: prints the issues, at most 20 per symbol, plus totals.
  - `lab backtest STRATEGY [--symbol "NSE:NIFTY 50"] [--param k=v ...] [--start] [--end] [--synthetic] [--unlock-holdout] [--reason TEXT]`. It runs these steps in order:
    1. `run_backtest`
    2. `new_run_id`
    3. `TrialRegister.record`
    4. the counts
    5. `save_run`
    6. `build_report(load_run(dir))`, written to `report.html`
    7. a summary printout whose first line is `Run <run_id>`, then the window; final value after tax for the strategy and buy-and-hold; max drawdown for each; trades; `"<n> variant(s) of <strategy> tried"` ("1 variant", "2 variants"); the report path
  - `lab report RUN_ID`: rebuilds `report.html` from the stored artifacts and prints its path.
  - `lab trials [--strategy S]`: no header; one line per run, newest first: `<run_id>  <symbol>  <params json>  <data_source>  CAGR <x.x%>  MaxDD <x.x%>`, plus `  UNLOCKED` when applicable. The strategy name appears only inside the run id.
  - Any `LabError` is printed as `Error: <message>` with exit code 1.
- `README.md` covers:
  - setup (venv, `pip install -e ".[dev]"`)
  - the two environment variables, and a warning never to paste keys into chats or commit them
  - the daily `lab login`
  - the command list
  - what the hold-out lock means
  - "the cost and tax rates in config/lab.toml must be checked and `verified = true` set before trusting a real run"

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_cli.py
import shutil
import pytest
from typer.testing import CliRunner
from lab.cli import app
from tests.helpers import CONFIG

R = CliRunner()

@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir(); shutil.copy(CONFIG, tmp_path / "config" / "lab.toml")
    monkeypatch.chdir(tmp_path); monkeypatch.delenv("KITE_API_KEY", raising=False)
    assert R.invoke(app, ["data", "synthetic", "--end", "2024-12-31"]).exit_code == 0
    return tmp_path

def test_backtest_report_and_trials_end_to_end(project):
    r = R.invoke(app, ["backtest", "trend_filter", "--synthetic"])
    assert r.exit_code == 0, r.output
    run_id = next(l.split()[-1] for l in r.output.splitlines() if l.startswith("Run "))
    assert "Synthetic data" in (project / "runs" / run_id / "report.html").read_text()
    assert "1 variant of trend_filter tried" in r.output
    r2 = R.invoke(app, ["backtest", "trend_filter", "--synthetic", "--param", "sma_days=150"])
    assert "2 variants of trend_filter tried" in r2.output
    assert R.invoke(app, ["report", run_id]).exit_code == 0
    assert R.invoke(app, ["trials"]).output.count("trend_filter") == 2
    assert R.invoke(app, ["data", "validate", "--synthetic"]).exit_code == 0

def test_holdout_guard_on_the_command_line(project):
    r = R.invoke(app, ["backtest", "trend_filter", "--synthetic", "--end", "2023-06-30"])
    assert r.exit_code == 1 and "hold-out" in r.output and "Traceback" not in r.output
    assert R.invoke(app, ["backtest", "trend_filter", "--synthetic", "--unlock-holdout", "--reason", "short"]).exit_code == 1
    ok = R.invoke(app, ["backtest", "trend_filter", "--synthetic", "--unlock-holdout",
                        "--reason", "final hold-out check, trend filter v1"])
    assert ok.exit_code == 0 and "UNLOCKED" in R.invoke(app, ["trials"]).output

def test_update_without_key_explains(project):
    r = R.invoke(app, ["data", "update"])
    assert r.exit_code == 1 and "KITE_API_KEY" in r.output
```

- [ ] **Step 2: Run them to verify they fail.** `.venv/bin/pytest tests/test_cli.py -v`. Expected: FAIL on import.
- [ ] **Step 3: Implement `cli.py` and write `README.md`.** Use the same `"1 variant"` / `"<n> variants"` wording in the report (Task 12) as in the CLI.
- [ ] **Step 4: Run the whole suite and a manual smoke run.** Run `.venv/bin/pytest -v`; all tests pass. Then run `.venv/bin/lab data synthetic --end 2024-12-31 && .venv/bin/lab backtest breakout --synthetic`, which should print a summary. Open the report and check that it reads correctly.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "Command line, README and end-to-end tests"`
