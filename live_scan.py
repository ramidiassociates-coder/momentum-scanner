"""Live picks: the momentum and swing scans re-run on today's prices so far (every 15 minutes in the app).

The evening scan (scanner.py, 4:45 PM on GitHub) stays the official list: it adds company data (fundamentals,
deals), logs every signal for the Track record and is the list e-mailed to subscribers. During market hours the
app also re-runs the price part of both scans with today's half-finished price bar, so people can see how the
lists are changing during the day. Company data is copied from the evening list.

Care taken with a half-finished day:
  - today's volume is scaled up to a full-day estimate (volume so far / share of the session that has passed),
    otherwise every "big volume" check would fail in the morning
  - the swing win rates come from the evening backtest (swing_stats.csv); only today's setups are looked for
  - nothing here is written to the Track record or the results files
Live picks are a preview: a breakout at 11 AM can disappear by 3:30 PM. The app says so next to them.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

import scanner

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def session_fraction(t: dt.datetime) -> float:
    mins = (t.hour * 60 + t.minute) - (9 * 60 + 15)
    return float(min(1.0, max(0.08, mins / 375)))


def universe() -> tuple[list[str], dict[str, str]]:
    d = pd.read_csv(scanner.RESULTS_DIR / "latest.csv", usecols=["ticker", "name"])
    return d.ticker.tolist(), dict(zip(d.ticker, d.name))


def history(tickers: list[str]) -> dict[str, pd.DataFrame]:
    """3 years of daily prices (downloaded once a day, then cached on disk by scanner.download_prices)."""
    return scanner.download_prices(tickers + [scanner.BENCHMARK], period="3y")


def today_bars(tickers: list[str], today: dt.date, chunk: int = 300) -> dict[str, pd.Series]:
    """Today's (unfinished) daily bar for each ticker: {ticker: Series(Open, High, Low, Close, Volume)}."""
    import yfinance as yf
    out: dict[str, pd.Series] = {}
    for i in range(0, len(tickers), chunk):
        batch = tickers[i:i + chunk]
        try:
            raw = yf.download(batch, period="5d", interval="1d", auto_adjust=True, group_by="ticker",
                              threads=True, progress=False)
        except Exception as e:
            print(f"[live scan] batch failed ({e.__class__.__name__})")
            continue
        for t in batch:
            try:
                d = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
            except KeyError:
                continue
            if len(d) and pd.Timestamp(d.index[-1]).date() == today:
                out[t] = d.iloc[-1][["Open", "High", "Low", "Close", "Volume"]]
    return out


def splice(hist: dict[str, pd.DataFrame], bars: dict[str, pd.Series], today: dt.date,
           frac: float) -> dict[str, pd.DataFrame]:
    """History with today's bar put at the end (replacing an older copy of today), volume scaled to a full day."""
    out = {}
    ts = pd.Timestamp(today)
    for t, df in hist.items():
        b = bars.get(t)
        base = df[df.index.normalize() < ts] if len(df) else df
        if b is None:
            out[t] = base
            continue
        row = b.astype(float).copy()
        row["Volume"] = row["Volume"] / frac
        idx = pd.DatetimeIndex([ts], tz=base.index.tz) if getattr(base.index, "tz", None) else pd.DatetimeIndex([ts])
        out[t] = pd.concat([base, pd.DataFrame([row.values], columns=row.index, index=idx)])
    return out


def run(hist: dict[str, pd.DataFrame], names: dict[str, str], now: dt.datetime | None = None) -> dict | None:
    """Live momentum list and swing setups. None if there is no price bar for today yet."""
    now = now or dt.datetime.now(IST)
    today = now.date()
    tickers = [t for t in hist if t != scanner.BENCHMARK]
    bars = today_bars(tickers + [scanner.BENCHMARK], today)
    if scanner.BENCHMARK not in bars:
        print("[live scan] no Nifty bar for today yet")
        return None
    prices = splice(hist, bars, today, session_fraction(now))
    return {"updated": now.strftime("%Y-%m-%d %H:%M"), "date": today.isoformat(),
            "stocks": len(bars) - 1, **scan(prices, names, today)}


