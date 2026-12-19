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
