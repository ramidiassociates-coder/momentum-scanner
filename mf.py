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
    r.encoding = "utf-8"  # AMFI files are UTF-8 (fund names contain ’ etc.)
    return r.text


def _columns(text: str, legacy: dict) -> dict:
    """Column positions from the file's header line ('Scheme Code;...'). AMFI has changed the
    column order before, so positions are looked up by name; `legacy` is the fallback."""
    for line in text.splitlines()[:5]:
        if line.startswith("Scheme Code"):
            h = [c.strip().lower() for c in line.split(";")]
            find = lambda *keys: next((i for i, c in enumerate(h) if any(k == c for k in keys)), None)
            cols = {"name": find("scheme name", "nav name"), "nav": find("net asset value"),
                    "date": find("date"), "plan": find("plan"), "option": find("option")}
            if cols["name"] is not None and cols["nav"] is not None:
                return cols
    return legacy


def _norm_category(cat: str) -> str:
    """AMFI writes the same category several ways ('Equity Scheme - Flexi Cap Fund' and
    'Equity Schemes - Flexi Cap Fund', curly vs straight apostrophes, extra spaces); without this
    one category is split in two and the ranks are wrong."""
    c = re.sub(r"\s+", " ", cat.replace("’", "'")).strip()
    c = re.sub(r"\s*-\s*", " - ", c)
    c = re.sub(r"^(Equity|Debt|Hybrid|Other|Solution Oriented) Schemes\b", r"\1 Scheme", c, flags=re.I)
    c = c.replace(" ** ", " ").replace("**", "")
    return CATEGORY_ALIASES.get(c, c)


# same SEBI category under two AMFI labels
CATEGORY_ALIASES = {
    "Equity Scheme - ELSS - Tax Saver Fund": "Equity Scheme - ELSS",
    "Equity Scheme - Sectoral Fund": "Equity Scheme - Sectoral/ Thematic",
    "Equity Scheme - Thematic Fund": "Equity Scheme - Sectoral/ Thematic",
    "Hybrid Scheme - Equity Savings Fund": "Hybrid Scheme - Equity Savings",
    "Hybrid Scheme - Multi Asset Allocation Fund": "Hybrid Scheme - Multi Asset Allocation",
    "Hybrid Scheme - Dynamic Asset Allocation or Balanced Advantage":
        "Hybrid Scheme - Balanced Advantage Fund/ Dynamic Asset Allocation",
}


def parse_nav_all(text: str) -> pd.DataFrame:
    """AMFI NAVAll.txt -> one row per scheme with its category and fund house."""
    col = _columns(text, {"name": 3, "nav": 4, "date": 5, "plan": None, "option": None})
    need = max(v for v in col.values() if v is not None) + 1
    rows, category, amc = [], "", ""
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("Scheme Code"):
            continue
        if ";" not in line:
            m = re.match(r"(Open Ended|Close Ended|Interval Fund)[^(]*\((.+)\)", line)
            if m:
                category = f"{m.group(1)}|{_norm_category(m.group(2))}"
            else:
                amc = line
            continue
        p = [c.strip() for c in line.split(";")]
        if len(p) < need:
            continue
        try:
            nav = float(p[col["nav"]])
        except ValueError:
            continue
        # newer files keep plan / option in their own columns: add them to the name so each
        # row is self-describing ("X Fund - Direct Plan - Growth Option")
        name = p[col["name"]]
        extra = [p[col[k]] for k in ("plan", "option") if col.get(k) is not None and p[col[k]] not in ("", "-")]
        extra = [e for e in extra if e.lower() not in name.lower()]
        if extra:
            name = " - ".join([name] + extra)
        rows.append({"code": p[0], "name": name, "nav": nav, "nav_date": p[col["date"]],
                     "category": category, "amc": amc})
    df = pd.DataFrame(rows, columns=["code", "name", "nav", "nav_date", "category", "amc"])
    if df.empty:
        raise ValueError("AMFI NAVAll.txt: no scheme rows parsed (format changed?)")
    df[["structure", "category"]] = df.category.str.split("|", n=1, expand=True)
    return df


