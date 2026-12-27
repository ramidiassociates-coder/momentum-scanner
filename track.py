"""Live track record: every signal the app shows is logged on the day it appears and followed afterwards.

results/signal_log.csv grows by a few rows a day (committed by the daily GitHub Action):
    date, ticker, kind ("Swing: <setup>" or "Momentum pick"), entry, stop, target
The app then checks each one against prices since that day: target hit, stop hit, or still open.
Nothing is back-filled or edited later, so this is an honest forward test.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

LOG = Path(__file__).parent / "results" / "signal_log.csv"
PRICES = Path(__file__).parent / "results" / "signal_prices.csv"   # daily OHLC of every logged stock (+ Nifty)
COLS = ["date", "ticker", "kind", "entry", "stop", "target", "max_hold", "target1", "entry_type"]
# entry_type "buy_stop": buy only if the day after the signal trades above `entry` (swing rules from Dec 2026);
# empty: bought at `entry` (the signal day's close), as older rows were logged
T1_R = 2.0      # Target 1 in multiples of the risk, for rows logged before target1 was stored
BOOK_AT_T1 = 0.5
MOMENTUM_HOLD = 21  # trading days a momentum pick is followed (about a month)
COST_PCT = 0.0025   # round trip (brokerage, STT, charges, slippage), the same as the swing backtest


def log_swing(sw: pd.DataFrame, day: str | None = None) -> None:
    """day: the date of the last price bar the setups were found on (not the date the scan ran), so a
    scan that runs before the day's prices are out does not log yesterday's setups again under today's date."""
    if sw is None or sw.empty or "ticker" not in sw:
        return
    ok = sw[~sw.get("watch_only", pd.Series(False, index=sw.index)).fillna(False).astype(bool)]
    rows = pd.DataFrame({"date": day or dt.date.today().isoformat(), "ticker": ok.ticker,
                         "kind": "Swing: " + ok.setup.astype(str), "entry": ok.entry.round(2),
                         "stop": ok.stop.round(2), "target": ok.target.round(2),
                         "max_hold": ok.get("max_hold", pd.Series(15, index=ok.index)),
                         "target1": ok.get("target1", pd.Series(np.nan, index=ok.index)).round(2),
                         "entry_type": "buy_stop"})
    _append(rows)


def log_momentum(res: pd.DataFrame, day: str | None = None) -> None:
    if res is None or res.empty or "new_today" not in res:
        return
    new = res[res.qualified & res.new_today.fillna(False).astype(bool)]
    rows = pd.DataFrame({"date": day or dt.date.today().isoformat(), "ticker": new.ticker, "kind": "Momentum pick",
                         "entry": new.price.round(2), "stop": None, "target": None, "max_hold": MOMENTUM_HOLD})
    _append(rows)


def _append(rows: pd.DataFrame) -> None:
    if rows.empty:
        return
    old = pd.read_csv(LOG) if LOG.exists() else pd.DataFrame(columns=COLS)
    allr = pd.concat([old.reindex(columns=COLS), rows.reindex(columns=COLS)], ignore_index=True)
    allr = dedupe(allr)
    LOG.parent.mkdir(exist_ok=True)
    allr.to_csv(LOG, index=False)


def dedupe(log: pd.DataFrame) -> pd.DataFrame:
    """One row per trade. A scan that ran before the day's prices were out re-logged the previous day's
    setups (same stock, setup, entry and stop) under a new date; only the first one is a real signal."""
    if log.empty:
        return log
    log = log.drop_duplicates(["date", "ticker", "kind"], keep="first")
    # momentum picks have no stop: that column can hold None, which .round() cannot handle (this silently stopped
    # the momentum log from 11 to 24 Dec 2026)
    entry, stop = pd.to_numeric(log.entry, errors="coerce"), pd.to_numeric(log.stop, errors="coerce")
    key = log[["ticker", "kind"]].astype(str).agg("|".join, axis=1) + "|" + \
        entry.round(2).astype(str) + "|" + stop.round(2).astype(str)
    swing_ = log.kind.astype(str).str.startswith("Swing")
    return log[~(swing_ & key.duplicated(keep="first"))].reset_index(drop=True)


def split_factor(entry: float, close: float) -> float:
    """How much to multiply a logged price by when the share was split or gave a bonus later. Price history is
    adjusted for splits but the logged entry is not (Bosch, 23 Dec 2026: 1 share became 20, so Rs 54,735 became
    Rs 2,737). 1.0 when the two prices simply agree."""
    if not (entry > 0 and close > 0) or 0.75 < close / entry < 1.33:
        return 1.0
    r = entry / close
    return 1 / (round(r * 2) / 2) if r > 1 else float(round(1 / r))


