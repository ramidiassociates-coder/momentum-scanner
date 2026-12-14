"""Swing / short-term trade setups with entry, stop-loss, targets and an honest backtest.

Rules (revised Dec 2026 after a 6-year test on ~2,000 NSE stocks, research/ folder):

  * Momentum burst  – up 4%+ on 2x volume, closing near the high, above the 50 EMA
  * Base breakout   – closes above a tight 20-day range on 1.5x volume
  * RSI bullish divergence – the user's checklist (experimental)

All of them only count as trade setups when
  * the stock's RS rating (momentum rank vs all NSE stocks that day) is 90 or more (divergence: 50),
  * the Nifty 50 closes above its 50 EMA AND at least half of liquid NSE stocks close above their own
    50 EMA (market breadth: breakouts fail far more often when most stocks are falling),
  * the stock is calm enough: average daily range (ATR 14) at most 3% of the price. Wild, jumpy stocks
    hit any sensible stop-loss on noise alone; this filter cut stop-outs the most in the test,
  * the stock trades at least ₹5 crore a day.

Entry is NOT the signal day's close (nobody can buy at that price after seeing the scan): it is a buy-stop
just above the signal day's high, so you only buy if the next day confirms the move. If the next day never
trades above it, there is no trade. The backtest uses exactly this entry and the same stop and targets.

"Oversold in uptrend" (RSI(2) bounce), "Pullback to 20 EMA" and "Tight setup near highs" were tested and
showed no edge after costs, so they are not shown.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from scanner import rsi

SETUPS = ["Momentum burst", "Base breakout", "RSI bullish divergence"]
HOLD_DAYS = {"Momentum burst": 15, "Base breakout": 25, "RSI bullish divergence": 20}
MIN_BREADTH = 50.0           # % of liquid NSE stocks above their 50 EMA needed for any swing trade
MAX_ATR_PCT = 0.03           # skip stocks whose ATR(14) is more than 3% of the price (too jumpy)
STOP_ATR = 3.0               # stop-loss this many ATRs below the entry
ENTRY_ABOVE_HIGH = 0.001     # buy-stop 0.1% above the signal day's high
# One trade plan for every setup (stocks and commodities alike), in multiples of the risk R = entry - stop:
#   * stop-loss at the setup's chart level, never more than MAX_RISK_PCT below entry
#   * Target 1 at 2R (1:2): book half the position and move the stop on the rest to the entry price (no-loss trade)
#   * Target 2 at 3R (1:3): exit the rest. E.g. risk ₹30 a share -> Target 1 +₹60, Target 2 +₹90.
# 1:2 is the usual minimum reward-to-risk traders accept; 1:3 is the common "good trade" benchmark.
T1_R = 2.0
T2_R = 3.0
BOOK_AT_T1 = 0.5             # share of the position sold at Target 1
TARGET_R = {k: T2_R for k in SETUPS}  # final target, same for all setups (kept for older callers)
PLAN_TEXT = (f"**Same plan for every swing trade:** buy only if the next day trades above the signal day's "
             f"high (place a buy-stop order at the entry price; no fill, no trade). Stop-loss {STOP_ATR:.0f}× the "
             f"stock's average daily range (ATR) below entry, never more than 10%. **Target 1 = {T1_R:.0f}× the risk (1:{T1_R:.0f})**: sell half and move the stop "
             f"on the rest up to your buy price, so the trade can no longer lose. **Target 2 = {T2_R:.0f}× the risk "
             f"(1:{T2_R:.0f})**: sell the rest. Example: buy at ₹1,000 with a stop at ₹970 (risk ₹30): Target 1 "
             f"₹1,060, Target 2 ₹1,090. If neither is hit within the holding period, exit at the close.")
MIN_RS = 90                  # top 10% by momentum (6-year test: win rate 54% vs 50% at RS 80, profitable in both halves)
# RS filter per setup (the divergence setup is a turn after a pullback, so it uses a softer RS floor)
SETUP_MIN_RS = {"RSI bullish divergence": 50}
MIN_TURNOVER_CR = 5.0        # for a signal to fire
STATS_MIN_TURNOVER_CR = 1.0  # for a trade to count in the statistics
COST_PCT = 0.0025            # round trip
MAX_RISK_PCT = 0.10          # skip setups whose stop is more than 10% below entry
DESCRIPTION = {
    "Momentum burst": "Up 4% or more on 2x average volume, closing in the top quarter of the day's range, above "
                      "the 50 EMA. Hold up to 15 days.",
    "Base breakout": "Closed above a tight 20-day range (≤15% wide) on at least 1.5x average volume. "
                     "Hold up to 25 days.",
    "RSI bullish divergence": "(experimental, no proven edge) Your checklist: two completed swing lows where "
                              "price made a lower low but RSI(14) a higher low; confirmed by the first close above "
                              "the swing high between them, on 1.5x+ average volume, not a doji, not stretched "
                              "more than 3% past the trigger, with a rising 50 EMA and the close above the 20 EMA. "
                              "Hold up to 20 days.",
}
FILTER_NOTE = (f"All setups require RS rating ≥ {MIN_RS}, the Nifty 50 above its 50 EMA, at least {MIN_BREADTH:.0f}% "
               f"of liquid NSE stocks above their own 50 EMA (market breadth), a calm stock (average daily range "
               f"at most {MAX_ATR_PCT:.0%} of the price) and ≥ ₹{MIN_TURNOVER_CR:.0f} Cr daily traded value. "
               "Oversold-bounce, pullback-to-20-EMA and tight-range setups were tested and dropped: no edge after "
               "costs. Companies flagged High risk (e.g. on NSE surveillance lists) are moved to the watchlist.")


def _indicators(df: pd.DataFrame) -> pd.DataFrame:
    c, h, l, v = df.Close, df.High, df.Low, df.Volume
    x = pd.DataFrame(index=df.index)
    x["c"], x["h"], x["l"], x["v"] = c, h, l, v
    x["o"] = df.Open if "Open" in df else c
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
    x["ema20"] = c.ewm(span=20, adjust=False).mean()
    x["body"] = (c - df.Open).abs() / rng.replace(0, np.nan)
    _divergence(x)
    return x


def _pivots(s: pd.Series, k: int, low: bool) -> np.ndarray:
    """Bars that are the lowest (or highest) of k bars on each side; confirmed k bars later."""
    w = s.rolling(2 * k + 1, center=True)
    ext = w.min() if low else w.max()
    return (s == ext).values & s.notna().values


def _divergence(x: pd.DataFrame, k: int = 3, max_gap: int = 60, min_gap: int = 5) -> None:
    """Adds bull_div_level / bull_div_low (bullish) and bear_div (bearish) columns.

    Bullish: the last two confirmed swing lows (within max_gap bars) have price lower-low and
    RSI(14) higher-low. bull_div_level = highest high between them (the trigger),
    bull_div_low = the second low (for the stop). Values are known only once the second low
    is confirmed (k bars after it), so there is no look-ahead.
    Bearish: last two swing highs have price higher-high and RSI lower-high."""
    n = len(x)
    lows = _pivots(x.l, k, True)
    highs = _pivots(x.h, k, False)
    lvl = np.full(n, np.nan)
    low2 = np.full(n, np.nan)
    bear = np.zeros(n, dtype=bool)
    lo_idx = np.flatnonzero(lows)
    hi_idx = np.flatnonzero(highs)
    L, H, R = x.l.values, x.h.values, x.rsi14.values
    for a, b in zip(lo_idx[:-1], lo_idx[1:]):
        if not (min_gap <= b - a <= max_gap):
            continue
        if L[b] < L[a] and R[b] > R[a] and not np.isnan(R[a]):
            start, end = b + k, min(n, b + k + 15)  # actionable for 15 bars after confirmation
            trig = H[a:b + 1].max()
            lvl[start:end] = trig
            low2[start:end] = L[b]
    for a, b in zip(hi_idx[:-1], hi_idx[1:]):
        if min_gap <= b - a <= max_gap and H[b] > H[a] and R[b] < R[a] and not np.isnan(R[a]):
            bear[b + k:min(n, b + k + 15)] = True
    x["bull_div_level"] = lvl
    x["bull_div_low"] = low2
    x["bear_div"] = bear


def _signals(x: pd.DataFrame, rs: pd.Series | None, regime: pd.Series | None,
             min_turnover: float, breadth: pd.Series | None = None
             ) -> tuple[dict[str, pd.Series], dict[str, pd.Series]]:
    """(raw pattern signals, filter mask per setup). Filters: RS, market regime and breadth, volatility,
    liquidity."""
    ok = pd.Series(True, index=x.index)
    if breadth is not None:
        ok &= breadth.reindex(x.index).ffill().fillna(0) >= MIN_BREADTH
    if MAX_ATR_PCT and min_turnover:   # stocks only (commodities are left as they were)
        ok &= (x.atr / x.c) <= MAX_ATR_PCT
    rsx = rs.reindex(x.index).fillna(0) if rs is not None else None
    if regime is not None:
        ok &= regime.reindex(x.index).ffill().fillna(False).astype(bool)
    if min_turnover:
        ok &= x.turn >= min_turnover
    base_tight = (x.hi20_prev / x.lo20_prev - 1) <= 0.15
    lvl = x.bull_div_level
    raw_div = (lvl.notna() & (x.c > lvl) & (x.c.shift() <= lvl) & (x.c <= lvl * 1.03)
               & (x.v >= 1.5 * x.vol20) & (x.body >= 0.3)
               & (x.ema50 > x.ema50.shift(5)) & (x.c > x.ema20))
    raw = {
        "Momentum burst": (x.chg >= 0.04) & (x.v >= 2 * x.vol20) & (x.close_pos >= 0.75) & (x.c > x.ema50),
        "Base breakout": (x.c > x.hi20_prev) & base_tight & (x.v >= 1.5 * x.vol20) & (x.close_pos >= 0.6),
        "RSI bullish divergence": raw_div,
    }
    oks = {}
    for k_ in raw:
        m = ok.copy()
        if rsx is not None:
            m &= rsx >= SETUP_MIN_RS.get(k_, MIN_RS)
        oks[k_] = m
    return raw, oks


def _levels(setup: str, x: pd.DataFrame, i: int) -> tuple[float, float, float]:
    """(entry, stop, Target 2). Entry is a buy-stop just above the signal day's high; the stop is STOP_ATR
    average daily ranges below it (the same for every setup)."""
    r = x.iloc[i]
    atr = r.atr if pd.notna(r.atr) and r.atr > 0 else r.c * 0.03
    entry = r.h * (1 + ENTRY_ABOVE_HIGH)
    risk = max(STOP_ATR * atr, entry * 0.005)
    return float(entry), float(entry - risk), float(entry + T2_R * risk)


def plan_levels(entry: float, stop: float) -> tuple[float, float]:
    """(Target 1, Target 2) for a long trade under the standard plan."""
    risk = entry - stop
    return float(entry + T1_R * risk), float(entry + T2_R * risk)


def commodity_plan(df: pd.DataFrame, setups: list[dict] | None = None) -> dict:
    """Entry, stop-loss, Target 1 and Target 2 for a commodity under the standard plan.

    With a tested setup today its own levels are used; otherwise the stop is 2x ATR(14) below today's close
    (capped at MAX_RISK_PCT), i.e. the levels to use if you buy at today's price."""
    out = {"plan_basis": "", "plan_entry": np.nan, "plan_stop": np.nan, "plan_t1": np.nan, "plan_t2": np.nan,
           "plan_risk_pct": np.nan}
    if setups:
        z = setups[0]
        e, st, basis = z["entry"], z["stop"], z["setup"]
    else:
        if len(df) < 20:
            return out
        x = _indicators(df)
        e = float(x.c.iloc[-1])
        atr = float(x.atr.iloc[-1]) if pd.notna(x.atr.iloc[-1]) and x.atr.iloc[-1] > 0 else e * 0.03
        st, basis = max(e - 2 * atr, e * (1 - MAX_RISK_PCT)), "No setup: 2× ATR stop from today's close"
    t1, t2 = plan_levels(e, st)
    out.update(plan_basis=basis, plan_entry=e, plan_stop=st, plan_t1=t1, plan_t2=t2, plan_risk_pct=(e - st) / e)
    return out


