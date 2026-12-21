"""The `lab` command line. Run it from the project folder (the one holding config/lab.toml)."""
from __future__ import annotations

import os
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Optional

import typer

from lab.config import LabConfig, load_config
from lab.errors import LabError
from lab.paths import ProjectPaths

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  help="Honest backtesting lab for index strategies on Zerodha Kite Connect data.")
data_app = typer.Typer(no_args_is_help=True, help="Download, generate and check price data.")
app.add_typer(data_app, name="data")

STRATEGY_HELP = ("Strategy name: trend_filter, breakout, sma_cross, tsmom, macd, rsi2, bollinger, ibs, down_days, "
                 "new_low, turn_of_month, sell_in_may, engulfing, hammer, morning_star, three_soldiers, inside_bar")
DateOpt = Annotated[Optional[datetime], typer.Option(formats=["%Y-%m-%d"], help="YYYY-MM-DD")]


@contextmanager
def _user_errors():
    try:
        yield
    except LabError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)


def _setup() -> tuple[ProjectPaths, LabConfig]:
    paths = ProjectPaths(Path.cwd())
    return paths, load_config(paths.config_file)


def _now_ist() -> datetime:
    from lab.data.kite_session import IST
    return datetime.now(IST)


@app.command()
def login() -> None:
    """Log in to Kite for today (needs KITE_API_KEY and KITE_API_SECRET in the environment)."""
    with _user_errors():
        from kiteconnect import KiteConnect
        from kiteconnect import exceptions as kx
        from lab.data import kite_session
        paths, _ = _setup()
        key, secret = os.environ.get("KITE_API_KEY"), os.environ.get("KITE_API_SECRET")
        if not key or not secret:
            raise LabError("Set the KITE_API_KEY and KITE_API_SECRET environment variables first "
                           "(never paste them into chats or commit them).")
        client = KiteConnect(api_key=key)
        typer.echo(f"Open this address, log in, then copy the address you land on:\n{client.login_url()}")
        redirect = typer.prompt("Paste the address you were sent to after logging in")
        try:
            kite_session.login(client, secret, redirect, paths.session_file, _now_ist())
        except kx.KiteException as exc:
            raise LabError(f"Kite refused the login ({type(exc).__name__}). Log in again for a fresh address.") from exc
        typer.echo("Logged in; session valid until 06:00 IST")


@data_app.command("update")
def data_update(symbol: Annotated[Optional[str], typer.Option(help="Only this symbol")] = None) -> None:
    """Download or update daily candles from Kite into data/kite, then check them."""
    with _user_errors():
        from lab.data.downloader import RateLimiter, last_complete_day, update_all
        from lab.data.kite_source import KiteSource, make_kite_client
        from lab.data.store import Store
        paths, cfg = _setup()
        now = _now_ist()
        client = make_kite_client(os.environ, paths.session_file, now)
        store = Store(paths.candles_dir("kite"))
        kite = KiteSource(client)
        results = update_all(kite, store, cfg, last_complete_day(now),
                             RateLimiter(cfg.data.requests_per_second), [symbol] if symbol else None)
        for r in results:
            if r.error:
                typer.echo(f"{r.symbol}: FAILED - {r.error} (data kept: {r.first} to {r.last})")
                continue
            note = "  (re-downloaded after a price adjustment)" if r.readjusted else ""
            typer.echo(f"{r.symbol}: {r.rows_added:+d} rows, data {r.first} to {r.last}{note}")
        for sym, day in kite.merged_days:
            typer.echo(f"  note: Kite sent more than one record for {sym} on {day}; merged into one day")
        _print_issue_totals(cfg, store)
        failed = [r.symbol for r in results if r.error]
        if failed:
            raise LabError(f"{len(failed)} symbol(s) failed: {', '.join(failed)}. See the lines above.")


@data_app.command("synthetic")
def data_synthetic(end: DateOpt = None) -> None:
    """Write made-up price series for every configured symbol into data/synthetic."""
    with _user_errors():
        from lab.data.store import Store
        from lab.data.synthetic import write_synthetic_store
        paths, cfg = _setup()
        last = end.date() if end else datetime.now().date()
        for s in write_synthetic_store(cfg, Store(paths.candles_dir("synthetic")), last):
            typer.echo(f"{s}: synthetic data written to {last}")


