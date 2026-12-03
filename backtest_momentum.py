"""Honest test of the Momentum picks: would buying them have beaten the Nifty?

Every month-end in the cached price history (point-in-time: only data up to that day is used) the scanner's own
rules are applied, and these portfolios are held until the next month-end, equal weight:

  * Top 20 picks   – the 20 highest-scoring qualified stocks (what the app shows first)
  * All picks      – every qualified stock
  * Top 20 by RS   – the 20 highest RS ratings, ignoring the trend checks (pure momentum)
  * All liquid     – every stock passing the liquidity filter (the "average stock")
  * Nifty 50

Costs: 0.5% round trip on the part of the portfolio that changes each month.
Caveat: today's stock list has no delisted companies (survivorship bias), which flatters every stock
portfolio a little, but not the Nifty.

Run:  python backtest_momentum.py      (uses the cached prices in data/, about 5-15 minutes)
Saves results/momentum_backtest.csv (summary) and results/momentum_backtest_monthly.csv.
"""
from __future__ import annotations

import glob
import pickle

import numpy as np
import pandas as pd

import scanner

COST = 0.005
TOP_N = 20


def _portfolios(t: pd.DataFrame) -> dict[str, list[str]]:
    liquid = t[(t.turnover_cr >= scanner.DEFAULTS["min_turnover_cr"]) & (t.price >= scanner.DEFAULTS["min_price"])]
    q = t[t.qualified].sort_values("score", ascending=False)
    return {"Top 20 picks": q.ticker.head(TOP_N).tolist(),
            "All picks": q.ticker.tolist(),
            "Top 20 by RS": liquid.sort_values("rs_rating", ascending=False).ticker.head(TOP_N).tolist(),
            "All liquid": liquid.ticker.tolist()}


def run(prices: dict[str, pd.DataFrame], months: int = 30) -> tuple[pd.DataFrame, pd.DataFrame]:
    bench = prices[scanner.BENCHMARK]["Close"]
    ends = bench.groupby(bench.index.to_period("M")).apply(lambda s: s.index[-1])
    ends = [d for d in ends if (d - bench.index[0]).days > 400][-months:]  # need ~1 year of history first
    closes = pd.DataFrame({t: df["Close"] for t, df in prices.items() if t != scanner.BENCHMARK})
    rows, prev_hold = [], {}
    for d, nxt in zip(ends[:-1], ends[1:]):
        recs = []
        for t, df in prices.items():
            if t == scanner.BENCHMARK:
                continue
            h = df.loc[:d]
            if len(h) < 130 or h.index[-1] < d - pd.Timedelta(days=5):
                continue
            try:
                m = scanner.compute_metrics(h)
            except Exception:
                continue
            if m:
                recs.append({"ticker": t, **m})
        if not recs:
            continue
        bc = bench.loc[:d]
        bench_ret = {"ret_6m": scanner._ret(bc, 126), "ret_12m": scanner._ret(bc, 252)}
        t = scanner.score(pd.DataFrame(recs), bench_ret, scanner.DEFAULTS)
        fwd = closes.loc[nxt] / closes.loc[d] - 1
        row = {"date": d.date(), "Nifty 50": bench.loc[nxt] / bench.loc[d] - 1}
        for name, hold in _portfolios(t).items():
            r = fwd.reindex(hold).dropna()
            old = prev_hold.get(name, set())
            turnover = 1.0 if not old else len(set(hold) - old) / max(len(hold), 1)
            row[name] = (r.mean() if len(r) else 0.0) - COST * turnover
            row[name + " (n)"] = len(r)
            prev_hold[name] = set(hold)
        rows.append(row)
        print(f"[momentum] {d.date()}: {row['Top 20 picks (n)']} top picks, {row['All picks (n)']} qualified")
    monthly = pd.DataFrame(rows).set_index("date")
    names = ["Top 20 picks", "All picks", "Top 20 by RS", "All liquid", "Nifty 50"]
    summ = []
    for n in names:
        r = monthly[n]
        eq = (1 + r).cumprod()
        yrs = len(r) / 12
        summ.append({"portfolio": n, "months": len(r), "total_return": eq.iloc[-1] - 1,
                     "cagr": eq.iloc[-1] ** (1 / yrs) - 1 if yrs else np.nan,
                     "avg_month": r.mean(), "pct_months_up": (r > 0).mean(),
                     "pct_months_beat_nifty": (r > monthly["Nifty 50"]).mean() if n != "Nifty 50" else np.nan,
                     "worst_month": r.min(), "max_drawdown": (eq / eq.cummax() - 1).min()})
    return pd.DataFrame(summ), monthly


if __name__ == "__main__":
    files = sorted(glob.glob("data/prices_*.pkl"), key=lambda f: int(f.rsplit("_", 1)[1].split(".")[0]))
    if not files:
        raise SystemExit("No cached prices in data/. Run python scanner.py first.")
    with open(files[-1], "rb") as f:
        prices = pickle.load(f)
    scanner.fix_demergers(prices)
    print(f"Testing on {len(prices)} price series from {files[-1]}")
    summ, monthly = run(prices)
    pd.set_option("display.width", 200)
    print(summ.round(4).to_string(index=False))
    scanner.RESULTS_DIR.mkdir(exist_ok=True)
    summ.to_csv(scanner.RESULTS_DIR / "momentum_backtest.csv", index=False)
    monthly.to_csv(scanner.RESULTS_DIR / "momentum_backtest_monthly.csv")
    print("saved results/momentum_backtest.csv")
