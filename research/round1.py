"""Round 1: why are live swing picks stopping out, and which plan / filters work better?"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, pandas as pd
import bt, swing

OUT = Path(__file__).parent / "results"; OUT.mkdir(exist_ok=True)
lines = []
def say(*a):
    s = " ".join(str(v) for v in a); print(s, flush=True); lines.append(s)
def save():
    (OUT / "round1.txt").write_text("\n".join(lines))

t0 = time.time()
P = bt.load(); X = bt.prep(P)
say(f"stocks {len(X)}; dates {min(x.index[0] for x in X.values()).date()} .. {max(x.index[-1] for x in X.values()).date()}; prep {time.time()-t0:.0f}s")
SPLIT = pd.Timestamp("2024-07-01")

def rep(label, df):
    a = bt.stats(df); b = bt.stats(df[df.date < SPLIT]); c = bt.stats(df[df.date >= SPLIT])
    f = lambda d: (f"n={d.get('n',0):5d} win={d.get('win',0):.0%} stop={d.get('full_stop',0):.0%} t1={d.get('hit_t1',0):.0%} "
                   f"R={d.get('avg_r',0):+.2f} pct={d.get('avg_pct',0):+.2f}% pf={d.get('pf',0):.2f}") if d else "n=0"
    say(f"{label:60s} | ALL {f(a)} | IN {f(b)} | OUT {f(c)}")

# ---- 0. live signals so far, scored the way the plan says
say("\n== Live swing signals in results/signal_log.csv, checked against prices ==")
log = pd.read_csv(Path(__file__).parent.parent / "results" / "signal_log.csv")
log = log[log.kind.str.startswith("Swing")]
for r in log.itertuples():
    x = X.get(r.ticker)
    if x is None: say(r.date, r.ticker, "no data"); continue
    aft = x[x.index > pd.Timestamp(r.date)]
    risk = r.entry - r.stop; t1 = r.entry + 2 * risk
    st = "open"
    for d, b in aft.iterrows():
        if b.l <= r.stop: st = f"STOP {d.date()}"; break
        if b.h >= r.target: st = f"T2 {d.date()}"; break
        if b.h >= t1: st = f"T1 {d.date()} (then stop->entry)"; break
    last = aft.c.iloc[-1] if len(aft) else np.nan
    say(f"{r.date} {r.ticker:16s} {r.kind:28s} entry {r.entry:9.2f} stop {r.stop:9.2f} ({risk/r.entry:5.1%}) now {last:9.2f} "
        f"({last/r.entry-1:+6.1%}) next-day open gap {(aft.o.iloc[0]/r.entry-1) if len(aft) else np.nan:+.1%}  -> {st}")
n = X[next(iter(X))]
nif = P["^NSEI"].Close
say("Nifty last 10 closes:", " ".join(f"{d.date()}:{v:.0f}" for d, v in nif.iloc[-10:].items()))
save()

HOLD = swing.HOLD_DAYS
SETUPS = ["Momentum burst", "Base breakout", "Oversold in uptrend"]
say("\n== 1. Current plan: as backtested (buy at signal close) vs realistic (buy next morning's open) ==")
for s in SETUPS + ["RSI bullish divergence"]:
    rep(f"{s} | close entry (app today)", bt.run(X, s, hold=HOLD[s]))
    rep(f"{s} | next-open entry", bt.run(X, s, entry="open", hold=HOLD[s]))
    rep(f"{s} | how the 'still running' table follows it (no T1, no time exit)",
        bt.run(X, s, hold=250, t1=99, be_after_t1=False))
save()

say("\n== 2. Stop width x targets (next-open entry, setup hold) ==")
for s in SETUPS:
    for sm, sa in [("orig", 0), ("atr", 1.5), ("atr", 2.0), ("atr", 2.5), ("atr", 3.0)]:
        for t1, t2, book in [(1.0, 2.0, 0.5), (1.0, 3.0, 0.5), (1.5, 3.0, 0.5), (2.0, 3.0, 0.5), (1.0, None, 1.0), (1.5, None, 1.0)]:
            rep(f"{s[:14]} stop={sm}{sa} T1={t1} T2={t2} book={book}",
                bt.run(X, s, entry="open", stop_mode=sm, stop_atr=sa, t1=t1, t2=t2, book=book, hold=HOLD[s]))
    save()

say("\n== 3. Oversold bounce with the classic exit (close above 5-day average) ==")
ex5 = lambda x, k: x.c.values[k] > x.sma5.values[k]
for sm, sa in [("atr", 2.0), ("atr", 3.0), ("none", 0)]:
    for hold in (5, 10):
        rep(f"Oversold exit close>SMA5 stop={sm}{sa} hold={hold}",
            bt.run(X, "Oversold in uptrend", entry="open", stop_mode=sm, stop_atr=sa, t1=99, t2=None, book=1.0,
                   hold=hold, exit_rule=ex5))
save()

say("\n== 4. Extra entry filters (next-open entry, stop 2xATR, T1 1.5R half, T2 3R) ==")
FILT = {
    "none": None,
    "not stretched (close < 3 ATR above 20 EMA)": lambda x: x.ext20 < 3,
    "not stretched (< 2 ATR)": lambda x: x.ext20 < 2,
    "Nifty above 20 EMA too": lambda x: x.r20.astype(bool),
    "Nifty 20 EMA rising": lambda x: x.n_ema20_up.astype(bool),
    "Nifty above 200 SMA": lambda x: x.r200.astype(bool),
    "RS >= 90": lambda x: x.rs >= 90,
    "turnover >= 25 Cr": lambda x: x.turn >= 25,
    "price >= 100": lambda x: x.c >= 100,
    "within 15% of 52w high": lambda x: x.c >= 0.85 * x.hi52,
    "day gain < 9% (no circuit chase)": lambda x: x.chg < 0.09,
    "above rising 200 SMA": lambda x: (x.c > x.sma200) & x.sma200_up,
    "5-day gain < 15%": lambda x: x.ret5 < 0.15,
}
for s in SETUPS:
    for name, f in FILT.items():
        rep(f"{s[:14]} + {name}", bt.run(X, s, extra=f, entry="open", stop_mode="atr", stop_atr=2.0,
                                          t1=1.5, t2=3.0, hold=HOLD[s]))
    save()
say(f"done in {time.time()-t0:.0f}s"); save()
