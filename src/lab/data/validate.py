"""Checks on stored candles. Problems are reported, never silently fixed."""
from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from lab.config import LabConfig

IssueKind = Literal["bad_ohlc", "jump", "zero_volume", "missing_day", "long_gap", "stale_opens", "flat_bars"]
_KIND_ORDER = {k: i for i, k in enumerate(["bad_ohlc", "jump", "zero_volume", "missing_day", "long_gap",
                                            "stale_opens", "flat_bars"])}
_SERIES_KINDS = {"stale_opens", "flat_bars"}   # whole-year warnings, dated at their first occurrence


@dataclass(frozen=True)
class Issue:
    kind: IssueKind
    date: date
    detail: str


def validate(df: pd.DataFrame, *, has_volume: bool, jump_threshold: float,
             reference: pd.DataFrame | None, max_gap_weekdays: int,
             accepted_dates: Collection[date] = (), stale_open_share: float | None = None) -> list[Issue]:
    """accepted_dates: dates the user has checked (a real market gap, a known closure); no
    per-day problem on those dates is reported. Whole-series warnings are never hidden.
    stale_open_share: above this share of bars opening exactly at the previous close (or flat
    open=high=low=close bars), the opens are probably not real, so next-open fills are not trustworthy.
    None turns the check off (the lab always passes the config value)."""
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
        if abs(move) > jump_threshold:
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

    if stale_open_share is not None and len(df) > 1:
        # Checked year by year: a run of filled-in early years must not hide behind good later ones.
        years = np.array([d.year for d in days])
        stale = np.zeros(len(df), dtype=bool)
        stale[1:] = np.isclose(o[1:], c[:-1], rtol=0.0, atol=1e-9)
        flat = (o == h) & (h == l) & (l == c)
        for year in np.unique(years):
            in_year = np.flatnonzero(years == year)
            transitions = in_year[in_year > 0]
            n_stale = int(stale[transitions].sum())
            if len(transitions) and n_stale / len(transitions) > stale_open_share:
                first = transitions[stale[transitions]][0]
                issues.append(Issue("stale_opens", days[first],
                                    f"{n_stale} of {len(transitions)} bars in {year} open exactly at the previous "
                                    f"close ({n_stale / len(transitions):.0%}); next-open fills may not be realistic"))
            n_flat = int(flat[in_year].sum())
            if n_flat / len(in_year) > stale_open_share:
                first = in_year[flat[in_year]][0]
                issues.append(Issue("flat_bars", days[first],
                                    f"{n_flat} of {len(in_year)} bars in {year} have open = high = low = close "
                                    f"({n_flat / len(in_year):.0%}); the prices may be filled in, not traded"))

    issues = [i for i in issues if i.kind in _SERIES_KINDS or i.date not in accepted_dates]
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
            max_gap_weekdays=cfg.data.max_gap_weekdays, accepted_dates=inst.accepted_dates,
            stale_open_share=cfg.data.stale_open_share)
    return out
