"""Nearby settings: each numeric setting moved down and up, one at a time."""
from __future__ import annotations

import dataclasses
import math

from lab.errors import LabError
from lab.strategy.registry import STRATEGIES, get_strategy


def _moved(value: int | float, factor: float, direction: int) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(value)
    if isinstance(value, int):
        moved = math.floor(value * factor + 0.5)
        return value + direction if moved == value else moved
    return round(value * factor, 6)


def neighbour_params(strategy: str, params: dict, step: float) -> tuple[list[tuple[str, dict]], list[str]]:
    """Returns (variants as (label, full settings), skipped labels). Labels look like 'sma_days 160'."""
    cls = STRATEGIES.get(strategy)
    if cls is None:
        get_strategy(strategy, params)          # raises the usual "Unknown strategy" error
    defaults = {f.name: f.default for f in dataclasses.fields(cls)}
    base = {**defaults, **{k: type(defaults[k])(v) if k in defaults else v for k, v in params.items()}}
    variants: list[tuple[str, dict]] = []
    skipped: list[str] = []
    for name in defaults:
        value = base[name]
        for factor, direction in ((1 - step, -1), (1 + step, 1)):
            candidate = {**base, name: _moved(value, factor, direction)}
            label = f"{name} {candidate[name]:g}"
            try:
                get_strategy(strategy, candidate)
            except LabError:
                skipped.append(f"{label} (invalid)")
                continue
            variants.append((label, candidate))
    return variants, skipped