def parse_nav_hist(text: str) -> pd.Series:
    """AMFI historical NAV report -> Series code -> NAV."""
    col = _columns(text, {"nav": 4})
    out = {}
    for line in text.splitlines():
        p = line.split(";")
        if len(p) > col["nav"] and p[0].strip().isdigit():
            try:
                out[p[0].strip()] = float(p[col["nav"]])
            except ValueError:
                pass
    return pd.Series(out, dtype=float)


def nav_on(date: dt.date, tries: int = 6) -> tuple[dt.date | None, pd.Series]:
    """All schemes' NAV on the last business day on or before `date`."""
    for k in range(tries):
        d = date - dt.timedelta(days=k)
        if d.weekday() >= 5:  # weekends: only liquid/overnight funds publish, so the file looks valid but isn't
            continue
        try:
            s = parse_nav_hist(_get(NAV_HIST, params={"frmdt": f"{d:%d-%b-%Y}", "todt": f"{d:%d-%b-%Y}"},
                                    timeout=90))
        except Exception as e:
            print(f"[mf] NAV history {d}: {e}")
            continue
        if len(s) > 2000:  # a full business day has ~8,000+ rows; holidays have only daily-NAV funds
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
    df.loc[df.peers < 5, "consistency"] = np.nan  # a rank among 1-4 funds says nothing (a lone fund scored 100)
    df["top_quartile_all"] = (pct >= 0.75).all(axis=1)
    df["asof"] = asof.isoformat()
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


# ------------------------------------------------------------------ low-risk / steady funds
LOWRISK_OUT = RESULTS / "mf_lowrisk.csv"
# share classes closed to new money (they share the fund's NAV history, so they would otherwise be picked):
# unclaimed-redemption/dividend pools, discontinued plans, investor-education pools, old retail and
# institutional plans (Franklin's open "Super Institutional" plan is kept) and segregated side-pockets
NOT_INVESTABLE = (r"unclaimed|discontinued|investor education|\bretail\b|(?<!super )\binstitutional\b|"
                  r"segregated portfolio\s*\d|side pocket")
# (group, plain-language risk note, [(label, category substring, optional name regex, exclude regex)])
LOW_RISK_GROUPS = [
    ("1. Very safe: park money for days to months",
     "Lowest risk of all funds. NAV almost never falls; returns are close to savings/FD rates. Small credit risk "
     "only if a borrower defaults (rare in these funds).",
     [("Overnight", "Overnight Fund", None, None), ("Liquid", "Liquid Fund", None, None)]),
    ("2. Arbitrage: low risk, equity taxation",
     "Low risk: earns the gap between cash and futures prices, so returns are steady but a single month can be "
     "flat. Best held 3 months or more.",
     [("Arbitrage", "Arbitrage Fund", None, None)]),
    ("3. Steady debt: 1 to 3+ years",
     "Low to moderate risk: NAV can dip for a few weeks when interest rates rise (gilt funds swing the most). "
     "Banking & PSU and corporate bond funds lend to strong, mostly government-linked borrowers.",
     [("Banking & PSU", "Banking and PSU", None, None), ("Corporate bond", "Corporate Bond", None, None),
      ("Gilt", "Gilt Fund", None, "10 year constant|constant maturity")]),
    ("4. Mild equity: 3 to 5+ years",
     "Moderate risk. Conservative hybrid funds hold 10-25% in shares and usually fall 5-10% at worst. Large cap and "
     "Nifty 50 index funds are equity: they can fall 25-35% in a crash, so only for 5+ years.",
     [("Conservative hybrid", "Conservative Hybrid", None, None),
      ("Large cap", "Large Cap Fund", None, None),
      ("Nifty 50 index", "Index Funds", r"nifty\s*50\b", r"next|equal|value|quality|momentum|alpha|low vol|"
                                                            r"dividend|shariah|enhanced|arbitrage|\d+\s*:\s*\d+")]),
]


