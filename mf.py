"""Mutual fund screener: every open-ended Indian mutual fund scheme from AMFI, with returns,
category ranks and a consistency score; plus risk and rolling returns for any one fund.

Data (free, official): AMFI daily NAV file and AMFI historical NAV reports; per-fund history
from mfapi.in (which mirrors AMFI).

Build the table:  python mf.py          (saves results/mf_latest.csv, about 1-2 minutes)
One fund:         python mf.py 122639
"""
from __future__ import annotations

import datetime as dt
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd
import requests

RESULTS = Path(__file__).parent / "results"
OUT = RESULTS / "mf_latest.csv"
NAV_ALL = "https://www.amfiindia.com/spages/NAVAll.txt"
NAV_HIST = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
MFAPI = "https://api.mfapi.in/mf/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
PERIODS = {"1M": 30, "3M": 91, "6M": 182, "1Y": 365, "3Y": 365 * 3, "5Y": 365 * 5}
RISK_FREE = 0.065
DISCLAIMER = ("Mutual fund investments are subject to market risks; read all scheme-related documents carefully. "
              "Past performance does not guarantee future returns. This screener ranks funds on historical data "
              "only and is not investment advice or a recommendation to buy or sell any scheme.")


def _get(url: str, **kw) -> str:
    r = requests.get(url, headers=UA, timeout=kw.pop("timeout", 60), **kw)
    r.raise_for_status()
    return r.text


def parse_nav_all(text: str) -> pd.DataFrame:
    """AMFI NAVAll.txt -> one row per scheme with its category and fund house."""
    rows, category, amc = [], "", ""
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("Scheme Code"):
            continue
        if ";" not in line:
            m = re.match(r"(Open Ended|Close Ended|Interval Fund)[^(]*\((.+)\)", line)
            if m:
                category = f"{m.group(1)}|{m.group(2).strip()}"
            else:
                amc = line
            continue
        p = line.split(";")
        if len(p) < 6:
            continue
        try:
            nav = float(p[4])
        except ValueError:
            continue
        rows.append({"code": p[0].strip(), "name": p[3].strip(), "nav": nav, "nav_date": p[5].strip(),
                     "category": category, "amc": amc})
    df = pd.DataFrame(rows)
    df[["structure", "category"]] = df.category.str.split("|", n=1, expand=True)
    return df


def parse_nav_hist(text: str) -> pd.Series:
    """AMFI historical NAV report -> Series code -> NAV."""
    out = {}
    for line in text.splitlines():
        p = line.split(";")
        if len(p) >= 8 and p[0].strip().isdigit():
            try:
                out[p[0].strip()] = float(p[4])
            except ValueError:
                pass
    return pd.Series(out, dtype=float)


def nav_on(date: dt.date, tries: int = 6) -> tuple[dt.date | None, pd.Series]:
    """All schemes' NAV on the last business day on or before `date`."""
    for k in range(tries):
        d = date - dt.timedelta(days=k)
        try:
            s = parse_nav_hist(_get(NAV_HIST, params={"frmdt": f"{d:%d-%b-%Y}", "todt": f"{d:%d-%b-%Y}"},
                                    timeout=90))
        except Exception as e:
            print(f"[mf] NAV history {d}: {e}")
            continue
        if len(s) > 500:
            return d, s
    return None, pd.Series(dtype=float)


def plan_of(name: str) -> str:
    return "Direct" if re.search(r"\bdirect\b", name, re.I) else "Regular"


def is_growth(name: str) -> bool:
    n = name.lower()
    return "growth" in n and not re.search(r"idcw|dividend|bonus|payout|reinvest", n)


