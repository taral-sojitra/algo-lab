"""Everything a run produced, saved so `lab report` can rebuild the same page later."""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from lab.config import LabConfig
from lab.engine.trade import Trade
from lab.errors import LabError
from lab.results.metrics import Metrics
from lab.results.trials import TrialRecord

_TRADE_COLUMNS = [f.name for f in dataclasses.fields(Trade)] + ["pnl"]


def _jsonable(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def tax_method(cfg: LabConfig) -> str:
    t = cfg.tax
    return (f"Capital gains tax ({t.stcg_rate:.1%} short term, {t.ltcg_rate:.1%} long term above "
            f"Rs {t.ltcg_exemption_inr_per_fy:,.0f} a year, plus {t.cess_rate:.0%} cess) and tax on cash interest "
            f"({t.interest_tax_rate:.1%}) are set aside when earned and paid each April for the year before; "
            "the last year is paid at the end. Not modelled: surcharge, advance-tax dates, the 8-year limit "
            "on carrying losses forward.")


def metrics_dict(m: Metrics) -> dict:
    return _jsonable(dataclasses.asdict(m))


def trial_record_from(outcome, run_id: str, created_at: datetime, code_version: str, config_sha256: str,
                      report_path: str) -> TrialRecord:
    spec = outcome.spec
    return TrialRecord(run_id, created_at, outcome.strategy_name, dict(outcome.strategy_params), spec.symbol,
                       spec.data_source, outcome.start, outcome.end, code_version, spec.unlock_holdout,
                       spec.unlock_reason if spec.unlock_holdout else None, config_sha256,
                       metrics_dict(outcome.strategy_metrics), report_path)


def _trades_frame(trades: list[Trade]) -> pd.DataFrame:
    rows = [{**dataclasses.asdict(t), "pnl": t.pnl} for t in trades]
    df = pd.DataFrame(rows, columns=_TRADE_COLUMNS)
    for col in ("entry_date", "exit_date"):
        df[col] = pd.to_datetime(df[col])
    return df


def save_run(outcome, run_id: str, runs_root: Path, *, variants_tried: int, runs_total: int, unlocks: int,
             code_version: str, cfg: LabConfig) -> Path:
    run_dir = Path(runs_root) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    spec = outcome.spec
    meta = {
        "run_id": run_id,
        "strategy": outcome.strategy_name,
        "params": dict(outcome.strategy_params),
        "symbol": spec.symbol,
        "data_source": spec.data_source,
        "start": outcome.start.isoformat(),
        "end": outcome.end.isoformat(),
        "holdout_unlocked": spec.unlock_holdout,
        "unlock_reason": spec.unlock_reason if spec.unlock_holdout else None,
        "holdout_start": (outcome.holdout_start or cfg.run.holdout_start).isoformat(),
        "strategy_metrics": metrics_dict(outcome.strategy_metrics),
        "benchmark_metrics": metrics_dict(outcome.benchmark_metrics),
        "dividend_method": outcome.dividend_method,
        "tax_method": tax_method(cfg),
        "data_issues": outcome.data_issues,
        "data_issue_examples": outcome.data_issue_examples,
        "costs_verified": cfg.costs.verified,
        "tax_verified": cfg.tax.verified,
        "capital": cfg.run.capital_inr,
        "cash_rate_annual": cfg.run.cash_rate_annual,
        "variants_tried": variants_tried,
        "runs_total": runs_total,
        "unlocks": unlocks,
        "code_version": code_version,
        "config_sha256": cfg.sha256,
    }
    (run_dir / "result.json").write_text(json.dumps(meta, indent=2))
    equity = pd.DataFrame({
        "date": outcome.strategy.equity["date"],
        "strategy": outcome.strategy.equity["equity"],
        "benchmark": outcome.benchmark.equity["equity"].to_numpy(),
        "strategy_units": outcome.strategy.equity["units"],
    })
    equity.to_parquet(run_dir / "equity.parquet", index=False)
    _trades_frame(outcome.strategy.trades).to_parquet(run_dir / "strategy_trades.parquet", index=False)
    _trades_frame(outcome.benchmark.trades).to_parquet(run_dir / "benchmark_trades.parquet", index=False)
    return run_dir


@dataclass(frozen=True)
class StoredRun:
    run_dir: Path
    meta: dict
    equity: pd.DataFrame
    strategy_trades: pd.DataFrame
    benchmark_trades: pd.DataFrame
    checks: dict | None = None      # robustness checks, when the run came from `lab check`
    screen: dict | None = None      # screen checks, when the run came from `lab screen`


def load_run(run_dir: Path) -> StoredRun:
    run_dir = Path(run_dir)
    if not (run_dir / "result.json").exists():
        raise LabError(f"No saved run {run_dir.name} in {run_dir.parent}. See `lab trials` for run ids.")
    return StoredRun(run_dir, json.loads((run_dir / "result.json").read_text()),
                     pd.read_parquet(run_dir / "equity.parquet"),
                     pd.read_parquet(run_dir / "strategy_trades.parquet"),
                     pd.read_parquet(run_dir / "benchmark_trades.parquet"),
                     json.loads((run_dir / "checks.json").read_text()) if (run_dir / "checks.json").exists() else None,
                     json.loads((run_dir / "screen.json").read_text()) if (run_dir / "screen.json").exists() else None)
