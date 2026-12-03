"""Live track record: every signal the app shows is logged on the day it appears and followed afterwards.

results/signal_log.csv grows by a few rows a day (committed by the daily GitHub Action):
    date, ticker, kind ("Swing: <setup>" or "Momentum pick"), entry, stop, target
The app then checks each one against prices since that day: target hit, stop hit, or still open.
Nothing is back-filled or edited later, so this is an honest forward test.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

LOG = Path(__file__).parent / "results" / "signal_log.csv"
COLS = ["date", "ticker", "kind", "entry", "stop", "target", "max_hold"]
MOMENTUM_HOLD = 21  # trading days a momentum pick is followed (about a month)


def log_swing(sw: pd.DataFrame, day: str | None = None) -> None:
    if sw is None or sw.empty or "ticker" not in sw:
        return
    ok = sw[~sw.get("watch_only", pd.Series(False, index=sw.index)).fillna(False).astype(bool)]
    rows = pd.DataFrame({"date": day or dt.date.today().isoformat(), "ticker": ok.ticker,
                         "kind": "Swing: " + ok.setup.astype(str), "entry": ok.entry.round(2),
                         "stop": ok.stop.round(2), "target": ok.target.round(2),
                         "max_hold": ok.get("max_hold", pd.Series(15, index=ok.index))})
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
    allr = pd.concat([old, rows[COLS]], ignore_index=True)
    allr = allr.drop_duplicates(["date", "ticker", "kind"], keep="first")  # same-day re-runs don't double count
    LOG.parent.mkdir(exist_ok=True)
    allr.to_csv(LOG, index=False)


def evaluate(log: pd.DataFrame, closes: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """closes: ticker -> daily OHLC frame. Adds status, exit, return and days held."""
    out = []
    for r in log.itertuples():
        h = closes.get(r.ticker)
        rec = r._asdict()
        rec.update(status="No data", ret=None, days=None, exit=None)
        if h is not None and not h.empty:
            after = h[h.index.date > dt.date.fromisoformat(r.date)].iloc[: int(r.max_hold or 15)]
            rec["status"], rec["days"] = "Open", len(after)
            last = after.Close.iloc[-1] if len(after) else r.entry
            for i, (_, b) in enumerate(after.iterrows(), 1):
                if pd.notna(r.stop) and b.Low <= r.stop:
                    rec.update(status="Stop hit", exit=r.stop, days=i)
                    break
                if pd.notna(r.target) and b.High >= r.target:
                    rec.update(status="Target hit", exit=r.target, days=i)
                    break
            else:
                if len(after) >= int(r.max_hold or 15):
                    rec.update(status="Time exit", exit=last)
            px = rec["exit"] if rec["exit"] is not None else last
            rec["ret"] = px / r.entry - 1 if r.entry else None
        out.append(rec)
    return pd.DataFrame(out).drop(columns=["Index"], errors="ignore")
