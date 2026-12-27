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
STALE_DAYS = 30  # a share class with no NAV for a month is merged / wound up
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
    c = CATEGORY_ALIASES.get(c, c)
    # AMFI now files some schemes under a second set of headings ("Income/Debt Oriented Schemes - Short Term
    # Fund", "Index Funds - Equity Funds"); map them onto the SEBI categories so each fund is ranked against
    # all of its real peers
    for pat, new in NEW_HEADINGS:
        if re.fullmatch(pat, c, flags=re.I):
            return new
    return c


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


_DEBT = "Debt Scheme - "
NEW_HEADINGS = [
    (r"Income/Debt Oriented Schemes - Overnight Fund", _DEBT + "Overnight Fund"),
    (r"Income/Debt Oriented Schemes - Liquid Fund", _DEBT + "Liquid Fund"),
    (r"Income/Debt Oriented Schemes - Money Market Fund", _DEBT + "Money Market Fund"),
    (r"Income/Debt Oriented Schemes - Ultra Short Term Fund", _DEBT + "Ultra Short Duration Fund"),
    (r"Income/Debt Oriented Schemes - Ultra Short to Short Term Fund", _DEBT + "Low Duration Fund"),
    (r"Income/Debt Oriented Schemes - Short Term Fund", _DEBT + "Short Duration Fund"),
    (r"Income/Debt Oriented Schemes - Medium Term Fund", _DEBT + "Medium Duration Fund"),
    (r"Income/Debt Oriented Schemes - Medium to Long Term Fund", _DEBT + "Medium to Long Duration Fund"),
    (r"Income/Debt Oriented Schemes - Long Term Fund", _DEBT + "Long Duration Fund"),
    (r"Income/Debt Oriented Schemes - Dynamic Term Fund", _DEBT + "Dynamic Bond"),
    (r"Income/Debt Oriented Schemes - Corporate Bond Fund", _DEBT + "Corporate Bond Fund"),
    (r"Income/Debt Oriented Schemes - Credit Risk Fund", _DEBT + "Credit Risk Fund"),
    (r"Income/Debt Oriented Schemes - Banking and PSU( Debt)? Fund", _DEBT + "Banking and PSU Fund"),
    (r"Income/Debt Oriented Schemes - Gilt Fund", _DEBT + "Gilt Fund"),
    (r"Income/Debt Oriented Schemes - 10 - year Constant Maturity Gilt Fund",
     _DEBT + "Gilt Fund with 10 year constant duration"),
    (r"Income/Debt Oriented Schemes - Floating Interest Rates? Fund", _DEBT + "Floater Fund"),
    (r"Index Funds - .*", "Other Scheme - Index Funds"),
    (r"Fund of Funds Scheme \(Domestic\).*", "Other Scheme - FoF Domestic"),
    (r"Overseas Fund of Funds.*", "Other Scheme - FoF Overseas"),
    (r"Exchange Traded Funds \(ETFs\) - Gold ETF", "Other Scheme - Gold ETF"),
    (r"Exchange Traded Funds \(ETFs\) - .*", "Other Scheme - Other ETFs"),
    (r"Children's Fund.*", "Solution Oriented Scheme - Children's Fund"),
]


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
        # ~1,100 open-ended rows (Motilal Oswal Midcap, ICICI Pru Corporate Bond, ...) have blank plan AND
        # option and a bare scheme name, so plan / growth can't be told apart: flag them for _fill_bare_names
        bare = not extra and not re.search(r"growth|idcw|dividend|bonus|direct|regular", name, re.I)
        extra = [e for e in extra if e.lower() not in name.lower()]
        if extra:
            name = " - ".join([name] + extra)
        rows.append({"code": p[0], "name": name, "nav": nav, "nav_date": p[col["date"]],
                     "category": category, "amc": amc, "bare": bare})
    df = pd.DataFrame(rows, columns=["code", "name", "nav", "nav_date", "category", "amc", "bare"])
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


