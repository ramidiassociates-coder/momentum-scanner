"""Round 2: confirmation entry, market-breadth filter, new setups, trailing exits."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, pandas as pd
import bt, swing

OUT = Path(__file__).parent / "results"; OUT.mkdir(exist_ok=True)
NAME = Path(__file__).stem
lines = []
def say(*a):
    s = " ".join(str(v) for v in a); print(s, flush=True); lines.append(s)
def save(): (OUT / f"{NAME}.txt").write_text("\n".join(lines))
SPLIT = pd.Timestamp("2024-07-01")
def f(d):
    return (f"n={d.get('n',0):5d} win={d.get('win',0):.0%} stop={d.get('full_stop',0):.0%} t1={d.get('hit_t1',0):.0%} "
            f"R={d.get('avg_r',0):+.2f} pct={d.get('avg_pct',0):+.2f}% pf={d.get('pf',0):.2f}") if d else "n=0"
def rep(label, df):
    say(f"{label:66s} | ALL {f(bt.stats(df))} | IN {f(bt.stats(df[df.date < SPLIT]))} | OUT {f(bt.stats(df[df.date >= SPLIT]))}")
    return df

t0 = time.time()
P = bt.load(); X = bt.prep(P)
say(f"stocks {len(X)}  prep {time.time()-t0:.0f}s")
br = next(iter(X.values())).breadth
say("breadth (% liquid stocks above 50 EMA), yearly mean:", br.groupby(br.index.year).mean().round(0).to_dict())

SET = {"Momentum burst": ("low_atr", 1.0, 15), "Base breakout": ("orig", 0, 25),
       "Trend pullback": ("swing_low", 0, 15), "52-week high breakout": ("low_atr", 1.0, 20)}
BREADTH = {"any breadth": None, "breadth>50": lambda x: x.breadth > 50, "breadth>60": lambda x: x.breadth > 60,
           "breadth>50 & rising": lambda x: (x.breadth > 50) & x.breadth_up}
PLANS = {
    "T1 2R half, T2 3R (app now)": dict(t1=2.0, t2=3.0, book=0.5),
    "T1 1R half+BE, T2 2R": dict(t1=1.0, t2=2.0, book=0.5),
    "T1 1.5R half+BE, rest trail <10EMA": dict(t1=1.5, t2=None, book=0.5, trail_ema="ema10"),
    "no target, exit close <10EMA": dict(t1=99, t2=None, book=1.0, trail_ema="ema10", trail_from_start=True),
    "T1 1R half+BE, rest trail <10EMA": dict(t1=1.0, t2=None, book=0.5, trail_ema="ema10"),
}
for s, (sm, sa, hold) in SET.items():
    say(f"\n== {s} (stop {sm}{sa}, hold {hold}) ==")
    for ent in ("open", "stop"):
        for bn, bf in BREADTH.items():
            for pn, pk in PLANS.items():
                rep(f"{s[:14]} {ent:4s} {bn:20s} {pn}", bt.run(X, s, extra=bf, entry=ent, stop_mode=sm, stop_atr=sa,
                                                              hold=hold, **pk))
            save()
say(f"done {time.time()-t0:.0f}s"); save()
