"""Estimated Indian capital-gains tax on a list of trades.

A simplified estimate, not tax advice:
- a gain is long term when held more than `long_term_after_days`;
- within a financial year a short-term loss first offsets long-term gains;
- carried short-term losses offset short-term then long-term gains; carried long-term
  losses offset long-term gains only; the 8-year carry-forward limit is not modelled;
- the yearly long-term exemption applies after set-off; cess applies on top; surcharge is ignored.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from lab.config import TaxConfig
from lab.engine.trade import Trade


def financial_year(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"FY{start}-{(start + 1) % 100:02d}"


@dataclass(frozen=True)
class TaxEstimate:
    total: float
    by_fy: dict[str, float]


def estimate_tax(trades: Sequence[Trade], cfg: TaxConfig) -> TaxEstimate:
    st_by_fy: dict[str, float] = defaultdict(float)
    lt_by_fy: dict[str, float] = defaultdict(float)
    for t in trades:
        fy = financial_year(t.exit_date)
        bucket = lt_by_fy if t.holding_days > cfg.long_term_after_days else st_by_fy
        bucket[fy] += t.pnl
    years = sorted(set(st_by_fy) | set(lt_by_fy))

    st_carry = lt_carry = 0.0
    by_fy: dict[str, float] = {}
    for fy in years:
        st, lt = st_by_fy[fy], lt_by_fy[fy]
        if st < 0 and lt > 0:
            use = min(-st, lt); st += use; lt -= use
        use = min(st_carry, max(st, 0.0)); st -= use; st_carry -= use
        use = min(st_carry, max(lt, 0.0)); lt -= use; st_carry -= use
        use = min(lt_carry, max(lt, 0.0)); lt -= use; lt_carry -= use
        if st < 0:
            st_carry += -st; st = 0.0
        if lt < 0:
            lt_carry += -lt; lt = 0.0
        taxable_lt = max(0.0, lt - cfg.ltcg_exemption_inr_per_fy)
        by_fy[fy] = (st * cfg.stcg_rate + taxable_lt * cfg.ltcg_rate) * (1 + cfg.cess_rate)
    return TaxEstimate(sum(by_fy.values()), by_fy)
