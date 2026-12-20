"""Position-size rules. Version 1: fully invested or all cash. Later: loss limits and a kill switch."""
import math

from lab.errors import LabError


def check_exposure(x: float) -> float:
    if x not in (0.0, 1.0):
        raise LabError(f"exposure must be 0 or 1 in version 1 (all cash or fully invested), got {x}")
    return x


def check_stop_distance(distance: float | None) -> float | None:
    """A stop must sit a positive, finite distance below the fill, or a NaN stop would silently never fire."""
    if distance is None:
        return None
    if not math.isfinite(distance) or distance <= 0:
        raise LabError(f"stop distance must be a positive number of price points, got {distance}")
    return distance
