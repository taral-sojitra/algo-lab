import pytest
from lab.errors import LabError
from lab.strategy.base import Decision
from lab.strategy.registry import get_strategy
from lab.strategy.trend import Macd, SmaCross, Tsmom
from tests.strategy.test_strategies import FLAT, series


def test_sma_cross_and_tsmom_and_macd_signals():
    up, down = series(range(1, 401)), series(range(400, 0, -1))
    for s in (SmaCross(), Tsmom(), Macd()):
        assert s.decide(up, FLAT) == Decision(1.0) and s.decide(down, FLAT) == Decision(0.0)
    assert SmaCross().warmup_bars == 200 and Tsmom().warmup_bars == 253 and Macd().warmup_bars == 350


def test_trend_validation_and_registry():
    with pytest.raises(LabError, match="fast"):
        SmaCross(fast=200, slow=200)
    with pytest.raises(LabError, match="fast"):
        Macd(fast=26, slow=26)
    assert get_strategy("macd", {"signal": "5"}).params == {"fast": 12, "slow": 26, "signal": 5}
    assert get_strategy("tsmom", {}).params == {"lookback": 252}