def _outcome(x: pd.DataFrame, i: int, entry: float, stop: float, target: float,
             hold: int) -> tuple[float, int, str] | None:
    """(R multiple after costs, trading days held, exit reason), or None if the trade is still open or was
    never triggered (the next day did not trade above the entry).

    Entry: buy-stop at `entry` on the day after the signal (at the open if it opens above). On that first day
    only the close is known to come after the fill, so the stop is checked against the close only.
    Then the standard plan: half off at Target 1 (T1_R), stop on the rest moved to the buy price, rest off at
    Target 2. When a day's range touches both the stop and a target, the stop is assumed first. A day that
    opens below the stop sells at that open (a gap down loses more than 1R), as it would in real trading."""
    n = len(x)
    j = i + 1
    if j >= n:
        return None
    o1, h1 = x.o.iloc[j] if "o" in x else x.c.iloc[i], x.h.iloc[j]
    if h1 < entry:
        return None                       # not triggered
    fill = max(entry, o1)
    risk = fill - stop
    if risk <= 0:
        return -1.0 - COST_PCT * 4, 1, "stop"   # opened below the stop: shown as a full loss
    t2 = fill + T2_R * risk
    cost_r = fill * COST_PCT / risk
    t1 = fill + T1_R * risk
    banked, live_stop, got1 = 0.0, stop, False
    rest = 1 - BOOK_AT_T1
    opens = x.o.values if "o" in x else x.c.shift().values
    for k in range(j, min(n, j + hold)):
        lo, hi, cl = x.l.iloc[k], x.h.iloc[k], x.c.iloc[k]
        # a stop-loss is a trigger, not a guaranteed price: if the day opens below it (gap down after bad
        # news), the sale happens around the open. The entry day's fill already came after the open.
        px_stop = live_stop if k == j or not opens[k] < live_stop else float(opens[k])
        if k == j:
            lo, hi = min(cl, fill), cl
        if not got1:
            if lo <= live_stop:
                return (px_stop - fill) / risk - cost_r, k - i, "stop"
            if hi >= t2:  # both targets the same day: half at Target 1, the rest at Target 2
                return BOOK_AT_T1 * T1_R + rest * T2_R - cost_r, k - i, "target"
            if hi >= t1:
                banked, live_stop, got1 = BOOK_AT_T1 * T1_R, fill, True
            continue
        if lo <= live_stop:
            return banked + rest * (px_stop - fill) / risk - cost_r, k - i, "target 1, rest at cost"
        if hi >= t2:
            return banked + rest * T2_R - cost_r, k - i, "target"
    if j + hold > n:
        return None
    close_r = (x.c.iloc[min(n - 1, j + hold - 1)] - fill) / risk
    if got1:
        return banked + rest * close_r - cost_r, hold, "target 1, rest on time"
    return close_r - cost_r, hold, "time"