@data_app.command("validate")
def data_validate(
    synthetic: Annotated[bool, typer.Option(help="Check data/synthetic instead of data/kite")] = False,
    symbol: Annotated[Optional[str], typer.Option(help="Only this symbol")] = None,
    all_issues: Annotated[bool, typer.Option("--all", help="List every problem, not just the first 20")] = False,
) -> None:
    """Show each symbol's date range and the problems found, by year."""
    with _user_errors():
        from lab.data.store import Store
        from lab.data.validate import validate_store
        paths, cfg = _setup()
        store = Store(paths.candles_dir("synthetic" if synthetic else "kite"))
        found = validate_store(cfg, store)
        if symbol:
            cfg.instrument(symbol)
            found = {k: v for k, v in found.items() if k == symbol}
        if not found:
            raise LabError("No stored data to check. Run `lab data update` (or `lab data synthetic`) first.")
        for sym, issues in found.items():
            df = store.read(sym)
            typer.echo(f"{sym}: {len(df)} bars, {df['date'].iloc[0].date()} to {df['date'].iloc[-1].date()}, "
                       f"{len(issues)} issue(s)")
            by_year: dict[int, Counter] = {}
            for i in issues:
                by_year.setdefault(i.date.year, Counter())[i.kind] += 1
            for year in sorted(by_year):
                kinds = ", ".join(f"{k} {n}" for k, n in sorted(by_year[year].items()))
                typer.echo(f"  {year}: {kinds}")
            shown = issues if all_issues else issues[:20]
            for i in shown:
                typer.echo(f"    {i.date}  {i.kind:<12} {i.detail}")
            if len(issues) > len(shown):
                typer.echo(f"    ... and {len(issues) - len(shown)} more (add --all to list them)")


def _print_issue_totals(cfg: LabConfig, store) -> None:
    from lab.data.validate import validate_store
    for symbol, issues in validate_store(cfg, store).items():
        counts = Counter(i.kind for i in issues)
        summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "no issues"
        typer.echo(f"  check {symbol}: {summary}")


def _parse_params(items: list[str]) -> dict[str, str]:
    params = {}
    for item in items:
        if "=" not in item:
            raise LabError(f"--param must look like name=value, got {item!r}")
        key, value = item.split("=", 1)
        params[key.strip()] = value.strip()
    return params


@app.command()
def backtest(
    strategy: Annotated[str, typer.Argument(help=STRATEGY_HELP)],
    symbol: Annotated[str, typer.Option(help="Symbol from config/lab.toml")] = "NSE:NIFTY 50",
    param: Annotated[Optional[list[str]], typer.Option(help="Change a setting: name=value (creates a new variant)")] = None,
    start: DateOpt = None,
    end: DateOpt = None,
    synthetic: Annotated[bool, typer.Option(help="Use data/synthetic instead of real Kite data")] = False,
    unlock_holdout: Annotated[bool, typer.Option(help="Include the locked hold-out years (recorded)")] = False,
    reason: Annotated[Optional[str], typer.Option(help="Why the hold-out is being opened")] = None,
) -> None:
    """Backtest a strategy against buy-and-hold, record the trial and write the report."""
    with _user_errors():
        from lab.record import run_and_record
        from lab.results.report import inr, pct, variants_line
        from lab.run import RunSpec
        paths, cfg = _setup()
        source = "synthetic" if synthetic else "kite"
        spec = RunSpec(strategy, _parse_params(param or []), symbol, source,
                       start.date() if start else None, end.date() if end else None, unlock_holdout, reason)
        rec = run_and_record(spec, cfg, paths, datetime.now())
        outcome, run_id, report_path = rec.outcome, rec.run_id, rec.report_path
        variants, runs, unlocks = rec.variants, rec.runs, rec.unlocks

        sm, bm = outcome.strategy_metrics, outcome.benchmark_metrics
        typer.echo(f"Run {run_id}")
        if synthetic:
            typer.echo("SYNTHETIC DATA - not market prices")
        if not (cfg.costs.verified and cfg.tax.verified):
            typer.echo("Cost or tax rates not yet verified in config/lab.toml")
        typer.echo(f"Window {outcome.start} to {outcome.end} on {symbol}")
        typer.echo(f"{'':22}{'Strategy':>16}{'Buy and hold':>16}")
        typer.echo(f"{'Final value after tax':22}{inr(sm.final_after_tax):>16}{inr(bm.final_after_tax):>16}")
        typer.echo(f"{'Worst fall from a high':22}{pct(sm.max_drawdown):>16}{pct(bm.max_drawdown):>16}")
        typer.echo(f"{'Trades':22}{sm.trades:>16}{bm.trades:>16}")
        typer.echo(variants_line(outcome.strategy_name, variants, runs, unlocks))
        typer.echo(f"Report: {report_path}")


