"""Bulk and block deals from NSE (market-wide, fetched once per day and cached).

Bulk deal: a single client trading more than 0.5% of a company's shares in a day.
Block deal: a large trade (≥ ₹10 crore) done in the special block-deal window.

Test: python deals.py SGMART
"""
from __future__ import annotations

import datetime as dt
import io
from pathlib import Path

import pandas as pd

from fundamentals import NSE, _num, _parse_date

DATA_DIR = Path(__file__).parent / "data"
COLS = ["date", "symbol", "kind", "client", "side", "qty", "price"]
_URL = "https://www.nseindia.com/api/historicalOR/bulk-block-short-deals"
_CSV_MAP = {"Date": "BD_DT_DATE", "Symbol": "BD_SYMBOL", "Client Name": "BD_CLIENT_NAME",
            "Buy / Sell": "BD_BUY_SELL", "Quantity Traded": "BD_QTY_TRD",
            "Trade Price / Wght. Avg. Price": "BD_TP_WATP"}


def _csv_rows(text: str, kind: str) -> list[dict]:
    """NSE's CSV download returns every row (the JSON reply is capped at 70)."""
    df = pd.read_csv(io.StringIO(text.lstrip("\ufeff")), dtype=str)
    df.columns = [c.strip().strip('"').strip() for c in df.columns]
    df = df.rename(columns=_CSV_MAP)
    return _rows(df.where(df.notna(), None).to_dict("records"), kind)


def _rows(items: list, kind: str) -> list[dict]:
    out = []
    for a in items or []:
        # NSE uses BD_* keys in the historical API; fall back to other spellings
        g = lambda *ks: next((a[k] for k in ks if k in a and a[k] not in (None, "")), None)
        d = _parse_date(g("BD_DT_DATE", "date", "mTIMESTAMP"))
        side = str(g("BD_BUY_SELL", "buySell", "buy_sell") or "").strip().upper()
        out.append({
            "date": d, "symbol": str(g("BD_SYMBOL", "symbol") or "").strip().upper(), "kind": kind,
            "client": str(g("BD_CLIENT_NAME", "clientName", "client_name") or "").strip(),
            "side": "BUY" if side.startswith("B") else "SELL" if side.startswith("S") else side,
            "qty": _num(g("BD_QTY_TRD", "qty", "quantity")),
            "price": _num(g("BD_TP_WATP", "watp", "tradePrice", "price")),
        })
    return out


def fetch_deals(days: int = 90, use_cache: bool = True) -> pd.DataFrame:
    """All NSE bulk and block deals in the last `days` days."""
    DATA_DIR.mkdir(exist_ok=True)
    cache = DATA_DIR / f"deals_{dt.date.today():%Y-%m-%d}_{days}.csv"
    if use_cache and cache.exists():
        df = pd.read_csv(cache, parse_dates=["date"])
        df["date"] = df["date"].dt.date
        return df
    nse = NSE()
    nse._warm()
    to = dt.date.today()
    rows: list[dict] = []
    for kind, opt in (("Bulk", "bulk_deals"), ("Block", "block_deals")):
        # NSE limits the date range per request, so ask month by month
        start = to - dt.timedelta(days=days)
        while start <= to:
            end = min(start + dt.timedelta(days=29), to)
            params = {"optionType": opt, "from": f"{start:%d-%m-%Y}", "to": f"{end:%d-%m-%Y}"}
            try:
                got: list[dict] = []
                r = nse.s.get(_URL, params={**params, "csv": "true"}, timeout=60)
                r.encoding = "utf-8"
                if r.ok and "csv" in r.headers.get("content-type", "").lower():
                    got = _csv_rows(r.text, kind)
                if not got:
                    r = nse.s.get(_URL, params=params, timeout=30)
                    js = r.json() if r.ok else {}
                    got = _rows(js.get("data", js) if isinstance(js, dict) else js, kind)
                rows += got
            except Exception as e:
                print(f"[deals] {kind} {start}–{end}: {e}")
            start = end + dt.timedelta(days=1)
    df = pd.DataFrame(rows, columns=COLS).dropna(subset=["date"])
    if not df.empty:
        df.to_csv(cache, index=False)
        for old in DATA_DIR.glob("deals_*.csv"):
            if old != cache:
                old.unlink(missing_ok=True)
    return df


def _fmt_qty(q: float) -> str:
    if q is None or pd.isna(q):
        return "?"
    return f"{q / 1e7:.2f} Cr" if q >= 1e7 else f"{q / 1e5:.1f} L" if q >= 1e5 else f"{q:,.0f}"


def churn_mask(d: pd.DataFrame) -> pd.Series:
    """True for rows where the same client both bought and sold on the same day."""
    sides = d.groupby(["date", "client"]).side.transform("nunique")
    return sides > 1


def summarize(deals: pd.DataFrame, symbol: str) -> dict:
    """Columns for the picks table."""
    d = deals[deals.symbol == symbol] if not deals.empty else deals
    if d is None or d.empty:
        return {"deals_90d": 0, "deals_net_cr": 0.0, "last_deal": ""}
    d = d.sort_values("date", ascending=False)
    d = d[~churn_mask(d)]  # ignore same-day buy+sell by the same client (HFT churn)
    if d.empty:
        return {"deals_90d": 0, "deals_net_cr": 0.0, "last_deal": "only same-day trading churn"}
    val = (d.qty.fillna(0) * d.price.fillna(0) / 1e7)
    net = float(val[d.side == "BUY"].sum() - val[d.side == "SELL"].sum())
    r = d.iloc[0]
    return {
        "deals_90d": int(len(d)),
        "deals_net_cr": round(net, 2),
        "last_deal": f"{r.date:%d %b} {r.kind} {r.side}: {r.client[:35]} {_fmt_qty(r.qty)} @ ₹{r.price:,.2f}",
    }


def add_deal_columns(res: pd.DataFrame, days: int = 90) -> pd.DataFrame:
    try:
        deals = fetch_deals(days)
    except Exception as e:
        print(f"[deals] skipped: {e}")
        return res
    sym = res.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
    extra = pd.DataFrame([summarize(deals, s) for s in sym], index=res.index)
    return pd.concat([res.drop(columns=[c for c in extra.columns if c in res.columns]), extra], axis=1)


def for_symbol(symbol: str, days: int = 365) -> pd.DataFrame:
    d = fetch_deals(days)
    return d[d.symbol == symbol.upper()].sort_values("date", ascending=False) if not d.empty else d


if __name__ == "__main__":
    import sys
    s = (sys.argv[1] if len(sys.argv) > 1 else "SGMART").upper()
    all_d = fetch_deals(90, use_cache=False)
    print(f"{len(all_d)} deals in 90 days")
    print(summarize(all_d, s))
    print(all_d[all_d.symbol == s].head(10).to_string(index=False))
