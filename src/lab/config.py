"""Load config/lab.toml into frozen dataclasses."""
from __future__ import annotations

import dataclasses
import hashlib
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from lab.errors import LabError


@dataclass(frozen=True)
class RunConfig:
    capital_inr: float
    cash_rate_annual: float
    holdout_start: date
    min_unlock_reason_chars: int


@dataclass(frozen=True)
class DataConfig:
    history_start: date
    max_days_per_request: int
    requests_per_second: float
    overlap_days: int
    readjust_tolerance: float
    jump_threshold: float
    max_gap_weekdays: int
    reference_symbol: str
    stale_open_share: float


@dataclass(frozen=True)
class CostConfig:
    verified: bool
    brokerage_per_order_inr: float
    stt_buy_rate: float
    stt_sell_rate: float
    exchange_txn_rate: float
    sebi_fee_rate: float
    stamp_duty_buy_rate: float
    gst_rate: float
    dp_charge_per_sell_inr: float
    slippage_bps: float


@dataclass(frozen=True)
class TaxConfig:
    verified: bool
    stcg_rate: float
    ltcg_rate: float
    ltcg_exemption_inr_per_fy: float
    cess_rate: float
    long_term_after_days: int
    interest_tax_rate: float


@dataclass(frozen=True)
class InstrumentConfig:
    symbol: str
    kind: Literal["index", "etf"]
    expense_drag_annual: float
    dividend_yield_annual: float
    accepted_jumps: tuple[date, ...] = ()   # real market gaps you have checked; not reported as data problems


@dataclass(frozen=True)
class LabConfig:
    run: RunConfig
    data: DataConfig
    costs: CostConfig
    tax: TaxConfig
    instruments: tuple[InstrumentConfig, ...]
    source_path: Path
    sha256: str

    def instrument(self, symbol: str) -> InstrumentConfig:
        for inst in self.instruments:
            if inst.symbol == symbol:
                return inst
        known = ", ".join(i.symbol for i in self.instruments)
        raise LabError(f"Unknown symbol {symbol!r}. Configured symbols: {known}")


def _section(raw: dict[str, Any], name: str, cls: type, path: Path, prefix: str | None = None):
    table = raw.get(name) if prefix is None else raw
    label = prefix or name
    if not isinstance(table, dict):
        raise LabError(f"config: missing [{label}] section in {path}")
    unknown = sorted(set(table) - set(cls.__dataclass_fields__))
    if unknown:
        raise LabError(f"config: unknown key {label}.{unknown[0]} in {path} (misspelt?)")
    values = {}
    for field in cls.__dataclass_fields__.values():
        if field.name not in table:
            if field.default is not dataclasses.MISSING:
                continue
            raise LabError(f"config: missing {label}.{field.name} in {path}")
        values[field.name] = table[field.name]
    if "accepted_jumps" in values:
        jumps = values["accepted_jumps"]
        if not isinstance(jumps, list) or not all(type(d) is date for d in jumps):
            raise LabError(f"config: {label}.accepted_jumps must be a list of dates like [2009-05-18] in {path}")
        values["accepted_jumps"] = tuple(jumps)
    return cls(**values)


def load_config(path: Path) -> LabConfig:
    path = Path(path)
    if not path.exists():
        raise LabError(f"Config file not found: {path}. Run commands from the project folder that holds config/lab.toml.")
    data = path.read_bytes()
    try:
        raw = tomllib.loads(data.decode("utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise LabError(f"config: {path} is not valid TOML ({exc})") from exc

    unknown = sorted(set(raw) - {"run", "data", "costs", "tax", "instruments"})
    if unknown:
        raise LabError(f"config: unknown section [{unknown[0]}] in {path} (misspelt?)")
    run = _section(raw, "run", RunConfig, path)
    data_cfg = _section(raw, "data", DataConfig, path)
    costs = _section(raw, "costs", CostConfig, path)
    tax = _section(raw, "tax", TaxConfig, path)
    raw_instruments = raw.get("instruments")
    if not raw_instruments:
        raise LabError(f"config: missing [[instruments]] entries in {path}")
    instruments = tuple(
        _section(item, "instruments", InstrumentConfig, path, prefix=f"instruments[{i}]")
        for i, item in enumerate(raw_instruments)
    )
    for inst in instruments:
        if inst.kind not in ("index", "etf"):
            raise LabError(f"config: instrument {inst.symbol} has kind {inst.kind!r}; use 'index' or 'etf'")
    cfg = LabConfig(run, data_cfg, costs, tax, instruments, path, hashlib.sha256(data).hexdigest())
    cfg.instrument(data_cfg.reference_symbol)  # reference must be configured
    return cfg
