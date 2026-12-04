"""IPO calendar with grey market premium (GMP), from the IPO Guru developer API (https://www.ipoguru.in/).

Run by GitHub Actions twice a day (python ipo.py). Needs the IPOGURU_KEY secret (free key from IPO Guru's developer
portal; the free plan allows 10 calls a day, this uses 1 per run). Writes results/ipo.csv.
GMP is an unofficial, unregulated grey-market indication, not an exchange price. The app says so wherever it is shown.
Attribution "IPO data by IPO Guru" with a link is required by their terms and shown in the app.
"""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "results" / "ipo.csv"
BASE = "https://www.ipoguru.in/api/v2"
COLS = ["name", "type", "status", "open_date", "close_date", "allotment_date", "listing_date", "price_band",
        "price_max", "lot_size", "issue_size", "gmp", "gmp_pct", "est_listing", "gmp_updated", "listing_price", "cmp"]


def _num(x):
    try:
        return float(str(x).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None


def parse(items: list[dict]) -> pd.DataFrame:
    rows = []
    for it in items:
        g = it.get("gmp") or {}
        if not isinstance(g, dict):
            g = {"price": g}
        pmax = _num(it.get("price_max")) or _num(it.get("issue_price"))
        if pmax is None and it.get("price_band"):
            pmax = _num(str(it["price_band"]).split("-")[-1])
        gmp = _num(g.get("price"))
        est = _num(g.get("estimated_listing_price")) or (pmax + gmp if pmax is not None and gmp is not None else None)
        pct = _num(g.get("percentage"))
        if pct is None and gmp is not None and pmax:
            pct = 100 * gmp / pmax
        rows.append({
            "slug": it.get("slug"), "name": it.get("display_name") or it.get("name"), "type": it.get("type"),
            "status": it.get("status"), "open_date": it.get("open_date"), "close_date": it.get("close_date"),
            "allotment_date": it.get("allotment_date"), "listing_date": it.get("listing_date"),
            "price_band": it.get("price_band"), "price_max": pmax, "lot_size": _num(it.get("lot_size")),
            "issue_size": it.get("issue_size"), "gmp": gmp, "gmp_pct": pct, "est_listing": est,
            "gmp_updated": g.get("updated_at_label") or g.get("updated_at"),
            "listing_price": _num(it.get("listing_price")), "cmp": _num(it.get("cmp"))})
    return pd.DataFrame(rows, columns=["slug"] + COLS)


def build() -> pd.DataFrame | None:
    import requests
    key = os.environ.get("IPOGURU_KEY", "").strip()
    if os.environ.get("IPO_SOURCE_ENABLED") != "1":
        # IPO Guru's terms require a visible credit in the app; the owner chose not to show one, so it stays off.
        print("[ipo] source switched off")
        return None
    if not key:
        print("[ipo] IPOGURU_KEY not set: skipped")
        return None
    r = requests.get(f"{BASE}/ipos", headers={"X-API-KEY": key, "User-Agent": "AashaSignals/1.0"}, timeout=40)
    try:
        js = r.json()
    except Exception:
        js = {}
    if not r.ok or not js.get("success", True) or not isinstance(js.get("data"), list):
        print(f"[ipo] API answered HTTP {r.status_code}: {str(js)[:200]}")
        return None
    df = parse(js["data"])
    if df.empty:
        print("[ipo] no IPOs in the answer; keeping the old file")
        return None
    df.insert(0, "fetched", dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M"))
    OUT.parent.mkdir(exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"[ipo] {len(df)} IPOs saved ({(df.status == 'Open').sum()} open, {(df.status == 'Upcoming').sum()} upcoming)")
    return df


if __name__ == "__main__":
    build()
