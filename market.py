"""Market overview (indices, sectors, breadth) and commodities in rupees."""
from __future__ import annotations

import numpy as np
import pandas as pd

# Yahoo has no daily history for the Nifty Midcap 100 / Smallcap 100 indices, so the midcap 50 index and
# the HDFC Smallcap 250 ETF stand in (the ETF's level is its price; returns and trend track the index).
INDICES = {"Nifty 50": "^NSEI", "Bank Nifty": "^NSEBANK", "Nifty Midcap 50": "^NSEMDCP50",
           "Nifty Smallcap 250 (ETF)": "HDFCSML250.NS", "Nifty 100": "^CNX100", "India VIX": "^INDIAVIX"}
SECTORS = {"IT": "^CNXIT", "Bank": "^NSEBANK", "PSU Bank": "^CNXPSUBANK", "Financial Services": "NIFTY_FIN_SERVICE.NS",
           "Auto": "^CNXAUTO", "Pharma": "^CNXPHARMA", "FMCG": "^CNXFMCG", "Metal": "^CNXMETAL",
           "Realty": "^CNXREALTY", "Energy": "^CNXENERGY", "Infra": "^CNXINFRA", "PSE": "^CNXPSE",
           "Consumption": "^CNXCONSUM", "MNC": "^CNXMNC"}

# International futures converted to Indian units. MCX prices are a few % higher
# because of import duty and GST, so treat these as the trend guide, not the MCX quote.
TROY_OZ_G = 31.1035
COMMODITIES = {
    "Gold": ("GC=F", "₹ / 10 g", lambda p, fx: p * fx / TROY_OZ_G * 10),
    "Silver": ("SI=F", "₹ / kg", lambda p, fx: p * fx / TROY_OZ_G * 1000),
    "Crude oil (WTI)": ("CL=F", "₹ / barrel", lambda p, fx: p * fx),
    "Brent crude": ("BZ=F", "₹ / barrel", lambda p, fx: p * fx),
    "Natural gas": ("NG=F", "₹ / mmBtu", lambda p, fx: p * fx),
    "Copper": ("HG=F", "₹ / kg", lambda p, fx: p * fx * 2.20462),
    "Aluminium": ("ALI=F", "₹ / kg", lambda p, fx: p * fx / 1000),
    "Platinum": ("PL=F", "₹ / 10 g", lambda p, fx: p * fx / TROY_OZ_G * 10),
}
INDIAN_ETFS = {"Gold BeES (NSE)": "GOLDBEES.NS", "Silver BeES (NSE)": "SILVERBEES.NS"}
FX = "USDINR=X"


def _download(tickers: list[str], period: str = "3y", min_rows: int = 31) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    raw = yf.download(tickers, period=period, interval="1d", auto_adjust=True, group_by="ticker",
                      progress=False, threads=True)
    out = {}
    for t in tickers:
        try:
            df = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
            if len(df) >= min_rows:
                out[t] = df[["Open", "High", "Low", "Close", "Volume"]]
        except KeyError:
            pass
    from market_calendar import drop_unfinished_day
    return drop_unfinished_day(out)


_LONG: dict[tuple, tuple[float, dict]] = {}   # (tickers, period) -> (time fetched, data); shared by all visitors
LONG_TTL = 6 * 3600


def market_open_now(now=None) -> bool:
    """True on trading days (not weekends or NSE holidays) between 9:00 AM and 4:00 PM IST, when daily prices can
    still change."""
    import datetime as dt
    import market_calendar
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    return market_calendar.is_trading_day(now.date()) and (9, 0) <= (now.hour, now.minute) < (16, 0)


def merge_recent(long: pd.DataFrame, recent: pd.DataFrame | None) -> pd.DataFrame:
    """Long daily history with the last few days replaced by a fresh download."""
    if recent is None or recent.empty:
        return long
    recent = recent[[c for c in long.columns if c in recent.columns]]
    return pd.concat([long[~long.index.isin(recent.index)], recent]).sort_index()


