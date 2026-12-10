"""Swing strategy research engine (offline, uses research/prices.pkl.gz)."""
import gzip, pickle, sys, itertools
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
import numpy as np, pandas as pd
import swing

COST = 0.0025

def load(path=str(__import__("pathlib").Path(__file__).parent / "prices.pkl.gz")):
    with gzip.open(path, "rb") as f:
        P = pickle.load(f)
    return {t: d.astype("float64") for t, d in P.items()}

def prep(P):
    rs = swing.rs_ratings(P)
    nifty = P["^NSEI"].Close
    reg = pd.DataFrame({"r50": nifty > nifty.ewm(span=50, adjust=False).mean(),
                        "r20": nifty > nifty.ewm(span=20, adjust=False).mean(),
                        "r200": nifty > nifty.rolling(200).mean(),
                        "n_ema20_up": nifty.ewm(span=20, adjust=False).mean().diff(5) > 0})
    X = {}
    for t, d in P.items():
        if t.startswith("^") or len(d) < 260:
            continue
        x = swing._indicators(d)
        x["o"] = d.Open
        x["sma5"] = d.Close.rolling(5).mean()
        x["sma10"] = d.Close.rolling(10).mean()
        x["ema10"] = d.Close.ewm(span=10, adjust=False).mean()
        x["hi52"] = d.High.rolling(250, min_periods=200).max()
        x["ret20"] = d.Close.pct_change(20)
        x["ret5"] = d.Close.pct_change(5)
        x["rs"] = rs[t].reindex(x.index) if t in rs else np.nan
        x = x.join(reg.reindex(x.index).ffill())
        x["ext20"] = (x.c - x.ema20) / x.atr
        x["hi252_prev"] = d.High.rolling(252, min_periods=200).max().shift(1)
        x["low3"] = d.Low.rolling(3).min()
        X[t] = x
    above = pd.DataFrame({t: (x.c > x.ema50).where(x.turn >= 1) for t, x in X.items()})
    br = above.mean(axis=1) * 100
    for x in X.values():
        x["breadth"] = br.reindex(x.index)
        x["breadth_up"] = (br - br.shift(10)).reindex(x.index) > 0
    return X

def raw_signals(x):
    raw, _ = swing._signals(x, None, None, 0)
    raw = {k: v.fillna(False) for k, v in raw.items()}
    up = (x.c > x.ema50) & (x.ema50 > x.sma200) & x.sma200_up & (x.c >= 0.8 * x.hi52)
    raw["Trend pullback"] = (up & ((x.l <= x.ema20 * 1.005) | (x.l <= x.ema10)) & (x.c > x.ema20)
                             & (x.ret5 < 0) & (x.v < x.vol20)).fillna(False)
    raw["52-week high breakout"] = ((x.c > x.hi252_prev) & (x.v >= 1.5 * x.vol20) & (x.close_pos >= 0.6)
                                    & (x.c > x.ema50)).fillna(False)
    return raw