def low_risk(df: pd.DataFrame | None = None, per_type: int = 3, candidates: int = 8,
             plans: tuple[str, ...] = ("Direct", "Regular"), progress=print) -> pd.DataFrame:
    """Steadiest funds in each low-risk type, chosen on returns AND smoothness.

    For each type: take funds with at least 3 years of history, keep the `candidates` best by 3Y return
    (in liquid, overnight and index funds a higher return mostly means a lower expense ratio), fetch daily
    NAVs, and rank on 3Y return, worst fall, volatility and the worst 1-year rolling return.
    """
    df = df if df is not None else build(save=False)
    rows = []
    for group, note, types in LOW_RISK_GROUPS:
        for label, cat_sub, name_re, excl_re in types:
            for plan in plans:
                c = df[df.category.fillna("").str.contains(cat_sub, case=False, regex=False)
                       & (df.plan == plan) & df["3Y"].notna()]
                if name_re:
                    c = c[c.name.str.contains(name_re, case=False, regex=True)]
                if excl_re:
                    c = c[~c.name.str.contains(excl_re, case=False, regex=True)]
                c = c[~c.name.str.contains(NOT_INVESTABLE, case=False, regex=True)]
                c = c.sort_values("3Y", ascending=False).head(candidates)
                stats = []
                for _, r in c.iterrows():
                    try:
                        _, nav = history(r["code"])
                    except Exception as e:
                        progress(f"[mf] {r['code']}: {e}")
                        continue
                    if len(nav) < 260 * 3:
                        continue
                    nav5 = nav[nav.index >= nav.index[-1] - pd.Timedelta(days=365 * 5)]
                    rs = risk_stats(nav5)
                    roll1 = rolling_series(nav5, 1)
                    stats.append({"code": r["code"], "name": r["name"], "amc": r["amc"], "plan": plan, "type": label,
                                  "group": group, "risk_note": note, "1Y": r["1Y"], "3Y": r["3Y"], "5Y": r["5Y"],
                                  "years": round((nav.index[-1] - nav.index[0]).days / 365, 1),
                                  "volatility": rs.get("volatility_3y"), "worst_fall": rs.get("max_drawdown"),
                                  "worst_1y": roll1.min() if len(roll1) else np.nan,
                                  "pct_1y_negative": (roll1 < 0).mean() if len(roll1) else np.nan})
                if not stats:
                    continue
                t = pd.DataFrame(stats)
                # higher is better for each of these; average of ranks = steadiness
                t["steady_score"] = (t["3Y"].rank(pct=True) + t.worst_fall.rank(pct=True)
                                     + (-t.volatility).rank(pct=True) + t.worst_1y.rank(pct=True)) / 4 * 100
                rows.append(t.sort_values("steady_score", ascending=False).head(per_type))
                progress(f"[mf] low-risk {label} ({plan}): {len(t)} checked")
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if not out.empty:
        out["asof"] = df["asof"].iloc[0]
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        meta, nav = history(sys.argv[1])
        print(meta)
        print({k: round(v, 4) for k, v in risk_stats(nav).items() if pd.notna(v)})
    else:
        t = build()
        try:
            lr = low_risk(t)
            lr.to_csv(LOWRISK_OUT, index=False)
            print(f"saved {len(lr)} low-risk picks to {LOWRISK_OUT}")
        except Exception as e:
            print(f"[mf] low-risk list skipped: {e}")
        print(f"{len(t):,} growth schemes, as of {t['asof'].iloc[0]}")  # t.asof is a DataFrame method
        print(t.sort_values("consistency", ascending=False)
              .head(10)[["name", "category", "plan", "1Y", "3Y", "5Y", "consistency"]].to_string(index=False))
