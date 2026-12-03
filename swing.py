"""Swing / short-term trade setups with entry, stop-loss, target and an honest 2-year backtest.

Only setups that showed a positive average result after costs on liquid stocks are kept
(tested on the full NSE list, last ~500 trading days, 0.25% round-trip cost):

  * Momentum burst  – up 4%+ on 2x volume, closing near the high, above the 50 EMA
  * Base breakout   – closes above a tight 20-day range on 1.5x volume
  * Oversold in uptrend – RSI(2) below 10 while above a rising 200 SMA (2-5 day bounce)

All three only fire when
  * the stock's RS rating (momentum rank vs all NSE stocks that day) is 80 or more,
  * the Nifty 50 closes above its 50 EMA (market in an uptrend), and
  * the stock trades at least ₹5 crore a day (so the backtest reflects fills you can get).

"Pullback to 20 EMA" and "Tight setup near highs" were tested too and showed no edge on
liquid stocks, so they are not shown.

Backtest statistics are computed only on stocks trading ≥ ₹1 crore a day and include costs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from scanner import rsi

SETUPS = ["Momentum burst", "Base breakout", "Oversold in uptrend"]
HOLD_DAYS = {"Momentum burst": 15, "Base breakout": 25, "Oversold in uptrend": 5}
TARGET_R = {"Momentum burst": 3.0, "Base breakout": 3.0, "Oversold in uptrend": 1.5}
MIN_RS = 80
MIN_TURNOVER_CR = 5.0        # for a signal to fire
STATS_MIN_TURNOVER_CR = 1.0  # for a trade to count in the statistics
COST_PCT = 0.0025            # round trip
MAX_RISK_PCT = 0.10          # skip setups whose stop is more than 10% below entry
DESCRIPTION = {
    "Momentum burst": "Up 4% or more on 2x average volume, closing in the top quarter of the day's range, above "
                      "the 50 EMA. Target 3x risk, hold up to 15 days.",
    "Base breakout": "Closed above a tight 20-day range (≤15% wide) on at least 1.5x average volume. "
                     "Target 3x risk, hold up to 25 days.",
    "Oversold in uptrend": "RSI(2) below 10 while above a rising 200 SMA. Short 2-5 day bounce, target 1.5x risk.",
}
FILTER_NOTE = (f"All setups require RS rating ≥ {MIN_RS}, Nifty 50 above its 50 EMA and ≥ ₹{MIN_TURNOVER_CR:.0f} Cr "
               f"daily traded value; setups with a stop more than {MAX_RISK_PCT:.0%} below entry are skipped. Pullback-to-20-EMA and tight-range setups were tested and dropped: no edge "
               "on liquid stocks.")


def _indicators(df: pd.DataFrame) -> pd.DataFrame:
    c, h, l, v = df.Close, df.High, df.Low, df.Volume
    x = pd.DataFrame(index=df.index)
    x["c"], x["h"], x["l"], x["v"] = c, h, l, v
    x["ema50"] = c.ewm(span=50, adjust=False).mean()
    x["sma200"] = c.rolling(200, min_periods=150).mean()
    x["sma200_up"] = x.sma200 > x.sma200.shift(20)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    x["atr"] = tr.rolling(14).mean()
    x["vol20"] = v.rolling(20).mean().shift(1)
    x["turn"] = (c * v).rolling(20).mean() / 1e7  # ₹ crore per day
    x["hi20_prev"] = h.rolling(20).max().shift(1)
    x["lo20_prev"] = l.rolling(20).min().shift(1)
    x["rsi14"] = rsi(c, 14)
    x["rsi2"] = rsi(c, 2)
    x["chg"] = c.pct_change()
    rng = h - l
    x["close_pos"] = (c - l) / rng.replace(0, np.nan)
    return x


def _signals(x: pd.DataFrame, rs: pd.Series | None, regime: pd.Series | None,
             min_turnover: float) -> tuple[dict[str, pd.Series], pd.Series]:
    """(raw pattern signals, filter mask). Filters: RS, market regime, liquidity."""
    ok = pd.Series(True, index=x.index)
    if rs is not None:
        ok &= rs.reindex(x.index).fillna(0) >= MIN_RS
    if regime is not None:
        ok &= regime.reindex(x.index).ffill().fillna(False).astype(bool)
    if min_turnover:
        ok &= x.turn >= min_turnover
    base_tight = (x.hi20_prev / x.lo20_prev - 1) <= 0.15
    raw = {
        "Momentum burst": (x.chg >= 0.04) & (x.v >= 2 * x.vol20) & (x.close_pos >= 0.75) & (x.c > x.ema50),
        "Base breakout": (x.c > x.hi20_prev) & base_tight & (x.v >= 1.5 * x.vol20) & (x.close_pos >= 0.6),
        "Oversold in uptrend": (x.rsi2 < 10) & (x.c > x.sma200) & x.sma200_up,
    }
    return raw, ok


def _levels(setup: str, x: pd.DataFrame, i: int) -> tuple[float, float, float]:
    r = x.iloc[i]
    atr = r.atr if pd.notna(r.atr) and r.atr > 0 else r.c * 0.03
    entry = r.c
    if setup == "Base breakout":
        stop = max(x.l.iloc[max(0, i - 4):i + 1].min(), entry - 2.5 * atr, r.hi20_prev - 1.0 * atr)
        stop = min(stop, entry - 0.5 * atr)
    elif setup == "Momentum burst":
        stop = min(r.l, entry - atr)
    else:
        stop = entry - 2 * atr
    risk = max(entry - stop, entry * 0.005)
    return float(entry), float(entry - risk), float(entry + TARGET_R[setup] * risk)


def _outcome(x: pd.DataFrame, i: int, entry: float, stop: float, target: float,
             hold: int) -> tuple[float, int, str] | None:
    """(R multiple after costs, trading days held, exit reason) or None if the trade is still open."""
    n = len(x)
    j = i + 1
    risk = entry - stop
    cost_r = entry * COST_PCT / risk
    for k in range(j, min(n, j + hold)):
        if x.l.iloc[k] <= stop:
            return -1.0 - cost_r, k - i, "stop"
        if x.h.iloc[k] >= target:
            return (target - entry) / risk - cost_r, k - i, "target"
    if j + hold > n:
        return None
    return (x.c.iloc[min(n - 1, j + hold - 1)] - entry) / risk - cost_r, hold, "time"


def analyze(df: pd.DataFrame, backtest_days: int = 500, rs: pd.Series | None = None,
            regime: pd.Series | None = None, min_turnover: float = MIN_TURNOVER_CR
            ) -> tuple[list[dict], list[dict]]:
    """(today's setups, historical trades) for one instrument.

    rs: the stock's daily RS rating (1-99); regime: True on days the Nifty is above its 50 EMA.
    Leave them None to skip those filters (e.g. commodities); pass min_turnover=0 for non-stocks.
    """
    if len(df) < 220:
        return [], []
    x = _indicators(df)
    raw, ok = _signals(x, rs, regime, min_turnover)
    okv = ok.fillna(False).values
    today, trades = [], []
    n = len(x)
    start = max(220, n - backtest_days)
    for setup, s in raw.items():
        rawv = s.fillna(False).values
        idx = np.flatnonzero(rawv[start:]) + start
        last_raw = -99
        for i in idx:
            # one trade per move: skip signals within 5 bars of an earlier raw signal
            fresh = i - last_raw >= 5
            last_raw = i
            if i == n - 1:  # today: keep filtered-out patterns too, with the reason, for the watchlist
                e, st, t = _levels(setup, x, i)
                why = []
                if rs is not None and rs.reindex(x.index).fillna(0).iloc[i] < MIN_RS:
                    why.append(f"RS below {MIN_RS}")
                if regime is not None and not bool(regime.reindex(x.index).ffill().fillna(False).iloc[i]):
                    why.append("Nifty below 50 EMA")
                if min_turnover and not x.turn.iloc[i] >= min_turnover:
                    why.append(f"traded value below ₹{min_turnover:.0f} Cr")
                if (e - st) / e > MAX_RISK_PCT:
                    why.append(f"stop more than {MAX_RISK_PCT:.0%} away")
                today.append(dict(setup=setup, entry=e, stop=st, target=t, risk_pct=(e - st) / e,
                                  filtered="; ".join(why),
                                  rsi14=float(x.rsi14.iloc[i]),
                                  vol_x=float(x.v.iloc[i] / x.vol20.iloc[i]) if x.vol20.iloc[i] else np.nan,
                                  rs=float(rs.reindex(x.index).iloc[-1]) if rs is not None else np.nan))
                continue
            if not okv[i]:
                continue
            e, st, t = _levels(setup, x, i)
            if (e - st) / e > MAX_RISK_PCT:
                continue
            if not fresh:
                continue
            out = _outcome(x, i, e, st, t, HOLD_DAYS[setup])
            if out is not None:
                r, days, why = out
                trades.append(dict(setup=setup, date=x.index[i].date(), r=r, days=days, exit=why,
                                   turnover=float(x.turn.iloc[i])))
    return today, trades


def summarize_trades(trades: pd.DataFrame, min_turnover: float = STATS_MIN_TURNOVER_CR) -> pd.DataFrame:
    cols = ["setup", "trades", "win_rate", "avg_r", "days_to_target", "avg_days_held", "max_hold"]
    if trades.empty:
        return pd.DataFrame(columns=cols)
    if min_turnover and "turnover" in trades:
        trades = trades[trades.turnover >= min_turnover]
    if trades.empty:
        return pd.DataFrame(columns=cols)
    g = trades.groupby("setup")
    out = pd.DataFrame({"trades": g.r.size(), "win_rate": g.r.apply(lambda r: (r > 0).mean()),
                        "avg_r": g.r.mean()})
    if "days" in trades:
        hit = trades[trades.exit == "target"].groupby("setup").days.median()
        out["days_to_target"] = hit.reindex(out.index)
        out["avg_days_held"] = g.days.mean()
    out["max_hold"] = [HOLD_DAYS.get(s_, np.nan) for s_ in out.index]
    return out.reset_index()


def rs_ratings(prices: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Daily RS rating (1-99) for every stock: weighted 3/6/9/12-month return ranked across stocks."""
    closes = pd.DataFrame({t: df.Close for t, df in prices.items() if not t.startswith("^")})
    closes = closes.sort_index().ffill(limit=5)
    mom = sum(w * (closes / closes.shift(n) - 1) for w, n in ((0.4, 63), (0.2, 126), (0.2, 189), (0.2, 252)))
    return (mom.rank(axis=1, pct=True) * 98 + 1).round()


def market_regime(bench: pd.DataFrame | None) -> pd.Series | None:
    if bench is None or bench.empty:
        return None
    c = bench.Close
    return c > c.ewm(span=50, adjust=False).mean()


def scan_swing(prices: dict[str, pd.DataFrame], names: dict | None = None,
               min_turnover_cr: float = MIN_TURNOVER_CR, min_price: float = 10.0,
               bench_ticker: str = "^NSEI") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Today's setups across all stocks + per-setup backtest stats (liquid stocks, after costs).

    The setups table has a 'filtered' column: empty = passes every filter (a trade setup);
    otherwise the pattern formed but a filter failed (watchlist only)."""
    names = names or {}
    rs_all = rs_ratings(prices)
    regime = market_regime(prices.get(bench_ticker))
    rows, all_trades = [], []
    for t, df in prices.items():
        if t.startswith("^"):
            continue
        try:
            rs = rs_all[t] if t in rs_all else None
            today, trades = analyze(df, rs=rs, regime=regime, min_turnover=min_turnover_cr)
        except Exception:
            continue
        for tr in trades:
            all_trades.append({"ticker": t, **tr})
        if df.Close.iloc[-1] < min_price:
            continue
        mine = pd.DataFrame(trades)
        for s in today:
            own = mine[mine.setup == s["setup"]] if not mine.empty else mine
            rows.append({"ticker": t, "name": names.get(t, t), "price": float(df.Close.iloc[-1]),
                         "chg_1d": float(df.Close.iloc[-1] / df.Close.iloc[-2] - 1),
                         "turnover_cr": float((df.Close.iloc[-20:] * df.Volume.iloc[-20:]).mean() / 1e7),
                         **s, "own_trades": len(own),
                         "own_win_rate": float((own.r > 0).mean()) if len(own) else np.nan})
    stats = summarize_trades(pd.DataFrame(all_trades))
    res = pd.DataFrame(rows)
    if not res.empty:
        res = res.merge(stats.rename(columns={"trades": "setup_trades", "win_rate": "setup_win_rate",
                                              "avg_r": "setup_avg_r"}), on="setup", how="left")
        res["reward_risk"] = (res.target - res.entry) / (res.entry - res.stop)
        res["watch_only"] = res.filtered.fillna("") != ""
        res = res.sort_values(["watch_only", "setup_avg_r", "rs", "vol_x"], ascending=[True, False, False, False])
    return res, stats


def position_size(capital: float, risk_pct: float, entry: float, stop: float) -> int:
    per_share = entry - stop
    if per_share <= 0:
        return 0
    qty = int(capital * risk_pct / per_share)
    return max(0, min(qty, int(capital / entry)))


def check_stock(df: pd.DataFrame, rs_today: float | None, regime: pd.Series | None,
                is_stock: bool = True) -> dict:
    """Is this stock OK for a swing trade right now? Returns verdict, rule checks and levels."""
    if len(df) < 220:
        return {"verdict": "Not enough data", "checks": [], "setups": [], "watch": [], "history": pd.DataFrame(),
                "note": "Needs about a year of daily prices."}
    x = _indicators(df)
    last = x.iloc[-1]
    min_turn = MIN_TURNOVER_CR if is_stock else 0
    checks = []
    # long-term trend is the rule all setups share (Oversold needs a rising 200 SMA; Momentum burst checks the
    # 50 EMA inside its own pattern), so the 50 EMA is shown as information, not as a pass/fail rule
    up = bool(last.sma200_up and last.c > last.sma200)
    above50 = bool(last.c > last.ema50)
    checks.append(("Long-term uptrend (price above a rising 200 SMA)", up,
                   f"close ₹{last.c:,.2f}, 200 SMA ₹{last.sma200:,.2f}"
                   f"{' (rising)' if last.sma200_up else ' (falling)'}; 50 EMA ₹{last.ema50:,.2f} "
                   f"({'above' if above50 else 'below'}: {'short-term trend up' if above50 else 'short-term dip'})"))
    if rs_today is not None and not pd.isna(rs_today):
        checks.append((f"Among the strongest stocks (RS ≥ {MIN_RS})", rs_today >= MIN_RS, f"RS {rs_today:.0f}"))
    mkt = bool(regime.iloc[-1]) if regime is not None and len(regime) else None
    if mkt is not None:
        checks.append(("Market in an uptrend (Nifty above 50 EMA)", mkt, "yes" if mkt else "no"))
    if min_turn:
        checks.append((f"Liquid (≥ ₹{min_turn:.0f} Cr traded a day)", bool(last.turn >= min_turn),
                       f"₹{last.turn:,.1f} Cr/day"))
    rs_series = pd.Series(rs_today if rs_today is not None else np.nan, index=df.index[-1:]) \
        if rs_today is not None else None
    today, _ = analyze(df, rs=rs_series, regime=regime, min_turnover=min_turn)
    setups = [z for z in today if not z.get("filtered")]
    watch = [z for z in today if z.get("filtered")]
    pat = ", ".join(z["setup"] for z in setups)
    if watch:
        pat += ("; " if pat else "") + "; ".join(f"{z['setup']} formed but filtered out ({z['filtered']})"
                                                for z in watch)
    checks.append(("A tested swing setup passed all filters today", bool(setups), pat or "none today"))
    # history on this stock (without the RS filter, which needs every day's ranking)
    _, trades = analyze(df, regime=regime, min_turnover=min_turn)
    hist = summarize_trades(pd.DataFrame(trades), min_turnover=0)
    # what would trigger a setup next
    nxt = []
    if pd.notna(last.hi20_prev) and pd.notna(last.lo20_prev) and last.hi20_prev / last.lo20_prev - 1 <= 0.15:
        nxt.append(f"Base breakout if it closes above ₹{max(last.hi20_prev, df.High.iloc[-1]):,.2f} "
                   f"on 1.5x average volume")
    if up:
        nxt.append(f"Oversold bounce if RSI(2) drops below 10 (now {last.rsi2:.0f})")
    nxt.append(f"Momentum burst if it rises 4%+ (above ₹{last.c * 1.04:,.2f}) on 2x volume, closing near the high")
    hard_fail = not up and last.c < last.sma200
    if setups:
        verdict = "Yes: swing setup today"
    elif hard_fail:
        verdict = "Avoid for now: below its 200-day average (downtrend)"
    else:
        verdict = "Not yet: wait for a setup"
    return {"verdict": verdict, "checks": checks, "setups": setups, "watch": watch, "history": hist,
            "next": nxt}
