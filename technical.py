"""Technical analysis in plain language, and a transparent BUY / HOLD / SELL rating.

The rating is a scorecard of 9 simple checks (trend, moving averages, MACD, RSI, momentum, distance from
the 52-week high, and volume). Each check adds or takes away points; the total decides the rating:

    score >= +6  -> BUY      (most signals agree the trend is up)
    score <= -4  -> SELL     (most signals agree the trend is down)
    otherwise    -> HOLD     (mixed signals)

A BUY is downgraded to HOLD ("good stock, but don't chase") when the price is stretched: more than 20%
above its 50-day EMA or RSI(14) above 80. Those spots often pull back before going higher.

The same rules are computed for every past day by `rating_series`, so `backtest` measures exactly what
the app shows. Run `python technical.py --backtest` to test it on the cached NSE prices.

This is a rules-based reading of the chart, not investment advice.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from scanner import rsi

BUY_AT, SELL_AT = 6, -4
STRETCH_EMA50, STRETCH_RSI = 0.20, 80
DISCLAIMER = ("**Not investment advice.** The rating is an automatic reading of the price chart using fixed rules. "
              "It describes the current trend; it is not a forecast. In a backtest on liquid NSE stocks (2024-26) "
              "BUY-rated stocks actually did slightly worse than average over the next 20 and 60 days, and "
              "SELL-rated ones slightly better, so do not buy or sell on this rating alone. It does not know about news, results or your situation, and past patterns do not "
              "guarantee future prices. Always use a stop-loss and decide for yourself.")

CHECKS = [  # key, max points, plain-language name
    ("trend200", 2, "Long-term trend (200-day average)"),
    ("cross", 1, "Golden / death cross (50-day vs 200-day average)"),
    ("above50", 1, "Price vs 50-day EMA (medium-term trend)"),
    ("ema20_up", 1, "20-day EMA direction (short-term trend)"),
    ("macd", 1, "MACD vs signal line (momentum)"),
    ("rsi", 1, "RSI(14) zone (buying strength)"),
    ("ret6m", 1, "6-month return"),
    ("near_high", 1, "Distance from 52-week high"),
    ("volume", 1, "Volume on up days vs down days (accumulation)"),
]
MAX_SCORE = sum(m for _, m, _ in CHECKS)


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    c, h, l, v = df.Close, df.High, df.Low, df.Volume
    x = pd.DataFrame(index=df.index)
    x["o"], x["h"], x["l"], x["c"], x["v"] = df.Open, h, l, c, v
    x["ema20"] = c.ewm(span=20, adjust=False).mean()
    x["ema50"] = c.ewm(span=50, adjust=False).mean()
    x["sma50"] = c.rolling(50).mean()
    x["sma200"] = c.rolling(200, min_periods=150).mean()
    x["rsi14"] = rsi(c, 14)
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    x["macd"] = ema12 - ema26
    x["macd_sig"] = x.macd.ewm(span=9, adjust=False).mean()
    x["macd_hist"] = x.macd - x.macd_sig
    x["vol20"] = v.rolling(20).mean()
    up_v = v.where(c > c.shift(), 0).rolling(20).sum()
    dn_v = v.where(c < c.shift(), 0).rolling(20).sum()
    x["updown_vol"] = up_v / dn_v.replace(0, np.nan)
    x["hi252"] = h.rolling(252, min_periods=120).max()
    x["ret6m"] = c / c.shift(126) - 1
    x["turn"] = (c * v).rolling(20).mean() / 1e7
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    x["atr"] = tr.rolling(14).mean()
    return x


def _points(x: pd.DataFrame) -> pd.DataFrame:
    """Points for each check on every day (vectorised, so the backtest uses the same rules)."""
    p = pd.DataFrame(index=x.index)
    rising200 = x.sma200 > x.sma200.shift(20)
    p["trend200"] = np.select([(x.c > x.sma200) & rising200, (x.c < x.sma200) & ~rising200], [2, -2], 0)
    p["cross"] = np.where(x.sma50 > x.sma200, 1, -1)
    p["above50"] = np.where(x.c > x.ema50, 1, -1)
    p["ema20_up"] = np.where(x.ema20 > x.ema20.shift(5), 1, -1)
    p["macd"] = np.where(x.macd > x.macd_sig, 1, -1)
    p["rsi"] = np.select([(x.rsi14 >= 50) & (x.rsi14 <= 70), x.rsi14 < 40], [1, -1], 0)
    p["ret6m"] = np.select([x.ret6m > 0.10, x.ret6m < -0.10], [1, -1], 0)
    p["near_high"] = np.select([x.c >= 0.85 * x.hi252, x.c <= 0.60 * x.hi252], [1, -1], 0)
    p["volume"] = np.select([x.updown_vol > 1.2, x.updown_vol < 0.8], [1, -1], 0)
    valid = x.sma200.notna() & x.hi252.notna() & x.ret6m.notna() & x.updown_vol.notna()
    return p.where(valid)


def rating_series(df: pd.DataFrame) -> pd.DataFrame:
    """score, rating (BUY/HOLD/SELL) and stretched flag for every day."""
    x = indicators(df)
    p = _points(x)
    score = p.sum(axis=1, min_count=len(p.columns))
    stretched = (x.c / x.ema50 - 1 > STRETCH_EMA50) | (x.rsi14 > STRETCH_RSI)
    rating = pd.Series(np.select([score >= BUY_AT, score <= SELL_AT], ["BUY", "SELL"], "HOLD"), index=x.index)
    rating[(rating == "BUY") & stretched] = "HOLD"
    rating[score.isna()] = None
    return pd.DataFrame({"score": score, "rating": rating, "stretched": stretched,
                         "c": x.c, "turn": x.turn})


def _explain(key: str, pts: int, x: pd.Series) -> str:
    c = x.c
    if key == "trend200":
        return {2: f"Price ₹{c:,.2f} is above a rising 200-day average (₹{x.sma200:,.2f}): the big trend is up.",
                -2: f"Price ₹{c:,.2f} is below a falling 200-day average (₹{x.sma200:,.2f}): the big trend is down.",
                }.get(pts, f"Price and the 200-day average (₹{x.sma200:,.2f}) disagree: the big trend is unclear.")
    if key == "cross":
        return ("50-day average is above the 200-day (golden cross): long-term buyers are in control."
                if pts > 0 else "50-day average is below the 200-day (death cross): long-term sellers are in control.")
    if key == "above50":
        return (f"Price is above its 50-day EMA (₹{x.ema50:,.2f}): the medium-term trend is up."
                if pts > 0 else f"Price is below its 50-day EMA (₹{x.ema50:,.2f}): the medium-term trend is weak.")
    if key == "ema20_up":
        return ("The 20-day EMA is rising: the short-term trend is up." if pts > 0
                else "The 20-day EMA is falling: the short-term trend is down.")
    if key == "macd":
        return ("MACD is above its signal line: momentum is improving." if pts > 0
                else "MACD is below its signal line: momentum is fading.")
    if key == "rsi":
        r = x.rsi14
        if pts > 0:
            return f"RSI is {r:.0f} (50-70): buyers are stronger, but it is not overheated."
        if pts < 0:
            return f"RSI is {r:.0f} (below 40): sellers are stronger."
        return (f"RSI is {r:.0f} (above 70): strong but overheated; a pause is common." if r > 70
                else f"RSI is {r:.0f} (40-50): neither side is in control.")
    if key == "ret6m":
        return (f"Up {x.ret6m:.0%} in 6 months: strong momentum." if pts > 0 else
                f"Down {-x.ret6m:.0%} in 6 months: weak momentum." if pts < 0 else
                f"{x.ret6m:+.0%} in 6 months: no clear momentum.")
    if key == "near_high":
        off = 1 - c / x.hi252
        return (f"Only {off:.0%} below its 52-week high: leaders trade near their highs." if pts > 0 else
                f"{off:.0%} below its 52-week high: a lot of damage to repair." if pts < 0 else
                f"{off:.0%} below its 52-week high.")
    if key == "volume":
        r = x.updown_vol
        return (f"More volume on up days than down days ({r:.1f}x): buyers are accumulating." if pts > 0 else
                f"More volume on down days ({1 / r:.1f}x the up-day volume): sellers are distributing." if pts < 0
                else "Volume on up and down days is balanced.")
    return ""


def rating(df: pd.DataFrame) -> dict:
    """Today's BUY/HOLD/SELL with every check explained in plain words."""
    if len(df) < 210:
        return {"rating": "N/A", "score": None, "reasons": [], "summary": "Needs about a year of daily prices."}
    x = indicators(df)
    p = _points(x)
    last, lp = x.iloc[-1], p.iloc[-1]
    if lp.isna().any():
        return {"rating": "N/A", "score": None, "reasons": [], "summary": "Not enough history for all checks."}
    score = int(lp.sum())
    rsr = rating_series(df)
    stretched = bool(rsr.stretched.iloc[-1])
    r = "BUY" if score >= BUY_AT else "SELL" if score <= SELL_AT else "HOLD"
    reasons = [(name, int(lp[k]), m, _explain(k, int(lp[k]), last)) for k, m, name in CHECKS]
    if r == "BUY" and stretched:
        r = "HOLD"
        summary = ("Strong stock, but stretched: it is "
                   f"{last.c / last.ema50 - 1:.0%} above its 50-day EMA (RSI {last.rsi14:.0f}). Holders can keep it "
                   f"with a trailing stop; fresh buyers should wait for a dip towards ₹{last.ema20:,.2f} (20-day EMA).")
    elif r == "BUY":
        summary = (f"Most signals agree the trend is up ({score:+d} of a possible {MAX_SCORE}). "
                   f"A sensible stop is below ₹{min(last.ema50, last.c - 2 * last.atr):,.2f}.")
    elif r == "SELL":
        summary = (f"Most signals agree the trend is down ({score:+d}). Holders should consider exiting or "
                   "tightening stops; avoid fresh buying until it reclaims its 50-day EMA "
                   f"(₹{last.ema50:,.2f}).")
    else:
        summary = (f"Mixed signals ({score:+d}). If you own it, hold with a stop; if not, wait for a clearer "
                   f"trend (BUY needs {BUY_AT:+d} or more).")
    # how long has it held this rating
    hist = rsr.rating.dropna()
    run = int((hist.iloc[::-1] != hist.iloc[-1]).cumsum().eq(0).sum()) if len(hist) else 0
    return {"rating": r, "score": score, "max": MAX_SCORE, "stretched": stretched, "reasons": reasons,
            "summary": summary, "since_days": run, "series": rsr}