def _hist_names(date: dt.date, tries: int = 6) -> dict:
    """code -> full scheme name from AMFI's NAV history report (it still spells out plan and option,
    e.g. 'Motilal Oswal Midcap Fund-Direct Plan-Growth Option', where NAVAll.txt now has a bare name)."""
    for k in range(tries):
        d = date - dt.timedelta(days=k)
        if d.weekday() >= 5:
            continue
        try:
            text = _get(NAV_HIST, params={"frmdt": f"{d:%d-%b-%Y}", "todt": f"{d:%d-%b-%Y}"}, timeout=90)
        except Exception as e:
            print(f"[mf] NAV history names {d}: {e}")
            continue
        col = _columns(text, {"name": 1, "plan": None, "option": None})
        out = {}
        for line in text.splitlines():
            p = [c.strip() for c in line.split(";")]
            if len(p) > col["name"] and p[0].isdigit():
                parts = [p[col["name"]]] + [p[col[k]] for k in ("plan", "option")
                                             if col.get(k) is not None and len(p) > col[k] and p[col[k]] not in ("", "-")]
                out[p[0]] = " - ".join(parts)
        if len(out) > 2000:
            return out
    return {}


def _fill_bare_names(df: pd.DataFrame) -> pd.DataFrame:
    """Give live rows with a bare scheme name (no plan / option) a usable name, so growth plans aren't dropped:
    1. take the full name from AMFI's NAV history report when it says growth / IDCW;
    2. otherwise, if it is the only share class of that scheme (mostly ETFs), treat it as growth;
    3. otherwise leave it out (can't tell plan or option apart)."""
    if "bare" not in df or not df.bare.any():
        return df.drop(columns=["bare"], errors="ignore")
    df = df.copy()
    navd = pd.to_datetime(df.nav_date, format="%d-%b-%Y", errors="coerce")
    asof = navd.max()
    live = df.bare & (df.structure == "Open Ended") & (navd >= asof - pd.Timedelta(days=STALE_DAYS))
    informative = lambda n: bool(re.search(r"growth|idcw|dividend|bonus|payout|reinvest", n or "", re.I))
    full = _hist_names(asof.date())
    hist = live & df.code.map(lambda c: informative(full.get(c)))
    df.loc[hist, "name"] = df.loc[hist, "code"].map(full)
    left = live & ~hist
    size = df.groupby(["amc", "category", "name"]).code.transform("size")
    single = left & (size == 1)
    df.loc[single, "name"] = df.loc[single, "name"] + " - Growth"
    print(f"[mf] live open-ended rows without plan/option: {int(live.sum())}; named from AMFI NAV history "
          f"{int(hist.sum())}, single share class {int(single.sum())}, "
          f"still unknown (skipped) {int((left & ~single).sum())}")
    return df.drop(columns=["bare"])


def adjust_unit_changes(nav: pd.Series) -> pd.Series:
    """Undo unit splits and face-value changes in a daily NAV series. A fund's NAV never doubles or halves in one
    day by itself: such a jump means the units were re-cut (UTI Liquid 10 to 1, gold ETFs 100 to 1), and investors
    neither gained nor lost. Earlier NAVs are rescaled so that day shows no change."""
    if len(nav) < 2:
        return nav
    step = nav / nav.shift(1)
    jump = step.where((step > 1.9) | (step < 0.55), 1.0).fillna(1.0)
    if (jump == 1.0).all():
        return nav
    after = jump[::-1].cumprod()[::-1].shift(-1).fillna(1.0)   # product of all later jumps
    return nav * after


# a change over the period (new NAV / old NAV) outside this range is far more likely a unit split than a real move
PLAUSIBLE = {"1M": (0.6, 1.7), "3M": (0.55, 2.0), "6M": (0.5, 2.5), "1Y": (0.45, 3.0), "3Y": (0.4, 5.5), "5Y": (0.35, 9.0)}