def build(save: bool = True) -> pd.DataFrame:
    df = parse_nav_all(_get(NAV_ALL))
    df = df[(df.structure == "Open Ended") & df.name.map(is_growth)].copy()
    df["plan"] = df.name.map(plan_of)
    asof = pd.to_datetime(df.nav_date, format="%d-%b-%Y", errors="coerce").max().date()
    for label, days in PERIODS.items():
        d, s = nav_on(asof - dt.timedelta(days=days))
        past = df.code.map(s)
        yrs = days / 365
        r = df.nav / past - 1
        df[label] = np.where(yrs > 1, (1 + r) ** (1 / yrs) - 1, r)
        print(f"[mf] {label}: NAVs for {past.notna().sum():,} schemes on {d}")
    # rank inside category and plan (1 = best), quartiles, and a consistency score
    grp = df.groupby(["category", "plan"])
    for label in ["1Y", "3Y", "5Y"]:
        df[f"rank_{label}"] = grp[label].rank(ascending=False, method="min")
        df[f"pct_{label}"] = grp[label].rank(pct=True)
    df["peers"] = grp.code.transform("size")
    pct = df[["pct_1Y", "pct_3Y", "pct_5Y"]]
    df["consistency"] = (pct.mean(axis=1) * 100).round(0)
    df.loc[pct.notna().sum(axis=1) < 2, "consistency"] = np.nan  # needs at least 3Y of history
    df["top_quartile_all"] = (pct >= 0.75).all(axis=1)
    df['asof'] = asof.isoformat()
    df = df.drop(columns=[c for c in df.columns if c.startswith("pct_")])
    if save:
        RESULTS.mkdir(exist_ok=True)
        df.to_csv(OUT, index=False)
    return df


def history(code: str) -> tuple[dict, pd.Series]:
    """(meta, daily NAV series) for one scheme from mfapi.in."""
    js = requests.get(MFAPI + str(code), headers=UA, timeout=30).json()
    d = pd.DataFrame(js.get("data", []))
    if d.empty:
        return js.get("meta", {}), pd.Series(dtype=float)
    s = pd.Series(pd.to_numeric(d.nav, errors="coerce").values,
                  index=pd.to_datetime(d.date, format="%d-%m-%Y")).sort_index().dropna()
    return js.get("meta", {}), s[s > 0]


def risk_stats(nav: pd.Series) -> dict:
    """Volatility, max drawdown, Sharpe and rolling-return statistics from daily NAVs."""
    if len(nav) < 260:
        return {}
    daily = nav.pct_change().dropna()
    last3 = daily[daily.index >= daily.index[-1] - pd.Timedelta(days=365 * 3)]
    vol = last3.std() * np.sqrt(252)
    yrs = (nav.index[-1] - nav.index[0]).days / 365
    cagr3 = (nav.iloc[-1] / nav[nav.index <= nav.index[-1] - pd.Timedelta(days=365 * 3)].iloc[-1]) ** (1 / 3) - 1 \
        if yrs >= 3 else np.nan
    dd = nav / nav.cummax() - 1
    out = {"volatility_3y": vol, "max_drawdown": dd.min(), "current_drawdown": dd.iloc[-1],
           "sharpe_3y": (cagr3 - RISK_FREE) / vol if vol and pd.notna(cagr3) else np.nan,
           "since_launch_cagr": (nav.iloc[-1] / nav.iloc[0]) ** (1 / yrs) - 1 if yrs >= 1 else np.nan}
    # rolling returns on a business-day grid
    b = nav.resample("B").last().ffill()
    for yrs_, lab in ((1, "1Y"), (3, "3Y")):
        n = 252 * yrs_
        if len(b) > n + 20:
            rr = (b / b.shift(n)) ** (1 / yrs_) - 1
            rr = rr.dropna()
            out.update({f"roll_{lab}_min": rr.min(), f"roll_{lab}_median": rr.median(), f"roll_{lab}_max": rr.max(),
                        f"roll_{lab}_pct_above_10": (rr > 0.10).mean(), f"roll_{lab}_pct_negative": (rr < 0).mean()})
    return out


def rolling_series(nav: pd.Series, years: int = 3) -> pd.Series:
    b = nav.resample("B").last().ffill()
    return ((b / b.shift(252 * years)) ** (1 / years) - 1).dropna()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        meta, nav = history(sys.argv[1])
        print(meta)
        print({k: round(v, 4) for k, v in risk_stats(nav).items() if pd.notna(v)})
    else:
        t = build()
        print(f"{len(t):,} growth schemes, as of {t['asof'].iloc[0]}")
        print(t.sort_values("consistency", ascending=False)
              .head(10)[["name", "category", "plan", "1Y", "3Y", "5Y", "consistency"]].to_string(index=False))
