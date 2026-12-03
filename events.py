"""Upcoming results and dividend dates for the stocks people look at most (built daily by the GitHub Action).

Covers the 60 largest companies plus today's momentum picks and swing setups, from Yahoo Finance's company calendar.
Saves results/events.csv: ticker, name, event, date.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "results" / "events.csv"


def universe(max_n: int = 160) -> dict[str, str]:
    names: dict[str, str] = {}
    try:
        lt = pd.read_csv(ROOT / "results" / "latest.csv")
        big = lt.dropna(subset=["mcap_cr"]).sort_values("mcap_cr", ascending=False).head(60)  # largest companies
        names.update(dict(zip(big.ticker, big.name)))
        top = lt[lt.qualified].sort_values("score", ascending=False).head(80)
        names.update(dict(zip(top.ticker, top.name)))
    except Exception:
        pass
    try:
        sw = pd.read_csv(ROOT / "results" / "swing_latest.csv")
        names.update(dict(zip(sw.ticker, sw.name)))
    except Exception:
        pass
    return dict(list(names.items())[:max_n])


def build() -> pd.DataFrame:
    import yfinance as yf
    today = dt.date.today()
    rows = []
    for t, n in universe().items():
        try:
            cal = yf.Ticker(t).calendar or {}
        except Exception:
            continue
        if isinstance(cal, pd.DataFrame):
            cal = cal.iloc[:, 0].to_dict() if not cal.empty else {}
        ed = cal.get("Earnings Date")
        eds = ed if isinstance(ed, (list, tuple)) else [ed]
        for d in eds[:1]:
            if d is not None:
                rows.append({"ticker": t, "name": n, "event": "Quarterly results", "date": pd.Timestamp(d).date()})
        for k, lab in (("Ex-Dividend Date", "Ex-dividend (buy before this to get it)"),
                       ("Dividend Date", "Dividend payment")):
            if cal.get(k) is not None:
                rows.append({"ticker": t, "name": n, "event": lab, "date": pd.Timestamp(cal[k]).date()})
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[(df.date >= today - dt.timedelta(days=3)) & (df.date <= today + dt.timedelta(days=60))]
        df = df.sort_values(["date", "name"])
    df.to_csv(OUT, index=False)
    return df


if __name__ == "__main__":
    print(f"[events] {len(build())} upcoming events")
