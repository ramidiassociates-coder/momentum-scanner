"""Round 3: combine the filters that helped; large caps; top-N per day; year by year."""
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
    if df.empty: say(f"{label:70s} | none"); return df
    say(f"{label:70s} | IN {f(bt.stats(df[df.date < SPLIT]))} | OUT {f(bt.stats(df[df.date >= SPLIT]))}")
    if years:
        y = df.groupby(df.date.dt.year).apply(lambda g: f"{g.date.dt.year.iloc[0]}: n={len(g)} win={(g.r>0).mean():.0%} pct={100*g.pct.mean():+.2f}%")
        say("      by year: " + " | ".join(y.tolist()))
    return df

t0 = time.time()
P = bt.load(); X = bt.prep(P)
say(f"stocks {len(X)} prep {time.time()-t0:.0f}s")

PLAN_NOW = dict(t1=2.0, t2=3.0, book=0.5)
PLAN_TRAIL = dict(t1=1.5, t2=None, book=0.5, trail_ema="ema10")
PLAN_12 = dict(t1=1.0, t2=2.0, book=0.5)
SET = {"Momentum burst": [("low_atr", 1.0, 15), ("atr", 3.0, 15)],
       "Base breakout": [("orig", 0, 25)],
       "52-week high breakout": [("low_atr", 1.0, 20)],
       "Trend pullback": [("swing_low", 0, 15)]}
FILT = {
    "base (RS80, Nifty>50EMA)": (None, 80),
    "breadth>50": (lambda x: x.breadth > 50, 80),
    "breadth>50 + RS90": (lambda x: x.breadth > 50, 90),
    "breadth>50 + RS90 + 52w-high within 15%": (lambda x: (x.breadth > 50) & (x.c >= 0.85 * x.hi52), 90),
    "breadth>50 + large (turnover>=50Cr)": (lambda x: (x.breadth > 50) & (x.turn >= 50), 80),
    "breadth>50 + RS90 + large": (lambda x: (x.breadth > 50) & (x.turn >= 50), 90),
    "breadth>55 + RS90": (lambda x: x.breadth > 55, 90),
}
for s, cfgs in SET.items():
    for sm, sa, hold in cfgs:
        say(f"\n== {s} (stop {sm}{sa}, hold {hold}) ==")
        for fn, (ff, rs) in FILT.items():
            for ent in ("open", "stop"):
                for pn, pk in (("plan 2R/3R", PLAN_NOW), ("plan 1R/2R", PLAN_12), ("plan 1.5R+trail", PLAN_TRAIL)):
                    df = bt.run(X, s, extra=ff, rs_min=rs, entry=ent, stop_mode=sm, stop_atr=sa, hold=hold, **pk)
                    rep(f"{s[:10]} {ent:4s} {fn:42s} {pn}", df)
            save()

say("\n== Top 5 per day (by RS) across all breakout setups, breadth>50, RS90, confirmation entry, 2R/3R ==")
allt = []
for s, cfgs in SET.items():
    sm, sa, hold = cfgs[0]
    d = bt.run(X, s, extra=lambda x: x.breadth > 50, rs_min=90, entry="stop", stop_mode=sm, stop_atr=sa, hold=hold, **PLAN_NOW)
    d["setup"] = s; allt.append(d)
allt = pd.concat(allt)
rep("all setups", allt, years=True)
rep("top 5 a day", bt.top_per_day(allt, 5), years=True)
rep("top 3 a day", bt.top_per_day(allt, 3), years=True)

say("\n== Oversold bounce on large caps (turnover>=50Cr), exit close>SMA5 ==")
ex5 = lambda x, k: x.c.values[k] > x.sma5.values[k]
for fn, ff in (("large", lambda x: x.turn >= 50), ("large + breadth>50", lambda x: (x.turn >= 50) & (x.breadth > 50))):
    for sa in (2.0, 3.0):
        rep(f"Oversold {fn} stop {sa}ATR hold 7", bt.run(X, "Oversold in uptrend", extra=ff, entry="open", stop_mode="atr",
            stop_atr=sa, t1=99, t2=None, book=1.0, hold=7, exit_rule=ex5), years=True)
say(f"done {time.time()-t0:.0f}s"); save()
