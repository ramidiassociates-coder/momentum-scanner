"""Builds the list of Indian stocks to scan.

Order of preference:
1. Full NSE equity list, downloaded from NSE's public archive (about 2,000+ stocks).
2. A cached copy of that list from an earlier run (data/nse_equity_list.csv).
3. The bundled starter list below, so the scanner still works offline.

You can also add your own tickers (including BSE-only stocks, e.g. "512329.BO")
in my_tickers.txt, one per line.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).parent / "data"
CACHE_FILE = DATA_DIR / "nse_equity_list.csv"
REPO_LIST = Path(__file__).parent / "nse_equity_list.csv"  # copy kept in the repo for online hosting
MY_TICKERS = Path(__file__).parent / "my_tickers.txt"

NSE_LIST_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,*/*",
}

# Fallback list: large, mid and small caps across sectors. Used only when the
# NSE list can't be downloaded. Yahoo Finance format: SYMBOL.NS
STARTER = """
RELIANCE TCS HDFCBANK ICICIBANK INFY BHARTIARTL ITC SBIN LT HINDUNILVR BAJFINANCE
KOTAKBANK AXISBANK MARUTI SUNPHARMA TITAN ULTRACEMCO NTPC ONGC POWERGRID TMPV TMCV
TATASTEEL JSWSTEEL ADANIENT ADANIPORTS COALINDIA M&M WIPRO HCLTECH TECHM ASIANPAINT
NESTLEIND BAJAJFINSV BAJAJ-AUTO HEROMOTOCO EICHERMOT DRREDDY CIPLA DIVISLAB APOLLOHOSP
GRASIM HINDALCO BPCL IOC TRENT DMART HAL BEL BHEL IRCTC IRFC RVNL MAZDOCK COCHINSHIP
BDL SOLARINDS ETERNAL PAYTM POLYCAB KEI DIXON PERSISTENT COFORGE MPHASIS KPITTECH
TATAELXSI CGPOWER ABB SIEMENS CUMMINSIND BHARATFORG TVSMOTOR TIINDIA SUZLON INOXWIND
TATAPOWER ADANIPOWER JSWENERGY NHPC SJVN IREDA PFC RECLTD CANBK BANKBARODA PNB UNIONBANK
INDIANB IDFCFIRSTB FEDERALBNK AUBANK CHOLAFIN MUTHOOTFIN SHRIRAMFIN BAJAJHLDNG LICI
SBILIFE HDFCLIFE ICICIGI MAXHEALTH FORTIS LUPIN AUROPHARMA ZYDUSLIFE TORNTPHARM ALKEM
GLENMARK BIOCON LAURUSLABS PIDILITIND BERGEPAINT HAVELLS VOLTAS BLUESTARCO CROMPTON
GODREJCP DABUR MARICO COLPAL BRITANNIA TATACONSUM VBL UBL JUBLFOOD PAGEIND
INDHOTEL DLF GODREJPROP OBEROIRLTY PRESTIGE LODHA PHOENIXLTD SHREECEM AMBUJACEM ACC
DALBHARAT JKCEMENT RAMCOCEM APLAPOLLO JINDALSTEL SAIL NMDC VEDL HINDZINC NATIONALUM
GAIL PETRONET IGL MGL OIL HINDPETRO CONCOR DELHIVERY INDIGO BOSCHLTD MOTHERSON
SONACOMS UNOMINDA EXIDEIND ARE&M ASHOKLEY ESCORTS BALKRISIND MRF APOLLOTYRE
CEATLTD ASTRAL SUPREMEIND DEEPAKNTR PIIND UPL SRF NAVINFLUOR AARTIIND ATUL TATACHEM
COROMANDEL CHAMBLFERT GNFC BSOFT ZENSARTECH SONATSOFTW MASTEK HAPPSTMNDS NAUKRI
POLICYBZR CDSL BSE MCX ANGELONE MOTILALOFS CAMS KFINTECH HDFCAMC NAM-INDIA ABCAPITAL
MANAPPURAM LICHSGFIN CANFINHOME APTUS AAVAS PNBHOUSING HUDCO NBCC NCC KEC KPIL
GRSE RAILTEL RITES IRCON TITAGARH JWL BEML DATAPATTNS ZENTEC ASTRAMICRO PARAS
KAYNES SYRMA AMBER PGEL CAMPUS METROBRAND RELAXO BATAINDIA VGUARD ORIENTELEC
ANANDRATHI GPIL JAIBALAJI LLOYDSME SHYAMMETL SGMART WELCORP RATNAMANI JINDALSAW
HBLENGINE TDPOWERSYS TRITURBINE ELECON THERMAX GRINDWELL CARBORUNIV SCHAEFFLER TIMKEN
SKFINDIA AIAENG KIRLOSENG KIRLOSBROS PRAJIND GMDCLTD MOIL HFCL STLTECH TEJASNET
ROUTE TANLA NETWEB NEWGEN INTELLECT CYIENT LATENTVIEW AFFLE NAZARA
""".split()


def _clean_symbol(sym: str) -> str:
    return sym.strip().upper()


def fetch_nse_list(timeout: int = 20) -> pd.DataFrame | None:
    """Download NSE's list of listed equities. Returns None on failure."""
    try:
        s = requests.Session()
        s.headers.update(HEADERS)
        r = s.get(NSE_LIST_URL, timeout=timeout)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text))
        df.columns = [c.strip() for c in df.columns]
        if "SERIES" in df.columns:
            # EQ = normal equity, BE = trade-to-trade (many small caps), BZ excluded
            df = df[df["SERIES"].str.strip().isin(["EQ", "BE", "SM", "ST"])]
        df = df.rename(columns={"SYMBOL": "symbol", "NAME OF COMPANY": "name"})
        df = df[["symbol", "name"]]
        DATA_DIR.mkdir(exist_ok=True)
        df.to_csv(CACHE_FILE, index=False)
        try:
            df.to_csv(REPO_LIST, index=False)
        except Exception:
            pass
        return df
    except Exception as e:  # network blocked, NSE changed the file, etc.
        print(f"[universe] Could not download NSE list ({e}).")
        return None


def get_universe(source: str = "auto") -> pd.DataFrame:
    """Return a DataFrame with columns: ticker (Yahoo format), symbol, name.

    source: "auto" (NSE list, then cache, then starter) or "starter".
    """
    df = None
    if source == "auto":
        df = fetch_nse_list()
        for f in (CACHE_FILE, REPO_LIST):
            if df is None and f.exists():
                print(f"[universe] Using saved NSE list ({f.name}).")
                df = pd.read_csv(f)
    if df is None:
        print(f"[universe] Using bundled starter list ({len(STARTER)} stocks).")
        df = pd.DataFrame({"symbol": STARTER, "name": STARTER})

    df["symbol"] = df["symbol"].map(_clean_symbol)
    df["ticker"] = df["symbol"] + ".NS"

    if MY_TICKERS.exists():
        extra = [
            line.strip().upper()
            for line in MY_TICKERS.read_text().splitlines()
            if line.strip() and not line.startswith("#")
        ]
        extra = [t if "." in t else t + ".NS" for t in extra]
        add = pd.DataFrame(
            {"ticker": extra, "symbol": [t.split(".")[0] for t in extra], "name": extra}
        )
        df = pd.concat([df, add], ignore_index=True)

    return df.drop_duplicates("ticker").reset_index(drop=True)[["ticker", "symbol", "name"]]


if __name__ == "__main__":
    u = get_universe()
    print(u.head(20))
    print(f"{len(u)} stocks")
