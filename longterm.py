"""Long-term ideas: a transparent quality-and-value screen of large and mid-sized NSE companies.

Run after the daily scan (python longterm.py). Reads results/latest.csv for prices and trend, fetches company
fundamentals for the ~350 most traded stocks (Screener / Yahoo, cached for the run), and writes
results/longterm.csv with every company checked, the rules it passes, and a quality score.

The rules (all must pass to be listed):
  market cap >= ₹5,000 Cr · ROCE >= 15% · ROE >= 12% · debt / equity <= 0.5 (not applied to banks & finance)
  sales growth (3y) >= 8% · profit growth (3y) >= 10% · operating cash flow >= 70% of profit (3y)
  P/E between 0 and 60 · no red-flag rating of "High risk"
This is a screen to start research from, not a recommendation.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
RES = ROOT / "results"
OUT = RES / "longterm.csv"
FINANCE = re.compile(r"bank|financ|nbfc|insurance|capital market|asset manage|credit|lending|housing fin", re.I)


def short_brief(text, n: int = 110) -> str:
    """'What they do' in one short line, from the company description."""
    s = str(text or "").strip()
    if not s or s.lower() == "nan":
        return ""
    s = re.sub(r"^(Incorporated|Established|Founded|Set up)( in)? \d{4},?\s*", "", s, flags=re.I)
    s = re.split(r"(?<=[a-z\)])\.\s", s)[0].rstrip(".")
    s = s[0].upper() + s[1:] if s else s
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def checks(r: pd.Series) -> dict[str, bool | None]:
    fin = bool(FINANCE.search(f"{r.get('sector', '')} {r.get('industry', '')}"))

    def ge(k, v):
        x = r.get(k)
        return None if pd.isna(x) else float(x) >= v

    de = r.get("de")
    pe = r.get("pe")
    return {
        "Size ₹5,000 Cr+": ge("mcap_cr", 5000),
        "ROCE 15%+": True if fin and pd.isna(r.get("roce")) else ge("roce", 15),
        "ROE 12%+": ge("roe", 12),
        "Low debt": True if fin else (None if pd.isna(de) else float(de) <= 0.5),
        "Sales growth 8%+": ge("sales_g3y", 8),
        "Profit growth 10%+": ge("profit_g3y", 10),
        "Cash backs profit": True if fin and pd.isna(r.get("cfo_pat_3y")) else ge("cfo_pat_3y", 0.7),
        "P/E below 60": None if pd.isna(pe) else 0 < float(pe) <= 60,
        "No red flags": None if pd.isna(r.get("genuine")) else r.get("genuine") != "High risk",
    }


def score(r: pd.Series) -> float:
    """Quality first, then growth, then a fair price. 0-100."""
    def clip(x, lo, hi):
        try:
            x = float(x)
        except (TypeError, ValueError):
            return 0.0
        if pd.isna(x):
            return 0.0
        return max(0.0, min(1.0, (x - lo) / (hi - lo)))
    q = 0.5 * clip(r.get("roce"), 10, 40) + 0.5 * clip(r.get("roe"), 10, 35)
    g = 0.5 * clip(r.get("sales_g3y"), 5, 25) + 0.5 * clip(r.get("profit_g3y"), 5, 30)
    v = 1 - clip(r.get("pe"), 15, 60)
    c = clip(r.get("cfo_pat_3y"), 0.5, 1.2)
    t = 1.0 if r.get("price", 0) > r.get("sma200", 1e18) else 0.0
    return round(100 * (0.35 * q + 0.25 * g + 0.15 * v + 0.15 * c + 0.10 * t), 1)


def build(n_universe: int = 350) -> pd.DataFrame:
    from fundamentals import get_fundamentals, to_columns
    lat = pd.read_csv(RES / "latest.csv")
    base_cols = ["ticker", "name", "price", "ret_1m", "ret_6m", "ret_12m", "sma200", "rs_rating", "turnover_cr"]
    uni = lat.sort_values("turnover_cr", ascending=False).head(n_universe)
    have = lat[lat.get("brief").notna()] if "brief" in lat else lat.iloc[0:0]
    need = [t for t in uni.ticker if t not in set(have.ticker)]
    fund = get_fundamentals(need, pause=0.8) if need else {}
    f = pd.DataFrame([{"ticker": t, **to_columns(v)} for t, v in fund.items()])
    fcols = ["ticker", "sector", "industry", "brief", "mcap_cr", "pe", "roe", "roce", "de", "sales_g3y",
             "profit_g3y", "cfo_pat_3y", "promoter", "verdict", "genuine", "red_flags"]
    known = have[[c for c in fcols if c in have]]
    allf = pd.concat([known, f[[c for c in fcols if c in f]]] if not f.empty else [known], ignore_index=True)
    allf = allf.drop_duplicates("ticker")
    df = lat[base_cols].merge(allf, on="ticker", how="inner")
    rows = []
    for _, r in df.iterrows():
        ch = checks(r)
        passed = [k for k, v in ch.items() if v]
        failed = [k for k, v in ch.items() if v is False]
        rows.append({**r.to_dict(), "what_they_do": short_brief(r.get("brief")),
                     "checks_passed": len(passed), "checks_total": len(ch),
                     "fails": ", ".join(failed), "missing": sum(v is None for v in ch.values()),
                     "listed": not failed and sum(v is None for v in ch.values()) <= 1,
                     "above_200dma": bool(r.get("price", 0) > r.get("sma200", 1e18)),
                     "lt_score": score(r)})
    out = pd.DataFrame(rows).sort_values(["listed", "lt_score"], ascending=False)
    out.insert(0, "scan_date", lat.scan_date.iloc[0])
    out = out.drop(columns=["brief"], errors="ignore")
    out.to_csv(OUT, index=False)
    print(f"[longterm] {int(out.listed.sum())} of {len(out)} companies pass all checks")
    return out


if __name__ == "__main__":
    build(int(sys.argv[1]) if len(sys.argv) > 1 else 350)