def analyze(df: pd.DataFrame, backtest_days: int = 500, rs: pd.Series | None = None,
            regime: pd.Series | None = None, min_turnover: float = MIN_TURNOVER_CR,
            breadth: pd.Series | None = None) -> tuple[list[dict], list[dict]]:
    """(today's setups, historical trades) for one instrument.

    rs: the stock's daily RS rating (1-99); regime: True on days the Nifty is above its 50 EMA;
    breadth: daily % of liquid NSE stocks above their 50 EMA.
    Leave them None to skip those filters (e.g. commodities); pass min_turnover=0 for non-stocks.
    """
    if len(df) < 220:
        return [], []
    x = _indicators(df)
    raw, oks = _signals(x, rs, regime, min_turnover, breadth)
    today, trades = [], []
    n = len(x)
    start = max(220, n - backtest_days)
    for setup, s in raw.items():
        okv = oks[setup].fillna(False).values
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
                need_rs = SETUP_MIN_RS.get(setup, MIN_RS)
                if rs is not None and rs.reindex(x.index).fillna(0).iloc[i] < need_rs:
                    why.append(f"RS below {need_rs}")
                if regime is not None and not bool(regime.reindex(x.index).ffill().fillna(False).iloc[i]):
                    why.append("Nifty below 50 EMA")
                if breadth is not None:
                    b_ = breadth.reindex(x.index).ffill().iloc[i]
                    if not b_ >= MIN_BREADTH:
                        why.append(f"weak market: only {b_:.0f}% of stocks above 50 EMA (need {MIN_BREADTH:.0f}%)")
                atrp_ = x.atr.iloc[i] / x.c.iloc[i]
                if MAX_ATR_PCT and min_turnover and not atrp_ <= MAX_ATR_PCT:
                    why.append(f"too jumpy: moves {atrp_:.1%} a day on average (max {MAX_ATR_PCT:.0%})")
                if min_turnover and not x.turn.iloc[i] >= min_turnover:
                    why.append(f"traded value below ₹{min_turnover:.0f} Cr")
                if (e - st) / e > MAX_RISK_PCT:
                    why.append(f"stop more than {MAX_RISK_PCT:.0%} away")
                today.append(dict(setup=setup, entry=e, stop=st, target1=plan_levels(e, st)[0], target=t,
                                  risk_pct=(e - st) / e, atr_pct=float(x.atr.iloc[i] / x.c.iloc[i]),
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
    cols = ["setup", "trades", "win_rate", "hit_t1", "avg_r", "days_to_target", "avg_days_held", "max_hold"]
    if trades.empty:
        return pd.DataFrame(columns=cols)
    if min_turnover and "turnover" in trades:
        trades = trades[trades.turnover >= min_turnover]
    if trades.empty:
        return pd.DataFrame(columns=cols)
    g = trades.groupby("setup")
    out = pd.DataFrame({"trades": g.r.size(), "win_rate": g.r.apply(lambda r: (r > 0).mean()),
                        "avg_r": g.r.mean()})
    if "exit" in trades:  # share of trades that reached at least Target 1
        out["hit_t1"] = g.exit.apply(lambda e: e.astype(str).str.startswith("target").mean())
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


def market_breadth(prices: dict[str, pd.DataFrame], min_turnover_cr: float = 1.0) -> pd.Series:
    """Daily % of liquid stocks (≥ ₹1 Cr a day) closing above their own 50 EMA."""
    above, valid = {}, {}
    for t, df in prices.items():
        if t.startswith("^") or len(df) < 60:
            continue
        c = df.Close
        liquid = (c * df.Volume).rolling(20).mean() / 1e7 >= min_turnover_cr
        above[t] = (c > c.ewm(span=50, adjust=False).mean()) & liquid
        valid[t] = liquid
    if not above:
        return pd.Series(dtype=float)
    a = pd.DataFrame(above).sort_index().fillna(False)
    v = pd.DataFrame(valid).sort_index().fillna(False)
    return (100 * a.sum(axis=1) / v.sum(axis=1).replace(0, np.nan)).dropna()


def market_regime(bench: pd.DataFrame | None) -> pd.Series | None:
    if bench is None or bench.empty:
        return None
    c = bench.Close
    return c > c.ewm(span=50, adjust=False).mean()


def scan_swing(prices: dict[str, pd.DataFrame], names: dict | None = None,
               min_turnover_cr: float = MIN_TURNOVER_CR, min_price: float = 10.0,
               bench_ticker: str = "^NSEI", backtest_days: int = 500) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Today's setups across all stocks + per-setup backtest stats (liquid stocks, after costs).

    The setups table has a 'filtered' column: empty = passes every filter (a trade setup);
    otherwise the pattern formed but a filter failed (watchlist only)."""
    names = names or {}
    rs_all = rs_ratings(prices)
    regime = market_regime(prices.get(bench_ticker))
    breadth = market_breadth(prices)
    rows, all_trades = [], []
    for t, df in prices.items():
        if t.startswith("^"):
            continue
        try:
            rs = rs_all[t] if t in rs_all else None
            today, trades = analyze(df, backtest_days=backtest_days, rs=rs, regime=regime,
                                    min_turnover=min_turnover_cr, breadth=breadth)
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
        res = res.sort_values(["watch_only", "rs", "setup_avg_r", "vol_x"], ascending=[True, False, False, False])
    if len(breadth):
        stats.attrs["breadth"] = float(breadth.iloc[-1])
    return res, stats


def position_size(capital: float, risk_pct: float, entry: float, stop: float) -> int:
    per_share = entry - stop
    if per_share <= 0:
        return 0
    qty = int(capital * risk_pct / per_share)
    return max(0, min(qty, int(capital / entry)))


def check_stock(df: pd.DataFrame, rs_today: float | None, regime: pd.Series | None,
                is_stock: bool = True, breadth_today: float | None = None) -> dict:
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
    if breadth_today is not None and not pd.isna(breadth_today):
        checks.append((f"Most stocks rising (≥ {MIN_BREADTH:.0f}% of liquid NSE stocks above their 50 EMA)",
                       breadth_today >= MIN_BREADTH, f"{breadth_today:.0f}% today"))
    atrp = last.atr / last.c
    checks.append((f"Calm enough for a sensible stop (moves ≤ {MAX_ATR_PCT:.0%} a day on average)",
                   bool(atrp <= MAX_ATR_PCT), f"average daily range {atrp:.1%} of the price"))
    if min_turn:
        checks.append((f"Liquid (≥ ₹{min_turn:.0f} Cr traded a day)", bool(last.turn >= min_turn),
                       f"₹{last.turn:,.1f} Cr/day"))
    ema9 = df.Close.ewm(span=9, adjust=False).mean()
    ema21 = df.Close.ewm(span=21, adjust=False).mean()
    sma50 = df.Close.rolling(50).mean()
    context = [f"RSI(14) {last.rsi14:.0f}" + (" (overbought above 70)" if last.rsi14 > 70 else
                                               " (oversold below 30)" if last.rsi14 < 30 else ""),
               f"9 EMA {'above' if ema9.iloc[-1] > ema21.iloc[-1] else 'below'} 21 EMA "
               f"({'short-term bullish' if ema9.iloc[-1] > ema21.iloc[-1] else 'short-term bearish'})",
               ("Golden cross: 50-day average above 200-day" if sma50.iloc[-1] > last.sma200
                else "Death cross: 50-day average below 200-day")]
    xr = (ema9 > ema21).astype(int).diff().iloc[-10:]
    if (xr > 0).any():
        context.append("9/21 EMA bullish crossover in the last 10 days")
    if (xr < 0).any():
        context.append("9/21 EMA bearish crossover in the last 10 days")
    if bool(x.bear_div.iloc[-1]):
        context.append("⚠️ Bearish RSI divergence: price made a higher high but RSI a lower high "
                       "(momentum weakening; tighten stops)")
    if pd.notna(x.bull_div_level.iloc[-1]) and x.c.iloc[-1] <= x.bull_div_level.iloc[-1]:
        context.append(f"Bullish RSI divergence formed: watch for a close above ₹{x.bull_div_level.iloc[-1]:,.2f} "
                       f"on 1.5x volume to trigger")
    if pd.notna(last.body) and last.body < 0.1:
        context.append("Today's candle is a doji (indecision): wait for the next close")
    rs_series = pd.Series(rs_today if rs_today is not None else np.nan, index=df.index[-1:]) \
        if rs_today is not None else None
    br_series = pd.Series(breadth_today, index=df.index[-1:]) if breadth_today is not None else None
    today, _ = analyze(df, rs=rs_series, regime=regime, min_turnover=min_turn, breadth=br_series)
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
    nxt.append(f"Momentum burst if it rises 4%+ (above ₹{last.c * 1.04:,.2f}) on 2x volume, closing near the high")
    hard_fail = not up and last.c < last.sma200
    if setups:
        verdict = "Yes: swing setup today"
    elif hard_fail:
        verdict = "Avoid for now: below its 200-day average (downtrend)"
    else:
        verdict = "Not yet: wait for a setup"
    return {"verdict": verdict, "checks": checks, "setups": setups, "watch": watch, "history": hist,
            "next": nxt, "context": context}