# ------------------------------------------------------------------ support / resistance and chart notes
def support_resistance(df: pd.DataFrame, lookback: int = 250, k: int = 5) -> tuple[list[float], list[float]]:
    """Nearest swing-low supports below and swing-high resistances above today's price."""
    d = df.iloc[-lookback:]
    lo = d.Low[(d.Low == d.Low.rolling(2 * k + 1, center=True).min())]
    hi = d.High[(d.High == d.High.rolling(2 * k + 1, center=True).max())]
    c = df.Close.iloc[-1]

    def _cluster(levels: list[float]) -> list[float]:
        out: list[float] = []
        for lv in levels:
            if not out or abs(lv / out[-1] - 1) > 0.02:
                out.append(lv)
        return out

    sup = _cluster(sorted([v for v in lo if v < c], reverse=True))[:2]
    res = _cluster(sorted([v for v in hi if v > c]))[:2]
    return sup, res


def chart_notes(df: pd.DataFrame) -> dict[str, str]:
    """One plain-language paragraph per chart, using today's numbers."""
    xi = indicators(df)
    x, prev_hist = xi.iloc[-1], xi.macd_hist.iloc[-2]
    sup, res = support_resistance(df)
    above = [n for n, v in (("20", x.ema20), ("50", x.ema50), ("200", x.sma200)) if x.c > v]
    where = ("none of the averages" if not above else f"the {above[0]}-day average" if len(above) == 1 else
             f"the {', '.join(above[:-1])} and {above[-1]}-day averages")
    price = (f"**What it shows:** each candle is one day (green = closed higher, red = lower). The lines are "
             f"averages of past prices: 20-day (short term), 50-day (medium) and 200-day (long term).  \n"
             f"**Now:** price ₹{x.c:,.2f} is above {where}. " + ("All three are below the price, the healthiest picture." if len(above) == 3 else
                              "Below all three is a downtrend; buying here is catching a falling knife."
                              if not above else "Some averages are above the price, so the trend is mixed."))
    sr = "**Support** is a price where buyers stepped in before; **resistance** is where sellers did.  \n"
    sr += (f"Nearest support: {', '.join(f'₹{s:,.2f}' for s in sup)}. " if sup else "No recent support below. ")
    sr += (f"Nearest resistance: {', '.join(f'₹{r:,.2f}' for r in res)}." if res else
           "No resistance above: it is at a 1-year high, with no sellers from the past waiting.")
    vol = (f"**What it shows:** how many shares traded each day. Big volume on up days means big buyers are "
           f"getting in.  \n**Now:** today's volume is {x.v / x.vol20:.1f}x the 20-day average; over 20 days, "
           f"up-day volume is {x.updown_vol:.1f}x down-day volume "
           f"({'buyers in control' if x.updown_vol > 1.2 else 'sellers in control' if x.updown_vol < 0.8 else 'balanced'}).")
    rz = ("overbought (above 70): strong, but often pauses or pulls back" if x.rsi14 > 70 else
          "oversold (below 30): sellers exhausted, a bounce is possible but the trend is weak" if x.rsi14 < 30 else
          "in the bullish zone (50-70)" if x.rsi14 >= 50 else "in the weak zone (below 50)")
    rsi_t = (f"**What it shows:** RSI measures the speed of recent moves on a 0-100 scale. Above 50 = buyers "
             f"stronger, above 70 = overheated, below 30 = oversold.  \n**Now:** RSI is {x.rsi14:.0f}, {rz}.")
    mz = ("above" if x.macd > x.macd_sig else "below")
    macd_t = (f"**What it shows:** MACD compares a fast and a slow average. When the MACD line (blue) crosses "
              f"above the signal line (orange) momentum is turning up; the bars show the gap between them.  \n"
              f"**Now:** MACD is {mz} its signal line and the bars are "
              f"{'growing' if abs(x.macd_hist) > abs(prev_hist) else 'shrinking'}, so "
              f"momentum is {'improving' if x.macd > x.macd_sig else 'fading'}.")
    return {"price": price, "sr": sr, "volume": vol, "rsi": rsi_t, "macd": macd_t}


