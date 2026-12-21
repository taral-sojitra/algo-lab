import shutil
import pytest
from typer.testing import CliRunner
from lab.cli import app
from tests.helpers import CONFIG

R = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    shutil.copy(CONFIG, tmp_path / "config" / "lab.toml")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("KITE_API_KEY", raising=False)
    assert R.invoke(app, ["data", "synthetic", "--end", "2024-12-31"]).exit_code == 0
    return tmp_path


def test_backtest_report_and_trials_end_to_end(project):
    r = R.invoke(app, ["backtest", "trend_filter", "--synthetic"])
    assert r.exit_code == 0, r.output
    run_id = next(line.split()[-1] for line in r.output.splitlines() if line.startswith("Run "))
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


def test_validate_summarises_range_and_problems_by_year(project):
    from lab.data.store import Store
    s = Store(project / "data" / "synthetic")
    df = s.read("NSE:NIFTYBEES")
    df.loc[df["date"] >= "2005-03-01", ["open", "high", "low", "close"]] *= 1.2
    s.write("NSE:NIFTYBEES", df)
    r = R.invoke(app, ["data", "validate", "--synthetic", "--symbol", "NSE:NIFTYBEES", "--all"])
    assert r.exit_code == 0, r.output
    assert "bars, 1995-01-02 to 2024-12-31" in r.output and "  2005: jump 1" in r.output
    assert "2005-03-01  jump" in r.output and "NSE:NIFTY 50" not in r.output


def test_update_reports_a_failed_symbol_and_merged_days_but_keeps_going(project, monkeypatch):
    import lab.data.kite_source as ks
    from lab.data.synthetic import make_synthetic
    from datetime import date as d
    from lab.errors import LabError
    series = make_synthetic(d(2000, 1, 1), d(2001, 12, 31), seed=1)

    class FakeKite:
        def __init__(self, client):
            self.merged_days = [("NSE:NIFTY BANK", d(2001, 6, 29))]

        def fetch(self, symbol, start, end):
            if symbol == "NSE:NIFTY NEXT 50":
                raise LabError("Kite has no instrument NSE:NIFTY NEXT 50")
            m = (series["date"] >= str(start)) & (series["date"] <= str(end))
            return series[m].reset_index(drop=True)

    monkeypatch.setattr(ks, "make_kite_client", lambda env, path, now: object())
    monkeypatch.setattr(ks, "KiteSource", FakeKite)
    r = R.invoke(app, ["data", "update"])
    assert r.exit_code == 1
    assert "NSE:NIFTY BANK: +" in r.output and "NSE:NIFTY NEXT 50: FAILED" in r.output
    assert "more than one record for NSE:NIFTY BANK on 2001-06-29" in r.output


@pytest.fixture
def project_with_checks(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    text = CONFIG.read_text()
    for symbol in ("NSE:NIFTY BANK", "NSE:NIFTY NEXT 50"):
        text = text.replace(f'symbol = "{symbol}"\n', f'symbol = "{symbol}"\ntest_from = 2017-01-02\n')
    text += "\n[checks]\nrandom_runs = 40\nreshuffles = 200\nbase_share = 0.5\n"
    (tmp_path / "config" / "lab.toml").write_text(text)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("KITE_API_KEY", raising=False)
    assert R.invoke(app, ["data", "synthetic", "--end", "2024-12-31"]).exit_code == 0
    return tmp_path


def test_check_command_prints_a_scorecard(project_with_checks):
    r = R.invoke(app, ["check", "trend_filter", "--synthetic", "--start", "2017-01-02"])
    assert r.exit_code == 0, r.output
    assert "Checks for trend_filter" in r.output and "Verdict: " in r.output and "Report: " in r.output
    assert sum(line.lstrip()[:1] in "123456" and ("PASS" in line or "FAIL" in line) for line in r.output.splitlines()) == 6
    assert "--unlock-holdout" not in R.invoke(app, ["check", "--help"]).output


def test_check_command_does_not_print_a_wrong_estimate(project_with_checks):
    r = R.invoke(app, ["check", "trend_filter", "--synthetic", "--start", "2017-01-02"])
    assert r.exit_code == 0 and "Running about" not in r.output and "Random timing:" in r.output


def test_screen_command(project_with_checks):
    from lab.strategy.registry import BATCH_1
    r = R.invoke(app, ["screen", "--synthetic", "--start", "2017-01-02"])
    assert r.exit_code == 0, r.output
    assert "Survivors:" in r.output and sum(name in r.output for name in BATCH_1) == 15


def test_screen_defaults_to_the_registered_window(project_with_checks, monkeypatch):
    from datetime import date
    from lab.checks.run_checks import CheckResult
    from lab.checks.screen import ScreenRow
    seen = {}

    def fake(names, symbol, source, start, end, cfg, paths, now, progress=None):
        seen["start"] = start
        ok = tuple(CheckResult(n, "x", True, "d") for n in (1, 3, 4, 5, 6))
        return [ScreenRow("tsmom", "run-1", ok, None, date(2005, 1, 3), date(2022, 12, 30))]
    monkeypatch.setattr("lab.checks.screen.screen", fake)
    r = R.invoke(app, ["screen", "--synthetic"])
    assert r.exit_code == 0, r.output
    assert seen["start"] == date(2005, 1, 3) and "Window: 2005-01-03 to 2022-12-30" in r.output
    assert "lab check tsmom --start 2005-01-03" in r.output


def test_strategy_help_lists_more_than_the_first_two(project):
    assert "rsi2" in R.invoke(app, ["backtest", "--help"]).output
    assert "rsi2" in R.invoke(app, ["check", "--help"]).output
