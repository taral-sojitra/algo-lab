"""One self-contained HTML page per run. Every number carries a one-line plain explanation."""
from __future__ import annotations

import html
import json

import pandas as pd
import plotly.graph_objects as go

from lab.results.artifacts import StoredRun

EXPLANATIONS: dict[str, str] = {
    "final_after_tax": "What the money would be worth at the end, after every cost and the estimated tax.",
    "total_return_after_tax": "How much the money grew over the whole window, after costs and estimated tax.",
    "cagr_after_tax": "The steady yearly growth rate that gives the same end result, after costs and tax.",
    "max_drawdown": "The biggest fall from a previous high: how much you would have watched disappear before it recovered.",
    "worst_month": "The worst single calendar month. Ask yourself whether you would have kept going after it.",
    "losing_months_share": "The share of months that ended lower than they started.",
    "volatility_annual": "How much the value bounced around day to day, scaled to a year. Lower is a calmer ride.",
    "time_in_market": "The share of trading days the money was invested rather than sitting in cash.",
    "trades": "How many round trips were made. Each one pays costs and can trigger tax.",
    "win_rate": "The share of trades that made money after costs. A low win rate is fine if the wins are big.",
    "avg_win": "The average profit on a winning trade, after costs.",
    "avg_loss": "The average loss on a losing trade, after costs. Compare it with the average win.",
    "expectancy": "The average profit per trade, wins and losses together. Below zero means there is no edge.",
    "largest_losses": "The three worst trades. Big single losses are what end trading careers.",
    "costs_paid": "Trading taxes, exchange, regulator, stamp and depository charges paid on every buy and sell.",
    "slippage_paid": "Money lost because fills happen a little worse than the quoted price.",
    "tax": "Estimated tax on realised gains and cash interest, paid each April, plus the final sale. An estimate, not advice.",
    "dividends": "Estimated dividends received while invested.",
}

LABELS = {
    "final_after_tax": "Final value after tax", "total_return_after_tax": "Total return after tax",
    "cagr_after_tax": "Yearly growth after tax", "max_drawdown": "Worst fall from a high",
    "worst_month": "Worst month", "losing_months_share": "Losing months", "volatility_annual": "Volatility",
    "time_in_market": "Time invested", "trades": "Trades", "win_rate": "Winning trades",
    "avg_win": "Average win", "avg_loss": "Average loss", "expectancy": "Profit per trade",
    "largest_losses": "Largest losses", "costs_paid": "Costs paid", "slippage_paid": "Slippage",
    "tax": "Estimated tax", "dividends": "Dividends",
}
_MONEY = {"final_after_tax", "avg_win", "avg_loss", "expectancy", "costs_paid", "slippage_paid", "tax", "dividends"}
_PCT = {"total_return_after_tax", "cagr_after_tax", "max_drawdown", "worst_month", "losing_months_share",
        "volatility_annual", "time_in_market", "win_rate"}

CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:960px;margin:32px auto;padding:0 16px;color:#1d1d1f;line-height:1.45}
h1{font-size:24px;margin-bottom:4px}h2{font-size:18px;margin-top:32px;border-bottom:1px solid #ddd;padding-bottom:4px}
.lead{font-size:16px}.muted{color:#666;font-size:13px}
.banner{padding:10px 14px;border-radius:6px;margin:8px 0;font-weight:600}
.warn{background:#fff4e5;border:1px solid #f0b35a}.alert{background:#fdecea;border:1px solid #e57373}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:6px 8px;text-align:right;border-bottom:1px solid #eee}
th:first-child,td:first-child{text-align:left}tr.explain td{color:#666;font-size:12px;text-align:left;border-bottom:1px solid #ddd;padding-top:0}
"""


def inr(x: float | None) -> str:
    if x is None:
        return "—"
    sign = "-" if x < 0 else ""
    digits = str(int(round(abs(x))))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"{sign}₹{digits}"


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def _value(key: str, m: dict) -> str:
    if key == "tax":
        return inr(m.get("tax"))
    v = m.get(key)
    if key == "largest_losses":
        return ", ".join(inr(x) for x in v) if v else "none"
    if key == "trades":
        return str(v)
    if key in _MONEY:
        return inr(v)
    if key in _PCT:
        return pct(v)
    return html.escape(str(v))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def variants_line(strategy: str, variants: int, runs: int, unlocks: int) -> str:
    return (f"{_plural(variants, 'variant')} of {strategy} tried "
            f"({_plural(runs, 'run')}, hold-out opened {_plural(unlocks, 'time')} by any strategy)")


def _charts(equity: pd.DataFrame) -> str:
    dates = pd.to_datetime(equity["date"])
    eq = go.Figure()
    eq.add_trace(go.Scatter(x=dates, y=equity["strategy"], name="Strategy", line={"width": 1.6}))
    eq.add_trace(go.Scatter(x=dates, y=equity["benchmark"], name="Buy and hold", line={"width": 1.6}))
    eq.update_layout(title="Value of the account (before tax)", height=380, margin={"l": 60, "r": 20, "t": 50, "b": 40},
                     yaxis_title="₹", legend={"orientation": "h"})
    dd = go.Figure()
    for col, name in (("strategy", "Strategy"), ("benchmark", "Buy and hold")):
        dd.add_trace(go.Scatter(x=dates, y=(equity[col] / equity[col].cummax() - 1) * 100, name=name,
                                line={"width": 1.2}))
    dd.update_layout(title="Fall from previous high (%)", height=300, margin={"l": 60, "r": 20, "t": 50, "b": 40},
                     yaxis_title="%", legend={"orientation": "h"})
    return (eq.to_html(full_html=False, include_plotlyjs=True)
            + dd.to_html(full_html=False, include_plotlyjs=False))


def _checks_section(checks: dict) -> str:
    esc = html.escape
    rows = "".join(f"<tr><td>{c['number']}</td><td>{esc(c['name'])}</td>"
                   f"<td>{'PASS' if c['passed'] else 'FAIL'}</td><td style='text-align:left'>{esc(c['detail'])}</td></tr>"
                   for c in checks["results"])
    fs, fb = checks.get("planned_fall_strategy"), checks.get("planned_fall_benchmark")
    fall = ("Not enough months to estimate the worst fall to plan for." if fs is None or fb is None else
            f"Worst fall to plan for (95% of {checks['reshuffles']:,} resampled histories stay above it): "
            f"strategy {pct(fs)}, buy and hold {pct(fb)}.")
    verdict = checks["verdict"]
    total = checks.get("variants_total")
    bar = (f" The random-timing bar counted {total} variant{'' if total == 1 else 's'} of all strategies tried "
           "on this data." if total else "")
    return (f"<h2>Robustness checks: {esc(verdict)}</h2>"
            f"<p>PASS needs every check to pass. The random-timing bar rises with every variant tried.{esc(bar)}</p>"
            f"<table><tr><th>#</th><th>Check</th><th>Result</th><th>Detail</th></tr>{rows}</table>"
            f"<p>{esc(fall)}</p>")


def _screen_section(screen: dict) -> str:
    esc = html.escape
    rows = "".join(f"<tr><td>{c['number']}</td><td>{esc(c['name'])}</td>"
                   f"<td>{'PASS' if c['passed'] else 'FAIL'}</td><td style='text-align:left'>{esc(c['detail'])}</td></tr>"
                   for c in screen["results"])
    result = "survived" if screen.get("survived") else "out"
    return (f"<h2>Screen checks: {result}</h2>"
            "<p>`lab screen` runs every check except random timing. Survivors go on to the full `lab check`.</p>"
            f"<table><tr><th>#</th><th>Check</th><th>Result</th><th>Detail</th></tr>{rows}</table>")


def build_report(stored: StoredRun) -> str:
    m = stored.meta
    sm, bm = m["strategy_metrics"], m["benchmark_metrics"]
    esc = html.escape
    parts: list[str] = []
    title = f"{m['strategy']} on {m['symbol']}"
    parts.append(f"<h1>{esc(title)}</h1>")
    parts.append(f"<p class='muted'>Run {esc(m['run_id'])} · {esc(m['start'])} to {esc(m['end'])} · "
                 f"settings {esc(json.dumps(m['params']))}</p>")

    if m["data_source"] == "synthetic":
        parts.append("<div class='banner alert'>Synthetic data — these are not market prices. "
                     "Use it to check the lab works, never to judge a strategy.</div>")
    if not (m["costs_verified"] and m["tax_verified"]):
        parts.append("<div class='banner warn'>Cost or tax rates not yet verified — check config/lab.toml "
                     "against current Zerodha charges and tax rules before trusting these numbers.</div>")
    issues = m.get("data_issues") or {}
    if issues:
        total = sum(issues.values())
        kinds = ", ".join(f"{k} {v}" for k, v in sorted(issues.items()))
        examples = "".join(f"<br>{esc(e)}" for e in m.get("data_issue_examples", []))
        parts.append(f"<div class='banner alert'>Data checks found {total} problem{'' if total == 1 else 's'} "
                     f"in the candles this run used ({esc(kinds)}). Check them with `lab data validate` before "
                     f"trusting this result.{examples}</div>")
    if m["holdout_unlocked"]:
        parts.append(f"<div class='banner warn'>Hold-out unlocked: {esc(m['unlock_reason'] or '')}</div>")

    parts.append(f"<p class='lead'>After costs and estimated tax, {esc(m['strategy'])} turned "
                 f"{inr(m['capital'])} into <b>{inr(sm['final_after_tax'])}</b>. Buy and hold turned it into "
                 f"<b>{inr(bm['final_after_tax'])}</b>.</p>")

    parts.append("<h2>Strategy against buy and hold</h2><table><tr><th></th><th>Strategy</th><th>Buy and hold</th></tr>")
    for key in EXPLANATIONS:
        parts.append(f"<tr><td>{LABELS[key]}</td><td>{_value(key, sm)}</td><td>{_value(key, bm)}</td></tr>"
                     f"<tr class='explain'><td colspan='3'>{EXPLANATIONS[key]}</td></tr>")
    parts.append("</table>")

    parts.append(f"<p><b>{esc(variants_line(m['strategy'], m['variants_tried'], m['runs_total'], m['unlocks']))}</b>. "
                 "The more variants you try, the more likely it is that the best one simply got lucky.</p>")

    if stored.checks:
        parts.append(_checks_section(stored.checks))
    if stored.screen:
        parts.append(_screen_section(stored.screen))

    parts.append("<h2>Charts</h2>" + _charts(stored.equity))

    parts.append("<h2>Year by year (before tax)</h2><table><tr><th>Year</th><th>Strategy</th><th>Buy and hold</th></tr>")
    for year in sorted(set(sm["yearly_returns"]) | set(bm["yearly_returns"]), key=int):
        parts.append(f"<tr><td>{year}</td><td>{pct(sm['yearly_returns'].get(year))}</td>"
                     f"<td>{pct(bm['yearly_returns'].get(year))}</td></tr>")
    parts.append("</table>")

    parts.append("<h2>Trades</h2>")
    trades = stored.strategy_trades
    if trades.empty:
        parts.append("<p>No trades in this window.</p>")
    else:
        parts.append("<table><tr><th>Bought</th><th>Price</th><th>Sold</th><th>Price</th><th>Why sold</th>"
                     "<th>Profit after costs</th></tr>")
        for t in trades.itertuples():
            parts.append(f"<tr><td>{t.entry_date:%Y-%m-%d}</td><td>{t.entry_price:,.2f}</td>"
                         f"<td>{t.exit_date:%Y-%m-%d}</td><td>{t.exit_price:,.2f}</td>"
                         f"<td>{esc(str(t.exit_reason))}</td><td>{inr(t.pnl)}</td></tr>")
        parts.append("</table>")

    parts.append("<h2>Run details</h2><table>")
    details = [
        ("Window", f"{m['start']} to {m['end']}"), ("Symbol", m["symbol"]), ("Data source", m["data_source"]),
        ("Dividends", m["dividend_method"]), ("Tax", m.get("tax_method", "not recorded")),
        ("Starting capital", inr(m["capital"])),
        ("Cash earns", f"{pct(m['cash_rate_annual'])} a year"), ("Hold-out starts", m["holdout_start"]),
        ("Code version", m["code_version"]), ("Config sha256", m["config_sha256"]),
        ("Open position", "An open position is valued as if sold at the last close, after costs."),
    ]
    for label, value in details:
        parts.append(f"<tr><td>{label}</td><td style='text-align:left'>{esc(str(value))}</td></tr>")
    parts.append("</table>")

    body = "\n".join(parts)
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{esc(title)}</title>"
            f"<style>{CSS}</style></head><body>{body}</body></html>")
