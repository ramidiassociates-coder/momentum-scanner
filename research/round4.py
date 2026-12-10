"""Round 4: is stock volatility (ATR as % of price) the main reason for stop-outs?"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, pandas as pd
import bt

OUT = Path(__file__).parent / "results"; OUT.mkdir(exist_ok=True)
NAME = Path(__file__).stem
lines = []
def say(*a):
    s = " ".join(str(v) for v in a); print(s, flush=True); lines.append(s)
def save(): (OUT / f"{NAME}.txt").write_text("\n".join(lines))
SPLIT = pd.Timestamp("2024-07-01")
def f(d):
    return (f"n={d.get('n',0):5d} win={d.get('win',0):.0%} stop={d.get('full_stop',0):.0%} t1={d.get('hit_t1',0):.0%} "
            f"pct={d.get('avg_pct',0):+.2f}% pf={d.get('pf',0):.2f}") if d else "n=0"
def rep(label, df, years=False):
    if df.empty: say(f"{label:66s} | none"); return df
    say(f"{label:66s} | IN {f(bt.stats(df[df.date < SPLIT]))} | OUT {f(bt.stats(df[df.date >= SPLIT]))}")
    if years:
        y = df.groupby(df.date.dt.year).apply(lambda g: f"{g.date.dt.year.iloc[0]}: n={len(g)} win={(g.r>0).mean():.0%} stop={(g.exit=='stop').mean():.0%} pct={100*g.pct.mean():+.2f}%")
        say("      by year: " + " | ".join(y.tolist()))
    return df

t0 = time.time()
P = bt.load(); X = bt.prep(P)
for x in X.values():
    x["atrp"] = x.atr / x.c
say(f"stocks {len(X)} prep {time.time()-t0:.0f}s")

# who gets stopped? stop rate by volatility bucket, current rules (next-open entry)
say("\n== Current rules (next-open entry, 2R/3R): results by stock volatility (ATR % of price) ==")
for s, (sm, sa, hold) in {"Momentum burst": ("orig", 0, 15), "Base breakout": ("orig", 0, 25)}.items():
    df = bt.run(X, s, entry="open", stop_mode=sm, hold=hold, t1=2.0, t2=3.0)
    atrp = pd.Series([X[t].atrp.get(d, np.nan) for t, d in zip(df.t, df.date)])
    df["vb"] = pd.cut(atrp.values, [0, 0.02, 0.025, 0.03, 0.04, 0.06, 1])
    for b, g in df.groupby("vb", observed=True):
        rep(f"{s} ATR% {b}", g)
save()

VOL = {"any": None, "ATR%<=4": 0.04, "ATR%<=3": 0.03, "ATR%<=2.5": 0.025}
BR = {"Nifty>50EMA only": None, "breadth>50": 50}
for s, stops, hold in (("Momentum burst", [("orig", 0), ("atr", 2.0), ("atr", 3.0)], 15),
                       ("Base breakout", [("orig", 0), ("atr", 2.0), ("atr", 3.0)], 25),
                       ("52-week high breakout", [("low_atr", 1.0), ("atr", 2.0), ("atr", 3.0)], 20)):
    say(f"\n== {s} ==")
    for vn, vv in VOL.items():
        for bn, bv in BR.items():
            ff = (lambda vv, bv: (lambda x: ((x.atrp <= vv) if vv else (x.c > 0)) & ((x.breadth > bv) if bv else (x.c > 0))))(vv, bv)
            for sm, sa in stops:
                for ent in ("open", "stop"):
                    for pn, pk in (("2R/3R", dict(t1=2.0, t2=3.0)), ("1R/2R", dict(t1=1.0, t2=2.0))):
                        rep(f"{s[:10]} {vn:9s} {bn:16s} stop {sm}{sa} {ent:4s} {pn}",
                            bt.run(X, s, extra=ff, entry=ent, stop_mode=sm, stop_atr=sa, hold=hold, max_risk=0.12, **pk))
        save()

say("\n== Candidate rule sets, year by year ==")
cands = {
    "MB ATR%<=3 breadth>50 stop2ATR open 1R/2R": ("Momentum burst", 0.03, 50, "atr", 2.0, "open", 1.0, 2.0, 15),
    "MB ATR%<=3 breadth>50 stop3ATR open 1R/2R": ("Momentum burst", 0.03, 50, "atr", 3.0, "open", 1.0, 2.0, 15),
    "MB ATR%<=3 breadth>50 stop2ATR stop-entry 2R/3R": ("Momentum burst", 0.03, 50, "atr", 2.0, "stop", 2.0, 3.0, 15),
    "BB ATR%<=3 breadth>50 orig stop-entry 2R/3R": ("Base breakout", 0.03, 50, "orig", 0, "stop", 2.0, 3.0, 25),
    "BB ATR%<=3 breadth>50 stop2ATR stop-entry 1R/2R": ("Base breakout", 0.03, 50, "atr", 2.0, "stop", 1.0, 2.0, 25),
    "52W ATR%<=3 breadth>50 stop2ATR stop-entry 1R/2R": ("52-week high breakout", 0.03, 50, "atr", 2.0, "stop", 1.0, 2.0, 20),
}
for name, (s, vv, bv, sm, sa, ent, t1, t2, hold) in cands.items():
    ff = (lambda vv, bv: (lambda x: (x.atrp <= vv) & (x.breadth > bv)))(vv, bv)
    for rs in (80, 90):
        rep(f"{name} RS{rs}", bt.run(X, s, extra=ff, rs_min=rs, entry=ent, stop_mode=sm, stop_atr=sa, hold=hold,
                                     t1=t1, t2=t2, max_risk=0.12), years=True)
    save()
say(f"done {time.time()-t0:.0f}s"); save()
