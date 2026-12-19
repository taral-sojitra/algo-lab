from datetime import date
from pytest import approx
from lab.engine.costs import CostModel
from lab.engine.trade import Trade
from tests.helpers import etf_costs


def test_etf_delivery_buy_costs_on_ten_lakh():
    b = CostModel(etf_costs()).buy(1_000_000)
    assert (b.stt, b.dp) == (0, 0)
    assert (b.exchange, b.sebi, b.stamp, b.gst) == (approx(32.2), approx(1.0), approx(150.0), approx(5.976))
    assert b.total == approx(189.176)


def test_etf_delivery_sell_costs_on_ten_lakh():
    s = CostModel(etf_costs()).sell(1_000_000)
    assert (s.stt, s.stamp, s.dp) == (approx(10.0), 0, approx(15.34))
    assert s.total == approx(64.516)
    assert CostModel(etf_costs()).sell(0).total == 0


def test_slippage_moves_fills_against_us():
    m = CostModel(etf_costs())
    assert m.buy_fill(102) == approx(102.051) and m.sell_fill(100) == approx(99.95)


def test_trade_pnl():
    t = Trade(date(2024, 1, 2), 100, 10, 1, date(2024, 3, 1), 110, 9.9, 2, 0, "signal")
    assert (t.cost_basis, t.proceeds, t.pnl, t.holding_days) == (1001, approx(1087), approx(86), 59)