def evaluate(log: pd.DataFrame, closes: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """closes: ticker -> daily OHLC frame. Adds status, exit, return and days held.

    Swing trades follow the app's plan: at Target 1 half is sold and the stop on the rest moves to the
    entry price; the rest is sold at the final target, at the entry price, or at the close on the last
    planned day ("Time exit"). When one day touches both the stop and a target, the stop is assumed first.
    Real-world fills: a buy-stop that the day opens above is bought at the open (not the lower entry price),
    and a day that opens below the stop-loss sells at the open (a gap down loses more than planned).
    ret is the blended result of the whole position after COST_PCT round-trip costs; `fill` is the buy price."""
    out = []
    log = dedupe(log)
    log = log.assign(**{c: pd.to_numeric(log[c], errors="coerce") for c in ("entry", "stop", "target")})
    for r in log.itertuples():
        h = closes.get(r.ticker)
        rec = r._asdict()
        rec.update(status="No data", ret=None, days=None, exit=None, fill=None)
        hold = int(r.max_hold) if pd.notna(r.max_hold) and r.max_hold else 15
        if h is not None and not h.empty and r.entry:
            on_day = h.Close[h.index.date <= dt.date.fromisoformat(r.date)]
            k = split_factor(float(r.entry), float(on_day.iloc[-1])) if len(on_day) else 1.0
            if k != 1.0:
                t1_ = getattr(r, "target1", np.nan)
                r = r._replace(entry=r.entry * k, stop=r.stop * k, target=r.target * k,
                               **({"target1": t1_ * k} if hasattr(r, "target1") else {}))
                rec.update(entry=round(r.entry, 2), stop=r.stop, target=r.target)
            after = h[h.index.date > dt.date.fromisoformat(r.date)].iloc[:hold]
            rec["status"], rec["days"] = "Open", len(after)
            buy_stop = str(getattr(r, "entry_type", "")) == "buy_stop"
            if buy_stop:
                if after.empty:
                    rec["status"] = "Waiting for entry"
                    out.append(rec)
                    continue
                if after.High.iloc[0] < r.entry:
                    rec.update(status="Not triggered", days=1)
                    out.append(rec)
                    continue
            fill = float(r.entry)
            if buy_stop and pd.notna(after.Open.iloc[0]) and after.Open.iloc[0] > fill:
                fill = float(after.Open.iloc[0])     # opened above the buy-stop: bought at the open
            rec["fill"] = fill
            last = float(after.Close.iloc[-1]) if len(after) else fill
            t1 = getattr(r, "target1", np.nan)
            if pd.notna(r.stop) and pd.notna(r.target) and not (pd.notna(t1) and t1 > 0):
                t1 = r.entry + T1_R * (r.entry - r.stop)
            if not (pd.notna(t1) and pd.notna(r.target) and t1 < r.target):
                t1 = np.nan          # no partial booking (momentum picks, or old rows)
            stop, got1, booked = r.stop, False, 0.0
            for i, (_, b) in enumerate(after.iterrows(), 1):
                lo_, hi_ = b.Low, b.High
                if buy_stop and i == 1:   # bought intraday: only the close is known to come after the fill
                    lo_, hi_ = min(b.Close, fill), b.Close
                if pd.notna(stop) and lo_ <= stop:
                    px_ = stop if (buy_stop and i == 1) or not b.Open < stop else float(b.Open)  # gap down
                    if got1:
                        rec.update(status="Target 1 hit, rest at cost", exit=px_, days=i)
                    else:
                        rec.update(status="Stop hit", exit=px_, days=i)
                    break
                if pd.notna(r.target) and hi_ >= r.target:
                    rec.update(status="Target hit", exit=r.target, days=i)
                    if pd.notna(t1) and not got1:
                        got1, booked = True, t1
                    break
                if pd.notna(t1) and not got1 and hi_ >= t1:
                    got1, booked, stop = True, t1, fill
                    rec["status"] = "Open · Target 1 booked"
            else:
                if len(after) >= hold:
                    rec.update(status="Target 1 hit, rest on time" if got1 else "Time exit", exit=last)
            px = rec["exit"] if rec["exit"] is not None else last
            if got1:
                px = BOOK_AT_T1 * booked + (1 - BOOK_AT_T1) * px
            rec["ret"] = px / fill - 1 - COST_PCT
        out.append(rec)
    return pd.DataFrame(out).drop(columns=["Index"], errors="ignore")


def save_prices(prices: dict[str, pd.DataFrame], bench: str = "^NSEI") -> None:
    """Written by the daily scan: daily prices of every stock in the signal log since its first signal, so the
    app can follow every signal without downloading hundreds of price histories on each visit."""
    if not LOG.exists():
        return
    log = pd.read_csv(LOG)
    if log.empty:
        return
    start = pd.Timestamp(dt.date.fromisoformat(str(log.date.min())) - dt.timedelta(days=7))
    frames = []
    for t in list(dict.fromkeys(list(log.ticker.astype(str)) + [bench])):
        df = prices.get(t)
        if df is None or df.empty:
            continue
        d = df.loc[df.index >= start, ["Open", "High", "Low", "Close"]].round(2)
        frames.append(d.assign(ticker=t))
    if frames:
        out = pd.concat(frames).rename_axis("date").reset_index()
        out["date"] = pd.to_datetime(out.date).dt.strftime("%Y-%m-%d")
        out[["date", "ticker", "Open", "High", "Low", "Close"]].to_csv(PRICES, index=False)


def load_prices() -> dict[str, pd.DataFrame]:
    if not PRICES.exists():
        return {}
    d = pd.read_csv(PRICES, parse_dates=["date"])
    return {t: g.drop(columns="ticker").set_index("date").sort_index() for t, g in d.groupby("ticker")}


OPEN = ("Open", "Open · Target 1 booked", "Waiting for entry")
CLOSED = ("Target hit", "Target 1 hit, rest at cost", "Target 1 hit, rest on time", "Stop hit", "Time exit")