def sim(x, i, setup, *, entry="close", stop_mode="orig", stop_atr=2.0, t1=2.0, t2=3.0, book=0.5,
        hold=15, exit_rule=None, be_after_t1=True, trail_atr=None, max_risk=0.10, gap_max=None, trail_ema=None, trail_from_start=False):
    """Returns (r, pct, exit) or None (skipped/open)."""
    n = len(x)
    r = x.iloc[i]
    atr = r.atr if r.atr > 0 else r.c * 0.03
    if entry == "close":
        e, j0 = r.c, i + 1
    elif entry == "open":
        if i + 1 >= n: return None
        e, j0 = x.o.iloc[i + 1], i + 1
        if gap_max is not None and e > r.c * (1 + gap_max): return None
    else:  # "stop": buy only if the next day trades above the signal day's high
        if i + 1 >= n: return None
        trig = r.h * 1.001
        o1, h1 = x.o.iloc[i + 1], x.h.iloc[i + 1]
        if o1 > trig: e = o1
        elif h1 >= trig: e = trig
        else: return None
        if gap_max is not None and e > r.c * (1 + gap_max): return None
        j0 = i + 1
    if stop_mode == "orig":
        _, st, _ = swing._levels(setup, x, i)
    elif stop_mode == "atr":
        st = r.c - stop_atr * atr
    elif stop_mode == "low_atr":   # below signal-day low with ATR buffer
        st = min(r.l - 0.25 * atr, r.c - stop_atr * atr)
    elif stop_mode == "swing_low":
        st = min(r.low3 - 0.25 * atr, r.c - 0.5 * atr)
    elif stop_mode == "none":
        st = e * (1 - 0.15)
    if e <= st: return None
    risk = e - st
    if risk / e > max_risk: return None
    cost_r = e * COST / risk
    T1, T2 = e + t1 * risk, (e + t2 * risk if t2 else np.inf)
    banked, live, got1, hh = 0.0, st, False, e
    L, H, C, O = x.l.values, x.h.values, x.c.values, x.o.values
    entry_day_open = entry == "open"
    end = min(n, j0 + hold)
    for k in range(j0, end):
        lo, hi, cl = L[k], H[k], C[k]
        if entry == "stop" and k == j0:   # bought intraday: only the close is known to come after the fill
            lo, hi = min(cl, e), cl
        rest = 1 - book if got1 else 1.0
        if lo <= live:
            px = min(live, O[k]) if k > j0 or not entry_day_open else live  # gap through stop
            res = banked + rest * (px - e) / risk
            return res - cost_r, res * risk / e - COST, ("stop" if not got1 else "t1+stop")
        if hi >= T2:
            res = banked + rest * (max(T2, O[k]) - e) / risk if not got1 else banked + rest * (T2 - e) / risk
            if not got1: res = book * min(t1, t2) + (1 - book) * t2 if book < 1 else t1
            return res - cost_r, res * risk / e - COST, "t2"
        if not got1 and hi >= T1 and t1 is not None:
            got1 = True; banked = book * t1
            if book >= 1: return banked - cost_r, banked * risk / e - COST, "t1"
            if be_after_t1: live = max(live, e)
        hh = max(hh, cl)
        if trail_ema and (got1 or trail_from_start) and cl < x[trail_ema].values[k]:
            rest = 1 - book if got1 else 1.0
            res = banked + rest * (cl - e) / risk
            return res - cost_r, res * risk / e - COST, "trail"
        if trail_atr and got1:
            live = max(live, hh - trail_atr * x.atr.values[k])
        if exit_rule is not None and exit_rule(x, k):
            rest = 1 - book if got1 else 1.0
            res = banked + rest * (cl - e) / risk
            return res - cost_r, res * risk / e - COST, "rule"
    if j0 + hold > n: return None
    rest = 1 - book if got1 else 1.0
    res = banked + rest * (C[end - 1] - e) / risk
    return res - cost_r, res * risk / e - COST, "time"

_RAW = {}
def signals(x, setup, extra=None, rs_min=None, regime=True):
    key = id(x)
    if key not in _RAW: _RAW[key] = raw_signals(x)
    s = _RAW[key][setup]
    rs_min = swing.SETUP_MIN_RS.get(setup, 80) if rs_min is None else rs_min
    m = s & (x.turn >= 5) & (x.rs >= rs_min)
    if regime: m &= x.r50.fillna(False).astype(bool)
    if extra is not None:
        m &= extra(x).fillna(False)
    return m

def run(X, setup, extra=None, rs_min=None, regime=True, **kw):
    rows = []
    for t, x in X.items():
        m = signals(x, setup, extra, rs_min, regime).values
        idx = np.flatnonzero(m)
        last = -99
        for i in idx:
            if i < 260 or i - last < 5:
                continue
            last = i
            o = sim(x, i, setup, **kw)
            if o is None: continue
            rows.append((t, x.index[i], *o, x.rs.iloc[i], x.turn.iloc[i], x.breadth.iloc[i]))
    return pd.DataFrame(rows, columns=["t", "date", "r", "pct", "exit", "rs", "turn", "breadth"])

def top_per_day(df, n=5, by="rs"):
    return df.sort_values(by, ascending=False).groupby("date").head(n)

def stats(df):
    if df.empty: return {}
    return dict(n=len(df), win=(df.r > 0).mean().round(3), full_stop=(df.exit == "stop").mean().round(3),
                hit_t1=df.exit.isin(["t1", "t2", "t1+stop"]).mean().round(3) if "exit" in df else np.nan,
                avg_r=df.r.mean().round(3), avg_pct=(100 * df.pct.mean()).round(2),
                pf=(df.pct[df.pct > 0].sum() / -df.pct[df.pct < 0].sum()).round(2))