@app.command()
def check(
    strategy: Annotated[str, typer.Argument(help=STRATEGY_HELP)],
    symbol: Annotated[str, typer.Option(help="Symbol from config/lab.toml")] = "NSE:NIFTY 50",
    param: Annotated[Optional[list[str]], typer.Option(help="Change a setting: name=value (creates a new variant)")] = None,
    start: DateOpt = None,
    end: DateOpt = None,
    synthetic: Annotated[bool, typer.Option(help="Use data/synthetic instead of real Kite data")] = False,
) -> None:
    """Run the six robustness checks on a strategy (never opens the hold-out); recorded as one try."""
    with _user_errors():
        from lab.checks.run_checks import scorecard_lines
        from lab.record import check_and_record
        from lab.results.report import variants_line
        from lab.run import RunSpec
        paths, cfg = _setup()
        source = "synthetic" if synthetic else "kite"
        spec = RunSpec(strategy, _parse_params(param or []), symbol, source,
                       start.date() if start else None, end.date() if end else None)
        if synthetic:
            typer.echo("SYNTHETIC DATA - not market prices")
        if not (cfg.costs.verified and cfg.tax.verified):
            typer.echo("Cost or tax rates not yet verified in config/lab.toml")
        typer.echo("Running the checks; this takes a few minutes, longer after many variants.")
        rec = check_and_record(spec, cfg, paths, datetime.now(), progress=typer.echo)
        run, outcome = rec.recorded, rec.recorded.outcome
        settings = ", ".join(f"{k}={v}" for k, v in outcome.strategy_params.items())
        typer.echo(f"Run {run.run_id}")
        typer.echo(f"Checks for {outcome.strategy_name} ({settings}) on {symbol}, {outcome.start} to {outcome.end}")
        for line in scorecard_lines(rec.checks):
            typer.echo(line)
        typer.echo(f"Random-timing bar counts {run.variants_total} variant{'' if run.variants_total == 1 else 's'} "
                   "of all strategies tried")
        typer.echo(variants_line(outcome.strategy_name, run.variants, run.runs, run.unlocks))
        typer.echo(f"Report: {run.report_path}")


@app.command()
def screen(
    symbol: Annotated[str, typer.Option(help="Symbol from config/lab.toml")] = "NSE:NIFTY 50",
    start: DateOpt = None,
    end: DateOpt = None,
    synthetic: Annotated[bool, typer.Option(help="Use data/synthetic instead of real Kite data")] = False,
) -> None:
    """Screen strategy batch 1 at its registered settings with every check except random timing."""
    with _user_errors():
        from lab.checks.screen import screen as run_screen
        from lab.strategy.registry import BATCH_1, BATCH_1_START
        paths, cfg = _setup()
        first_day = start.date() if start else BATCH_1_START
        source = "synthetic" if synthetic else "kite"
        if synthetic:
            typer.echo("SYNTHETIC DATA - not market prices")
        typer.echo(f"Screening {len(BATCH_1)} strategies on {symbol}; each counts as one try. "
                   "This takes several minutes.")
        rows = run_screen(BATCH_1, symbol, source, first_day, end.date() if end else None,
                          cfg, paths, datetime.now(), progress=typer.echo)
        typer.echo("")
        done = next((r for r in rows if r.start), None)
        if done:
            typer.echo(f"Window: {done.start} to {done.end} on {symbol}")
        typer.echo(f"{'Strategy':16}{'1':>6}{'3':>6}{'4':>6}{'5':>6}{'6':>6}  Result")
        for row in rows:
            if row.error:
                typer.echo(f"{row.strategy:16}  could not run: {row.error}")
                continue
            marks = "".join(f"{'PASS' if c.passed else 'FAIL':>6}" for c in row.results)
            typer.echo(f"{row.strategy:16}{marks}  {'SURVIVES' if row.survived else 'out'}")
        typer.echo("Checks: 1 beats buy-and-hold, 3 costs doubled, 4 nearby settings, 5 both halves, 6 other indexes")
        survivors = [r.strategy for r in rows if r.survived]
        typer.echo(f"Survivors: {', '.join(survivors) if survivors else 'none'}")
        if survivors:
            typer.echo("Next, run the full check on each survivor:")
            for name in survivors:
                sym = "" if symbol == "NSE:NIFTY 50" else f' --symbol "{symbol}"'
                typer.echo(f"  lab check {name}{sym} --start {first_day}")
        typer.echo("Each run's report page shows the details of its checks: see `lab trials` for run ids.")


@app.command()
def report(run_id: Annotated[str, typer.Argument(help="Run id from `lab trials`")]) -> None:
    """Rebuild a run's HTML report from its saved results."""
    with _user_errors():
        from lab.results.artifacts import load_run
        from lab.results.report import build_report
        paths, _ = _setup()
        stored = load_run(paths.runs_dir / run_id)
        out = stored.run_dir / "report.html"
        out.write_text(build_report(stored), encoding="utf-8")
        typer.echo(str(out))


@app.command()
def trials(strategy: Annotated[Optional[str], typer.Option(help="Only this strategy")] = None) -> None:
    """List recorded runs, newest first."""
    with _user_errors():
        import json
        from lab.results.report import pct
        from lab.results.trials import TrialRegister
        paths, _ = _setup()
        rows = TrialRegister(paths.trials_db).list_runs(strategy)
        if not rows:
            typer.echo("No runs recorded yet.")
            return
        for r in rows:
            line = (f"{r.run_id}  {r.symbol}  {json.dumps(r.params, sort_keys=True)}  {r.data_source}  "
                    f"CAGR {pct(r.metrics.get('cagr_after_tax'))}  MaxDD {pct(r.metrics.get('max_drawdown'))}")
            typer.echo(line + ("  UNLOCKED" if r.holdout_unlocked else ""))
