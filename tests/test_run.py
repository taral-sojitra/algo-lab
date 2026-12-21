from datetime import date
import pandas as pd
import pytest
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
    s = Store(tmp_path)
    s.write(N50, make_synthetic(date(2015, 1, 1), date(2024, 12, 31), seed=3))
    return s


def spec(**kw):
    return RunSpec(**{"strategy": "trend_filter", "params": {}, "symbol": N50, "data_source": "synthetic", **kw})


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
    assert m.final_after_tax == approx(o.strategy.final_value) and m.tax == approx(o.strategy.tax_paid)
    assert o.benchmark.tax_paid > 0                       # one sale at the end, taxed like everything else
    assert "1.30% a year" in o.dividend_method and "reinvested" in o.dividend_method


def test_falling_market_runs_with_zero_trades(tmp_path):
    s = Store(tmp_path)
    s.write(N50, candles([(str(d.date()), 1000 - i, 1001 - i, 999 - i, 1000 - i)
                          for i, d in enumerate(pd.bdate_range("2020-01-01", periods=260))]))
    o = run_backtest(spec(), CFG, s)
    assert o.strategy_metrics.trades == 0 and o.strategy_metrics.win_rate is None


def test_data_problems_in_the_window_are_reported(tmp_path, store):
    clean = run_backtest(spec(), CFG, store)
    assert clean.data_issues == {}
    df = store.read(N50)
    after = df["date"] >= "2019-06-03"
    df.loc[after, ["open", "high", "low", "close"]] *= 1.2              # an unadjusted split-like jump
    store.write(N50, df)
    o = run_backtest(spec(), CFG, store)
    assert o.data_issues == {"jump": 1} and "2019-06-03" in o.data_issue_examples[0]


def test_accepted_market_gap_does_not_raise_a_data_problem(store):
    import dataclasses
    df = store.read(N50)
    df.loc[df["date"] >= "2019-06-03", ["open", "high", "low", "close"]] *= 1.2
    store.write(N50, df)
    accepted = tuple(dataclasses.replace(i, accepted_dates=(date(2019, 6, 3),)) if i.symbol == N50 else i
                     for i in CFG.instruments)
    assert run_backtest(spec(), dataclasses.replace(CFG, instruments=accepted), store).data_issues == {}


def test_data_check_covers_only_the_bars_the_run_uses(store):
    df = store.read(N50)
    df.loc[df["date"] >= "2016-03-01", ["open", "high", "low", "close"]] *= 1.2     # bad jump in 2016
    store.write(N50, df)
    late = run_backtest(spec(start=date(2019, 1, 1)), CFG, store)   # warm-up starts in 2018: never sees 2016
    assert late.data_issues == {}
    assert run_backtest(spec(), CFG, store).data_issues == {"jump": 1}