def download_fresh(tickers: list[str], period: str = "3y") -> dict[str, pd.DataFrame]:
    """Same as _download, but fast: years of history are downloaded at most every 6 hours (they don't
    change); after that only the last 5 days are fetched again and merged in."""
    import time
    key = (tuple(tickers), period)
    hit = _LONG.get(key)
    if hit is None or time.time() - hit[0] > LONG_TTL:
        data = _download(tickers, period)
        if data:                # an empty answer (Yahoo down) is not kept, so the next call tries again
            _LONG[key] = (time.time(), data)
        return dict(data)
    data = dict(hit[1])
    try:
        recent = _download(tickers, "5d", min_rows=1)
    except Exception:
        recent = {}
    for t, df in data.items():
        data[t] = merge_recent(df, recent.get(t))
    return data


def _rets(c: pd.Series) -> dict:
    r = lambda n: c.iloc[-1] / c.iloc[-1 - n] - 1 if len(c) > n else np.nan
    return {"1D": r(1), "1W": r(5), "1M": r(21), "3M": r(63), "6M": r(126), "1Y": r(252)}


def overview() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame]]:
    """(indices table, sector table, raw data) with trend stage for each."""
    from stock_report import trend_stage
    data = download_fresh(list(dict.fromkeys(list(INDICES.values()) + list(SECTORS.values()))))
    def table(d: dict) -> pd.DataFrame:
        rows = []
        for name, t in d.items():
            if t not in data:
                continue
            df = data[t]
            ts = trend_stage(df) if len(df) >= 60 else {"stage": "-", "detail": ""}
            rows.append({"name": name, "ticker": t, "level": float(df.Close.iloc[-1]), **_rets(df.Close),
                         "stage": ts["stage"], "detail": ts.get("detail", "")})
        return pd.DataFrame(rows)
    sec = table(SECTORS)
    if not sec.empty:
        sec = sec.sort_values("3M", ascending=False)
    return table(INDICES), sec, data


def breadth(prices: dict[str, pd.DataFrame]) -> dict:
    """Market breadth from the scanned stocks."""
    a200 = a50 = hi = lo = adv = dec = n = 0
    for t, df in prices.items():
        if t.startswith("^") or len(df) < 200:
            continue
        c = df.Close
        n += 1
        a200 += c.iloc[-1] > c.rolling(200).mean().iloc[-1]
        a50 += c.iloc[-1] > c.ewm(span=50, adjust=False).mean().iloc[-1]
        hi += df.High.iloc[-1] >= df.High.iloc[-252:].max()
        lo += df.Low.iloc[-1] <= df.Low.iloc[-252:].min()
        adv += c.iloc[-1] > c.iloc[-2]
        dec += c.iloc[-1] < c.iloc[-2]
    if not n:
        return {}
    return {"stocks": n, "pct_above_200": a200 / n, "pct_above_50": a50 / n, "new_highs": int(hi),
            "new_lows": int(lo), "advancers": int(adv), "decliners": int(dec), "unchanged": int(n - adv - dec)}


def commodities() -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Commodity table in rupees with trend stage and today's swing setups."""
    from stock_report import trend_stage
    from swing import analyze, commodity_plan
    tick = [v[0] for v in COMMODITIES.values()] + list(INDIAN_ETFS.values()) + [FX]
    data = _download(tick)
    fx = data.get(FX)
    rows, inr = [], {}
    for name, (t, unit, conv) in COMMODITIES.items():
        if t not in data or fx is None:
            continue
        df = data[t].copy()
        rate = fx.Close.reindex(df.index).ffill().bfill()
        for col in ("Open", "High", "Low", "Close"):
            df[col] = conv(df[col], rate)
        inr[name] = df
    for name, t in INDIAN_ETFS.items():
        if t in data:
            inr[name] = data[t]
    for name, df in inr.items():
        ts = trend_stage(df) if len(df) >= 60 else {"stage": "-", "detail": ""}
        setups, _ = analyze(df, min_turnover=0) if len(df) >= 220 else ([], [])
        setups = [z for z in setups if not z.get("filtered")]
        unit = COMMODITIES[name][1] if name in COMMODITIES else "₹ / unit"
        rows.append({"commodity": name, "price_inr": float(df.Close.iloc[-1]), "unit": unit, **_rets(df.Close),
                     "stage": ts["stage"], "detail": ts.get("detail", ""),
                     "swing_setup": ", ".join(s["setup"] for s in setups),
                     **commodity_plan(df, setups),
                     "support": ts.get("support"), "resistance": ts.get("resistance")})
    return pd.DataFrame(rows), inr


