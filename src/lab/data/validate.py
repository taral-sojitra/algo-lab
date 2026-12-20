"""Checks on stored candles. Problems are reported, never silently fixed."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from lab.config import LabConfig

IssueKind = Literal["bad_ohlc", "jump", "zero_volume", "missing_day", "long_gap"]
_KIND_ORDER = {k: i for i, k in enumerate(["bad_ohlc", "jump", "zero_volume", "missing_day", "long_gap"])}


@dataclass(frozen=True)
class Issue:
    kind: IssueKind
    date: date
    detail: str


def validate(df: pd.DataFrame, *, has_volume: bool, jump_threshold: float,
             reference: pd.DataFrame | None, max_gap_weekdays: int,
             accepted_jumps: Collection[date] = ()) -> list[Issue]:
    """accepted_jumps: dates of real market gaps the user has checked; they are not reported."""
    issues: list[Issue] = []
    if df.empty:
        return issues
    days = [d.date() for d in df["date"]]
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))

    bad = (np.minimum.reduce([o, h, l, c]) <= 0) | (l > np.minimum(o, c)) | (h < np.maximum(o, c))
    for i in np.flatnonzero(bad):
        issues.append(Issue("bad_ohlc", days[i], f"open {o[i]} high {h[i]} low {l[i]} close {c[i]}"))

    for i in range(1, len(df)):
        move = o[i] / c[i - 1] - 1 if c[i - 1] else float("inf")
        if abs(move) > jump_threshold and days[i] not in accepted_jumps:
            issues.append(Issue("jump", days[i], f"opened {move:+.1%} from the previous close"))

    if has_volume:
        for i in np.flatnonzero(df["volume"].to_numpy() == 0):
            issues.append(Issue("zero_volume", days[i], "volume is zero"))

    if reference is not None:
        have = set(days)
        first, last = days[0], days[-1]
        for d in (x.date() for x in reference["date"]):
            if first <= d <= last and d not in have:
                issues.append(Issue("missing_day", d, "reference series traded but this one has no candle"))
    else:
        for i in range(1, len(days)):
            gap = int(np.busday_count(days[i - 1] + timedelta(days=1), days[i]))
            if gap > max_gap_weekdays:
                issues.append(Issue("long_gap", days[i], f"{gap} weekdays without data before this date"))

    return sorted(issues, key=lambda x: (x.date, _KIND_ORDER[x.kind]))


def validate_store(cfg: LabConfig, store) -> dict[str, list[Issue]]:
    ref_symbol = cfg.data.reference_symbol
    reference = store.read(ref_symbol)
    out: dict[str, list[Issue]] = {}
    for inst in cfg.instruments:
        df = store.read(inst.symbol)
        if df.empty:
            continue
        out[inst.symbol] = validate(
            df, has_volume=inst.kind == "etf", jump_threshold=cfg.data.jump_threshold,
            reference=None if inst.symbol == ref_symbol or reference.empty else reference,
            max_gap_weekdays=cfg.data.max_gap_weekdays, accepted_jumps=inst.accepted_jumps)
    return out
