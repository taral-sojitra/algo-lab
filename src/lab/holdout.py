"""The hold-out lock: recent years stay unseen unless deliberately (and visibly) unlocked."""
from __future__ import annotations

from datetime import date

import pandas as pd

from lab.errors import LabError


def holdout_window(candles: pd.DataFrame, *, holdout_start: date, start: date | None, end: date | None,
                   unlock: bool, reason: str | None, min_reason_chars: int) -> pd.DataFrame:
    if unlock:
        if len((reason or "").strip()) < min_reason_chars:
            raise LabError(f"Unlocking the hold-out needs a written reason of at least {min_reason_chars} "
                           "characters (--reason \"...\"). Every unlock is recorded in the trial register.")
        out = candles
    else:
        for label, value in (("end", end), ("start", start)):
            if value is not None and value >= holdout_start:
                raise LabError(f"The {label} date {value} is inside the locked hold-out period, which starts "
                               f"{holdout_start}. Pick a date before it, or run with --unlock-holdout "
                               "--reason \"...\" (each unlock is recorded).")
        out = candles[candles["date"] < pd.Timestamp(holdout_start)]
    if end is not None:
        out = out[out["date"] <= pd.Timestamp(end)]
    return out.reset_index(drop=True)
