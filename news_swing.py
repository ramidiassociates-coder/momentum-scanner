"""News-driven swing setups (results/news_swing.csv), built after the daily scan.

The idea: a stock with important GOOD company news (new plant, big order, strong results, fund raise...) can become
a swing trade even if no chart pattern fired, but only when the price confirms the news. News alone is not a trade:
  * the news is fresh (published in the last NEWS_DAYS days) and there is no bad news on the stock in the last 10 days
  * the market liked it: on or after the news day the stock closed up with volume well above its 20-day average
  * the trend is not broken: price above its 50-day average, not already stretched (RSI below 80, not far above the
    20-day average), and not too jumpy for a sensible stop (ATR under 5% of the price)
  * liquid (₹5 crore+ traded a day) and not flagged High risk by the company check
  * the market itself is healthy (Nifty 50 above its 50-day average); otherwise the setup goes on the watch list
Trade plan, same shape as the technical swings: buy-stop just above the last day's high; stop-loss below the news
day's low (at least 1.5 ATR, never more than 10% below entry); Target 1 = 2R, Target 2 = 3R; exit after
HOLD_DAYS trading days if neither is hit.

These rules have NOT been backtested like the chart setups; the app says so and suggests a smaller position.

Run: python news_swing.py     (needs results/company_news.csv from news.py)
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
RES = ROOT / "results"
OUT = RES / "news_swing.csv"
NEWS_DAYS = 3                # only news from the last 3 calendar days (plus the weekend) can start a setup
BAD_NEWS_DAYS = 10
MIN_VOL_X = 1.5              # news-day volume vs 20-day average
MIN_TURNOVER_CR = 5.0
MAX_ATR_PCT = 0.05
MAX_RSI = 80
MAX_ABOVE_EMA20 = 0.15       # skip if already more than 15% above the 20-day average (move mostly done)
STOP_MIN_ATR = 1.5
MAX_RISK_PCT = 0.10
HOLD_DAYS = 10
ENTRY_ABOVE_HIGH = 0.001
T1_R, T2_R = 2.0, 3.0
COLS = ["scan_date", "ticker", "symbol", "name", "news_date", "what", "headline", "source", "link", "price",
        "move_since_news", "vol_x", "rsi14", "entry", "stop", "target1", "target", "risk_pct", "hold_days",
        "turnover_cr", "watch_only", "reason"]


def _rsi(c: pd.Series, n: int = 14) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def evaluate(df: pd.DataFrame, news_day: dt.date, market_ok: bool | None = True) -> dict | None:
    """Price check and trade plan for one stock with good news on news_day. None if there isn't enough data;
    otherwise a dict with watch_only=True and a reason when a rule fails."""
    df = df.dropna(subset=["Close"])
    if len(df) < 60:
        return None
    c, h, l, v = df.Close, df.High, df.Low, df.Volume
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    ema20, ema50 = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    vol20 = v.rolling(20).mean().shift(1)
    turn = (c * v).rolling(20).mean() / 1e7
    rsi14 = _rsi(c)
    idx = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    after = np.where(idx >= pd.Timestamp(news_day))[0]
    if len(after) == 0:          # no trading day since the news yet (e.g. news on a holiday evening)
        return None
    k0 = int(after[0])           # first trading day on/after the news (the reaction day)
    if k0 == 0:
        return None
    last = len(df) - 1
    base = float(c.iloc[k0 - 1])
    move = float(c.iloc[last]) / base - 1
    react = range(k0, last + 1)
    vol_x = float(max((v.iloc[i] / vol20.iloc[i]) if vol20.iloc[i] > 0 else 0 for i in react))
    up_day = any(c.iloc[i] > c.iloc[i - 1] for i in react)
    a = float(atr.iloc[last]) if pd.notna(atr.iloc[last]) else float(c.iloc[last]) * 0.03
    px = float(c.iloc[last])
    entry = float(h.iloc[last]) * (1 + ENTRY_ABOVE_HIGH)
    news_low = float(l.iloc[k0:last + 1].min())
    stop = min(news_low * 0.995, entry - STOP_MIN_ATR * a)
    stop = max(stop, entry * (1 - MAX_RISK_PCT))
    risk = entry - stop
    fails = []
    if move <= 0 or not up_day:
        fails.append(f"price did not rise on the news ({move:+.1%} since)")
    if vol_x < MIN_VOL_X:
        fails.append(f"no volume surge ({vol_x:.1f}× average, needs {MIN_VOL_X}×)")
    if px <= float(ema50.iloc[last]):
        fails.append("price below its 50-day average (downtrend)")
    if pd.notna(rsi14.iloc[last]) and rsi14.iloc[last] >= MAX_RSI:
        fails.append(f"already overbought (RSI {rsi14.iloc[last]:.0f})")
    if px > float(ema20.iloc[last]) * (1 + MAX_ABOVE_EMA20):
        fails.append(f"already {px / float(ema20.iloc[last]) - 1:.0%} above its 20-day average (move mostly done)")
    if a / px > MAX_ATR_PCT:
        fails.append(f"too jumpy for a sensible stop (daily range {a / px:.1%})")
    if pd.notna(turn.iloc[last]) and turn.iloc[last] < MIN_TURNOVER_CR:
        fails.append(f"thinly traded (₹{turn.iloc[last]:.1f} Cr a day)")
    if market_ok is False:
        fails.append("market weak (Nifty 50 below its 50-day average)")
    return {"price": px, "move_since_news": move, "vol_x": vol_x,
            "rsi14": float(rsi14.iloc[last]) if pd.notna(rsi14.iloc[last]) else np.nan,
            "entry": entry, "stop": stop, "target1": entry + T1_R * risk, "target": entry + T2_R * risk,
            "risk_pct": risk / entry, "hold_days": HOLD_DAYS,
            "turnover_cr": float(turn.iloc[last]) if pd.notna(turn.iloc[last]) else np.nan,
            "watch_only": bool(fails), "reason": "; ".join(fails) if fails else "news confirmed by price and volume",
            "bar_day": idx[last].date().isoformat()}


def candidates(news: pd.DataFrame, today: dt.date) -> pd.DataFrame:
    """Latest good-news item per NSE stock, dropping stocks with any bad news recently."""
    n = news.copy()
    n["day"] = pd.to_datetime(n.published.str[:10], errors="coerce").dt.date
    n = n[(n.symbol.fillna("") != "") & n.day.notna()]
    bad = set(n[(n.tone == "negative") & (n.day >= today - dt.timedelta(days=BAD_NEWS_DAYS))].symbol)
    good = n[(n.tone == "positive") & (n.day >= today - dt.timedelta(days=NEWS_DAYS + 2))
             & ~n.symbol.isin(bad)]
    good = good.sort_values(["published"]).groupby("symbol", as_index=False).last()  # latest good item each
    return good


def build(prices: dict[str, pd.DataFrame] | None = None, today: dt.date | None = None) -> pd.DataFrame:
    today = today or dt.date.today()
    try:
        news = pd.read_csv(RES / "company_news.csv", dtype=str).fillna("")
    except Exception as e:
        print(f"[news-swing] no news file ({e})")
        return pd.DataFrame(columns=COLS)
    good = candidates(news, today)
    try:  # stocks already in today's technical swing list get a news badge there instead
        tech = set(pd.read_csv(RES / "swing_latest.csv").ticker.astype(str).str.split(".").str[0])
    except Exception:
        tech = set()
    good = good[~good.symbol.isin(tech)]
    risky, names = set(), {}
    try:
        lt = pd.read_csv(RES / "latest.csv", usecols=lambda c_: c_ in ("ticker", "name", "genuine"))
        names = dict(zip(lt.ticker.str.split(".").str[0], lt.name))
        if "genuine" in lt:
            risky = set(lt[lt.genuine.fillna("") == "High risk"].ticker.str.split(".").str[0])
    except Exception:
        pass
    if good.empty:
        print("[news-swing] no fresh good news on NSE stocks")
        pd.DataFrame(columns=COLS).to_csv(OUT, index=False)
        return pd.DataFrame(columns=COLS)
    tickers = [f"{s}.NS" for s in good.symbol]
    if prices is None:
        import yfinance as yf
        raw = yf.download(tickers + ["^NSEI"], period="1y", interval="1d", group_by="ticker",
                          auto_adjust=True, progress=False, threads=True)
        prices = {}
        for t in tickers + ["^NSEI"]:
            try:
                prices[t] = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
            except Exception:
                pass
        from market_calendar import drop_unfinished_day
        prices = drop_unfinished_day(prices)
    nifty = prices.get("^NSEI")
    market_ok = None
    if nifty is not None and len(nifty) > 60:
        market_ok = bool(nifty.Close.iloc[-1] > nifty.Close.ewm(span=50, adjust=False).mean().iloc[-1])
    rows = []
    for r in good.itertuples():
        t = f"{r.symbol}.NS"
        df = prices.get(t)
        if df is None or df.empty:
            continue
        try:
            z = evaluate(df, r.day, market_ok)
        except Exception as e:
            print(f"[news-swing] {t}: {e}")
            continue
        if z is None:
            continue
        if r.symbol in risky:
            z["watch_only"] = True
            z["reason"] = ("" if z["reason"].startswith("news confirmed") else z["reason"] + "; ") + \
                "company flagged High risk"
        rows.append({"scan_date": z.pop("bar_day"), "ticker": t, "symbol": r.symbol,
                     "name": names.get(r.symbol) or r.company, "news_date": str(r.day), "what": r.what,
                     "headline": r.headline, "source": r.source, "link": r.link, **z})
    out = pd.DataFrame(rows, columns=COLS)
    if not out.empty:
        out = out.sort_values(["watch_only", "vol_x"], ascending=[True, False])
    RES.mkdir(exist_ok=True)
    out.to_csv(OUT, index=False)
    return out


if __name__ == "__main__":
    d = build()
    ok = int((~d.watch_only.astype(bool)).sum()) if len(d) else 0
    print(f"[news-swing] {ok} news-driven setups, {len(d) - ok} on the watch list")
    if len(d):
        print(d[["symbol", "what", "move_since_news", "vol_x", "entry", "stop", "watch_only", "reason"]]
              .head(20).to_string(index=False))
    sys.exit(0)