# ------------------------------------------------------------------ stocks in each sector
NSE_IDX = "https://nsearchives.nseindia.com/content/indices/"
SECTOR_LISTS = {"IT": "ind_niftyitlist.csv", "Bank": "ind_niftybanklist.csv", "PSU Bank": "ind_niftypsubanklist.csv",
                "Financial Services": "ind_niftyfinancelist.csv", "Auto": "ind_niftyautolist.csv",
                "Pharma": "ind_niftypharmalist.csv", "FMCG": "ind_niftyfmcglist.csv", "Metal": "ind_niftymetallist.csv",
                "Realty": "ind_niftyrealtylist.csv", "Energy": "ind_niftyenergylist.csv",
                "Infra": "ind_niftyinfralist.csv", "PSE": "ind_niftypselist.csv",
                "Consumption": "ind_niftyconsumptionlist.csv", "MNC": "ind_niftymnclist.csv"}
# broad lists with NSE's own industry for ~1,000 stocks (large, mid, small and micro caps)
BROAD_LISTS = ["ind_niftytotalmarket_list.csv", "ind_niftymicrocap250_list.csv"]
SECTOR_INDUSTRIES = {  # NSE industry names that belong to each sector index (index members are always included)
    "IT": ["Information Technology"],
    "Financial Services": ["Financial Services"],
    "Auto": ["Automobile and Auto Components"],
    "Pharma": ["Healthcare"],
    "FMCG": ["Fast Moving Consumer Goods"],
    "Metal": ["Metals & Mining"],
    "Realty": ["Realty"],
    "Energy": ["Oil Gas & Consumable Fuels", "Power"],
    "Infra": ["Construction", "Construction Materials", "Telecommunication"],
    "Consumption": ["Consumer Durables", "Consumer Services", "Fast Moving Consumer Goods"],
}


def sector_members() -> dict[str, list[str]]:
    """{sector name: [NSE symbols]} from NSE index files. Raises if NSE can't be reached."""
    import io
    import requests
    from universe import HEADERS
    s = requests.Session()
    s.headers.update(HEADERS)

    def get(f: str) -> pd.DataFrame:
        r = s.get(NSE_IDX + f, timeout=30)
        r.raise_for_status()
        d = pd.read_csv(io.StringIO(r.text))
        d.columns = [c.strip() for c in d.columns]
        return d

    broad = []
    for f in BROAD_LISTS:
        try:
            broad.append(get(f))
        except Exception as e:
            print(f"[sectors] {f}: {e}")
    broad = pd.concat(broad).drop_duplicates("Symbol") if broad else pd.DataFrame(columns=["Symbol", "Industry"])
    out = {}
    for sec, f in SECTOR_LISTS.items():
        try:
            members = set(get(f).Symbol.str.strip())
        except Exception as e:
            print(f"[sectors] {f}: {e}")
            members = set()
        inds = SECTOR_INDUSTRIES.get(sec, [])
        if inds and "Industry" in broad:
            members |= set(broad[broad.Industry.str.strip().isin(inds)].Symbol.str.strip())
        if members:
            out[sec] = sorted(members)
    if not out:
        raise RuntimeError("NSE index lists not reachable")
    return out