# ------------------------------------------------------------------ backtest
def backtest(prices: dict[str, pd.DataFrame], step: int = 5, horizons: tuple[int, ...] = (20, 60),
             min_turn: float = 1.0, cost: float = 0.0025) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Forward returns after each rating, sampled every `step` days on liquid stocks.

    Returns (summary by rating, summary by rating and year)."""
    rows = []
    for t, df in prices.items():
        if len(df) < 300:
            continue
        rs = rating_series(df)
        for hz in horizons:
            rs[f"fwd{hz}"] = rs.c.shift(-hz) / rs.c - 1 - cost
        s = rs.iloc[::step].dropna(subset=["rating"])
        s = s[s.turn >= min_turn]
        if s.empty:
            continue
        s = s.assign(ticker=t, year=s.index.year)
        rows.append(s[["ticker", "year", "rating"] + [f"fwd{h}" for h in horizons]])
    if not rows:
        return pd.DataFrame(), pd.DataFrame()
    d = pd.concat(rows)
    agg = {}
    for h in horizons:
        agg[f"avg_{h}d"] = (f"fwd{h}", "mean")
        agg[f"median_{h}d"] = (f"fwd{h}", "median")
        agg[f"pct_up_{h}d"] = (f"fwd{h}", lambda s: (s > 0).mean())
    summ = d.groupby("rating").agg(n=("ticker", "size"), **agg)
    allrow = d.agg({f"fwd{h}": "mean" for h in horizons})
    for h in horizons:
        summ[f"vs_all_{h}d"] = summ[f"avg_{h}d"] - allrow[f"fwd{h}"]
    by_year = d.groupby(["year", "rating"])[f"fwd{horizons[0]}"].agg(["size", "mean"]).unstack("rating")
    return summ, by_year


if __name__ == "__main__":
    import argparse
    import glob
    import pickle

    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true")
    a = ap.parse_args()
    if a.backtest:
        files = sorted(glob.glob("data/prices_*.pkl"), key=lambda f: int(f.rsplit("_", 1)[1].split(".")[0]))
        if not files:
            raise SystemExit("No cached prices in data/. Run python scanner.py first.")
        with open(files[-1], "rb") as f:
            prices = pickle.load(f)
        __import__("scanner").fix_demergers(prices)  # same price adjustment as the scan
        prices = {t: df for t, df in prices.items() if not t.startswith("^")}  # stocks only
        print(f"Backtesting on {len(prices)} stocks from {files[-1]}")
        summ, by_year = backtest(prices)
        pd.set_option("display.width", 200)
        print(summ.round(4))
        print(by_year.round(4))
        out = __import__("scanner").RESULTS_DIR / "rating_backtest.csv"
        summ.reset_index().assign(stocks=len(prices), source=files[-1].split("/")[-1].split("\\")[-1]).to_csv(out, index=False)
        print(f"saved {out}")
