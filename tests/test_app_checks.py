"""Checks for faults found in the December 2026 app review."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import daily  # noqa: E402
import derivatives  # noqa: E402
import macro_news  # noqa: E402
import market  # noqa: E402
import market_calendar as cal  # noqa: E402
import mf  # noqa: E402
import track  # noqa: E402


def test_momentum_picks_are_logged(tmp_path, monkeypatch):
    monkeypatch.setattr(track, "LOG", tmp_path / "log.csv")
    track.LOG.write_text("date,ticker,kind,entry,stop,target,max_hold\n"
                         "2026-12-10,AAA.NS,Swing: Base breakout,100,95,115,5\n")
    res = pd.DataFrame({"ticker": ["BBB.NS", "CCC.NS"], "price": [50.0, 60.0], "qualified": [True, True],
                        "new_today": [True, False]})
    track.log_momentum(res, day="2026-12-24")
    track.log_momentum(res, day="2026-12-24")   # a second scan of the same day adds nothing
    log = pd.read_csv(track.LOG)
    assert log.ticker.tolist() == ["AAA.NS", "BBB.NS"]


def test_split_after_the_signal_is_not_a_loss():
    idx = pd.to_datetime(["2026-12-22", "2026-12-23", "2026-12-24"])
    px = pd.DataFrame({"Open": [2737, 2800, 2900], "High": [2750, 3275, 2950], "Low": [2700, 2790, 2880],
                       "Close": [2736.75, 3270, 2900]}, index=idx, dtype=float)
    log = pd.DataFrame([{"date": "2026-12-22", "ticker": "X", "kind": "Momentum pick", "entry": 54735.0, "stop": None,
                         "target": None, "max_hold": 21}])
    r = track.evaluate(log, {"X": px}).iloc[0]
    assert r.status == "Open"
    assert r.ret == pytest.approx(2900 / 2736.75 - 1 - track.COST_PCT, abs=1e-3)
    assert track.split_factor(100, 97) == 1.0


def test_2027_holidays_and_expiry():
    republic = dt.date(2027, 1, 26)
    assert cal.closed_reason(republic) == "Republic Day"
    assert not market.market_open_now(dt.datetime(2027, 1, 26, 11, 0))
    assert market.market_open_now(dt.datetime(2027, 1, 27, 11, 0))
    # 26 January 2027 is the last Tuesday: the expiry moves to Monday the 25th
    for sym in ("NIFTY", "BANKNIFTY"):
        e = derivatives.estimated_expiries(sym, dt.date(2027, 1, 20))
        assert e[0] == dt.date(2027, 1, 25) and republic not in e


def test_breadth_counts_unchanged_apart():
    idx = pd.bdate_range("2025-01-01", periods=210)
    def px(last):
        c = np.full(210, 100.0)
        c[-1] = last
        return pd.DataFrame({"High": c, "Low": c, "Close": c}, index=idx)
    b = market.breadth({"A": px(101), "B": px(99), "C": px(100)})
    assert (b["advancers"], b["decliners"], b["unchanged"]) == (1, 1, 1)


def test_fund_unit_split_is_not_a_loss():
    nav = pd.Series([1000.0, 1001, 100.2, 100.3, 0.99, 1.0], index=pd.bdate_range("2026-01-01", periods=6))
    a = mf.adjust_unit_changes(nav)
    assert a.iloc[-1] == 1.0
    assert a.pct_change().abs().max() < 0.02
    same = pd.Series([10.0, 9.0, 11.0])
    assert mf.adjust_unit_changes(same).equals(same)


def test_impossible_fund_returns_are_recomputed(monkeypatch):
    idx = pd.bdate_range(end="2026-12-23", periods=300)
    nav = pd.Series(np.linspace(100, 110, 300), index=idx)
    monkeypatch.setattr(mf, "_prefetch", lambda codes: None)
    monkeypatch.setattr(mf, "_nav", lambda code: nav)
    df = pd.DataFrame({"code": ["1", "2"], "1M": [0.01, 0.01], "3M": [0.02, 0.02], "6M": [0.03, 0.03],
                       "1Y": [-0.99, 0.08], "3Y": [-0.73, 0.1], "5Y": [np.nan, 0.1]})
    out = mf._fix_split_returns(df, dt.date(2026, 12, 23))
    assert 0 < out["1Y"].iloc[0] < 0.12 and pd.isna(out["3Y"].iloc[0])
    assert out.iloc[1].equals(df.iloc[1])


def test_diary_never_repeats_an_old_move():
    idx = pd.to_datetime(["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"])
    px = lambda v, i=idx: pd.DataFrame({"Close": v}, index=i, dtype=float)
    data = {"^NSEI": px([100, 101, 102, 103]), "HDFCSML250.NS": px([50, 51], idx[:2]), "^INDIAVIX": px([14, 13, 12, 15])}
    d = daily.rows_from_prices(data).set_index("date")
    assert d.smallcap_chg["2026-12-17"] == pytest.approx(0.02)
    assert pd.isna(d.smallcap_chg["2026-12-18"]) and pd.isna(d.smallcap_chg["2026-12-21"])
    assert d.vix["2026-12-21"] == 15
    # an old wrong value is replaced, the news count that only the old row had stays
    old = d.reset_index().astype({"news_good": object})
    old.loc[old.date == "2026-12-18", ["smallcap_chg", "news_good"]] = [0.02, 7]
    m = daily.merge(old, daily.rows_from_prices(data)).set_index("date")
    assert pd.isna(m.smallcap_chg["2026-12-18"]) and m.news_good["2026-12-18"] == 7


def test_news_rules():
    macro_news._selftest()   # exits with an error if any sample headline is explained wrongly
