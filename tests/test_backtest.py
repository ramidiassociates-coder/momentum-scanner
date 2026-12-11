"""Checks that the backtests and the live track record count trades the way a real trader would get them.

Run: python -m pytest tests -q   (made-up prices, no internet needed)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import paper  # noqa: E402
import scanner  # noqa: E402
import swing  # noqa: E402
import technical  # noqa: E402
import track  # noqa: E402


def random_walk(n=400, seed=1):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, n)))
    o = c * (1 + rng.normal(0, 0.004, n))
    h = np.maximum(o, c) * (1 + rng.uniform(0, 0.01, n))
    l = np.minimum(o, c) * (1 - rng.uniform(0, 0.01, n))
    v = rng.uniform(1e5, 3e5, n)
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}, index=idx)


def bars(rows, start="2026-01-05"):
    """rows: (open, high, low, close) per day."""
    idx = pd.bdate_range(start, periods=len(rows))
    o, h, l, c = zip(*rows)
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": 1e5}, index=idx)


def frame(rows):
    d = bars(rows)
    return pd.DataFrame({"o": d.Open, "h": d.High, "l": d.Low, "c": d.Close}, index=d.index)


# ------------------------------------------------------------------ swing backtest (swing._outcome)
def test_plain_stop_is_one_r_loss():
    # signal day 0; day 1 trades above entry 101 and closes 101; day 2 drifts down through the stop at 95
    x = frame([(100, 100, 99, 100), (100.5, 102, 100, 101), (100, 100.5, 94, 95)])
    r, days, why = swing._outcome(x, 0, entry=101, stop=95, target=119, hold=10)
    assert why == "stop" and days == 2
    assert r == pytest.approx(-1 - 101 * swing.COST_PCT / 6)


def test_gap_down_through_stop_loses_more_than_one_r():
    # day 2 opens at 90, far below the 95 stop: a real stop-loss order sells near 90, not 95
    x = frame([(100, 100, 99, 100), (100.5, 102, 100, 101), (90, 91, 89, 90)])
    r, _, why = swing._outcome(x, 0, entry=101, stop=95, target=119, hold=10)
    assert why == "stop"
    assert r == pytest.approx((90 - 101) / 6 - 101 * swing.COST_PCT / 6)
    assert r < -1.5


def test_gap_up_buy_fills_at_open():
    # day 1 opens at 104, above the 101 buy-stop: the buy happens at 104, so the risk is 104 - 95
    x = frame([(100, 100, 99, 100), (104, 105, 103, 104.5), (104, 104.5, 94, 95)])
    r, _, _ = swing._outcome(x, 0, entry=101, stop=95, target=119, hold=10)
    assert r == pytest.approx(-1 - 104 * swing.COST_PCT / 9)


def test_not_triggered_is_no_trade():
    x = frame([(100, 100, 99, 100), (99, 100.5, 98, 99.5), (99, 99, 90, 91)])
    assert swing._outcome(x, 0, entry=101, stop=95, target=119, hold=10) is None


def test_after_target1_gap_below_cost_loses_on_rest():
    # T1 = 101 + 2*6 = 113 reached on day 2, then day 3 opens at 99 (below the moved stop at cost 101)
    x = frame([(100, 100, 99, 100), (100.5, 102, 100, 101), (106, 114, 105, 112), (99, 100, 98, 99.5)])
    r, _, why = swing._outcome(x, 0, entry=101, stop=95, target=119, hold=10)
    assert why == "target 1, rest at cost"
    assert r == pytest.approx(0.5 * 2 + 0.5 * (99 - 101) / 6 - 101 * swing.COST_PCT / 6)


# ------------------------------------------------------------------ live track record (track.evaluate)
def log_row(entry_type="buy_stop", **kw):
    r = dict(date="2026-01-05", ticker="ABC.NS", kind="Swing: Base breakout", entry=101.0, stop=95.0,
             target=119.0, max_hold=10, target1=113.0, entry_type=entry_type)
    r.update(kw)
    return pd.DataFrame([r])


def test_track_gap_up_uses_real_buy_price():
    p = bars([(100, 100, 99, 100), (104, 105, 103, 104.5), (104, 104.5, 94, 95)])
    ev = track.evaluate(log_row(), {"ABC.NS": p}).iloc[0]
    assert ev.status == "Stop hit" and ev.fill == 104
    assert ev.ret == pytest.approx(95 / 104 - 1 - track.COST_PCT)


def test_track_gap_down_exits_at_open():
    p = bars([(100, 100, 99, 100), (100.5, 102, 100, 101), (90, 91, 89, 90)])
    ev = track.evaluate(log_row(), {"ABC.NS": p}).iloc[0]
    assert ev.status == "Stop hit" and ev.exit == 90
    assert ev.ret == pytest.approx(90 / 101 - 1 - track.COST_PCT)


def test_track_target1_then_target2():
    p = bars([(100, 100, 99, 100), (100.5, 102, 100, 101), (106, 114, 105, 112), (112, 120, 111, 119)])
    ev = track.evaluate(log_row(), {"ABC.NS": p}).iloc[0]
    assert ev.status == "Target hit"
    assert ev.ret == pytest.approx((0.5 * 113 + 0.5 * 119) / 101 - 1 - track.COST_PCT)


def test_track_not_triggered_has_no_result():
    p = bars([(100, 100, 99, 100), (99, 100.5, 98, 99.5), (99, 99, 90, 91)])
    ev = track.evaluate(log_row(), {"ABC.NS": p}).iloc[0]
    assert ev.status == "Not triggered" and pd.isna(ev.ret)


def test_track_momentum_pick_time_exit():
    p = bars([(100, 101, 99, 100)] + [(100, 111, 99, 110)] * 21)
    row = log_row(entry_type="", kind="Momentum pick", entry=100.0, stop=np.nan, target=np.nan, target1=np.nan,
                  max_hold=21)
    ev = track.evaluate(row, {"ABC.NS": p}).iloc[0]
    assert ev.status == "Time exit"
    assert ev.ret == pytest.approx(110 / 100 - 1 - track.COST_PCT)


# ------------------------------------------------------------------ paper trading
def test_paper_stop_sells_at_market_after_gap():
    pf = paper.new_portfolio("t")
    assert paper.buy(pf, "ABC.NS", 10, 100.0, stop=95.0) == ""
    paper.check_exits(pf, {"ABC.NS": 90.0})
    assert pf["trades"][-1]["price"] == 90.0


# ------------------------------------------------------------------ no look-ahead
def test_indicators_use_only_past_data():
    """Every indicator value on a day must be the same whether or not later days exist."""
    df = random_walk(400)
    full = swing._indicators(df)
    cut = swing._indicators(df.iloc[:300])
    cols = [c for c in full.columns if c != "bear_div"]   # bear_div is marked from the day it is confirmed
    pd.testing.assert_frame_equal(full.iloc[:300][cols], cut[cols], check_freq=False)
    t_full = technical.rating_series(df)
    t_cut = technical.rating_series(df.iloc[:300])
    pd.testing.assert_series_equal(t_full.iloc[:300].score, t_cut.score, check_freq=False)
    assert (t_full.iloc[:300].rating.fillna("-") == t_cut.rating.fillna("-")).all()


def test_rs_ratings_use_only_past_data():
    prices = {f"S{i}": random_walk(400, seed=i) for i in range(30)}
    full = swing.rs_ratings(prices)
    cut = swing.rs_ratings({k: v.iloc[:300] for k, v in prices.items()})
    pd.testing.assert_frame_equal(full.iloc[:300], cut, check_freq=False)


def test_scan_dated_by_last_price_bar():
    df = random_walk(300)
    assert scanner._bar_day({scanner.BENCHMARK: df}) == df.index[-1].date().isoformat()


# ------------------------------------------------------------------ speed helpers
def test_merge_recent_replaces_last_days():
    import market
    long = bars([(100, 101, 99, 100)] * 10)
    recent = bars([(200, 201, 199, 200)] * 3, start=str(long.index[-2].date()))
    m = market.merge_recent(long, recent)
    assert len(m) == 11 and m.Close.iloc[-1] == 200 and m.Close.iloc[-4] == 100
    assert list(m.columns) == list(long.columns)


def test_signal_prices_file_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(track, "LOG", tmp_path / "log.csv")
    monkeypatch.setattr(track, "PRICES", tmp_path / "px.csv")
    log_row().to_csv(track.LOG, index=False)
    p = bars([(100, 101, 99, 100), (101, 102, 100, 101)])
    track.save_prices({"ABC.NS": p.assign(Volume=1), "^NSEI": p.assign(Volume=1), "XYZ.NS": p})
    got = track.load_prices()
    assert set(got) == {"ABC.NS", "^NSEI"}
    assert got["ABC.NS"].Close.tolist() == [100, 101]


def test_market_hours():
    import datetime as dt
    import market
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    assert market.market_open_now(dt.datetime(2026, 12, 11, 10, 0, tzinfo=ist))
    assert not market.market_open_now(dt.datetime(2026, 12, 11, 17, 0, tzinfo=ist))
    assert not market.market_open_now(dt.datetime(2026, 12, 12, 10, 0, tzinfo=ist))   # Saturday
