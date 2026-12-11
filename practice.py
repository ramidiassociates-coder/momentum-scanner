"""Swing practice on real past charts, a daily 'market call', and progress (streak, scores, badges).

Swing practice: a real setup the swing rules found on a big NSE stock in the last ~3 years is shown up to the
signal day only (name and date hidden). The user decides how it will end; then the rest of the chart and
the actual result are revealed. Same setup rules and exits as the Swing trades tab.
"""
from __future__ import annotations

import datetime as dt
import random

import numpy as np
import pandas as pd

POOL = ["RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "SBIN", "BHARTIARTL", "ITC", "LT", "KOTAKBANK",
        "AXISBANK", "HINDUNILVR", "BAJFINANCE", "MARUTI", "SUNPHARMA", "TITAN", "M&M", "NTPC", "POWERGRID",
        "ULTRACEMCO", "ASIANPAINT", "TATASTEEL", "JSWSTEEL", "HCLTECH", "WIPRO", "ADANIPORTS", "COALINDIA",
        "ONGC", "BEL", "HAL", "TRENT", "DLF", "DIVISLAB", "CIPLA", "DRREDDY", "EICHERMOT", "HEROMOTOCO",
        "BAJAJ-AUTO", "TECHM", "HINDALCO", "VEDL", "BANKBARODA", "PNB", "TVSMOTOR", "LUPIN", "POLYCAB",
        "DIXON", "PERSISTENT", "COFORGE", "TATAPOWER"]
POOL = [p + ".NS" for p in POOL]

OUTCOMES = ["Reaches Target 1 or more (profit)", "Hits the stop-loss (loss)", "Neither: closed when time runs out"]
OUTCOME_OF_EXIT = {"target": 0, "target 1, rest at cost": 0, "target 1, rest on time": 0, "stop": 1, "time": 2}

BADGES = [(3, "🌱 Getting started"), (7, "📖 Market reader"), (15, "🎯 Swing apprentice"),
          (22, "🧠 Market analyst"), (30, "🏆 Market debater")]


def round_ticker(seed: str) -> str:
    return random.Random(seed).choice(POOL)


def make_case(df: pd.DataFrame, seed: str) -> dict | None:
    """Pick one finished past swing trade from this stock's history (deterministic for the seed)."""
    import swing
    if df is None or len(df) < 300:
        return None
    _, trades = swing.analyze(df, backtest_days=min(750, len(df) - 230), min_turnover=0)
    trades = [t for t in trades if t["exit"] in OUTCOME_OF_EXIT]
    if not trades:
        return None
    t = random.Random(seed + "|t").choice(trades)
    x = swing._indicators(df)
    i = int(np.flatnonzero(x.index.date == t["date"])[0])
    e, st, t2 = swing._levels(t["setup"], x, i)
    t1, _ = swing.plan_levels(e, st)
    r = x.iloc[i]
    clues = {
        "Volume vs 20-day average": f"{r.v / r.vol20:.1f}×" if r.vol20 else "n/a",
        "Change on signal day": f"{r.chg:+.1%}",
        "RSI (14)": f"{r.rsi14:.0f}",
        "Price vs 50-day average": f"{r.c / r.ema50 - 1:+.1%}",
        "Price vs 200-day average": f"{r.c / r.sma200 - 1:+.1%}" if pd.notna(r.sma200) else "n/a",
        "Stop distance": f"{(e - st) / e:.1%} below entry",
    }
    return {"i": i, "date": str(t["date"]), "setup": t["setup"], "entry": e, "stop": st, "t1": t1, "t2": t2,
            "r": float(t["r"]), "days": int(t["days"]), "exit": t["exit"], "answer": OUTCOME_OF_EXIT[t["exit"]],
            "hold": swing.HOLD_DAYS[t["setup"]], "clues": clues,
            "trend_ok": bool(r.c > r.ema50 and (pd.isna(r.sma200) or r.c > r.sma200))}


def explain(case: dict) -> str:
    ex = case["exit"]
    res = {"target": "went all the way to Target 2",
           "target 1, rest at cost": "reached Target 1 (half booked), then came back to the buy price",
           "target 1, rest on time": "reached Target 1 (half booked) and the rest was sold when time ran out",
           "stop": "fell to the stop-loss", "time": "did not reach a target or the stop in time"}[ex]
    tip = {0: "The plan worked. Notice what the clues looked like: trend, volume and a tight stop usually "
              "line up on trades like this.",
           1: "A loss, but only 1R (the risk you planned). Even good setups lose 40-50% of the time; the "
              "stop-loss is what keeps losers small so winners can pay for them.",
           2: "Neither the target nor the stop came within the planned days, so the plan closed it at that "
              "day's price. Swing trades have a time limit so money isn't stuck in a stock going nowhere."}
    return (f"The trade **{res}** after {case['days']} trading days, for **{case['r']:+.1f}R** "
            f"(R = the amount risked; costs included). {tip[case['answer']]}")


# ------------------------------------------------------------------ progress
def new_progress() -> dict:
    return {"days": {}, "calls": {}}


def record(prog: dict, date: str, part: str, correct: int, total: int) -> None:
    d = prog.setdefault("days", {}).setdefault(date, {})
    c, t = d.get(part, [0, 0])
    d[part] = [c + correct, t + total]


def active_days(prog: dict) -> list[str]:
    return sorted(d for d, v in prog.get("days", {}).items() if v)


def streak(prog: dict, today: str) -> int:
    """Consecutive weekdays with practice, ending today (or yesterday if today isn't done yet)."""
    act = set(active_days(prog))
    d = dt.date.fromisoformat(today)
    if d.isoformat() not in act:
        d -= dt.timedelta(days=1)
    n = 0
    while True:
        while d.weekday() >= 5:
            d -= dt.timedelta(days=1)
        if d.isoformat() not in act:
            return n
        n += 1
        d -= dt.timedelta(days=1)


def totals(prog: dict, part: str) -> tuple[int, int]:
    c = t = 0
    for v in prog.get("days", {}).values():
        a, b = v.get(part, [0, 0])
        c, t = c + a, t + b
    return c, t


def score_calls(prog: dict, diary: pd.DataFrame) -> list[dict]:
    """Each market call checked against the next trading day's Nifty move (once that day is in the diary)."""
    out = []
    if diary is None or diary.empty:
        return out
    d = diary.dropna(subset=["nifty_chg"])
    for day, c in sorted(prog.get("calls", {}).items()):
        nxt = d[d.date > day].head(1)
        row = {"date": day, "call": c.get("call"), "reason": c.get("reason", "")}
        if len(nxt):
            mv = float(nxt.nifty_chg.iloc[0])
            row.update(next_day=nxt.date.iloc[0], move=mv,
                       right=(mv > 0) == (c.get("call") == "Up"))
        out.append(row)
    return out


def badge(n_days: int) -> tuple[str | None, tuple[int, str] | None]:
    """(current badge, next (days, badge))."""
    cur = None
    for k, b in BADGES:
        if n_days >= k:
            cur = b
    nxt = next(((k, b) for k, b in BADGES if n_days < k), None)
    return cur, nxt
