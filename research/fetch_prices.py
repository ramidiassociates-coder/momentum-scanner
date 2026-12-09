"""Research helper: download ~6 years of daily prices for the NSE list and save a compact file
(research/prices.pkl.gz) for offline swing-strategy backtests. Run in GitHub Actions (Yahoo access)."""
import gzip, pickle, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import pandas as pd
import yfinance as yf
from universe import get_universe

uni = get_universe("auto")
tickers = uni.ticker.tolist() + ["^NSEI"]
out = {}
for i in range(0, len(tickers), 150):
    b = tickers[i:i + 150]
    print(i, flush=True)
    try:
        raw = yf.download(b, period="6y", interval="1d", auto_adjust=True, group_by="ticker",
                          threads=True, progress=False)
    except Exception as e:
        print("fail", e); continue
    for t in b:
        try:
            d = raw[t].dropna(subset=["Close"])[["Open", "High", "Low", "Close", "Volume"]]
        except KeyError:
            continue
        if len(d) < 250:
            continue
        turn = (d.Close * d.Volume).rolling(60).mean().max() / 1e7
        if t != "^NSEI" and not turn >= 1.0:   # never liquid -> irrelevant for swing signals
            continue
        out[t] = d.astype("float32")
print("kept", len(out))
with gzip.open(Path(__file__).parent / "prices.pkl.gz", "wb", compresslevel=9) as f:
    pickle.dump(out, f)
