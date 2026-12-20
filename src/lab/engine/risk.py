"""Position-size rules. Version 1: fully invested or all cash. Later: loss limits and a kill switch."""
from lab.errors import LabError


def check_exposure(x: float) -> float:
    if x not in (0.0, 1.0):
        raise LabError(f"exposure must be 0 or 1 in version 1 (all cash or fully invested), got {x}")
    return x