def scan(prices: dict[str, pd.DataFrame], names: dict[str, str], today: dt.date) -> dict:
    official = pd.read_csv(scanner.RESULTS_DIR / "latest.csv")
    # ---- momentum
    bench_ret = {}
    if scanner.BENCHMARK in prices:
        bc = prices[scanner.BENCHMARK]["Close"]
        bench_ret = {"ret_6m": scanner._ret(bc, 126), "ret_12m": scanner._ret(bc, 252)}
    rows = []
    for t, df in prices.items():
        if t == scanner.BENCHMARK:
            continue
        try:
            m = scanner.compute_metrics(df)
        except Exception:
            continue
        if m:
            rows.append({"ticker": t, "name": names.get(t, t), **m})
    res = scanner.score(pd.DataFrame(rows), bench_ret, scanner.DEFAULTS)
    res.insert(0, "scan_date", today.isoformat())
    top = res[res.qualified | res.ticker.isin(res.nlargest(300, "score").ticker)]
    res = res.merge(scanner.add_ratings(top[["ticker"]].copy(), prices), on="ticker", how="left")
    # company data (fundamentals, verdict, deals...) from the evening list
    extra = [c for c in official.columns if c not in res.columns and c != "new_today"]
    res = res.merge(official[["ticker"] + extra], on="ticker", how="left")
    was = set(official.loc[official.qualified.astype(bool), "ticker"]) if "qualified" in official else set()
    res["new_today"] = res.qualified & ~res.ticker.isin(was)
    res["dropped_today"] = False
    # ---- swing: only today's setups; win rates from the evening backtest
    from swing import scan_swing
    sw, _ = scan_swing(prices, names, backtest_days=1)
    try:
        stats = pd.read_csv(scanner.RESULTS_DIR / "swing_stats.csv")
        if not sw.empty:
            sw = sw.drop(columns=[c for c in ("setup_trades", "setup_win_rate", "setup_avg_r") if c in sw])
            sw = sw.merge(stats.rename(columns={"trades": "setup_trades", "win_rate": "setup_win_rate",
                                                "avg_r": "setup_avg_r"})[["setup", "setup_trades", "setup_win_rate",
                                                                          "setup_avg_r"]], on="setup", how="left")
    except Exception:
        pass
    if not sw.empty:
        try:  # company data and the High-risk rule, as in the evening scan
            off_sw = pd.read_csv(scanner.RESULTS_DIR / "swing_latest.csv")
            keep = [c for c in ("sector", "industry", "brief", "verdict", "genuine", "red_flags", "mcap_cr")
                    if c in official.columns]
            info = official[["ticker"] + keep]
            extra_sw = off_sw[[c for c in ["ticker"] + keep if c in off_sw]].drop_duplicates("ticker")
            info = pd.concat([info, extra_sw]).drop_duplicates("ticker")
            sw = sw.merge(info, on="ticker", how="left")
        except Exception:
            pass
        if "genuine" in sw:
            risky = sw.genuine.fillna("") == "High risk"
            sw.loc[risky, "filtered"] = sw.loc[risky, "filtered"].fillna("").map(
                lambda f_: (f_ + "; " if f_ else "") + "company flagged High risk")
            sw.loc[risky, "watch_only"] = True
        sw.insert(0, "scan_date", today.isoformat())
    return {"momentum": res, "swing": sw}


def _selftest() -> None:
    idx = pd.bdate_range(end="2026-12-10", periods=5)
    df = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": [1, 2, 3, 4, 5.0], "Volume": 100.0}, index=idx)
    bar = pd.Series({"Open": 5.0, "High": 6.0, "Low": 5.0, "Close": 6.0, "Volume": 50.0})
    out = splice({"A.NS": df, "B.NS": df}, {"A.NS": bar}, dt.date(2026, 12, 11), 0.5)
    ok = (len(out["A.NS"]) == 6 and out["A.NS"].Close.iloc[-1] == 6.0 and out["A.NS"].Volume.iloc[-1] == 100.0
          and len(out["B.NS"]) == 5)
    again = splice(out, {"A.NS": bar}, dt.date(2026, 12, 11), 1.0)
    ok &= len(again["A.NS"]) == 6 and again["A.NS"].Volume.iloc[-1] == 50.0
    ok &= abs(session_fraction(dt.datetime(2026, 12, 11, 12, 22)) - 0.4987) < 0.01
    print("ok" if ok else "FAIL")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    _selftest()