def _fix_split_returns(df: pd.DataFrame, asof: dt.date) -> pd.DataFrame:
    """Funds whose return looks impossible: recompute from the split-adjusted daily NAVs, blank if not available."""
    df = df.copy()
    odd = pd.Series(False, index=df.index)
    for lab, (lo, hi) in PLAUSIBLE.items():
        if lab in df:
            yrs = PERIODS[lab] / 365
            ratio = (1 + df[lab]) ** (yrs if yrs > 1 else 1)
            odd |= df[lab].notna() & ((ratio < lo) | (ratio > hi))
    _prefetch(df.code[odd].tolist())
    for i in df.index[odd]:
        nav = _nav(df.at[i, "code"])
        for lab, days in PERIODS.items():
            yrs = days / 365
            past = nav[nav.index <= pd.Timestamp(asof - dt.timedelta(days=days))] if len(nav) else nav
            if not len(past) or (pd.Timestamp(asof - dt.timedelta(days=days)) - past.index[-1]).days > 10:
                df.at[i, lab] = np.nan
                continue
            g = float(nav.iloc[-1] / past.iloc[-1])
            df.at[i, lab] = g ** (1 / yrs) - 1 if yrs > 1 else g - 1
    print(f"[mf] {int(odd.sum())} schemes with a unit split or odd jump: returns recomputed from daily NAVs")
    return df


def build(save: bool = True) -> pd.DataFrame:
    df = _fill_bare_names(parse_nav_all(_get(NAV_ALL)))
    df = df[(df.structure == "Open Ended") & df.name.map(is_growth)].copy()
    navd = pd.to_datetime(df.nav_date, format="%d-%b-%Y", errors="coerce")
    # AMFI keeps merged / wound-up share classes with their last NAV (some from 2018-2019): not investable
    df = df[(navd >= navd.max() - pd.Timedelta(days=STALE_DAYS)) & (df.nav > 0)].copy()  # NAV 0 = scheme matured
    df["plan"] = df.name.map(plan_of)
    asof = navd.max().date()
    for label, days in PERIODS.items():
        d, s = nav_on(asof - dt.timedelta(days=days))
        past = df.code.map(s)
        yrs = days / 365
        r = df.nav / past - 1
        df[label] = np.where(yrs > 1, (1 + r) ** (1 / yrs) - 1, r)
        print(f"[mf] {label}: NAVs for {past.notna().sum():,} schemes on {d}")
    df = _fix_split_returns(df, asof)
    df["asof"] = asof.isoformat()
    df = rank(df)
    if save:
        RESULTS.mkdir(exist_ok=True)
        df.to_csv(OUT, index=False)
    return df


def rank(df: pd.DataFrame) -> pd.DataFrame:
    """Rank inside category and plan (1 = best), peers, consistency and top-quartile flag."""
    df = df.copy()
    df["category"] = df.category.fillna("").map(_norm_category)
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
    return df.drop(columns=[c for c in df.columns if c.startswith("pct_")])


def history(code: str) -> tuple[dict, pd.Series]:
    """(meta, daily NAV series) for one scheme from mfapi.in."""
    js = requests.get(MFAPI + str(code), headers=UA, timeout=30).json()
    d = pd.DataFrame(js.get("data", []))
    if d.empty:
        return js.get("meta", {}), pd.Series(dtype=float)
    s = pd.Series(pd.to_numeric(d.nav, errors="coerce").values,
                  index=pd.to_datetime(d.date, format="%d-%m-%Y")).sort_index().dropna()
    return js.get("meta", {}), adjust_unit_changes(s[s > 0])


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
                _prefetch(c.code.tolist())
                for _, r in c.iterrows():
                    nav = _nav(r["code"])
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


# ------------------------------------------------------------------ best funds by category
BEST_OUT = RESULTS / "mf_best.csv"
NIFTY50_RE = r"nifty\s*50\b"
NIFTY50_EXCL = (r"next|equal|value|quality|momentum|alpha|low vol|dividend|shariah|enhanced|arbitrage|"
                r"\d+\s*:\s*\d+|g-sec|sdl|bond")
