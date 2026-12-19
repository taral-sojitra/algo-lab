from datetime import date, timedelta
from pytest import approx
from lab.config import load_config
from lab.engine.trade import Trade
from lab.results.tax import estimate_tax, financial_year
from tests.helpers import CONFIG

TAX = load_config(CONFIG).tax


def gain(entry: date, held: int, amount: float):
    return Trade(entry, 100, 1, 0, entry + timedelta(days=held), 100 + amount, 1, 0, 0, "signal")


def test_financial_year():
    assert financial_year(date(2024, 3, 31)) == "FY2023-24" and financial_year(date(2024, 4, 1)) == "FY2024-25"


def test_long_term_gain_above_exemption():
    t = estimate_tax([gain(date(2023, 5, 1), 400, 300_000)], TAX)   # exits 2024-06-04
    assert t.total == approx(22_750) and t.by_fy == {"FY2024-25": approx(22_750)}


def test_short_term_gains_net_within_year():
    t = estimate_tax([gain(date(2024, 5, 1), 30, 50_000), gain(date(2024, 6, 3), 30, -20_000)], TAX)
    assert t.total == approx(6_240)


def test_held_exactly_365_days_is_short_term():
    assert estimate_tax([gain(date(2023, 6, 1), 365, 10_000)], TAX).total == approx(2_080)


def test_short_term_loss_carries_forward_against_long_term_gain():
    t = estimate_tax([gain(date(2023, 6, 1), 61, -40_000),            # exits 2023-08-01, FY2023-24
                      gain(date(2023, 6, 1), 459, 200_000)], TAX)    # exits 2024-09-02, long term
    assert t.by_fy == {"FY2023-24": 0.0, "FY2024-25": approx(4_550)} and t.total == approx(4_550)


def test_no_trades_no_tax():
    assert estimate_tax([], TAX).total == 0 and estimate_tax([], TAX).by_fy == {}
