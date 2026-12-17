"""Daily momentum / trend scanner for Indian stocks (NSE, plus any BSE tickers you add).

Run:  python scanner.py              # full NSE list
      python scanner.py --starter    # quick run on ~300 bundled stocks

Results are saved to results/latest.csv and results/scan_YYYY-MM-DD.csv.

What it looks for (the pattern multibaggers like SG Mart showed during their run):
  * Price above rising moving averages (20 EMA > 50 EMA > 150 SMA > 200 SMA, 200 SMA rising)
  * Strong relative strength vs Nifty 50 and vs every other stock in the list
  * Trading near its 52-week high, well above its 52-week low
  * Volume expanding (buyers accumulating)
  * Strong trend strength (ADX) and steady monthly gains
"""
from __future__ import annotations

import argparse
import json
import datetime as dt
import os
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
BENCHMARK = "^NSEI"  # Nifty 50

DEFAULTS = dict(
    min_price=1.0,          # rupees. Keep low so early-stage small caps are included
    min_turnover_cr=0.5,    # average daily traded value, ₹ crore (filters illiquid traps)
    min_rs_rating=70,       # 1-99, percentile of momentum vs the whole universe
    min_trend_points=6,     # out of 8 trend-template checks
)


# --------------------------------------------------------------------------- data
def download_prices(tickers: list[str], period: str = "3y", chunk: int = 150,
                    use_cache: bool = True) -> dict[str, pd.DataFrame]:
    """Download daily OHLCV from Yahoo Finance. Cached once per day."""
    import yfinance as yf
    from market_calendar import drop_unfinished_day

    DATA_DIR.mkdir(exist_ok=True)
    cache = DATA_DIR / f"prices_{dt.date.today():%Y-%m-%d}_{len(tickers)}.pkl"
    if use_cache and cache.exists():
        with open(cache, "rb") as f:
            return drop_unfinished_day(pickle.load(f))

    out: dict[str, pd.DataFrame] = {}
    for i in range(0, len(tickers), chunk):
        batch = tickers[i:i + chunk]
        print(f"[prices] {i + len(batch)}/{len(tickers)}")
        try:
            raw = yf.download(batch, period=period, interval="1d", auto_adjust=True,
                              group_by="ticker", threads=True, progress=False)
        except Exception as e:
            print(f"[prices] batch failed: {e}")
            continue
        for t in batch:
            try:
                df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
                df = df.dropna(subset=["Close"])
                if len(df) > 60:
                    out[t] = df[["Open", "High", "Low", "Close", "Volume"]].copy()
            except KeyError:
                pass
    with open(cache, "wb") as f:
        pickle.dump(out, f)
    # keep only today's cache files
    for old in DATA_DIR.glob("prices_*.pkl"):
        if old != cache:
            old.unlink(missing_ok=True)
    return drop_unfinished_day(out)


# --------------------------------------------------------------------------- indicators
def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    h, l, c = df["High"], df["Low"], df["Close"]
    up, dn = h.diff(), -l.diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    mdi = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def _ret(close: pd.Series, days: int) -> float:
    if len(close) <= days:
        return np.nan
    return close.iloc[-1] / close.iloc[-1 - days] - 1


def compute_metrics(df: pd.DataFrame) -> dict | None:
    c, v = df["Close"], df["Volume"]
    if len(c) < 130:
        return None
    last = c.iloc[-1]
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    sma150 = c.rolling(150, min_periods=120).mean()
    sma200 = c.rolling(200, min_periods=130).mean()
    win = c.iloc[-252:]
    hi52 = df["High"].iloc[-252:].max()
    lo52 = df["Low"].iloc[-252:].min()
    prev_hi = df["High"].iloc[-253:-1].max()
    vol20 = v.iloc[-20:].mean()
    vol100 = v.iloc[-100:].mean()
    monthly = win.resample("ME").last().pct_change().dropna()

    m = dict(
        price=last,
        chg_1d=_ret(c, 1),
        ret_1w=_ret(c, 5),
        ret_1m=_ret(c, 21),
        ret_3m=_ret(c, 63),
        ret_6m=_ret(c, 126),
        ret_9m=_ret(c, 189),
        ret_12m=_ret(c, 252),
        ret_3y=_ret(c, 750),
        ema20=ema20.iloc[-1],
        ema50=ema50.iloc[-1],
        sma150=sma150.iloc[-1],
        sma200=sma200.iloc[-1],
        sma200_rising=bool(sma200.iloc[-1] > sma200.iloc[-22]) if sma200.notna().iloc[-22] else False,
        high_52w=hi52,
        low_52w=lo52,
        pct_from_high=last / hi52 - 1,
        pct_above_low=last / lo52 - 1,
        breakout_52w=bool(last >= prev_hi),
        vol_ratio=vol20 / vol100 if vol100 else np.nan,       # 20d vs 100d average volume
        vol_spike=v.iloc[-1] / vol20 if vol20 else np.nan,     # today vs 20d average
        turnover_cr=float((c.iloc[-20:] * v.iloc[-20:]).mean() / 1e7),
        rsi14=rsi(c).iloc[-1],
        adx14=adx(df).iloc[-1],
        up_months=float((monthly > 0).mean()) if len(monthly) else np.nan,
        days=len(c),
    )
    return m


