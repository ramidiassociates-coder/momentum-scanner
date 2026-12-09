"""Round 5: validate the app's own new swing code (swing.analyze) on 6 years, and compare plan variants."""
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

t0 = time.time()
P = bt.load()
rs_all = swing.rs_ratings(P)
regime = swing.market_regime(P["^NSEI"])
breadth = swing.market_breadth(P)
say(f"stocks {len(P)}; breadth last 8 days:", " ".join(f"{d.date()}:{v:.0f}%" for d, v in breadth.iloc[-8:].items()))
say("share of days breadth >= 50%, by year:", (breadth >= 50).groupby(breadth.index.year).mean().round(2).to_dict())

def run_all():
    rows = []
    for t, df in P.items():
        if t.startswith("^"): continue
        try:
            _, tr = swing.analyze(df, backtest_days=1300, rs=rs_all[t] if t in rs_all else None, regime=regime,
                                  breadth=breadth)
        except Exception as e:
            continue
        rows += [{"t": t, **r} for r in tr]
    d = pd.DataFrame(rows)
    if not d.empty:
        d["date"] = pd.to_datetime(d.date)
        d = d[d.turnover >= swing.STATS_MIN_TURNOVER_CR]
    return d

def line(d):
    if d.empty: return "n=0"
    return (f"n={len(d):4d} win={(d.r>0).mean():.0%} full-stop={(d.exit=='stop').mean():.0%} "
            f"reached-T1={d.exit.astype(str).str.startswith('target').mean():.0%} avgR={d.r.mean():+.2f}")

def report(label, d):
    say(f"\n{label}")
    if d.empty: say("  none"); return
    say(f"  ALL  {line(d)}   | before Jul-2024 {line(d[d.date < SPLIT])}   | since Jul-2024 {line(d[d.date >= SPLIT])}")
    for s, g in d.groupby("setup"):
        say(f"  {s:24s} {line(g)}   | before {line(g[g.date < SPLIT])}   | since {line(g[g.date >= SPLIT])}")
    y = d.groupby(d.date.dt.year).apply(lambda g: f"{g.date.dt.year.iloc[0]}: {line(g)}")
    for v in y: say("    " + v)
    months = max(1, (d.date.max() - d.date.min()).days / 30.4)
    say(f"  about {len(d)/months:.1f} trades a month")
    save()

VARIANTS = {
    "NEW RULES (breadth>=50, ATR<=3%, buy above high, 3xATR stop, T1 2R / T2 3R)": dict(),
    "same, but 2xATR stop": dict(STOP_ATR=2.0),
    "same, but T1 1R / T2 2R": dict(T1_R=1.0, T2_R=2.0),
    "same, but 2xATR stop and T1 1R / T2 2R": dict(STOP_ATR=2.0, T1_R=1.0, T2_R=2.0),
    "without the breadth gate": dict(MIN_BREADTH=0.0),
    "without the volatility filter": dict(MAX_ATR_PCT=1.0),
    "without breadth gate and volatility filter (only entry/stop changed)": dict(MIN_BREADTH=0.0, MAX_ATR_PCT=1.0),
    "new rules with RS >= 90": dict(MIN_RS=90),
}
base = {k: getattr(swing, k) for k in ("STOP_ATR", "T1_R", "T2_R", "MIN_BREADTH", "MAX_ATR_PCT", "MIN_RS")}
for name, ch in VARIANTS.items():
    for k, v in {**base, **ch}.items():
        setattr(swing, k, v)
    report(name, run_all())
for k, v in base.items(): setattr(swing, k, v)
say(f"\ndone {time.time()-t0:.0f}s"); save()