# label, category regex (full match on our normalised category), optional name regex, optional exclude regex
BEST_CATEGORIES = [
    ("Large cap", r"Equity Scheme - Large Cap Fund", None, None),
    ("Flexi cap", r"Equity Scheme - Flexi Cap Fund", None, None),
    ("Large & mid cap", r"Equity Scheme - Large & Mid Cap Fund", None, None),
    ("Multi cap", r"Equity Scheme - Multi Cap Fund", None, None),
    ("Mid cap", r"Equity Scheme - Mid Cap Fund", None, None),
    ("Small cap", r"Equity Scheme - Small Cap Fund", None, None),
    ("ELSS (tax saving)", r"Equity Scheme - ELSS", None, None),
    ("Focused", r"Equity Scheme - Focused Fund", None, None),
    ("Value / contra", r"Equity Scheme - (Value|Contra) Fund", None, None),
    ("Nifty 50 index", r"Other Scheme - Index Funds", NIFTY50_RE, NIFTY50_EXCL),
    ("Aggressive hybrid", r"Hybrid Scheme - Aggressive Hybrid Fund", None, None),
    ("Balanced advantage", r"Hybrid Scheme - Balanced Advantage.*", None, None),
    ("Multi asset", r"Hybrid Scheme - Multi Asset Allocation", None, None),
    ("Conservative hybrid", r"Hybrid Scheme - Conservative Hybrid Fund", None, None),
    ("Arbitrage", r"Hybrid Scheme - Arbitrage Fund", None, None),
    ("Short duration debt", r"Debt Scheme - Short Duration Fund", None, None),
    ("Corporate bond", r"Debt Scheme - Corporate Bond Fund", None, None),
    ("Banking & PSU debt", r"Debt Scheme - Banking and PSU Fund", None, None),
    ("Liquid", r"Debt Scheme - Liquid Fund", None, None),
]
# weights of the score (each part is a percentile rank inside the category, 100 = best)
BEST_WEIGHTS = {"ret_5y": 0.20, "ret_3y": 0.10, "roll3_median": 0.20, "roll3_worst": 0.15,
                "worst_fall": 0.15, "volatility": 0.10, "beat_median": 0.10}
_HIST: dict[str, pd.Series] = {}


_HIST_ERR: dict[str, str] = {}


def _nav(code: str, tries: int = 4) -> pd.Series:
    """Cached NAV history. mfapi.in drops / refuses requests in bursts (8 threads lost 706 of 1,260 histories,
    incl. every Direct mid cap fund), so retry with a growing pause before giving up."""
    import time
    code = str(code)
    if code not in _HIST:
        s, err = pd.Series(dtype=float), ""
        for k in range(tries):
            try:
                s = history(code)[1]
                if not s.empty or (err == "empty" and k >= 1):  # empty twice: the scheme has no history
                    break
                err = "empty"
            except Exception as e:
                err = type(e).__name__
            if k < tries - 1:
                time.sleep(2 * (k + 1))
        _HIST[code] = s
        if s.empty:
            _HIST_ERR[code] = err
    return _HIST[code]


def _prefetch(codes: list[str], workers: int = 4) -> None:
    from concurrent.futures import ThreadPoolExecutor
    todo = [str(c) for c in codes if str(c) not in _HIST]
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(_nav, todo))


def _drop_twins(t: pd.DataFrame, tol: float = 0.002) -> pd.DataFrame:
    """Old share classes of one portfolio (Edelweiss Large Cap 'Plan B' and 'Plan C', ...) are the same fund
    listed twice: keep one per fund house when 5Y, 3Y and typical rolling 3Y returns all agree within 0.2% a
    year, preferring the standard 'Regular Plan' / 'Direct Plan' row."""
    t = t.assign(_std=~t.name.str.contains(r"\b(?:regular|direct) plan\b", case=False)).sort_values("_std")
    keep = []
    for _, r in t.iterrows():
        twin = any(k["amc"] == r["amc"] and all(abs(k[c] - r[c]) < tol for c in ("ret_5y", "ret_3y", "roll3_median"))
                   for k in keep)
        if not twin:
            keep.append(r)
    return pd.DataFrame(keep).drop(columns="_std").reset_index(drop=True)