# --------------------------------------------------------------------------- scoring
def score(table: pd.DataFrame, bench_ret: dict[str, float], cfg: dict) -> pd.DataFrame:
    t = table.copy()

    # IBD-style weighted momentum, ranked 1-99 against the whole universe
    for col in ["ret_3m", "ret_6m", "ret_9m", "ret_12m"]:
        t[col + "_f"] = t[col].fillna(t[col].median())
    t["momentum"] = 0.4 * t.ret_3m_f + 0.2 * t.ret_6m_f + 0.2 * t.ret_9m_f + 0.2 * t.ret_12m_f
    t["rs_rating"] = (t["momentum"].rank(pct=True) * 98 + 1).round().astype(int)
    t["vs_nifty_6m"] = (1 + t["ret_6m"]) / (1 + bench_ret.get("ret_6m", 0)) - 1

    checks = pd.DataFrame({
        "above_150_200": (t.price > t.sma150) & (t.price > t.sma200),
        "150_above_200": t.sma150 > t.sma200,
        "200_rising": t.sma200_rising,
        "50_above_150": t.ema50 > t.sma150,
        "above_50": t.price > t.ema50,
        "30pct_above_low": t.pct_above_low >= 0.30,
        "near_high": t.pct_from_high >= -0.25,
        "rs_strong": t.rs_rating >= cfg["min_rs_rating"],
    })
    t["trend_points"] = checks.sum(axis=1)

    near_high_score = ((t.pct_from_high + 0.25) / 0.25).clip(0, 1) * 100
    vol_score = (t.vol_ratio.fillna(1) / 2).clip(0, 1) * 100
    adx_score = (t.adx14.fillna(0) / 50).clip(0, 1) * 100
    steady_score = t.up_months.fillna(0.5) * 100
    t["score"] = (0.35 * t.rs_rating + 0.25 * t.trend_points / 8 * 100 + 0.15 * near_high_score
                  + 0.10 * vol_score + 0.10 * adx_score + 0.05 * steady_score).round(1)

    def signals(r) -> str:
        s = []
        if r.breakout_52w:
            s.append("52W breakout")
        if r.vol_spike >= 2 and r.chg_1d > 0:
            s.append("Volume surge")
        if r.trend_points == 8:
            s.append("Stage-2 trend")
        if r.ret_12m >= 1.0 and r.trend_points >= 6:
            s.append("Multibagger pace")
        if r.price > r.ema20 and r.ret_1w > 0.05:
            s.append("Strong week")
        if r.ema50 and r.price / r.ema50 - 1 > 0.25:  # back-test: skipping these cut drawdowns; shown as a warning
            s.append("Extended: >25% above 50-day avg, wait for a pullback")
        return ", ".join(s)

    t["signals"] = t.apply(signals, axis=1)
    t["qualified"] = (
        (t.price >= cfg["min_price"])
        & (t.turnover_cr >= cfg["min_turnover_cr"])
        & (t.rs_rating >= cfg["min_rs_rating"])
        & (t.trend_points >= cfg["min_trend_points"])
    )
    return t.drop(columns=[c for c in t.columns if c.endswith("_f")]).sort_values(
        "score", ascending=False)


# --------------------------------------------------------------------------- demergers
# Yahoo adjusts prices for splits and bonuses but not for demergers: on the ex-date the parent's
# price simply drops (HEG Ltd -> HEGAM fell 63% on 7 Sep 2026 when the graphite business was
# split off). Without an adjustment the parent looks like it crashed. We confirm each big gap
# against NSE's corporate actions and scale pre-demerger prices by (ex-day open / previous close).
DEMERGER_CACHE = DATA_DIR / "demergers.json"
_PRICE_COLS = ["Open", "High", "Low", "Close"]


