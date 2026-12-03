"""Swing / short-term trade setups with entry, stop-loss, target and a 2-year backtest.

Setups (daily candles, long side):
  * Base breakout   – closes above a tight 20-day range on 1.5x volume
  * Pullback to 20 EMA – stock in an uptrend dips to its 20 EMA and holds
  * Tight setup (NR7 / inside day) near highs – range contraction before a move
  * Momentum burst  – up 4%+ on 2x volume, closing near the high
  * Oversold in uptrend – RSI(2) below 10 while above the 200 SMA (2-5 day bounce)

Every setup gives: entry, stop-loss, target (2R unless noted), risk %, and the
setup's historical record on the same stock and across all stocks scanned:
how often the target was hit before the stop within 15 trading days.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from scanner import rsi

SETUPS = ["Base breakout", "Pullback to 20 EMA", "Tight setup near highs", "Momentum burst",
          "Oversold in uptrend"]
HOLD_DAYS = {"Base breakout": 15, "Pullback to 20 EMA": 15, "Tight setup near highs": 15,
             "Momentum burst": 10, "Oversold in uptrend": 5}
DESCRIPTION = {
    "Base breakout": "Closed above a tight 20-day range (≤15% wide) on at least 1.5x average volume.",
    "Pullback to 20 EMA": "Uptrend (price > 50 EMA > 200 SMA, 200 rising); dipped to the 20 EMA and closed "
                          "back above it with RSI 40-60. Entry above today's high.",
    "Tight setup near highs": "Narrowest range of the last 7 days (or inside day) within 5% of the 52-week high "
                              "in an uptrend. Entry above today's high, stop below today's low.",
    "Momentum burst": "Up 4% or more on 2x average volume, closing in the top quarter of the day's range, above "
                      "the 50 EMA.",
    "Oversold in uptrend": "RSI(2) below 10 while above a rising 200 SMA. Short 2-5 day bounce; exit on a close "
                           "above the 5-day average or at target.",
}


def _indicators(df: pd.DataFrame) -> pd.DataFrame:
    c, h, l, v = df.Close, df.High, df.Low, df.Volume
    x = pd.DataFrame(index=df.index)
    x["c"], x["h"], x["l"], x["v"] = c, h, l, v
    x["ema20"] = c.ewm(span=20, adjust=False).mean()
    x["ema50"] = c.ewm(span=50, adjust=False).mean()
    x["sma200"] = c.rolling(200, min_periods=150).mean()
    x["sma200_up"] = x.sma200 > x.sma200.shift(20)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    x["atr"] = tr.rolling(14).mean()
    x["vol20"] = v.rolling(20).mean().shift(1)
    x["hi20_prev"] = h.rolling(20).max().shift(1)
    x["lo20_prev"] = l.rolling(20).min().shift(1)
    x["hi252"] = h.rolling(252, min_periods=120).max()
    x["rsi14"] = rsi(c, 14)
    x["rsi2"] = rsi(c, 2)
    x["sma5"] = c.rolling(5).mean()
    x["chg"] = c.pct_change()
    rng = h - l
    x["nr7"] = rng <= rng.rolling(7).min()
    x["inside"] = (h <= h.shift()) & (l >= l.shift())
    x["close_pos"] = (c - l) / rng.replace(0, np.nan)  # 0 = closed at low, 1 = at high
    x["uptrend"] = (c > x.ema50) & (x.ema50 > x.sma200) & x.sma200_up
    return x


def _signals(x: pd.DataFrame) -> dict[str, pd.Series]:
    base_tight = (x.hi20_prev / x.lo20_prev - 1) <= 0.15
    return {
        "Base breakout": (x.c > x.hi20_prev) & base_tight & (x.v >= 1.5 * x.vol20) & (x.close_pos >= 0.6),
        "Pullback to 20 EMA": x.uptrend & (x.l <= x.ema20 * 1.01) & (x.c > x.ema20)
                               & x.rsi14.between(40, 60) & (x.h.rolling(10).max() >= x.hi20_prev * 0.97),
        "Tight setup near highs": x.uptrend & (x.nr7 | x.inside) & (x.c >= x.hi252 * 0.95),
        "Momentum burst": (x.chg >= 0.04) & (x.v >= 2 * x.vol20) & (x.close_pos >= 0.75) & (x.c > x.ema50),
        "Oversold in uptrend": (x.rsi2 < 10) & (x.c > x.sma200) & x.sma200_up,
    }


def _levels(setup: str, x: pd.DataFrame, i: int) -> tuple[float, float, float]:
    """entry, stop, target for a signal on bar i."""
    r = x.iloc[i]
    atr = r.atr if pd.notna(r.atr) and r.atr > 0 else r.c * 0.03
    if setup == "Base breakout":
        entry = r.c
        stop = max(x.l.iloc[max(0, i - 4):i + 1].min(), entry - 2.5 * atr, r.hi20_prev - 1.0 * atr)
        stop = min(stop, entry - 0.5 * atr)
    elif setup == "Pullback to 20 EMA":
        entry = r.h * 1.001
        stop = min(x.l.iloc[max(0, i - 2):i + 1].min(), r.ema20) - 0.5 * atr
    elif setup == "Tight setup near highs":
        entry, stop = r.h * 1.001, min(r.l * 0.999, r.h * 1.001 - 0.75 * atr)
    elif setup == "Momentum burst":
        entry, stop = r.c, min(r.l, r.c - atr)
    else:  # Oversold in uptrend
        entry, stop = r.c, r.c - 2 * atr
    risk = max(entry - stop, entry * 0.005)
    target = entry + 2 * risk
    if setup == "Pullback to 20 EMA":
        target = max(target, x.h.iloc[max(0, i - 20):i + 1].max())
    if setup == "Oversold in uptrend":
        target = entry + 1.5 * risk
    return float(entry), float(entry - risk), float(target)


def _outcome(x: pd.DataFrame, i: int, entry: float, stop: float, target: float, hold: int,
             needs_trigger: bool) -> float | None:
    """R multiple of the trade (None = entry never triggered / not enough future bars)."""
    n = len(x)
    j = i + 1
    if needs_trigger:  # buy-stop entry must trade the next day
        if j >= n or x.h.iloc[j] < entry:
            return None
    risk = entry - stop
    for k in range(j, min(n, j + hold)):
        lo, hi = x.l.iloc[k], x.h.iloc[k]
        if lo <= stop:
            return -1.0
        if hi >= target:
            return (target - entry) / risk
    if j + hold > n:
        return None  # still open
    return (x.c.iloc[min(n - 1, j + hold - 1)] - entry) / risk


def analyze(df: pd.DataFrame, backtest_days: int = 500) -> tuple[list[dict], list[dict]]:
    """Returns (today's setups, historical trades) for one stock."""
    if len(df) < 220:
        return [], []
    x = _indicators(df)
    sig = _signals(x)
    today, trades = [], []
    n = len(x)
    start = max(220, n - backtest_days)
    for setup, s in sig.items():
        s = s.fillna(False)
        trigger = setup in ("Pullback to 20 EMA", "Tight setup near highs")
        idx = np.flatnonzero(s.values[start:]) + start
        last_used = -99
        for i in idx:
            if i == n - 1:
                e, st, t = _levels(setup, x, i)
                today.append(dict(setup=setup, entry=e, stop=st, target=t, risk_pct=(e - st) / e,
                                  atr_pct=float(x.atr.iloc[i] / x.c.iloc[i]),
                                  rsi14=float(x.rsi14.iloc[i]), vol_x=float(x.v.iloc[i] / x.vol20.iloc[i])
                                  if x.vol20.iloc[i] else np.nan))
                continue
            if i - last_used < 5:  # don't count the same move several times
                continue
            e, st, t = _levels(setup, x, i)
            r = _outcome(x, i, e, st, t, HOLD_DAYS[setup], trigger)
            if r is not None:
                trades.append(dict(setup=setup, date=x.index[i].date(), r=r))
                last_used = i
    return today, trades


def summarize_trades(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(columns=["setup", "trades", "win_rate", "avg_r"])
    g = trades.groupby("setup").r
    return pd.DataFrame({"trades": g.size(), "win_rate": g.apply(lambda r: (r > 0).mean()),
                         "avg_r": g.mean()}).reset_index()


def scan_swing(prices: dict[str, pd.DataFrame], names: dict | None = None,
               min_turnover_cr: float = 1.0, min_price: float = 10.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Today's setups across all stocks + per-setup backtest stats across all stocks."""
    names = names or {}
    rows, all_trades = [], []
    for t, df in prices.items():
        if t.startswith("^"):
            continue
        try:
            turnover = float((df.Close.iloc[-20:] * df.Volume.iloc[-20:]).mean() / 1e7)
            today, trades = analyze(df)
        except Exception:
            continue
        for tr in trades:
            all_trades.append({"ticker": t, **tr})
        if df.Close.iloc[-1] < min_price or turnover < min_turnover_cr:
            continue
        mine = pd.DataFrame([tr for tr in trades])
        for s in today:
            own = mine[mine.setup == s["setup"]] if not mine.empty else mine
            rows.append({"ticker": t, "name": names.get(t, t), "price": float(df.Close.iloc[-1]),
                         "chg_1d": float(df.Close.iloc[-1] / df.Close.iloc[-2] - 1), "turnover_cr": turnover,
                         **s, "own_trades": len(own),
                         "own_win_rate": float((own.r > 0).mean()) if len(own) else np.nan})
    tr = pd.DataFrame(all_trades)
    stats = summarize_trades(tr)
    res = pd.DataFrame(rows)
    if not res.empty:
        res = res.merge(stats.rename(columns={"trades": "setup_trades", "win_rate": "setup_win_rate",
                                              "avg_r": "setup_avg_r"}), on="setup", how="left")
        res["reward_risk"] = (res.target - res.entry) / (res.entry - res.stop)
        res = res.sort_values(["setup_avg_r", "vol_x"], ascending=False)
    return res, stats


def position_size(capital: float, risk_pct: float, entry: float, stop: float) -> int:
    per_share = entry - stop
    if per_share <= 0:
        return 0
    qty = int(capital * risk_pct / per_share)
    return max(0, min(qty, int(capital / entry)))