def best_funds(df: pd.DataFrame | None = None, min_years: float = 5.0, progress=print) -> pd.DataFrame:
    """Score every fund with 5+ years of history in the main categories on long-run, risk-aware measures.

    Parts (percentile ranks inside category and plan): 5Y CAGR, 3Y CAGR, median and worst rolling 3-year
    return over the fund's whole history (up to 10 years), worst fall in the last 5 years, 3-year volatility
    and how often its rolling 1-year return beat the category's median fund. Returns all scored funds;
    rank 1 = best."""
    df = df if df is not None else build(save=False)
    out = []
    for label, cat_re, name_re, excl_re in BEST_CATEGORIES:
        for plan in ("Direct", "Regular"):
            c = df[df.category.fillna("").str.fullmatch(cat_re, case=False) & (df.plan == plan)]
            c = c[~c.name.str.contains(NOT_INVESTABLE, case=False, regex=True)]
            if name_re:
                c = c[c.name.str.contains(name_re, case=False, regex=True)]
            if excl_re:
                c = c[~c.name.str.contains(excl_re, case=False, regex=True)]
            if c.empty:
                continue
            _prefetch(c.code.tolist())
            navs, rows = {}, []
            for _, r in c.iterrows():
                nav = _nav(r["code"])
                yrs = (nav.index[-1] - nav.index[0]).days / 365 if len(nav) > 1 else 0
                if yrs < min_years:
                    continue
                nav10 = nav[nav.index >= nav.index[-1] - pd.Timedelta(days=365 * 10)]
                b = nav10.resample("B").last().ffill()
                navs[r["code"]] = b
                roll3 = ((b / b.shift(756)) ** (1 / 3) - 1).dropna()
                rs = risk_stats(nav[nav.index >= nav.index[-1] - pd.Timedelta(days=365 * 5)])
                rows.append({"best_category": label, "plan": plan, "code": r["code"], "name": r["name"],
                             "amc": r["amc"], "1Y": r["1Y"], "ret_3y": r["3Y"], "ret_5y": r["5Y"],
                             "years": round(yrs, 1),
                             "roll3_median": roll3.median() if len(roll3) else np.nan,
                             "roll3_worst": roll3.min() if len(roll3) else np.nan,
                             "worst_fall": rs.get("max_drawdown"), "volatility": rs.get("volatility_3y")})
            if len(rows) < 3:
                continue
            t = _drop_twins(pd.DataFrame(rows))
            # how often each fund's rolling 1-year return beat the median fund of the category (last 5 years)
            grid = pd.DataFrame(navs)
            grid = grid[grid.index >= grid.index[-1] - pd.Timedelta(days=365 * 5)]
            r1 = (grid / grid.shift(252) - 1).dropna(how="all")
            med = r1.median(axis=1)
            t["beat_median"] = t.code.map(lambda k: (r1[k] > med)[r1[k].notna()].mean() if k in r1 else np.nan)
            score = 0
            for col, w in BEST_WEIGHTS.items():
                asc = col != "volatility"  # lower volatility is better; for the rest higher is better
                score = score + w * t[col].rank(pct=True, ascending=asc).fillna(0.5)
            t["score"] = (score * 100).round(0)
            t["rank"] = t.score.rank(ascending=False, method="min").astype(int)
            t["peers_5y"] = len(t)
            out.append(t.sort_values("rank"))
            progress(f"[mf] best {label} ({plan}): {len(t)} funds with {min_years:.0f}+ years")
    res = pd.concat(out, ignore_index=True) if out else pd.DataFrame()
    if not res.empty:
        res["asof"] = df["asof"].iloc[0]
    return res


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        meta, nav = history(sys.argv[1])
        print(meta)
        print({k: round(v, 4) for k, v in risk_stats(nav).items() if pd.notna(v)})
    else:
        t = build()
        try:
            bf = best_funds(t)
            bf.to_csv(BEST_OUT, index=False)
            print(f"saved {len(bf)} scored funds to {BEST_OUT}")
            from collections import Counter  # _nav swallows errors: say how many failed and why
            print(f"[mf] fund histories from mfapi.in: {len(_HIST)} requested, {len(_HIST_ERR)} failed "
                  f"after retries {dict(Counter(_HIST_ERR.values()))}")
        except Exception as e:
            print(f"[mf] best funds skipped: {e}")
        try:
            lr = low_risk(t)
            lr.to_csv(LOWRISK_OUT, index=False)
            print(f"saved {len(lr)} low-risk picks to {LOWRISK_OUT}")
        except Exception as e:
            print(f"[mf] low-risk list skipped: {e}")
        print(f"{len(t):,} growth schemes, as of {t['asof'].iloc[0]}")  # t.asof is a DataFrame method
        print(t.sort_values("consistency", ascending=False)
              .head(10)[["name", "category", "plan", "1Y", "3Y", "5Y", "consistency"]].to_string(index=False))