def _gap_dates(df: pd.DataFrame, min_drop: float = 0.25, lookback: int = 800) -> list[dt.date]:
    c = df["Close"]
    prev = c.shift()
    o = df["Open"].where(df["Open"] > 0) if "Open" in df else c
    drop = (o / prev - 1).fillna(c / prev - 1).iloc[-lookback:]
    return [ix.date() for ix in drop[drop <= -min_drop].index]


def _load_demerger_cache() -> dict:
    import json
    try:
        return json.loads(DEMERGER_CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_demerger_cache(cache: dict) -> None:
    import json
    DATA_DIR.mkdir(exist_ok=True)
    DEMERGER_CACHE.write_text(json.dumps(cache), encoding="utf-8")


def demerger_dates(symbol: str, cache: dict | None = None, nse=None) -> list[dt.date]:
    """Ex-dates of demergers for an NSE symbol (from NSE corporate actions, cached 7 days)."""
    cache = _load_demerger_cache() if cache is None else cache
    c = cache.get(symbol)
    if c and (dt.date.today() - dt.date.fromisoformat(c["fetched"])).days < 7:
        return [dt.date.fromisoformat(d) for d in c["dates"]]
    from fundamentals import NSE, _parse_date
    nse = nse or NSE()
    nse._warm()
    dates = []
    try:
        r = nse.s.get("https://www.nseindia.com/api/corporates-corporateActions",
                      params={"index": "equities", "symbol": symbol}, timeout=15)
        for a in (r.json() if r.ok else []):
            if "demerger" in str(a.get("subject", "")).lower():
                d = _parse_date(a.get("exDate"))
                if d:
                    dates.append(d)
    except Exception:
        return []  # don't cache failures
    cache[symbol] = {"fetched": dt.date.today().isoformat(), "dates": [d.isoformat() for d in dates]}
    return dates


def adjust_demergers(df: pd.DataFrame, ticker: str, cache: dict | None = None, nse=None) -> pd.DataFrame:
    """Back-adjust prices before NSE-confirmed demerger ex-dates. Returns df unchanged otherwise."""
    if not ticker.endswith(".NS") or df is None or len(df) < 2:
        return df
    gaps = _gap_dates(df)
    if not gaps:
        return df
    exd = demerger_dates(ticker[:-3], cache, nse)
    if not exd:
        return df
    df = df.copy()
    for g in gaps:
        if not any(abs((g - e).days) <= 3 for e in exd):
            continue
        ts = pd.Timestamp(g)
        pos = df.index.get_indexer([ts])[0] if ts in df.index else df.index.searchsorted(ts)
        prev_close = df["Close"].iloc[pos - 1]
        ex_open = df["Open"].iloc[pos] if "Open" in df and df["Open"].iloc[pos] > 0 else df["Close"].iloc[pos]
        ratio = float(ex_open / prev_close)
        if 0 < ratio < 0.9:
            cols = [c for c in _PRICE_COLS if c in df]
            df.iloc[:pos, [df.columns.get_loc(c) for c in cols]] *= ratio
            print(f"[demerger] {ticker}: prices before {g} scaled by {ratio:.3f}")
    return df


def fix_demergers(prices: dict) -> int:
    """Apply adjust_demergers to every NSE ticker with a big one-day gap. Returns how many changed."""
    cache = _load_demerger_cache()
    nse = None
    fixed = 0
    for t, df in list(prices.items()):
        if t.endswith(".NS") and _gap_dates(df):
            if nse is None:
                from fundamentals import NSE
                nse = NSE()
            new = adjust_demergers(df, t, cache, nse)
            if new is not df:
                prices[t] = new
                fixed += 1
    _save_demerger_cache(cache)
    return fixed


# --------------------------------------------------------------------------- main
def _bar_day(prices: dict) -> str:
    """Date of the last daily price bar (the Nifty's), i.e. the trading day a scan's numbers belong to."""
    bench = prices.get(BENCHMARK)
    return (bench.index[-1].date() if bench is not None and len(bench) else dt.date.today()).isoformat()


def run_scan(source: str = "auto", cfg: dict | None = None, prices: dict | None = None,
             names: dict | None = None, save: bool = True, fund_top: int = 400,
             swing: bool = True) -> pd.DataFrame:
    """fund_top: fetch fundamentals for up to this many qualified stocks (0 = skip).
    swing: also find swing / short-term setups (saved to results/swing_latest.csv)."""
    cfg = {**DEFAULTS, **(cfg or {})}
    if prices is None:
        from universe import get_universe
        uni = get_universe(source)
        names = dict(zip(uni.ticker, uni.name))
        prices = download_prices(uni.ticker.tolist() + [BENCHMARK])
    names = names or {}
    try:
        n = fix_demergers(prices)
        if n:
            print(f"[demerger] adjusted {n} stock(s) for demergers")
    except Exception as e:
        print(f"[demerger] skipped: {e}")

    bench_ret = {}
    if BENCHMARK in prices:
        bc = prices[BENCHMARK]["Close"]
        bench_ret = {"ret_6m": _ret(bc, 126), "ret_12m": _ret(bc, 252)}

    rows = []
    for t, df in prices.items():
        if t == BENCHMARK:
            continue
        try:
            m = compute_metrics(df)
        except Exception as e:
            print(f"[scan] {t}: {e}")
            continue
        if m:
            rows.append({"ticker": t, "name": names.get(t, t), **m})
    if not rows:
        raise RuntimeError("No price data. Check your internet connection / Yahoo Finance access.")

    res = score(pd.DataFrame(rows), bench_ret, cfg)
    # date the scan by the last price bar, not the clock: a scan that runs before the market opens (GitHub
    # often starts the evening job hours late) uses yesterday's prices and must be dated yesterday
    bar_day = _bar_day(prices)
    res.insert(0, "scan_date", bar_day)
    res = add_ratings(res, prices)

    if fund_top:
        res = add_fundamentals(res, fund_top)
    from deals import add_deal_columns
    res = add_deal_columns(res)

    if save:
        RESULTS_DIR.mkdir(exist_ok=True)
        prev = RESULTS_DIR / "latest.csv"
        prev_q = set()
        if prev.exists():
            p = pd.read_csv(prev)
            if p.scan_date.iloc[0] != res.scan_date.iloc[0]:
                prev_q = set(p.loc[p.qualified, "ticker"])
            elif "new_today" in p.columns:  # re-run same day: keep yesterday's baseline
                prev_q = set(p.loc[p.qualified & ~p.new_today, "ticker"])
        res["new_today"] = res.qualified & ~res.ticker.isin(prev_q) if prev_q else False
        res.to_csv(RESULTS_DIR / f"scan_{bar_day}.csv", index=False)
        res.to_csv(prev, index=False)
        try:
            import track
            track.log_momentum(res, day=bar_day)
        except Exception as e:
            print(f"[track] momentum log skipped: {e}")
        for old in sorted(RESULTS_DIR.glob("scan_*.csv"))[:-30]:  # keep the last 30 daily files
            old.unlink(missing_ok=True)

    if swing:
        run_swing(prices, names, fund=bool(fund_top), save=save)
    if save:
        try:
            import track
            track.save_prices(prices, BENCHMARK)
        except Exception as e:
            print(f"[track] prices not saved: {e}")
    try:
        import json
        from market import breadth
        RESULTS_DIR.mkdir(exist_ok=True)
        (RESULTS_DIR / "breadth.json").write_text(json.dumps({**breadth(prices),
                                                             "date": dt.date.today().isoformat()}))
    except Exception as e:
        print(f"[breadth] {e}")
    try:
        import json
        from market import sector_members
        (RESULTS_DIR / "sector_members.json").write_text(json.dumps(sector_members()))
    except Exception as e:  # keep the previous file if NSE is not reachable
        print(f"[sectors] {e}")
    return res


def add_ratings(res: pd.DataFrame, prices: dict) -> pd.DataFrame:
    """Today's BUY/HOLD/SELL technical rating (see technical.py) for every scanned stock."""
    from technical import rating_series
    out = {}
    for t in res.ticker:
        try:
            r = rating_series(prices[t]).iloc[-1]
            out[t] = (r.rating, r.score)
        except Exception:
            pass
    res["ta_rating"] = res.ticker.map(lambda t: out.get(t, (None, None))[0])
    res["ta_score"] = res.ticker.map(lambda t: out.get(t, (None, None))[1])
    return res


def run_swing(prices: dict, names: dict, fund: bool = True, save: bool = True,
              top_fund: int = 150) -> pd.DataFrame:
    from swing import scan_swing
    print("[swing] finding setups and backtesting...")
    sw, stats = scan_swing(prices, names)
    if not sw.empty and fund:
        try:
            from fundamentals import get_fundamentals
            order = sw.sort_values("watch_only") if "watch_only" in sw else sw
            pick = list(dict.fromkeys(order.ticker))[:top_fund]
            fd = get_fundamentals(pick)
            keep = ["sector", "industry", "brief", "verdict", "genuine", "red_flags", "mcap_cr"]
            f = pd.DataFrame([{"ticker": t, **{k: v.get(k) for k in keep}} for t, v in fd.items()])
            if not f.empty:
                sw = sw.merge(f, on="ticker", how="left")
        except Exception as e:
            print(f"[swing] fundamentals skipped: {e}")
    if not sw.empty and "genuine" in sw:  # surveillance-list / red-flag companies: watch only, never a trade
        risky = sw.genuine.fillna("") == "High risk"
        if risky.any():
            sw.loc[risky, "filtered"] = sw.loc[risky, "filtered"].fillna("").map(
                lambda f_: (f_ + "; " if f_ else "") + "company flagged High risk")
            sw.loc[risky, "watch_only"] = True
    if save:
        RESULTS_DIR.mkdir(exist_ok=True)
        # date the setups by the last price bar they were found on: a scan that runs before the day's
        # prices are out must not re-log yesterday's setups under today's date
        bar_day = _bar_day(prices)
        sw.insert(0, "scan_date", bar_day)
        sw.to_csv(RESULTS_DIR / "swing_latest.csv", index=False)
        stats.to_csv(RESULTS_DIR / "swing_stats.csv", index=False)
        if "breadth" in stats.attrs:  # the swing market-breadth gate, for the app's stock checker
            bf = RESULTS_DIR / "breadth.json"
            try:
                b_ = json.loads(bf.read_text()) if bf.exists() else {}
                b_["swing_breadth_pct"] = round(stats.attrs["breadth"], 1)
                bf.write_text(json.dumps(b_))
            except Exception as e:
                print(f"[swing] breadth not saved: {e}")
        try:
            import track
            track.log_swing(sw, day=bar_day)
        except Exception as e:
            print(f"[track] swing log skipped: {e}")
    n_ok = int((~sw.watch_only).sum()) if "watch_only" in sw else len(sw)
    print(f"[swing] {n_ok} setups today, {len(sw) - n_ok} on the watchlist")
    return sw


def add_fundamentals(res: pd.DataFrame, top: int = 100, progress=print) -> pd.DataFrame:
    """Attach sector, brief, ratios, shareholding, verdict and upcoming actions."""
    from fundamentals import get_fundamentals, to_columns
    pick = res[res.qualified].head(top).ticker.tolist()
    try:
        fund = get_fundamentals(pick, progress=progress)
    except Exception as e:
        print(f"[fundamentals] skipped: {e}")
        return res
    f = pd.DataFrame([{"ticker": t, **to_columns(v)} for t, v in fund.items()])
    if f.empty:
        return res
    return res.merge(f, on="ticker", how="left")


def notify_telegram(res: pd.DataFrame, top: int = 15) -> None:
    """Send the top picks to Telegram if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set."""
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    import requests
    q = res[res.qualified].head(top)
    lines = [f"Momentum scan {res.scan_date.iloc[0]}: {int(res.qualified.sum())} stocks qualify"]
    for _, r in q.iterrows():
        new = " NEW" if r.get("new_today") else ""
        fv = f"  [{r.verdict}]" if isinstance(r.get("verdict"), str) else ""
        lines.append(f"{r.ticker.split('.')[0]}  ₹{r.price:,.1f}  score {r.score:.0f}  "
                     f"RS {r.rs_rating}  12M {r.ret_12m:+.0%}{new}{fv}  {r.signals}")
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  data={"chat_id": chat, "text": "\n".join(lines)}, timeout=20)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--starter", action="store_true", help="scan only the bundled ~300 stocks")
    ap.add_argument("--min-price", type=float, default=DEFAULTS["min_price"])
    ap.add_argument("--min-turnover", type=float, default=DEFAULTS["min_turnover_cr"],
                    help="min avg daily traded value in ₹ crore")
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--fund-top", type=int, default=400,
                    help="fetch fundamentals for up to this many qualified stocks (0 = skip)")
    a = ap.parse_args()

    res = run_scan("starter" if a.starter else "auto",
                   {"min_price": a.min_price, "min_turnover_cr": a.min_turnover},
                   fund_top=a.fund_top)
    q = res[res.qualified]
    print(f"\n{len(q)} of {len(res)} stocks qualify. Top {a.top}:\n")
    cols = ["ticker", "price", "score", "rs_rating", "trend_points", "ret_3m", "ret_12m",
            "pct_from_high", "vol_ratio", "new_today", "signals"]
    cols += [c for c in ["sector", "verdict", "promoter"] if c in res.columns]
    with pd.option_context("display.width", 200, "display.max_columns", 20,
                           "display.float_format", "{:,.2f}".format):
        print(q[cols].head(a.top).to_string(index=False))
    notify_telegram(res)


if __name__ == "__main__":
    main()
