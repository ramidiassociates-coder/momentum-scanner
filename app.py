"""Streamlit dashboard for the momentum scanner.

Run:  streamlit run app.py
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

# charts match the app theme: transparent background, soft grid, Inter font
pio.templates["aasha"] = go.layout.Template(layout=go.Layout(
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Inter, system-ui, sans-serif", color="#cbd5e1"),
    xaxis=dict(gridcolor="rgba(51,65,85,0.45)", zerolinecolor="#334155"),
    yaxis=dict(gridcolor="rgba(51,65,85,0.45)", zerolinecolor="#334155"),
    colorway=["#facc15", "#38bdf8", "#22c55e", "#f472b6", "#a78bfa", "#fb923c", "#ef4444"],
    hoverlabel=dict(bgcolor="#0f172a", bordercolor="#facc15", font=dict(family="Inter")),
))
pio.templates.default = "plotly_dark+aasha"
import streamlit as st
from plotly.subplots import make_subplots


def _reload_changed_helpers() -> None:
    """Streamlit re-runs app.py on every visit but keeps the app's other .py files (track, swing, scanner...)
    in memory from the first time they were imported. After an update is pulled, app.py is new while those
    stay old, so a name added to them (e.g. track.OPEN) is "missing" and the page errors. Reload any of our
    own modules whose file changed since it was loaded."""
    import importlib
    import os
    import sys
    import threading
    # one visitor at a time: two people opening the app right after a restart could otherwise get a half-loaded file
    lock = sys.__dict__.setdefault("_aasha_reload_lock", threading.RLock())
    with lock:
        _reload_changed_helpers_locked(importlib, os, sys)


def _reload_changed_helpers_locked(importlib, os, sys) -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if not f or name == "__main__" or os.path.dirname(os.path.abspath(f)) != here:
            continue
        if getattr(getattr(mod, "__spec__", None), "_initializing", False):
            continue   # another visitor's page is loading it right now, so it is already the new version
        try:
            mtime = os.path.getmtime(f)
            if getattr(mod, "_aasha_mtime", None) != mtime:  # no stamp yet = loaded before this check existed
                mod = importlib.reload(mod)
                mod._aasha_mtime = mtime
        except Exception as e:  # never let a reload problem stop the page
            print("[reload]", name, e)


_reload_changed_helpers()

import scanner

ROOT = Path(__file__).parent
WATCHLIST = ROOT / "data" / "watchlist.json"
LATEST = scanner.RESULTS_DIR / "latest.csv"
RESULTS_BT = scanner.RESULTS_DIR / "rating_backtest.csv"

st.set_page_config(page_title="Aasha Signals", page_icon=str(ROOT / "assets" / "icon.png"), layout="wide",
                   initial_sidebar_state="auto")


PHONE = st.query_params.get("mobile") == "1"  # set by the "📱 Mobile view" switch at the top of the page

import i18n
from i18n import t as T

# language: link (?lang=te) first, then what this device chose last time (cookie), else English
i18n.set_lang(st.query_params.get("lang") or st.context.cookies.get("aasha_lang") or "en")


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _has_secrets() -> bool:
    try:
        return len(st.secrets) > 0
    except Exception:
        return False


def show_chart(fig, **kw):
    """st.plotly_chart with a compact layout on phones."""
    if PHONE:
        h = fig.layout.height or 450
        fig.update_layout(height=int(min(h, 380)) if h > 300 else int(h * 0.85),
                          margin=dict(l=4, r=4, t=36, b=4), font=dict(size=10),
                          legend=dict(font=dict(size=9), orientation="h", y=1.12))
        fig.update_layout(dragmode=False)  # a finger on the chart scrolls the page instead of moving the chart
        fig.update_xaxes(fixedrange=True)
        fig.update_yaxes(fixedrange=True)
        kw.setdefault("config", {"displayModeBar": False, "scrollZoom": False})
    kw.setdefault("width", "stretch")
    return st.plotly_chart(fig, **kw)



# --------------------------------------------------------------------------- helpers
def _secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, "")).strip() if _has_secrets() else ""
    except Exception:
        return ""


def email_signup(key: str):
    """Opt-in form for the daily e-mail update (stored in the author's private Google Sheet)."""
    import notify
    st.caption("A short market note on weekday evenings (market mood, number of setups, leading sectors and the "
               "app link) plus festival greetings. No stock tips. Unsubscribe any time with one click.")
    url, skey = _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY")
    if not url:
        st.info("E-mail sign-ups open soon.")
        return
    with st.form(f"signup_{key}", clear_on_submit=True):
        name = st.text_input("Your name")
        email = st.text_input("E-mail")
        phone = st.text_input("WhatsApp number (optional, for later)")
        agree = st.checkbox("I agree to receive the Aasha Signals daily e-mail. I understand it is not investment "
                            "advice.")
        if st.form_submit_button("Sign me up", type="primary"):
            import re
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
                st.error("Please enter a valid e-mail address.")
            elif not agree:
                st.error("Please tick the consent box.")
            else:
                try:
                    ok = notify.save_signup(url, skey, name.strip(), email, phone.strip())
                except Exception:
                    ok = False
                if ok:
                    st.success("You're signed up. The first update arrives on the next weekday evening.")
                else:
                    st.error("Couldn't save right now, please try again later.")


# ---------------------------------------------------------------- drill-down: tap a stock anywhere -> Stock search
def go_stock(ticker: str) -> None:
    """Jump to the Stock search tab with this stock loaded (used from callbacks)."""
    cur = st.session_state.get("main_tab")
    if cur and cur != st.session_state.get("_search_label"):
        st.session_state["drill_back"] = cur
    st.session_state["main_tab"] = st.session_state.get("_search_label")
    st.session_state["goto_ticker"] = ticker


def _drill_cb(key: str) -> None:
    rows = st.session_state[key].selection.rows
    tks = st.session_state.get(f"_drill_{key}", [])
    if rows and rows[0] < len(tks):
        go_stock(tks[rows[0]])


def drill_df(data, tickers, key: str, **kw):
    """st.dataframe where tapping a row opens that stock's full analysis."""
    import functools
    st.session_state[f"_drill_{key}"] = [str(t) for t in tickers]
    st.caption("👆 Tap any row to open that stock's full analysis.")
    return st.dataframe(data, key=key, on_select=functools.partial(_drill_cb, key),
                        selection_mode="single-row", **kw)


def _size_bucket(m) -> str:
    """SEBI-style size: roughly top 100 = large, next 150 = mid (cut-offs approximate)."""
    try:
        m = float(m)
    except (TypeError, ValueError):
        return ""
    if pd.isna(m):
        return ""
    return "Large cap" if m >= 1_00_000 else "Mid cap" if m >= 33_000 else "Small cap" if m >= 1_000 else "Micro cap"


@st.cache_data(ttl=600)
def company_info(_v: float = 0) -> pd.DataFrame:
    """What each company does, its kind of business and size, from the daily scan and the long-term screen."""
    import longterm as lt_mod
    frames = []
    for f_, cols_ in [(scanner.RESULTS_DIR / "longterm.csv", ["ticker", "industry", "sector", "what_they_do", "mcap_cr"]),
                      (LATEST, ["ticker", "industry", "sector", "brief", "mcap_cr"])]:
        try:
            d_ = pd.read_csv(f_, usecols=lambda c: c in cols_)
            if "brief" in d_:
                d_["what_they_do"] = d_.pop("brief").map(lt_mod.short_brief)
            frames.append(d_.dropna(subset=["what_they_do"]))
        except Exception:
            pass
    if not frames:
        return pd.DataFrame(columns=["ticker", "business", "what_they_do", "mcap_cr"])
    d_ = pd.concat(frames, ignore_index=True)
    d_ = d_[d_.what_they_do.astype(str).str.len() > 0].drop_duplicates("ticker")
    d_["business"] = d_.get("industry").fillna(d_.get("sector")) if "industry" in d_ else d_.get("sector")
    return d_[["ticker", "business", "what_they_do", "mcap_cr"]]


NEWS_BADGE_DAYS = 7  # how far back company news counts as a badge on a swing pick


@st.cache_data(ttl=600, show_spinner=False)
def load_news(_v: float = 0) -> pd.DataFrame:
    """Important company news (results/company_news.csv, built by news.py on GitHub). Empty if missing or broken."""
    cols = ["published", "symbol", "ticker", "company", "source", "tone", "what", "headline", "details", "link",
            "verdict", "analysis"]
    try:
        d_ = pd.read_csv(scanner.RESULTS_DIR / "company_news.csv", dtype=str).fillna("")
        for c_ in cols:
            if c_ not in d_.columns:
                d_[c_] = ""
        d_["when"] = pd.to_datetime(d_.published, errors="coerce")
        return d_.sort_values("published", ascending=False)
    except Exception as e:
        if not isinstance(e, FileNotFoundError):
            print("[news]", repr(e))
        return pd.DataFrame(columns=cols + ["when"])


def news_badges(news: pd.DataFrame, days: int = NEWS_BADGE_DAYS) -> pd.DataFrame:
    """One row per symbol: news_badge ('🔴 Auditor quit' if any bad news, else '🟢 Order win', else '🔵 Results out'),
    news_bad (bool) and news_text (the headlines). Bad news always wins: it is a reason to skip the trade."""
    out_cols = ["symbol", "news_badge", "news_bad", "news_text"]
    if news is None or news.empty:
        return pd.DataFrame(columns=out_cols)
    cut = pd.Timestamp.now() - pd.Timedelta(days=days)
    n_ = news[(news.symbol != "") & (news["when"] >= cut)]
    rows = []
    for sym_, g_ in n_.groupby("symbol"):
        bad_, good_, info_ = (g_[g_.tone == t_] for t_ in ("negative", "positive", "info"))
        top_ = bad_ if len(bad_) else good_ if len(good_) else info_
        icon_ = "🔴" if len(bad_) else "🟢" if len(good_) else "🔵"
        _v = str(top_.verdict.iloc[0]) if "verdict" in top_ and str(top_.verdict.iloc[0]).strip() else ""
        rows.append({"symbol": sym_, "news_badge": (_v if _v else f"{icon_} {top_.what.iloc[0]}")
                     + (f" +{len(g_) - 1}" if len(g_) > 1 else ""), "news_bad": bool(len(bad_)),
                     "news_text": " | ".join(f"{w_[:10]} {h_}" for w_, h_ in zip(g_.published, g_.headline))[:300]})
    return pd.DataFrame(rows, columns=out_cols)


TONE_ICON = {"positive": "🟢 Good", "negative": "🔴 Bad", "info": "🔵 Check"}


def _show_news_table(n_: pd.DataFrame, key: str, height: int | None = None) -> None:
    """Company news as a table; tapping a row opens the stock (when it has an NSE symbol)."""
    d_ = n_.copy()
    d_["tone_lbl"] = d_.tone.map(TONE_ICON).fillna("")
    d_["tk"] = d_.ticker.where(d_.ticker != "", d_.symbol + ".NS")
    d_["symbol"] = d_.symbol.where(d_.symbol != "", d_.company.str[:28])  # BSE-only companies have no NSE symbol
    for c_ in ("verdict", "analysis"):
        if c_ not in d_.columns:
            d_[c_] = ""
    d_["verdict"] = d_.verdict.where(d_.verdict.astype(str) != "", d_.tone_lbl.str[:2] + " " + d_.what)
    cols_ = (["published", "symbol", "verdict", "headline", "analysis", "in_lists", "source", "link"] if not PHONE
             else ["symbol", "verdict", "analysis", "headline", "in_lists", "published", "link"])
    cols_ = [c_ for c_ in cols_ if c_ in d_.columns]
    kw_ = {"height": height} if height else {}
    drill_df(d_[cols_], d_.tk, key, hide_index=True, width="stretch", **kw_, column_config={
        "published": st.column_config.TextColumn("When (IST)"), "symbol": "Symbol", "tone_lbl": "News",
        "what": "What happened", "headline": st.column_config.TextColumn("Headline / filing", width="large"),
        "verdict": st.column_config.TextColumn("Verdict", help="Results: compared with the same quarter last year. "
                                               "Orders: size compared with the company's yearly sales."),
        "analysis": st.column_config.TextColumn("What it means", width="large",
                                                help="Plain-language reading of the news. Tap the row and widen "
                                                     "the column to read it all."),
        "in_lists": "In today's lists",
        "source": "Source", "link": st.column_config.LinkColumn("Link", display_text="Open")})


def _news_cards(n_: pd.DataFrame, key: str, limit: int = 25) -> None:
    """The latest news as short cards: verdict, what it means in plain words, and the filing link."""
    for j_, r_ in enumerate(n_.head(limit).itertuples()):
        verdict_ = str(getattr(r_, "verdict", "") or "").strip() or f"{TONE_ICON.get(r_.tone, '')[:2]} {r_.what}"
        name_ = r_.symbol or r_.company
        with st.expander(f"{verdict_}  ·  **{name_}**  ·  {str(r_.headline)[:90]}"):
            an_ = str(getattr(r_, "analysis", "") or "").strip()
            if an_:
                st.markdown(f"**What it means:** {an_}")
            st.caption(f"{r_.published} IST · {r_.source} · {r_.company}"
                       + (f" · in today's lists: {r_.in_lists}" if getattr(r_, "in_lists", "") else ""))
            st.markdown(f"**Filing / headline:** {r_.headline}")
            if str(r_.link).startswith("http"):
                st.markdown(f"[Open the filing]({r_.link})")
    if len(n_) > limit:
        st.caption(f"Showing the latest {limit}. All {len(n_)} are in the table below.")


def _news_setups(capital: float, risk_pct: float, swing_mod) -> None:
    """Swing setups started by good company news and confirmed by price and volume (results/news_swing.csv)."""
    f_ = scanner.RESULTS_DIR / "news_swing.csv"
    st.subheader(T("📰 News-driven swing setups"))
    st.caption("Stocks NOT in the chart setups above, where important good news (new plant, big order, strong "
               "results, fund raise...) came out in the last few days **and the price confirmed it**: closed up on "
               "high volume, still above its 50-day average, not already overextended, liquid, market healthy. "
               "Same plan: buy only above the entry price, Target 1 = 2× risk, Target 2 = 3× risk, exit within "
               "10 trading days.")
    st.warning("These are **newer and not backtested** like the chart setups above, so the quantity shown uses "
               "**half** your usual risk. News can be priced in within hours; if the stock opens far above the "
               "entry, skip it rather than chase.")
    if not f_.exists():
        st.info("No news-driven setups yet. They are built with the daily scan after market close.")
        return
    d_ = pd.read_csv(f_)
    if d_.empty:
        st.info("No news-driven setups today: no fresh good news where the price and volume confirmed it.")
        return
    d_["watch_only"] = d_.watch_only.astype(str).str.lower().eq("true")
    ok_, wl_ = d_[~d_.watch_only].copy(), d_[d_.watch_only].copy()
    if "scan_date" in d_:
        st.caption(f"Prices as of {d_.scan_date.iloc[0]}.")
    if ok_.empty:
        st.info("No news-driven setup passed all the price checks today. Stocks with good news that didn't "
                "qualify are listed below with the reason.")
    else:
        ok_["qty"] = [swing_mod.position_size(capital, risk_pct / 2, e, s_) for e, s_ in zip(ok_.entry, ok_.stop)]
        ok_["capital_needed"] = ok_.qty * ok_.entry
        ok_["exit_by"] = [str(np.busday_offset(dt.date.today(), int(h_), roll="forward")) for h_ in ok_.hold_days]
        for c_ in ("move_since_news", "risk_pct"):
            ok_[c_] = ok_[c_] * 100
        cols_ = (["symbol", "what", "entry", "stop", "target1", "target", "qty", "hold_days", "headline", "link"]
                 if PHONE else
                 ["symbol", "name", "what", "headline", "news_date", "move_since_news", "vol_x", "entry", "stop",
                  "target1", "target", "risk_pct", "qty", "capital_needed", "hold_days", "exit_by", "source", "link"])
        drill_df(ok_[[c_ for c_ in cols_ if c_ in ok_.columns]], ok_.ticker, "news_swing_tbl", hide_index=True,
                 width="stretch", column_config={
                     "symbol": "Symbol", "name": "Company", "what": "News",
                     "headline": st.column_config.TextColumn("Headline / filing", width="large"),
                     "news_date": "News date",
                     "move_since_news": st.column_config.NumberColumn("Move since news", format="%+.1f%%"),
                     "vol_x": st.column_config.NumberColumn("Volume x avg", format="%.1fx"),
                     "entry": st.column_config.NumberColumn("Entry ₹ (buy above)", format="%.2f"),
                     "stop": st.column_config.NumberColumn("Stop-loss ₹", format="%.2f",
                                                           help="Below the news day's low (at least 1.5 ATR, "
                                                                "at most 10% below entry)"),
                     "target1": st.column_config.NumberColumn("Target 1 ₹", format="%.2f"),
                     "target": st.column_config.NumberColumn("Target 2 ₹", format="%.2f"),
                     "risk_pct": st.column_config.NumberColumn("Risk %", format="%.1f%%"),
                     "qty": st.column_config.NumberColumn("Qty (half risk)"),
                     "capital_needed": st.column_config.NumberColumn("Capital ₹", format="%,.0f"),
                     "hold_days": st.column_config.NumberColumn("Hold (max days)"),
                     "exit_by": "Exit by", "source": "Source",
                     "link": st.column_config.LinkColumn("Link", display_text="Open")})
    if not wl_.empty:
        with st.expander(f"Good news, but the price didn't confirm ({len(wl_)}) — watch, don't buy"):
            drill_df(wl_[["symbol", "what", "headline", "news_date", "reason"]], wl_.ticker, "news_swing_watch",
                     hide_index=True, width="stretch", column_config={
                         "symbol": "Symbol", "what": "News", "headline": st.column_config.TextColumn("Headline", width="large"),
                         "news_date": "News date", "reason": st.column_config.TextColumn("Why not a trade", width="large")})


def load_watchlist() -> list[str]:
    if WATCHLIST.exists():
        return json.loads(WATCHLIST.read_text())
    return []


def save_watchlist(items: list[str]) -> None:
    WATCHLIST.parent.mkdir(exist_ok=True)
    WATCHLIST.write_text(json.dumps(sorted(set(items))))


def swing_std_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Apply the standard swing plan (Target 1 = 2R, Target 2 = 3R) to a saved setups table, so files written
    before the plan existed show the same targets as new ones."""
    if df.empty or not {"entry", "stop"} <= set(df.columns):
        return df
    import swing as swing_mod
    df = df.copy()
    risk = df.entry - df.stop
    df["target1"] = df.entry + swing_mod.T1_R * risk
    df["target"] = df.entry + swing_mod.T2_R * risk
    df["reward_risk"] = swing_mod.T2_R
    return df


def norm_ticker(t: str) -> str:
    t = t.strip().upper()
    return t if "." in t or t.startswith("^") else t + ".NS"


def _yf_daily(ticker: str, period: str) -> pd.DataFrame:
    import yfinance as yf
    df = yf.download(ticker, period=period, interval="1d", auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df.dropna(subset=["Close"])


@st.cache_data(ttl=240, show_spinner=False)  # short, so the 5-minute auto-refresh shows fresh prices
def history(ticker: str, period: str) -> pd.DataFrame:
    """Daily prices. Years of history come from a 6-hour cache; only the last 5 days are downloaded again
    (a few rows instead of years), which keeps the 5-minute refresh fast."""
    import market as market_mod
    if period in ("5d", "1d"):   # short periods are small: always fresh
        return _yf_daily(ticker, period)
    try:
        df = _history_long(ticker, period)
    except ValueError:          # no data (Yahoo down or unknown ticker): not cached, so the next visit retries
        return pd.DataFrame()
    try:
        return market_mod.merge_recent(df, _yf_daily(ticker, "5d"))
    except Exception:
        return df


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _history_long(ticker: str, period: str) -> pd.DataFrame:
    df = _yf_daily(ticker, period)
    if df.empty:
        raise ValueError(f"no prices for {ticker}")
    try:  # Yahoo does not adjust for demergers; confirm big gaps against NSE and back-adjust
        cache = scanner._load_demerger_cache()
        df = scanner.adjust_demergers(df, ticker, cache)
        scanner._save_demerger_cache(cache)
    except Exception:
        pass
    return df


@st.cache_data(ttl=3600, show_spinner=False)
def info(ticker: str) -> dict:
    import yfinance as yf
    try:
        return yf.Ticker(ticker).info or {}
    except Exception:
        return {}


@st.cache_data(ttl=3 * 3600, show_spinner=False)
def _daily_1y(tickers: tuple[str, ...]) -> pd.DataFrame:
    import yfinance as yf
    return yf.download(list(tickers), period="1y", interval="1d", group_by="ticker",
                       auto_adjust=True, progress=False, threads=True)


@st.cache_data(ttl=55, show_spinner=False)
def live_quotes(tickers: tuple[str, ...]) -> pd.DataFrame:
    """Latest intraday price (1-minute bars; Yahoo NSE data can lag a few minutes)."""
    import yfinance as yf
    if not tickers:
        return pd.DataFrame()
    raw = yf.download(list(tickers), period="5d", interval="1m", group_by="ticker",
                      auto_adjust=True, progress=False, threads=True)
    daily = _daily_1y(tickers)  # previous close and 52-week high: from a 3-hour cache, not every minute
    rows = []
    for t in tickers:
        try:
            m = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
            d = (daily[t] if isinstance(daily.columns, pd.MultiIndex) else daily).dropna(subset=["Close"])
            last_day = m.index[-1].date()
            today = m[m.index.date == last_day]
            prev_close = d.loc[d.index.date < last_day, "Close"].iloc[-1]
            hi52 = d.loc[d.index.date < last_day, "High"].iloc[-252:].max()
            price = today["Close"].iloc[-1]
            rows.append(dict(
                ticker=t, price=price, change=price / prev_close - 1,
                day_high=today["High"].max(), day_low=today["Low"].min(),
                volume=today["Volume"].sum(), prev_close=prev_close, high_52w=hi52,
                new_52w_high=bool(today["High"].max() > hi52),
                updated=m.index[-1].tz_convert("Asia/Kolkata").strftime("%d %b %H:%M")
                if m.index.tz is not None else str(m.index[-1]),
            ))
        except Exception:
            rows.append(dict(ticker=t))
    return pd.DataFrame(rows)


def price_chart(df: pd.DataFrame, title: str) -> go.Figure:
    c = df["Close"]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25],
                        vertical_spacing=0.03)
    fig.add_trace(go.Candlestick(x=df.index, open=df.Open, high=df.High, low=df.Low, close=c,
                                 name="Price", increasing_line_color="#16a34a",
                                 decreasing_line_color="#dc2626"), row=1, col=1)
    for n, label, color, kind in [(20, "20 EMA", "#f59e0b", "ema"), (50, "50 EMA", "#3b82f6", "ema"),
                                  (200, "200 SMA", "#a855f7", "sma")]:
        line = c.ewm(span=n, adjust=False).mean() if kind == "ema" else c.rolling(n).mean()
        fig.add_trace(go.Scatter(x=df.index, y=line, name=label, line=dict(width=1.4, color=color)),
                      row=1, col=1)
    fig.add_trace(go.Bar(x=df.index, y=df.Volume, name="Volume", marker_color="#94a3b8"),
                  row=2, col=1)
    fig.update_layout(title=title, height=620, xaxis_rangeslider_visible=False,
                      margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.02))
    return fig


RATING_STYLE = {"BUY": (st.success, "🟢"), "HOLD": (st.warning, "🟡"), "SELL": (st.error, "🔴"),
                "N/A": (st.info, "⚪")}


def company_simple_card(sym: str, name: str, f: dict, inf: dict, ex: dict, compact: bool = False) -> None:
    """'What this company does, in simple words' + the brands people know (Fundamentals tab and stock header)."""
    import company_profile as cp_mod
    brief_ = f.get("brief") or inf.get("longBusinessSummary") or ex.get("about") or ""
    c_ = cp_mod.explain(sym, name, f.get("sector") or inf.get("sector"), f.get("industry") or inf.get("industry"),
                        brief_, ex.get("key_points"))
    if not c_:
        return
    esc_ = lambda x_: str(x_).replace("$", "\\$")
    if compact:
        st.markdown(f"🏷️ **In simple words:** {esc_(c_['what'])}"
                    + (f"  \n**Brands you may know:** {esc_(c_['brands'])}" if c_.get("brands") else ""))
        return
    lines_ = ["#### 🏷️ What this company does, in simple words", f"**{esc_(c_['what'])}**"]
    if c_.get("brands"):
        lines_.append(f"**Brands / products you may know:** {esc_(c_['brands'])}")
    if c_.get("note"):
        lines_.append(("ℹ️ " if c_["source"] == "known" else "**From the company's own description:** ") + esc_(c_["note"]))
    st.info("\n\n".join(lines_))
    if c_["source"] != "known":
        st.caption("Built from the company's industry and its own description. Brand names are shown when the "
                   "company lists them.")


def rating_card(df: pd.DataFrame, sym: str, title: str = "Technical rating", show_reasons: bool = True,
                expanded: bool = False) -> dict:
    """Big BUY/HOLD/SELL box with the scorecard behind it."""
    import technical as ta_mod
    r = ta_mod.rating(df)
    box, icon = RATING_STYLE.get(r["rating"], (st.info, "⚪"))
    score = f" (score {r['score']:+d} of ±{r['max']})" if r.get("score") is not None else ""
    since = (f" · {r['rating']} for {r['since_days']} trading day{'s' if r['since_days'] != 1 else ''}"
             if r.get("since_days") else "")
    box(f"## {icon} {sym}: {r['rating']}\n**{title}{score}{since}.** {r['summary']}")
    if show_reasons and r["reasons"]:
        with st.expander("Why this rating (every check, in plain words)", expanded=expanded):
            for name_, pts_, max_, why_ in r["reasons"]:
                mark = "✅" if pts_ > 0 else "❌" if pts_ < 0 else "➖"
                st.markdown(f"{mark} **{name_}** ({pts_:+d} of {max_}) — {why_}")
            st.caption(f"BUY = score {ta_mod.BUY_AT:+d} or more, SELL = {ta_mod.SELL_AT:+d} or less, otherwise HOLD. "
                       f"A BUY becomes HOLD when the price is more than {ta_mod.STRETCH_EMA50:.0%} above its 50-day "
                       f"EMA or RSI is above {ta_mod.STRETCH_RSI} (don't chase).")
            bt = RESULTS_BT
            if bt.exists():
                b = pd.read_csv(bt)
                if not b.empty and "avg_20d" in b:
                    st.caption("How this rating worked in the past on liquid NSE stocks (average return over the "
                               "next 20 / 60 trading days after costs): " + "; ".join(
                                   f"{x.rating}: {x.avg_20d:+.1%} / {x.avg_60d:+.1%}, up {x.pct_up_60d:.0%} of the time"
                                   for x in b.itertuples()))
            st.caption(ta_mod.DISCLAIMER)
    return r


def fmt_cr(x) -> str:
    if not x:
        return "-"
    return f"₹{x / 1e7:,.0f} Cr"


# --------------------------------------------------------------------------- sidebar
# --------------------------------------------------------------------------- shared daily scan
SHARED_URL = "https://raw.githubusercontent.com/ramidiassociates-coder/momentum-scanner/main/results/"
SHARED_FILES = ["signal_prices.csv", "ipo_nse.csv", "ipo.csv", "longterm.csv", "events.csv", "signal_log.csv", "latest.csv", "swing_latest.csv", "swing_stats.csv", "breadth.json", "mf_latest.csv",
                "rating_backtest.csv", "sector_members.json", "mf_lowrisk.csv", "mf_best.csv",
                "momentum_backtest.csv", "company_news.csv", "news_swing.csv"]


@st.cache_data(ttl=1800, show_spinner=False)
def _daily_note(app_url: str) -> str:
    import notify
    return notify.daily_message(app_url or None)[1]


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:
        print("[shared]", a, e.__class__.__name__)


@st.cache_data(ttl=900, show_spinner=False)
def sync_shared_results(_bust: int = 0) -> str:
    """Copy the official daily scan (run on GitHub after market close) into results/, so this
    computer shows exactly what everyone using the online link sees."""
    import requests
    try:
        r = requests.get(SHARED_URL + "latest.csv", timeout=20)
        if not r.ok:
            return "shared scan not reachable"
        remote_date = r.text.split("\n", 2)[1].split(",", 1)[0] if r.text.count("\n") > 1 else ""
        local_date = ""
        if LATEST.exists():
            with open(LATEST, encoding="utf-8") as f:
                f.readline()
                local_date = f.readline().split(",", 1)[0]
        if remote_date < local_date:
            return f"kept this computer's newer scan ({local_date})"
        scanner.RESULTS_DIR.mkdir(exist_ok=True)
        if r.content:
            LATEST.write_bytes(r.content)

        def _get(name: str) -> None:
            # files that did not change since the last copy come back as a tiny "304 Not modified"
            tag_f = scanner.RESULTS_DIR / f".{name}.etag"
            hdr = {"If-None-Match": tag_f.read_text()} if tag_f.exists() and (scanner.RESULTS_DIR / name).exists() \
                else {}
            rr = requests.get(SHARED_URL + name, timeout=30, headers=hdr)
            if rr.status_code == 200 and rr.content:
                (scanner.RESULTS_DIR / name).write_bytes(rr.content)
                if rr.headers.get("ETag"):
                    tag_f.write_text(rr.headers["ETag"])

        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:   # all files at once instead of one after another
            list(ex.map(lambda n_: _safe(_get, n_), [n for n in SHARED_FILES if n != "latest.csv"]))
        return f"shared daily scan of {remote_date}"
    except Exception as e:
        return f"shared scan not reachable ({e.__class__.__name__})"


# ---------------------------------------------------------------- today's market, kept fresh by the app itself
LIVE_DATA_URL = SHARED_URL.replace("/main/results/", "/live-data/")
TODAY_EVERY_MIN = 15


@st.cache_data(ttl=240, show_spinner=False)
def _today_from_github(_bust: int = 0) -> dict:
    """today.json published by the GitHub workflow (a backup: GitHub often starts scheduled runs late)."""
    import requests
    try:
        r = requests.get(LIVE_DATA_URL + "today.json", timeout=10)
        if r.ok:
            return r.json()
    except Exception:
        pass
    try:
        return json.loads((scanner.RESULTS_DIR / "today.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


@st.cache_resource
def _today_holder() -> dict:
    """One shared copy for everyone using this app server: the newest picture and whether an update is running."""
    return {"snap": {}, "running": False, "error": ""}


def _market_hours(t_: dt.datetime) -> bool:
    """Trading day (not a weekend or NSE holiday), 9:20 AM to 3:50 PM IST (a little after the close, for the
    closing picture)."""
    import market_calendar
    return market_calendar.is_trading_day(t_.date()) and (9, 20) <= (t_.hour, t_.minute) <= (15, 50)


def load_today() -> dict:
    """The newest of: the picture this app made itself, and the one GitHub published."""
    a_, b_ = _today_holder()["snap"] or {}, _today_from_github() or {}
    return max((a_, b_), key=lambda x_: x_.get("updated", ""))


def refresh_today_in_background() -> None:
    """While the market is open, rebuild today's picture every 15 minutes in a background thread, so nobody waits
    and the tab no longer depends on GitHub starting its scheduled runs on time."""
    import threading
    h_ = _today_holder()
    now_ = dt.datetime.now(IST)
    if h_["running"] or not _market_hours(now_):
        return
    cur_ = load_today()
    try:
        age_ = (now_ - dt.datetime.strptime(cur_["updated"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)).total_seconds() / 60
    except Exception:
        age_ = 1e9
    if age_ < TODAY_EVERY_MIN:
        return
    h_["running"] = True

    def work_(prev_: dict) -> None:
        try:
            import intraday
            s_ = intraday.build(prev=prev_)
            if s_:
                h_["snap"], h_["error"] = s_, ""
        except Exception as e_:
            h_["error"] = repr(e_)
            print("[today refresh]", repr(e_))
        finally:
            h_["running"] = False

    threading.Thread(target=work_, args=(cur_,), daemon=True).start()


try:
    refresh_today_in_background()
except Exception as _e:
    print("[today refresh start]", repr(_e))


# ---------------------------------------------------------------- live picks: momentum + swing re-scanned every 15 min
@st.cache_resource
def _picks_holder() -> dict:
    """Shared by everyone on this app server: 3-year price history (loaded once a day) and the newest live scan."""
    return {"hist": None, "hist_day": "", "names": {}, "out": None, "running": False, "error": ""}


def live_picks() -> dict | None:
    """Today's live re-scan (momentum and swing lists on today's prices so far), or None."""
    o_ = _picks_holder()["out"]
    return o_ if o_ and o_.get("date") == dt.datetime.now(IST).date().isoformat() else None


def refresh_picks_in_background() -> None:
    """While the market is open, re-run the momentum and swing scans on today's prices every 15 minutes, in a
    background thread (about 1 to 3 minutes each time; the first run of the day also loads 3 years of prices)."""
    import threading
    h_ = _picks_holder()
    now_ = dt.datetime.now(IST)
    if h_["running"] or not _market_hours(now_) or not LATEST.exists():
        return
    o_ = live_picks()
    if o_:
        age_ = (now_ - dt.datetime.strptime(o_["updated"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)).total_seconds() / 60
        if age_ < TODAY_EVERY_MIN:
            return
    h_["running"] = True

    def work_() -> None:
        try:
            import live_scan
            day_ = now_.date().isoformat()
            if h_["hist"] is None or h_["hist_day"] != day_:
                tick_, names_ = live_scan.universe()
                h_["hist"], h_["names"], h_["hist_day"] = live_scan.history(tick_), names_, day_
            out_ = live_scan.run(h_["hist"], h_["names"])
            if out_:
                h_["out"], h_["error"] = out_, ""
        except Exception as e_:
            h_["error"] = repr(e_)
            print("[live picks]", repr(e_))
        finally:
            h_["running"] = False

    threading.Thread(target=work_, daemon=True).start()


try:
    refresh_picks_in_background()
except Exception as _e:
    print("[live picks start]", repr(_e))


def _hhmm(stamp_: str) -> str:
    return dt.datetime.strptime(stamp_, "%Y-%m-%d %H:%M").strftime("%I:%M %p").lstrip("0")


def picks_when_text() -> str:
    """'updated 11:30 AM today (live)' or 'final list from the scan of 11 Dec, after the close'."""
    lp_ = live_picks()
    if lp_ and st.session_state.get("picks_view", "live") == "live":
        return f"updated {_hhmm(lp_['updated'])} today (live)"
    try:
        with open(LATEST, encoding="utf-8") as f_:
            f_.readline()
            d_ = f_.readline().split(",", 1)[0]
        return f"final list from the scan of {dt.date.fromisoformat(d_):%d %b}, after the close"
    except Exception:
        return ""


# ---------------------------------------------------------------- weekends and holidays: market closed, news goes on
@st.cache_data(ttl=240, show_spinner=False)
def _closed_from_github(_bust: int = 0) -> dict:
    """closed_day.json (built by closed_day.py on weekends and NSE holidays, published on the live-data branch)."""
    import requests
    try:
        r = requests.get(LIVE_DATA_URL + "closed_day.json", timeout=10)
        if r.ok:
            return r.json()
    except Exception:
        pass
    try:
        return json.loads((scanner.RESULTS_DIR / "closed_day.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def market_status() -> dict:
    """Is the market open today? In plain words (market_calendar.py). Never raises."""
    try:
        import market_calendar
        return market_calendar.status(dt.datetime.now(IST))
    except Exception as e:
        print("[market status]", repr(e))
        return {}


def load_closed_day() -> dict:
    """Today's market-closed page, or {} on a trading day. An older file from the same closed stretch (e.g. Saturday's
    on Sunday morning, before the first Sunday update) is still used; one from an earlier weekend is not."""
    ms_ = market_status()
    if ms_.get("state") != "closed_day":
        return {}
    cd_ = _closed_from_github() or {}
    if cd_.get("date", "") > ms_.get("last_trading_day", "9999") and cd_.get("date", "") <= ms_["date"]:
        return cd_
    return {}


@st.cache_data(ttl=600, show_spinner=False)
def _live_csv(name: str) -> bytes:
    """A news file from the live-data branch (refreshed every 15 minutes on trading days and a few times a day on
    weekends and holidays), b'' if not reachable."""
    import requests
    try:
        r = requests.get(LIVE_DATA_URL + name, timeout=15)
        return r.content if r.ok else b""
    except Exception:
        return b""


def use_newer_live_news() -> None:
    """The daily files on the main branch are updated only on weekday evenings. On weekends and holidays (and during
    the day) the live-data branch has newer company and market news: use it when it is newer."""
    import io
    for name_ in ("company_news.csv", "market_news.csv"):
        try:
            new_ = _live_csv(name_)
            if not new_:
                continue
            newest_ = pd.read_csv(io.BytesIO(new_), usecols=["published"], dtype=str).published.max()
            f_ = scanner.RESULTS_DIR / name_
            old_ = pd.read_csv(f_, usecols=["published"], dtype=str).published.max() if f_.exists() else ""
            if str(newest_) > str(old_ or ""):
                f_.write_bytes(new_)
        except Exception as e:
            print("[live news]", name_, repr(e))


st.sidebar.title("Scanner settings")
use_shared = st.sidebar.toggle("Use the shared daily scan", value=True,
                               help="Shows the same results as the online link (scanned on GitHub every weekday "
                                    "at 4:45 PM). Turn off to use scans run on this computer.")
if use_shared:
    st.sidebar.caption("Data: " + sync_shared_results())
    use_newer_live_news()
universe = st.sidebar.radio("Stocks to scan", ["Full NSE list", "Starter list (~300, faster)"])
min_price = st.sidebar.number_input("Min price (₹)", 0.0, 10000.0, scanner.DEFAULTS["min_price"], 1.0)
min_turn = st.sidebar.number_input("Min avg daily traded value (₹ Cr)", 0.0, 1000.0,
                                   scanner.DEFAULTS["min_turnover_cr"], 0.5)
min_rs = st.sidebar.slider("Min RS rating (1-99)", 1, 99, scanner.DEFAULTS["min_rs_rating"])
min_tp = st.sidebar.slider("Min trend checks passed (of 8)", 0, 8, scanner.DEFAULTS["min_trend_points"])
fund_top = st.sidebar.number_input("Fetch fundamentals for up to N picks", 0, 1000, 400, 50,
                                   help="Sector, brief, ratios, shareholding, verdict, upcoming actions. "
                                        "About 2 seconds per stock the first time, then cached 3 days.")

if st.sidebar.button("Run scan now", type="primary", width="stretch"):
    with st.spinner("Downloading prices and scanning. Full NSE takes a few minutes..."):
        try:
            scanner.run_scan("starter" if universe.startswith("Starter") else "auto",
                             {"min_price": min_price, "min_turnover_cr": min_turn,
                              "min_rs_rating": min_rs, "min_trend_points": min_tp},
                             fund_top=int(fund_top))
            st.sidebar.success("Scan complete. Turn off 'Use the shared daily scan' to keep showing it.")
        except Exception as e:
            st.sidebar.error("The scan could not finish right now. Please try again in a few minutes."); print("[scan]", e)

# --------------------------------------------------------------------------- auto-refresh every 5 minutes
import time as _time
st.session_state["_last_full_run"] = _time.time()
auto_refresh = st.sidebar.toggle("Auto-refresh every 5 minutes", value=True,
                                 help="Reloads prices, indices and charts every 5 minutes while the market is open "
                                      "(9 AM to 4 PM IST, Monday to Friday; Yahoo prices are about 1-15 minutes "
                                      "delayed). Outside market hours prices don't change, so the page is not "
                                      "reloaded. The scan lists change once a day, after the 4:45 PM scan.")
import market as _market_mod
_refresh_now = auto_refresh and _market_mod.market_open_now()


@st.fragment(run_every=300 if _refresh_now else None)
def _auto_refresh():
    if _refresh_now and _time.time() - st.session_state.get("_last_full_run", 0) >= 290:
        st.rerun(scope="app")


_auto_refresh()

st.sidebar.subheader("Trade sizing")
capital = st.sidebar.number_input("Trading capital (₹)", 10000, 100_000_000, 500_000, 50_000)
risk_pct = st.sidebar.slider("Risk per trade (% of capital)", 0.25, 5.0, 1.0, 0.25) / 100
st.sidebar.link_button("📸 Follow us on Instagram: @ramidiandassociates", "https://instagram.com/ramidiandassociates",
                       width="stretch")
st.sidebar.caption("Data: Yahoo Finance, screener.in, NSE (free; prices may lag a few minutes). "
                   "A screening tool, not investment advice.")

# --------------------------------------------------------------------------- main
def _hero_chart_svg() -> str:
    """Decorative rising market line for the header backdrop (fixed shape, no data)."""
    import math
    pts = []
    for i in range(61):
        x = i / 60 * 1000
        y = 150 - i * 1.55 - 18 * math.sin(i / 4.2) - 9 * math.sin(i / 1.7) + 6 * math.cos(i / 9)
        pts.append((x, y))
    line = " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)
    area = f"0,200 {line} 1000,200"
    bars = "".join(
        f"<rect x='{i * 25 + 4:.0f}' y='{200 - h:.0f}' width='14' height='{h:.0f}' rx='2' "
        f"fill='{'#22c55e' if (i * 7) % 5 > 1 else '#ef4444'}' opacity='0.16'/>"
        for i, h in enumerate([12 + (i * 37 % 29) for i in range(40)]))
    lx, ly = pts[-1]
    return f"""
    <svg class="aasha-svg" viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="ag" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#facc15" stop-opacity="0.35"/>
          <stop offset="1" stop-color="#facc15" stop-opacity="0"/>
        </linearGradient>
        <linearGradient id="lg" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stop-color="#f59e0b" stop-opacity="0.15"/>
          <stop offset="1" stop-color="#fde047"/>
        </linearGradient>
      </defs>
      <g stroke="#334155" stroke-width="1" opacity="0.45">
        <line x1="0" y1="50" x2="1000" y2="50"/><line x1="0" y1="100" x2="1000" y2="100"/>
        <line x1="0" y1="150" x2="1000" y2="150"/>
      </g>
      {bars}
      <polygon points="{area}" fill="url(#ag)" class="aasha-area"/>
      <polyline points="{line}" fill="none" stroke="url(#lg)" stroke-width="3" vector-effect="non-scaling-stroke"
                stroke-linejoin="round" class="aasha-line" pathLength="1"/>
      <circle cx="{lx:.0f}" cy="{ly:.0f}" r="5" fill="#fde047" class="aasha-dot"/>
    </svg>"""


def _hero_chips() -> str:
    try:
        b = json.loads((scanner.RESULTS_DIR / "breadth.json").read_text())
        p200 = b["pct_above_200"]
        mood, cls = (("Healthy", "up") if p200 >= 0.6 else ("Weak", "down") if p200 < 0.4 else ("Mixed", "flat"))
        day = dt.date.fromisoformat(b["date"]).strftime("%d %b %Y")
        td_ = load_today()
        if td_.get("date") == dt.datetime.now(IST).date().isoformat() and td_.get("breadth"):
            tb_ = td_["breadth"]
            tm_, tc_ = {"up": ("Rising", "up"), "down": ("Falling", "down"), "mixed_up": ("Nifty up, most shares down", "flat"),
                        "mixed_down": ("Nifty down, most shares up", "flat")}.get(td_.get("mood"), ("Flat", "flat"))
            when_ = dt.datetime.strptime(td_["updated"], "%Y-%m-%d %H:%M").strftime("%I:%M %p").lstrip("0")
            return (f"<span class='chip {tc_}'>Today · {tm_}</span>"
                    f"<span class='chip up'>▲ {tb_['adv']:,} up today</span>"
                    f"<span class='chip down'>▼ {tb_['dec']:,} down today</span>"
                    f"<span class='chip'>🕒 Live update {when_}</span>"
                    f"<span class='chip muted'>Picks {picks_when_text()}</span>")
        return (f"<span class='chip {cls}'>Market mood · {mood}</span>"
                f"<span class='chip up'>▲ {b['advancers']:,} rose</span>"
                f"<span class='chip down'>▼ {b['decliners']:,} fell</span>"
                f"<span class='chip'>★ {b['new_highs']} new 52-week highs</span>"
                + (f"<span class='chip muted'>Picks {picks_when_text()}</span>" if live_picks() else
                   f"<span class='chip muted'>Scan of {b['stocks']:,} NSE stocks · {day}, after the close</span>"))
    except Exception:
        return "<span class='chip muted'>Momentum · Swing trades · Mutual funds · Derivatives</span>"


THEME_CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
  html, body, .stApp, .stMarkdown, .stMarkdown p, button p, input, textarea, [role="tab"] p, label p,
  [data-testid="stMetricValue"], [data-testid="stCaptionContainer"]
      {font-family:'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif}
  .stApp {background:
      radial-gradient(1200px 500px at 85% -10%, rgba(250,204,21,0.07), transparent 60%),
      radial-gradient(900px 500px at -10% 10%, rgba(56,189,248,0.06), transparent 60%),
      linear-gradient(180deg, #0b1222 0%, #0f172a 40%, #0b1222 100%) fixed}
  [data-testid="stHeader"] {background:rgba(11,18,34,0.6); backdrop-filter:blur(8px)}
  [data-testid="stSidebar"] {background:linear-gradient(180deg,#111a2e 0%,#0b1222 100%);
      border-right:1px solid rgba(250,204,21,0.15)}

  /* hero */
  .aasha-hero {position:relative; overflow:hidden; border-radius:18px; margin:0.2rem 0 0.8rem 0;
      padding:22px 26px 18px 26px; border:1px solid rgba(250,204,21,0.35);
      background:linear-gradient(135deg,#131d33 0%,#0d1527 55%,#2a2108 120%);
      box-shadow:0 10px 40px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.04)}
  .aasha-hero::before {content:""; position:absolute; inset:0; pointer-events:none;
      background:linear-gradient(110deg, transparent 30%, rgba(253,224,71,0.08) 45%, transparent 60%);
      transform:translateX(-100%); animation:aasha-shine 7s ease-in-out 1.2s infinite}
  .aasha-svg {position:absolute; left:0; right:0; bottom:0; width:100%; height:78%; opacity:0.9}
  .aasha-line {stroke-dasharray:1; stroke-dashoffset:1; animation:aasha-draw 2.2s ease-out forwards}
  .aasha-area {opacity:0; animation:aasha-fade 1.2s ease-out 1.4s forwards}
  .aasha-dot {opacity:0; animation:aasha-fade .4s 2s forwards, aasha-pulse 2.4s ease-in-out 2.4s infinite;
      filter:drop-shadow(0 0 6px #fde047); transform-box:fill-box; transform-origin:center}
  .aasha-hero .inner {position:relative; z-index:1}
  .aasha-title {font-size:2.7rem; font-weight:900; line-height:1.05; letter-spacing:-0.5px;
      background:linear-gradient(90deg,#fef08a 0%,#facc15 40%,#f59e0b 100%);
      -webkit-background-clip:text; background-clip:text; color:transparent;
      text-shadow:0 0 30px rgba(250,204,21,0.15)}
  .aasha-sub {font-size:1.02rem; color:#e2e8f0; margin-top:4px; font-weight:600; letter-spacing:0.3px}
  .aasha-sub span {color:#94a3b8; font-weight:500} .aasha-sub i {font-style:normal}
  .aasha-chips {display:flex; flex-wrap:wrap; gap:8px; margin-top:14px}
  .chip {font-size:0.8rem; font-weight:600; padding:5px 11px; border-radius:999px; color:#e2e8f0;
      background:rgba(15,23,42,0.75); border:1px solid #334155; backdrop-filter:blur(4px)}
  .chip.up {color:#4ade80; border-color:rgba(74,222,128,0.4)}
  .chip.down {color:#f87171; border-color:rgba(248,113,113,0.4)}
  .chip.flat {color:#fde047; border-color:rgba(253,224,71,0.45)}
  .chip.muted {color:#94a3b8}
  @keyframes aasha-draw {to {stroke-dashoffset:0}}
  @keyframes aasha-fade {to {opacity:1}}
  @keyframes aasha-pulse {0%,100% {transform:scale(1)} 50% {transform:scale(1.6)}}
  @keyframes aasha-shine {0% {transform:translateX(-100%)} 40%,100% {transform:translateX(100%)}}
  @media (prefers-reduced-motion: reduce) {
      .aasha-line {animation:none; stroke-dashoffset:0} .aasha-area, .aasha-dot {animation:none; opacity:1}
      .aasha-hero::before {animation:none}}

  /* tabs */
  .stTabs [role="tablist"] {gap:4px !important; background:rgba(15,23,42,0.7); padding:5px; border-radius:12px;
      border:1px solid #1e293b; overflow-x:auto}
  .stTabs [role="tab"] {border-radius:9px; padding:6px 14px !important; color:#94a3b8; font-weight:600;
      transition:background .2s, color .2s}
  .stTabs [role="tab"]:hover {color:#fde047; background:rgba(250,204,21,0.06)}
  .stTabs [aria-selected="true"] {color:#0f172a !important;
      background:linear-gradient(135deg,#fde047,#f59e0b) !important; box-shadow:0 4px 14px rgba(245,158,11,0.3)}
  .stTabs [aria-selected="true"] p {color:#0f172a !important; font-weight:700}
  .stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {display:none}

  /* metric cards */
  [data-testid="stMetric"] {background:linear-gradient(160deg,#16213a 0%,#111a2e 100%);
      border:1px solid #23314f; border-radius:14px; padding:12px 14px;
      box-shadow:0 4px 18px rgba(0,0,0,0.25); transition:transform .15s, border-color .15s}
  [data-testid="stMetric"]:hover {transform:translateY(-2px); border-color:rgba(250,204,21,0.45)}
  [data-testid="stMetricLabel"] p {color:#94a3b8; font-weight:600; text-transform:uppercase;
      letter-spacing:0.5px; font-size:0.74rem}
  [data-testid="stMetricValue"] {font-weight:800; color:#f8fafc}
  [data-testid="stMetricDelta"] svg {display:inline}

  /* surfaces */
  [data-testid="stExpander"] details {border-radius:12px; border:1px solid #23314f; background:rgba(17,26,46,0.6)}
  [data-testid="stExpander"] summary:hover {color:#fde047}
  [data-testid="stDataFrame"], [data-testid="stTable"] {border-radius:12px; overflow:hidden;
      border:1px solid #1e293b}
  [data-testid="stPlotlyChart"] {border-radius:14px; overflow:hidden; border:1px solid #1e293b;
      background:rgba(17,26,46,0.5)}
  [data-testid="stAlert"] {border-radius:12px}
  [data-testid="stForm"] {border-radius:14px; border:1px solid #23314f; background:rgba(17,26,46,0.5)}
  .stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button
      {border-radius:10px; font-weight:600; transition:transform .1s, box-shadow .2s}
  .stButton button:hover, [data-testid="stFormSubmitButton"] button:hover
      {transform:translateY(-1px); box-shadow:0 4px 14px rgba(250,204,21,0.2)}
  button[kind="primary"], button[data-testid="stBaseButton-primary"]
      {background:linear-gradient(135deg,#fde047,#f59e0b) !important; color:#0f172a !important; border:0 !important}
  h1, h2, h3 {letter-spacing:-0.3px; font-weight:800}
  h3 {border-left:4px solid #facc15; padding-left:10px}
  hr {border-color:#1e293b}
  ::-webkit-scrollbar {height:8px; width:8px} ::-webkit-scrollbar-thumb {background:#334155; border-radius:8px}

  /* footer */
  .aasha-footer {position:fixed;left:0;right:0;bottom:0;padding:6px 0;text-align:center;
                 font-size:0.85rem;color:#94a3b8;background:rgba(11,18,34,0.92);backdrop-filter:blur(6px);
                 border-top:1px solid rgba(250,204,21,0.18);z-index:999}
  .aasha-footer b {color:#f87171}
  /* pop-ups: the footer must never cover the OK button */
  body:has([role="dialog"]) .aasha-footer {display:none}
  [role="dialog"] {padding-bottom:calc(16px + env(safe-area-inset-bottom))}
  .block-container {padding-bottom:3rem}
</style>
"""

def _flat(html: str) -> str:
    """No indentation or blank lines, so markdown doesn't treat the HTML as a code block."""
    return "".join(l.strip() for l in html.splitlines() if l.strip())


import theme as theme_mod

_N_MAIN_TABS = 18  # 17 tabs + About; the backdrop follows the selected one
st.markdown(
    THEME_CSS + "<style>" + theme_mod.backdrop_css(_N_MAIN_TABS) + theme_mod.cards_css() + theme_mod.EXTRA_CSS
    + "</style>" + _flat(f"""
    <div class="aasha-hero">
      {_hero_chart_svg()}
      {theme_mod.sparkles_html()}
      <div class="inner">
        <div class="aasha-title">Aasha Signals</div>
        <div class="aasha-sub">by Aasha Anna <span><i>· </i>{T("NSE momentum, swing setups, funds and derivatives")}</span></div>
        <div class="aasha-chips">{_hero_chips()}</div>
      </div>
    </div>
    <div class="aasha-footer">{T("Made for Ruhi & Jai Veer").replace("&", "&amp;")} <b>&#10084;</b></div>
    """),
    unsafe_allow_html=True,
)
_ticker_slot = st.empty()


def _brand_host_page():
    """Give the hosted page our name and icon for "Add to Home Screen" (Streamlit's host page shows its own).

    Runs in a tiny same-site frame and edits the top page's <head>; harmless if the browser blocks it."""
    import streamlit.components.v1 as components
    base = "https://ramidiassociates-coder.github.io/momentum-scanner/"
    components.html("""<script>
    (function () {
      var B = "%s";
      function brand(w) {
        try {
          var d = w.document, h = d.head;
          d.title = "Aasha Signals";
          function link(rel, href, extra) {
            var el = d.querySelector('link[rel="' + rel + '"]') || d.createElement("link");
            el.rel = rel; el.href = href; if (extra) for (var k in extra) el.setAttribute(k, extra[k]);
            h.appendChild(el);
          }
          function meta(name, content) {
            var el = d.querySelector('meta[name="' + name + '"]') || d.createElement("meta");
            el.name = name; el.content = content; h.appendChild(el);
          }
          link("apple-touch-icon", B + "apple-touch-icon.png", {sizes: "180x180"});
          d.querySelectorAll('link[rel~="icon"]').forEach(function (e) { e.href = B + "favicon.png"; });
          meta("apple-mobile-web-app-title", "Aasha Signals");
          meta("application-name", "Aasha Signals");
          meta("apple-mobile-web-app-capable", "yes");
          meta("mobile-web-app-capable", "yes");
          meta("theme-color", "#0b1222");
          var man = {name: "Aasha Signals", short_name: "Aasha Signals", display: "standalone",
                     start_url: w.location.origin + "/?mobile=1", scope: w.location.origin + "/",
                     background_color: "#0b1222", theme_color: "#0b1222",
                     icons: [{src: B + "icon-192.png", sizes: "192x192", type: "image/png"},
                             {src: B + "icon-512.png", sizes: "512x512", type: "image/png"}]};
          link("manifest", "data:application/manifest+json," + encodeURIComponent(JSON.stringify(man)));
        } catch (e) {}
      }
      brand(window.parent);
      try { if (window.top !== window.parent) brand(window.top); } catch (e) {}
    })();
    </script>""" % base, height=0)


_brand_host_page()
_mob = st.toggle("📱 Mobile view", value=PHONE, help="Compact layout for phones: short tab names, key columns only, "
                 "smaller charts. Bookmark the page after turning it on to keep it.")
_lang_names = list(i18n.LANGS.values())
_lang_pick = st.segmented_control("Language", _lang_names, default=i18n.LANGS[i18n.LANG], key="lang_pick",
                                  label_visibility="collapsed")
if _lang_pick and _lang_pick != i18n.LANGS[i18n.LANG]:
    import streamlit.components.v1 as _components
    _code = [k for k, v in i18n.LANGS.items() if v == _lang_pick][0]
    st.query_params["lang"] = _code
    _components.html("<script>try{document.cookie='aasha_lang=%s; max-age=31536000; path=/; SameSite=None; Secure'}"
                     "catch(e){}</script>" % _code, height=0)
    i18n.set_lang(_code)
    time.sleep(0.3)  # let the browser keep the choice before the page redraws
    st.rerun()
if _mob != PHONE:
    if _mob:
        st.query_params["mobile"] = "1"
    else:
        st.query_params.pop("mobile", None)
    st.rerun()
if PHONE:
    st.markdown("""<style>
        .block-container {padding:4rem 0.6rem 3.2rem 0.6rem !important}
        .aasha-hero {padding:16px 16px 14px 16px !important; border-radius:16px !important}
        .aasha-title {font-size:2rem !important}
        .aasha-sub {font-size:0.88rem !important}
        .aasha-sub span {display:block; margin-top:2px; font-size:0.78rem} .aasha-sub i {display:none}
        .chip {font-size:0.7rem !important; padding:3px 8px !important}
        .aasha-chips {gap:5px !important; margin-top:10px !important}
        .stTabs [role="tab"] {padding:5px 10px !important}
        .tk {font-size:0.78rem !important; margin:0 14px !important}
        .stApp {background-attachment:scroll !important}
        [data-testid="stMetric"] {padding:8px 10px !important}
        .aasha-footer {font-size:0.72rem;padding:4px 0}
        h1 {font-size:1.45rem !important} h2 {font-size:1.2rem !important} h3 {font-size:1.05rem !important}
        h4 {font-size:0.98rem !important}
        [data-testid="stMetricValue"] {font-size:clamp(0.95rem, 11cqi, 1.25rem) !important}
        [data-testid="stMetricLabel"] p {font-size:0.75rem !important}
        .stTabs [role="tab"] p {font-size:0.85rem}
        [data-testid="stAlert"] {padding:0.5rem 0.7rem}
        /* rows of metrics: two per line instead of one long column */
        [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) {flex-wrap:wrap !important; gap:0.4rem !important}
        [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) > [data-testid="stColumn"]
            {min-width:calc(50% - 0.4rem) !important; flex:1 1 calc(50% - 0.4rem) !important}
    </style>""", unsafe_allow_html=True)
    with st.expander("📲 Put the app on your phone's home screen"):
        st.markdown("**Best:** open **ramidiassociates-coder.github.io/momentum-scanner** and add *that* page: it "
                    "saves with the Aasha Signals name and gold icon.  \n"
                    "**Android (Chrome):** open the app link → tap **⋮** (top-right) → **Add to Home screen** → "
                    "**Add**.  \n**iPhone (Safari):** open the app link → tap **Share** (square with an arrow) → "
                    "**Add to Home Screen** → **Add**.  \nIt then opens like an app from its own icon. If the app was "
                    "asleep it takes about 30 seconds to wake up the first time.")

SHOW_ABOUT = True  # About tab: presents the app as by Aasha Anna
_labels = (["📊 Market", "🕒 Today", "🚀 Picks", "🔁 Swing", "📰 News", "🌍 Economy", "🌳 Long-term", "🔍 Search", "📐 Technical", "⚡ F&O", "🪙 Commodities",
            "💰 Funds", "🆕 IPOs", "🔴 Live", "🏆 Track record", "📘 Guide", "🎯 Paper", "🧮 Tools", "🎓 Learn"]
           if PHONE else
           ["📊 Market", "🕒 Today's market", "🚀 Momentum picks", "🔁 Swing trades", "📰 Company news", "🌍 Market news", "🌳 Long-term ideas", "🔍 Stock search", "📐 Technical analysis",
            "⚡ Derivatives", "🪙 Commodities", "💰 Mutual funds", "🆕 IPOs & GMP", "🔴 Live tracker", "🏆 Track record",
            "📘 How it works", "🎯 Paper trading", "🧮 Tax & money tools", "🎓 Learn corner"])
if "unsubscribe" in st.query_params:
    import hmac as _hmac
    import notify
    _em, _tk = st.query_params.get("unsubscribe", ""), st.query_params.get("t", "")
    _sec = _secret("UNSUB_SECRET")
    if _sec and _em and _hmac.compare_digest(_tk, notify.unsub_token(_em, _sec)):
        try:
            _ok = notify.save_signup(_secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"), "", _em,
                                     action="unsubscribe")
        except Exception:
            _ok = False
        if _ok:
            st.success(f"{_em} is unsubscribed. You won't get the daily e-mail any more.")
        else:
            st.error("Couldn't unsubscribe right now. Please try the link again later.")
    else:
        st.error("This unsubscribe link isn't valid.")

# ---------------------------------------------------------------- sign-in on first open (remembered on the device)
def _user_token(email: str) -> str:
    import base64
    import hmac as _h
    import hashlib as _hl
    e_ = email.strip().lower()
    sig = _h.new(_secret("UNSUB_SECRET").encode(), ("user|" + e_).encode(), _hl.sha256).hexdigest()[:16]
    return base64.urlsafe_b64encode(e_.encode()).decode().rstrip("=") + "." + sig


def _user_from_token(tok: str) -> str | None:
    import base64
    try:
        b64, sig = tok.split(".", 1)
        e_ = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode()
        return e_ if _user_token(e_) == tok else None
    except Exception:
        return None


def _remember_device(tok: str) -> None:
    """Keep the person signed in on this device: browser storage + cookie on the app site, and a note to the
    launcher page (which keeps its own copy, since browsers wall off storage inside another site's frame)."""
    import streamlit.components.v1 as components
    t_ = json.dumps(tok)
    components.html(f"""<script>
      var t = {t_};
      try {{ window.parent.localStorage.setItem("aasha_u", t); }} catch (e) {{}}
      try {{ localStorage.setItem("aasha_u", t); }} catch (e) {{}}
      try {{ document.cookie = "aasha_u=" + encodeURIComponent(t) + "; max-age=31536000; path=/; SameSite=None; Secure"; }} catch (e) {{}}
      try {{ window.top.postMessage({{aasha_u: t}}, "*"); }} catch (e) {{}}
    </script>""", height=0)


def _restore_device() -> None:
    """On the sign-in screen: if this device signed in before, hand the saved sign-in back to the app
    (through a hidden box, since the app can't read browser storage directly)."""
    import streamlit.components.v1 as components
    with st.container(key="restore_box"):
        st.text_input("restore", key="restore_tok", label_visibility="collapsed")
    components.html("""<script>
    (function () {
      var tok = null;
      try { tok = window.parent.localStorage.getItem("aasha_u"); } catch (e) {}
      if (!tok) { try { tok = localStorage.getItem("aasha_u"); } catch (e) {} }
      if (!tok) { var m = (document.cookie || "").match(/(?:^|; )aasha_u=([^;]+)/); if (m) tok = decodeURIComponent(m[1]); }
      if (!tok) return;
      var tries = 0;
      (function fill() {
        var el = null;
        try { el = window.parent.document.querySelector(".st-key-restore_box input"); } catch (e) { return; }
        if (!el) { if (tries++ < 40) setTimeout(fill, 250); return; }
        if (el.value === tok) return;
        var set = Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype, "value").set;
        el.focus(); set.call(el, tok);
        el.dispatchEvent(new window.parent.Event("input", {bubbles: true}));
        el.dispatchEvent(new window.parent.KeyboardEvent("keydown", {key: "Enter", code: "Enter", keyCode: 13, bubbles: true}));
        el.blur();
      })();
    })();
    </script>""", height=0)
    tok_ = st.session_state.get("restore_tok", "")
    em_ = _user_from_token(tok_) if tok_ else None
    if em_:
        st.session_state["user_email"] = em_
        st.rerun()


def _forget_device() -> None:
    import streamlit.components.v1 as components
    components.html("""<script>
      try { window.parent.localStorage.removeItem("aasha_u"); } catch (e) {}
      try { localStorage.removeItem("aasha_u"); } catch (e) {}
      document.cookie = "aasha_u=; max-age=0; path=/; SameSite=None; Secure";
      try { window.top.postMessage({aasha_u: ""}, "*"); } catch (e) {}
      try { var u = new URL(window.top.location.href); u.searchParams.delete("u"); window.top.history.replaceState(null, "", u.toString()); } catch (e) {}
    </script>""", height=0)


GATE_ON = bool(_secret("SUBSCRIBERS_URL") and _secret("UNSUB_SECRET"))
if GATE_ON and not st.session_state.get("user_email") and not st.session_state.get("signed_out"):
    _tok = st.query_params.get("u") or st.context.cookies.get("aasha_u") or ""
    _em = _user_from_token(_tok) if _tok else None
    if _em:
        st.session_state["user_email"] = _em
if GATE_ON and not st.session_state.get("user_email"):
    if st.session_state.get("signed_out"):
        _forget_device()
    else:
        _restore_device()
    st.markdown("### " + T("👋 Welcome to Aasha Signals"))
    st.caption(T("Free for everyone. Tell us who you are once and this device remembers you."))
    with st.form("gate"):
        g_name = st.text_input(T("Your name"), max_chars=60)
        g_email = st.text_input(T("E-mail (required)"))
        g_phone = st.text_input(T("Mobile / WhatsApp number (optional)"), max_chars=15)
        g_daily = st.checkbox(T("Also e-mail me the short daily market update (unsubscribe any time)"))
        st.caption("We use these only to count users and, if you tick the box, send the daily update. "
                   "They are never shared or sold. Aasha Signals is a learning tool, not investment advice.")
        g_go = st.form_submit_button(T("Start using Aasha Signals"), type="primary")
    if g_go:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", g_email.strip()):
            st.error("Please enter a valid e-mail address.")
        elif g_phone.strip() and not re.fullmatch(r"[+\d][\d\s-]{6,14}", g_phone.strip()):
            st.error("Please check the mobile number (digits only), or leave it empty.")
        else:
            import notify
            _url, _key = _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY")
            try:  # the 'register' action needs the updated Apps Script (v2); older ones would subscribe everyone
                import requests
                _v = requests.get(_url, params={"key": _key, "action": "version"}, timeout=20).json().get("v", 1)
                if _v >= 2:
                    notify.save_signup(_url, _key, g_name.strip(), g_email, g_phone.strip(), action="register")
                if g_daily:
                    notify.save_signup(_url, _key, g_name.strip(), g_email, g_phone.strip())
            except Exception:
                pass  # never block the app because the sheet is slow
            st.session_state["user_email"] = g_email.strip().lower()
            st.session_state["user_name"] = g_name.strip()
            st.session_state["_just_signed_in"] = True
            st.session_state.pop("signed_out", None)
            st.rerun()
    st.stop()
st.session_state.pop("_just_signed_in", None)
if GATE_ON and st.session_state.get("user_email"):
    _remember_device(_user_token(st.session_state["user_email"]))  # every run: survives interrupted reruns
    with (st.expander(f"👤 {st.session_state['user_email']}") if PHONE else st.sidebar):
        st.caption(f"Signed in as {st.session_state['user_email']}. This device remembers you.")
        if st.button("Switch account / sign out", key="sign_out"):
            for k_ in ("user_email", "user_name", "pt_pf", "pt_key"):
                st.session_state.pop(k_, None)
            st.session_state["signed_out"] = True
            st.query_params.pop("u", None)
            st.rerun()

_labels = [T(l) for l in _labels]
# ---------------------------------------------------------------- pop-up notice for important news (notices.json)
@st.cache_data(ttl=600, show_spinner=False)
def _auto_notices() -> list[dict]:
    """Automatic notices made by GitHub Actions (results/auto_notices.json): read fresh from GitHub, else local."""
    import requests
    try:
        r = requests.get(SHARED_URL + "auto_notices.json", timeout=10)
        if r.ok:
            return r.json()
    except Exception:
        pass
    try:
        return json.loads((scanner.RESULTS_DIR / "auto_notices.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def _seen_store_key() -> str | None:
    """Per-person record of pop-ups already shown (kept in the private sheet, so it follows them across devices)."""
    em_, salt_ = st.session_state.get("user_email"), _secret("UNSUB_SECRET")
    if not (em_ and salt_ and _secret("SUBSCRIBERS_URL")):
        return None
    import paper as pt_
    return pt_.user_key(em_, "notices-seen", salt_)


def _seen_remote() -> set:
    k_ = _seen_store_key()
    if not k_:
        return set()
    if "_seen_remote" not in st.session_state:
        try:
            import paper as pt_
            d_ = pt_.load(k_, _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY")) or {}
            st.session_state["_seen_remote"] = set(d_.get("seen", []))
        except Exception:
            st.session_state["_seen_remote"] = set()
    return st.session_state["_seen_remote"]


def _mark_seen(nid: str) -> None:
    """Remember a shown pop-up everywhere we can: this visit, this browser, the launcher page and the person."""
    import streamlit.components.v1 as _components
    st.session_state.setdefault("_seen_notices", set()).add(nid)
    local_ = set(filter(None, (st.context.cookies.get("aasha_seen") or "").split(",")))
    local_ |= set(filter(None, st.query_params.get("seen", "").split(",")))
    ids_ = ",".join(sorted(local_ | st.session_state["_seen_notices"])[-20:])
    _components.html("""<script>
      var s = %s;
      try { document.cookie = "aasha_seen=" + s + "; max-age=2592000; path=/; SameSite=None; Secure"; } catch (e) {}
      try { window.parent.localStorage.setItem("aasha_seen", s); } catch (e) {}
      try { window.top.postMessage({aasha_seen: s}, "*"); } catch (e) {}
    </script>""" % json.dumps(ids_), height=0)
    k_ = _seen_store_key()
    if k_:
        try:
            import paper as pt_
            rem_ = _seen_remote() | {nid}
            pt_.save(k_, {"seen": sorted(rem_)[-40:]}, _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"))
            st.session_state["_seen_remote"] = rem_
        except Exception:
            pass


def _active_notice() -> dict | None:
    if st.session_state.get("_seen_notices"):
        return None  # one pop-up per visit at most; the next one waits for the next visit
    items = []
    try:
        items += json.loads((ROOT / "notices.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    items += _auto_notices()
    today = dt.datetime.now(IST).date().isoformat()
    live = [n_ for n_ in sorted(items, key=lambda x: x.get("date", ""), reverse=True)
            if n_.get("id") and n_.get("date", "") <= today <= n_.get("until", n_.get("date", ""))]
    if not live:
        return None
    seen = set(filter(None, (st.context.cookies.get("aasha_seen") or "").split(",")))
    seen |= set(filter(None, st.query_params.get("seen", "").split(",")))  # from the launcher page
    live = [n_ for n_ in live if n_["id"] not in seen]
    if live:
        seen |= _seen_remote()  # only asked when there is something new for this browser
        live = [n_ for n_ in live if n_["id"] not in seen]
    return live[0] if live else None


def _md_html(md: str) -> str:
    """The few markdown bits notices use (bold, italic, bullets, paragraphs) as safe HTML."""
    import html as _h
    out = []
    for block in md.strip().split("\n\n"):
        lines = [l for l in block.splitlines() if l.strip()]
        fmt = lambda s: re.sub(r"\*(.+?)\*", r"<i>\1</i>", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", _h.escape(s)))
        if lines and all(l.lstrip().startswith(("- ", "* ")) for l in lines):
            out.append("<ul>" + "".join(f"<li>{fmt(l.lstrip()[2:])}</li>" for l in lines) + "</ul>")
        else:
            out.append("<p>" + "<br>".join(fmt(l) for l in lines) + "</p>")
    return "".join(out)


_notice = _active_notice()
if _notice:
    _mark_seen(_notice["id"])  # counted as seen once shown, even if closed without OK
    import html as _h
    # a pure-HTML pop-up: "OK, got it" closes it instantly on the phone, without reloading the app
    st.html(f"""
    <style>
      .nt-x {{display:none}}
      .nt-ov {{position:fixed; inset:0; z-index:1000100; background:rgba(2,6,23,0.72); display:flex;
               align-items:center; justify-content:center; padding:14px; backdrop-filter:blur(3px)}}
      .nt-x:checked + .nt-ov {{display:none}}
      .nt-box {{background:#0f172a; border:1px solid rgba(250,204,21,0.45); border-radius:18px; max-width:640px;
                width:100%; max-height:86vh; display:flex; flex-direction:column; box-shadow:0 20px 60px #000;
                font-family:'Source Sans Pro',system-ui,sans-serif; color:#e2e8f0}}
      .nt-body {{overflow-y:auto; padding:20px 22px 6px 22px; -webkit-overflow-scrolling:touch}}
      .nt-body h3 {{margin:0 0 4px 0; font-size:1.25rem; color:#facc15; line-height:1.3;
                    background:none !important; -webkit-text-fill-color:#facc15 !important}}
      .nt-body small {{color:#94a3b8}}
      .nt-body p, .nt-body li {{font-size:0.98rem; line-height:1.55}}
      .nt-ok {{display:block; margin:10px 22px calc(18px + env(safe-area-inset-bottom)) 22px; padding:12px;
               text-align:center; border-radius:12px; cursor:pointer; font-weight:700; font-size:1.02rem;
               color:#0b1222; background:linear-gradient(90deg,#fde047,#facc15,#fb923c); user-select:none;
               -webkit-tap-highlight-color:transparent}}
      body:has(.nt-x:not(:checked)) .aasha-footer {{display:none}}
    </style>
    <input type="checkbox" id="nt-x" class="nt-x">
    <div class="nt-ov">
      <div class="nt-box" role="dialog" aria-label="{_h.escape(_notice['title'])}">
        <div class="nt-body">
          <h3>{_h.escape(_notice['title'])}</h3>
          <small>Aasha Signals update · {_h.escape(str(_notice['date']))}</small>
          {_md_html(_notice['body'])}
        </div>
        <label for="nt-x" class="nt-ok">OK, got it</label>
      </div>
    </div>""")

def _active_swings(today_sw: pd.DataFrame) -> None:
    """Swing setups from earlier days, kept on screen until they reach their target or stop-loss."""
    import track as track_mod
    if not track_mod.LOG.exists():
        return
    log_ = pd.read_csv(track_mod.LOG)
    log_ = log_[log_.kind.astype(str).str.startswith("Swing")]
    today_d = str(today_sw.scan_date.iloc[0]) if "scan_date" in today_sw and len(today_sw) else \
        dt.datetime.now(IST).date().isoformat()
    log_ = log_[log_.date < today_d]
    st.markdown("#### 📌 Still running from earlier days")
    st.caption("Swing setups from earlier scans stay here until the plan closes them: Target 2, the stop-loss, "
               "the stop at your buy price after Target 1, or the last planned holding day. Each one keeps its "
               "original entry, stop-loss and targets.")
    if log_.empty:
        st.caption("None yet: setups from today's scan will appear here from tomorrow until they finish.")
        return
    try:
        recent_ = log_[log_.date >= (dt.date.today() - dt.timedelta(days=45)).isoformat()]  # can still be running
        px_ = signal_prices(tuple(sorted(log_.ticker.unique())), str(log_.date.min()),
                            live=tuple(sorted(recent_.ticker.unique())))
        ev_ = track_mod.evaluate(log_, px_)  # follows the plan: Target 1, stop to cost, planned holding days
        ev_["planned"] = ev_.max_hold
    except Exception as e:
        print("[active swings]", e)
        st.caption("Prices for earlier setups are not available right now.")
        return
    ev_["symbol"] = ev_.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
    ev_["setup"] = ev_.kind.str.replace("Swing: ", "", regex=False)
    ev_["now"] = [float(px_[t].Close.iloc[-1]) if t in px_ else np.nan for t in ev_.ticker]
    buy_ = pd.to_numeric(ev_["fill"], errors="coerce") if "fill" in ev_ else ev_.entry
    ev_["pl"] = 100 * (ev_.now / buy_ - 1)   # blank while waiting for entry: nothing bought yet
    ev_["to_target"] = 100 * (ev_.target / ev_.now - 1)
    ev_["note"] = ev_.status.map({
        "Open": "Running",
        "Open · Target 1 booked": "Running · half booked at Target 1, stop now at your buy price",
        "Target hit": "✅ Target 2 reached",
        "Target 1 hit, rest at cost": "✅ Half booked at Target 1, rest closed at buy price",
        "Target 1 hit, rest on time": "✅ Half booked at Target 1, rest sold on the last planned day",
        "Stop hit": "🛑 Stop-loss hit",
        "Time exit": "⏱ Planned days over: sell at the close",
        "Waiting for entry": "Waiting: buy only if the price trades above the entry",
        "Not triggered": "Not triggered (price never crossed the entry): no trade",
    }).fillna(ev_.status)
    open_ = ev_[ev_.status.isin(track_mod.OPEN)].sort_values("date")
    done_ = ev_[ev_.status.isin(track_mod.CLOSED)].copy()
    if not done_.empty:  # finished in the last few trading days: show once so people can act
        last_day = {t: px_[t].index[-1] for t in done_.ticker if t in px_}
        done_ = done_[[(last_day.get(t) is not None and d_ >= len(px_[t][px_[t].index.date > dt.date.fromisoformat(dd)]) - 3)
                       for t, d_, dd in zip(done_.ticker, done_.days, done_.date)]]
    show_ = pd.concat([open_, done_])
    if show_.empty:
        st.caption("Nothing running from earlier days.")
        return
    cols_ = (["symbol", "entry", "stop", "target", "now", "note"] if PHONE else
             ["symbol", "name", "date", "setup", "entry", "stop", "target", "now", "pl", "to_target", "days", "note"])
    drill_df(show_[[c_ for c_ in cols_ if c_ in show_.columns]], show_.ticker, "swing_active", hide_index=True,
             width="stretch", height=min(460, 38 + 35 * len(show_)), column_config={
                 "symbol": "Symbol", "name": "Company", "date": "Picked on", "setup": "Setup",
                 "entry": st.column_config.NumberColumn("Entry ₹", format="%.2f"),
                 "stop": st.column_config.NumberColumn("Stop-loss ₹", format="%.2f"),
                 "target": st.column_config.NumberColumn("Target ₹", format="%.2f"),
                 "now": st.column_config.NumberColumn("Price now ₹", format="%.2f"),
                 "pl": st.column_config.NumberColumn("Gain / loss", format="%+.1f%%"),
                 "to_target": st.column_config.NumberColumn("To target", format="%+.1f%%"),
                 "days": st.column_config.NumberColumn("Days", format="%.0f"),
                 "note": "Status"})
    st.caption("Running = the plan has not closed the trade yet. Finished trades show here for a few days, "
               "then move to the Track record tab. A trade is closed on its last planned day even if neither "
               "target nor stop was touched: holding longer turns a swing trade into a hope trade.")


@st.cache_data(ttl=900, show_spinner="Checking earlier signals against prices...")
def signal_prices(tickers: tuple[str, ...], start: str, live: tuple[str, ...] = ()) -> dict:
    """Daily prices since the first signal date, for following earlier signals until they finish.

    Fast path: the evening scan saves these prices (results/signal_prices.csv), so nothing is downloaded for
    them. Only stocks missing from that file are downloaded, plus, while the market is open, the last 5 days
    of the `live` stocks (the swing trades still running) so their status is up to date during the day."""
    import market as market_mod
    import track as track_mod
    want = list(dict.fromkeys(list(tickers) + ["^NSEI"]))
    saved = track_mod.load_prices()
    out = {t: saved[t] for t in want if t in saved and not saved[t].empty}
    s0 = (dt.date.fromisoformat(start) - dt.timedelta(days=7)).isoformat()
    first_saved = min((d.index[0] for d in out.values()), default=None)
    if first_saved is not None and first_saved > pd.Timestamp(s0) + pd.Timedelta(days=10):
        out = {}                    # saved file starts too late for these signals: download everything
    missing = [t for t in want if t not in out]
    fresh = [t for t in dict.fromkeys(list(live) + ["^NSEI"]) if t in out] if market_mod.market_open_now() else []
    for group, kw in ((missing, {"start": s0}), (fresh, {"period": "5d"})):
        if not group:
            continue
        raw = _yf_batch(tuple(group), **kw)
        for t in group:
            try:
                d = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
                if d.empty:
                    continue
                out[t] = market_mod.merge_recent(out[t], d) if t in out else d
            except Exception:
                pass
    return out


def _yf_batch(tickers: tuple[str, ...], **kw) -> pd.DataFrame:
    import yfinance as yf
    return yf.download(list(tickers), interval="1d", group_by="ticker", auto_adjust=True, progress=False,
                       threads=True, **kw)


st.session_state["_search_label"] = _labels[7]


def _watch_videos() -> None:
    """Banner 'Watch' button: open the Market tab, where Anna's videos sit at the top."""
    st.session_state["main_tab"] = _labels[0]


def _open_today_tab() -> None:
    st.session_state["main_tab"] = _labels[1]


def market_closed_strip() -> None:
    """At the very top: on Saturdays, Sundays and NSE holidays, say plainly that the market is closed today, which
    other days around it are closed, and when it opens again. On the evening before (e.g. Friday), a one-line note."""
    ms_ = market_status()
    if ms_.get("state") == "closed_day":
        sub_ = (f"{ms_['line']} {ms_.get('since', '')} Today's news, a simple summary and what to expect next are in "
                f"the {_labels[1]} tab.")
        st.markdown(
            "<div style='background:linear-gradient(90deg,#0f766e,#0369a1);border-radius:16px;padding:14px 18px;"
            "color:#fff;margin:4px 0 8px 0'>"
            "<span style='background:#fde68a;color:#111827;font-weight:800;font-size:12px;padding:3px 10px;"
            "border-radius:999px'>MARKET CLOSED TODAY</span>"
            f"<div style='font-weight:800;font-size:{18 if PHONE else 22}px;margin-top:6px'>🏖️ {ms_['title']}</div>"
            f"<div style='font-size:{14 if PHONE else 15}px;opacity:.95;margin-top:4px'>{sub_}</div></div>",
            unsafe_allow_html=True)
        st.button("📰 Today's news and holiday summary", key="closed_strip_btn", on_click=_open_today_tab,
                  width="stretch")
    elif ms_.get("coming_holidays"):
        st.info(f"📅 {ms_['coming_holidays']}")


try:
    market_closed_strip()
except Exception as e:
    print("[closed strip]", repr(e))

try:
    import anna_video as _av
    _av.banner(st, dt.datetime.now(IST), _watch_videos, PHONE)
except Exception as e:
    print("[anna banner]", repr(e))
_tabs = st.tabs(_labels + ([T("👤 About")] if SHOW_ABOUT else []), key="main_tab", on_change="rerun")
(tab_mkt, tab_today, tab_picks, tab_swing, tab_news, tab_macro, tab_lt, tab_detail, tab_ta, tab_fo, tab_comm, tab_mf,
 tab_ipo, tab_live, tab_hist, tab_how, tab_paper, tab_tools, tab_learn) = _tabs[:19]
tab_about = _tabs[19] if SHOW_ABOUT else None

def _tab_open(tab) -> bool:
    """Only the tab on screen runs its code (st.tabs(on_change="rerun") tells us which one). Running all 19 tabs
    on every click made the app slow. If Streamlit can't tell (older version), every tab runs as before."""
    o = getattr(tab, "open", None)
    return True if o is None else bool(o)


STAGE_BOX = {"Uptrend": st.success, "Downtrend": st.error}


# ---------------------------------------------------------------- 🌍 Market news: big-picture events and a verdict
@st.cache_data(ttl=600, show_spinner=False)
def load_market_news(_v: float = 0) -> pd.DataFrame:
    """Big-picture market news with a one-line verdict (results/market_news.csv, built by macro_news.py)."""
    try:
        d_ = pd.read_csv(scanner.RESULTS_DIR / "market_news.csv", dtype=str).fillna("")
        d_["when"] = pd.to_datetime(d_.published, errors="coerce")
        return d_.sort_values("published", ascending=False)
    except Exception as e:
        if not isinstance(e, FileNotFoundError):
            print("[market news]", repr(e))
        return pd.DataFrame()


def _md_safe(s_: str) -> str:
    """Headline text shown as markdown: $ would start a maths formula, * and _ would change the style."""
    return re.sub(r"([$*_`\\[\]])", r"\\\1", str(s_))


def _mn_pick(key: str, opts: dict) -> None:
    sel_ = st.session_state.get(key)
    if sel_ in opts:
        go_stock(opts[sel_])


with tab_macro:
    if _tab_open(tab_macro):
        st.subheader(T("🌍 Market news: what is happening and what it means"))
        st.caption("Big events in India and the world that move Indian shares, each with a one-line verdict. "
                   "Refreshed 3 times a day." if PHONE else
                   "The big events in India and around the world that move Indian shares: RBI and US Fed rate "
                   "decisions, wars and ceasefires, sanctions, tariffs and trade deals, import duties and export bans, "
                   "GST and income tax, the Budget, crude oil, the rupee, inflation, growth, the monsoon and foreign "
                   "investors. Each item has a one-line verdict. Sources: RBI and US Fed (official), Economic Times, "
                   "Mint, Business Standard, BusinessLine, The Hindu. Refreshed before market open, at midday and after "
                   "close.")
        try:
            _mf = scanner.RESULTS_DIR / "market_news.csv"
            mn_ = load_market_news(_mf.stat().st_mtime if _mf.exists() else 0).copy()
            if mn_.empty:
                st.info("No market news yet. It is collected a few times a day; please check back later.")
            else:
                c1_, c2_, c3_, c4_ = st.columns([2, 1, 1, 1])
                q_ = c1_.text_input("Search the news", key="mn_q", placeholder="e.g. RBI, tariff, crude, rupee")
                topics_ = ["All topics"] + sorted(mn_.topic.unique().tolist())
                tp_ = c2_.selectbox("Topic", topics_, key="mn_topic")
                dd_ = c3_.selectbox("Period", [1, 3, 7, 14], index=2, format_func=lambda d_: f"Last {d_} day(s)",
                                    key="mn_days")
                sort_ = c4_.selectbox("Show", ["Biggest news first", "Newest first"], key="mn_sort")
                mn_ = mn_[mn_["when"] >= pd.Timestamp.now() - pd.Timedelta(days=dd_)]
                if tp_ != "All topics":
                    mn_ = mn_[mn_.topic == tp_]
                if q_:
                    mn_ = mn_[(mn_.headline + " " + mn_.title + " " + mn_.topic).str.contains(re.escape(q_), case=False)]
                if "story" not in mn_.columns:  # older file without story numbers: every headline is its own story
                    mn_["story"], mn_["lead"] = range(len(mn_)), "yes"
                more_ = mn_[mn_.lead != "yes"]
                mn_ = mn_[mn_.lead == "yes"].copy()
                if sort_ == "Biggest news first":  # how many papers carried it, official decisions first, then newest
                    mn_["_n"] = (pd.to_numeric(mn_.reports, errors="coerce").fillna(1)
                                 + 50 * mn_.official.eq("yes")) * (1 + (mn_["when"] >= pd.Timestamp.now() - pd.Timedelta(days=2)))
                    mn_ = mn_.sort_values(["_n", "when"], ascending=[False, False])
                pos_, neg_, mix_ = (int((mn_.mood == m_).sum()) for m_ in ("pos", "neg", "mixed"))
                m1_, m2_, m3_ = st.columns(3)
                m1_.metric("🟢 Positive for the market", pos_)
                m2_.metric("🔴 Negative for the market", neg_)
                m3_.metric("🟡 Mixed", mix_)
                if mn_.empty:
                    st.caption("No market news matches these filters.")
                for i_, r_ in enumerate(mn_.head(60).itertuples()):
                    with st.container(border=True):
                        st.markdown(f"**{_md_safe(r_.headline)}**" + (f"  [Open ↗]({r_.link})" if r_.link else ""))
                        meta_ = [r_.topic, r_.published, r_.source]
                        if r_.official == "yes":
                            meta_.append("✅ Official")
                        others_ = more_[more_.story == r_.story]
                        if len(others_):
                            meta_.append(f"{len(others_) + 1} headlines on this")
                        st.caption(" · ".join(m_ for m_ in meta_ if m_))
                        st.markdown(f"**Verdict:** {r_.verdict}")
                        if r_.maybe == "yes":
                            st.caption("⏳ Not final yet: this is a plan, proposal or expectation, so the effect is "
                                       "smaller until it actually happens.")
                        opts_ = {}
                        for icon_, col_ in (("🟢", r_.gain_stocks), ("🔴", r_.lose_stocks), ("👀", r_.watch_stocks)):
                            for s_ in str(col_).split():
                                opts_.setdefault(f"{icon_} {s_}", f"{s_}.NS")
                        if opts_:
                            st.pills("Example stocks (tap to open)", list(opts_), key=f"mn_pick_{i_}",
                                     on_change=_mn_pick, args=(f"mn_pick_{i_}", opts_))
                        if len(others_):
                            with st.expander(f"More headlines on this ({len(others_)})"):
                                st.markdown("\n".join(
                                    f"- {_md_safe(o_.headline)} · {o_.source}" + (f" · [Open ↗]({o_.link})" if o_.link else "")
                                    for o_ in others_.head(15).itertuples()))
                        with st.expander("Why?"):
                            st.markdown(r_.simple)
                            if r_.gain_sectors:
                                st.markdown(f"🟢 **Usually helped:** {r_.gain_sectors}")
                            if r_.lose_sectors:
                                st.markdown(f"🔴 **Usually hurt:** {r_.lose_sectors}")
                            if r_.watch_sectors:
                                st.markdown(f"👀 **Sectors to watch:** {r_.watch_sectors}")
                st.caption("Verdicts show how markets usually react to this kind of news; the real move also depends on "
                           "how much was already expected. Example stocks are well-known names in each sector, for "
                           "learning, not tips. Educational only, not investment advice.")
        except Exception as e:
            print("[market news tab]", repr(e))
            st.warning("Market news can't be shown right now. Please refresh in a minute.")

# ---------------------------------------------------------------- 🕒 Today's market: updated every 15 minutes
def _today_age(td_: dict) -> tuple[str, bool]:
    """('updated 10:45 AM', is_old) in plain words."""
    try:
        up_ = dt.datetime.strptime(td_["updated"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
    except Exception:
        return "", True
    now_ = dt.datetime.now(IST)
    when_ = up_.strftime("%I:%M %p").lstrip("0")
    if up_.date() != now_.date():
        return f"from the last trading day, {up_:%a %d %b} (closing picture at {when_})", True
    mins_ = int((now_ - up_).total_seconds() // 60)
    import market_calendar
    market_open_ = market_calendar.is_trading_day(now_.date()) and (9, 15) <= (now_.hour, now_.minute) <= (15, 30)
    return f"updated today at {when_} IST ({mins_} min ago)", market_open_ and mins_ > 40


def _today_words(td_: dict) -> tuple[str, list[str]]:
    """Headline and summary lines; in the past tense once that trading day is over ('The market fell on Thursday')."""
    import intraday
    day_ = str(td_.get("date", ""))
    over_ = td_.get("status") == "closed" or day_ < dt.datetime.now(IST).date().isoformat()
    head_, lines_ = td_.get("headline", ""), td_.get("summary", [])
    if not over_ or not day_:
        return head_, lines_
    when_ = "today" if day_ == dt.datetime.now(IST).date().isoformat() else f"on {dt.date.fromisoformat(day_):%A}"
    return intraday.past_tense(head_, when_), [intraday.past_tense(l_, when_) for l_ in lines_]


def _pct_md(x_) -> str:
    try:
        x_ = float(x_)
    except Exception:
        return "-"
    return f":{'green' if x_ > 0 else 'red' if x_ < 0 else 'gray'}[{x_:+.2%}]"


def _today_mover(m_: dict, key_: str) -> None:
    with st.container(border=True):
        prev_ = f" · yesterday {m_['prev_pct']:+.1%}" if m_.get("prev_pct") is not None else ""
        st.markdown(f"**{m_['symbol']}** {_pct_md(m_['pct'])} · ₹{m_['price']:,.2f}{prev_}  \n"
                    f"<small>{m_['name']}" + (f" · {m_['group']}" if m_.get("group") else "") + "</small>",
                    unsafe_allow_html=True)
        st.markdown("\n".join(f"- {_md_safe(w_)}" for w_ in m_.get("why", [])))
        links_ = [(n_["title"], n_["link"], n_.get("source", "")) for n_ in m_.get("news", []) if n_.get("link")]
        links_ += [(f_["headline"], f_["link"], f_.get("source", "")) for f_ in m_.get("filings", []) if f_.get("link")]
        if links_:
            st.caption(" · ".join(f"[{_md_safe(t_[:70])}{'…' if len(t_) > 70 else ''} ({s_}) ↗]({l_})"
                                  for t_, l_, s_ in links_[:3]))
        st.button("Open full analysis", key=key_, on_click=go_stock, args=(m_["ticker"],))


def today_banner() -> None:
    """Short 'today so far' box at the top of the Market tab (on weekends and holidays: the closed-day summary)."""
    ms_ = market_status()
    if ms_.get("state") == "closed_day":
        cd_ = load_closed_day()
        lines_ = cd_.get("summary", [])[1:3] if cd_ else []
        st.info(f"🏖️ **{ms_['title']}.** {ms_['line']}" + ("  \n" + " ".join(lines_) if lines_ else "")
                + f"  \nOpen the **{_labels[1]}** tab for today's news day by day and a look ahead to the next "
                  "trading day.")
        return
    td_ = load_today()
    if not td_:
        return
    age_, old_ = _today_age(td_)
    box_ = {"down": st.error, "up": st.success, "mixed_up": st.warning, "mixed_down": st.warning}.get(td_.get("mood"), st.info)
    head_, lines_ = _today_words(td_)
    first_ = " ".join(lines_[:2])
    if "last trading day" in age_:
        box_ = st.info
    box_(f"**{head_}**, {age_}. {first_}  \nOpen the **{_labels[1]}** tab to see which stocks "
         "and sectors are moving and why.")


def _news_item_md(r_: dict, kind: str) -> str:
    """One news line in simple words, with what it may mean and a link."""
    link_ = f" · <a href='{r_['link']}' target='_blank'>Open ↗</a>" if r_.get("link") else ""
    if kind == "company":
        icon_ = {"positive": "🟢", "negative": "🔴"}.get(r_.get("tone"), "📰")
        txt_ = f"- {icon_} **{_md_safe(r_.get('symbol') or r_.get('company', ''))}**: {_md_safe(r_['headline'])}"
        why_ = r_.get("analysis") or r_.get("verdict") or ""
        if why_:
            txt_ += f"  \n  *{_md_safe(why_)}*"
        return txt_ + f"  \n  <small>{r_.get('time', '')} · {r_.get('source', '')}{link_}</small>"
    if kind == "headline":
        return f"- {_md_safe(r_['title'])}  \n  <small>{r_.get('time', '')} · {r_.get('source', '')}{link_}</small>"
    txt_ = f"- **{_md_safe(r_['headline'])}**"
    if r_.get("simple"):
        txt_ += f"  \n  {_md_safe(r_['simple'])}"
    if r_.get("verdict"):
        txt_ += f"  \n  {_md_safe(r_['verdict'])}"
    return txt_ + f"  \n  <small>{r_.get('topic', '')} · {r_.get('time', '')} · {r_.get('source', '')}{link_}</small>"


def render_news_day(dd_: dict, key_: str) -> None:
    """One day's news in four groups: India economy and policy, world, companies, market headlines."""
    mood_box_ = {"pos": st.success, "neg": st.error, "mixed": st.warning}.get(dd_.get("mood"), st.info)
    n_ = sum(len(dd_.get(k_, [])) for k_ in ("india", "world", "company", "headlines"))
    mood_box_(f"**{dd_.get('label', '')}**" + (f" · market closed ({dd_['reason']})" if dd_.get("reason") not in
                                                ("", "trading day", None) else "")
              + f" · {n_} news item{'s' if n_ != 1 else ''}. {dd_.get('mood_line', '')}")
    groups_ = [("🇮🇳 India: economy and policy", "india", "economy"), ("🌍 World events", "world", "economy"),
               ("🏢 Company news", "company", "company"), ("📈 Market headlines", "headlines", "headline")]
    shown_ = [(t_, k_, kind_) for t_, k_, kind_ in groups_ if dd_.get(k_)]
    if not shown_:
        st.caption("No big news for the market on this day.")
        return
    tabs_ = st.tabs([f"{t_} ({len(dd_[k_])})" for t_, k_, _ in shown_])
    for tb_, (t_, k_, kind_) in zip(tabs_, shown_):
        with tb_:
            st.markdown("\n".join(_news_item_md(r_, kind_) for r_ in dd_[k_]), unsafe_allow_html=True)


def closed_day_view(cd_: dict, ms_: dict) -> None:
    """Saturday, Sunday or a holiday: market closed note, simple summary, today's news day by day, look ahead."""
    st.subheader(T("🏖️ Market closed today: what happened and what comes next"))
    st.info(f"**{ms_.get('title', 'Market closed today')}.** {ms_.get('line', '')} {ms_.get('since', '')}")
    if not cd_:
        st.caption("Today's news summary is made a few times a day (7 AM, 10 AM, 1 PM, 4 PM, 7 PM and 10 PM). The "
                   "first one for today will appear soon. Meanwhile, the news below is the newest we have.")
        return
    try:
        up_ = dt.datetime.strptime(cd_["updated"], "%Y-%m-%d %H:%M")
        when_ = ("today" if up_.date().isoformat() == ms_.get("date") else f"{up_:%A}") + \
            f" at {up_:%I:%M %p}".replace(" 0", " ")
    except Exception:
        when_ = ""
    st.markdown("#### 📝 The weekend in simple words" if ms_.get("reason") in ("Saturday", "Sunday") else
                "#### 📝 The holiday in simple words")
    st.markdown("\n".join(f"- {_md_safe(l_)}" for l_ in cd_.get("summary", [])[1:]))
    if when_:
        st.caption(f"Updated {when_} IST. Refreshed a few times a day while the market is closed.")
    im_, wm_ = cd_.get("india_markets", []), cd_.get("world_markets", [])
    if im_:
        cs_ = st.columns(min(len(im_), 2 if PHONE else 4))
        for i_, r_ in enumerate(im_):
            wk_ = f" · week {r_['week']:+.1%}" if r_.get("week") is not None else ""
            cs_[i_ % len(cs_)].metric(f"{r_['name']} (last close)", f"{r_['level']:,.0f}", f"{r_['day']:+.2%}",
                                      help=f"Closing level on the last trading day{wk_}.")
    if wm_:
        st.caption("🌎 World markets at their last close: " +
                   " · ".join(f"{r_['name']} {r_['day']:+.1%}" for r_ in wm_) +
                   ". The US market closes after midnight India time, so its Friday close comes after ours.")
    la_ = cd_.get("look_ahead", [])
    if la_:
        nxt_ = cd_.get("next_trading_day", "")
        nxt_t_ = f" ({dt.date.fromisoformat(nxt_):%A, %d %b})" if nxt_ else ""
        with st.container(border=True):
            st.markdown(f"#### 🔭 Looking ahead to the next trading day{nxt_t_}")
            st.markdown("\n".join(f"- {_md_safe(l_)}" for l_ in la_[:-1]))
            st.caption(la_[-1])
    ld_ = cd_.get("last_day") or {}
    if ld_.get("summary"):
        st.caption("Last trading day's closing picture: " + " ".join(ld_["summary"][:2]))


def _news_day_from_files(day_: dt.date) -> dict:
    """One day's news built from the company and market news files (any day in the last week)."""
    import closed_day as cdm
    import market_calendar as mcal
    india_, world_ = cdm.economy_news(load_market_news(_mtime("market_news.csv")).drop(columns=["when"], errors="ignore"), day_)
    comp_ = cdm.company_news(load_news(_mtime("company_news.csv")).drop(columns=["when"], errors="ignore"), day_)
    mood_, line_ = cdm.news_mood(india_, world_, comp_)
    return {"date": day_.isoformat(), "label": f"{day_:%A}, {day_.day} {day_:%b}",
            "reason": mcal.closed_reason(day_) or "trading day", "mood": mood_, "mood_line": line_,
            "india": india_, "world": world_, "company": comp_, "headlines": []}


def _mtime(name_: str) -> float:
    f_ = scanner.RESULTS_DIR / name_
    return f_.stat().st_mtime if f_.exists() else 0


def day_wise_news() -> None:
    """Pick any of the last 7 days and read that day's news: economy, world, companies."""
    st.markdown("#### 📅 News day by day")
    st.caption("Pick a day to read what happened that day, in simple words. Days the market was closed are marked 🏖️.")
    import market_calendar as mcal
    today_ = dt.datetime.now(IST).date()
    days_ = [today_ - dt.timedelta(days=k_) for k_ in range(7)]
    lab_ = {d_: (("Today" if d_ == today_ else "Yesterday" if d_ == today_ - dt.timedelta(days=1) else f"{d_:%a} {d_.day} {d_:%b}")
                 + (" 🏖️" if mcal.closed_reason(d_) else "")) for d_ in days_}
    pick_ = st.segmented_control("Day", days_, format_func=lambda d_: lab_[d_], default=today_, key="news_day_pick",
                                 label_visibility="collapsed") or today_
    cd_ = load_closed_day()
    from_json_ = next((x_ for x_ in cd_.get("days", []) if x_.get("date") == pick_.isoformat()), None)
    render_news_day(from_json_ or _news_day_from_files(pick_), f"dw_{pick_}")
    st.caption("Each story says, in simple words, what it may mean for shares. This explains the news; it is not a "
               "buy or sell call. Educational only, not investment advice.")


def _day_wise_news_safe() -> None:
    try:
        day_wise_news()
    except Exception as e:
        print("[day-wise news]", repr(e))


with tab_today:
    if _tab_open(tab_today):
        _ms_t = market_status()
        _closed_t = _ms_t.get("state") == "closed_day"
        if _closed_t:
            try:
                closed_day_view(load_closed_day(), _ms_t)
            except Exception as e:
                print("[closed day view]", repr(e))
                st.warning("The holiday summary can't be shown right now. Please refresh in a minute.")
            _day_wise_news_safe()
        _lt_ = _ms_t.get("last_trading_day", "")
        _holder_t = st.expander(f"📊 Last trading day's full market picture ({dt.date.fromisoformat(_lt_):%A, %d %b})"
                                if _lt_ else "📊 Last trading day's full market picture") if _closed_t else st.container()
        with _holder_t:
            st.subheader(T("🕒 Today's market: what is moving and why"))
            td_ = load_today()
            if not td_:
                st.info("Today's market picture is made every 15 minutes while the market is open (9:15 AM to 3:30 PM, "
                        "Monday to Friday). The first one appears about 15 minutes after the market opens.")
            else:
                try:
                    age_, old_ = _today_age(td_)
                    st.caption(f"🕒 {age_[:1].upper() + age_[1:]}. Refreshed every 15 minutes while the market is open. Prices can be "
                               "about 15 minutes behind NSE.")
                    if _today_holder()["running"]:
                        st.caption("🔄 A fresh update is being made right now; refresh the page in a minute to see it.")
                    if old_ and "last trading day" not in age_:
                        st.warning("This update is late. The next one should arrive within a few minutes.")
                    if "last trading day" in age_:
                        st.info("The market has not opened yet today (or it is a holiday), so this is the last trading "
                                "day's picture. Today's first update comes about 15 minutes after 9:15 AM.")
                    box_ = {"down": st.error, "up": st.success, "mixed_up": st.warning, "mixed_down": st.warning}.get(td_.get("mood"), st.info)
                    head_, lines_ = _today_words(td_)
                    box_(f"### {head_}\n" + "\n".join(f"- {_md_safe(l_)}" for l_ in lines_))

                    ix_ = td_.get("indices", [])
                    if ix_:
                        cs_ = st.columns(min(len(ix_), 3 if PHONE else 6))
                        for i_, r_ in enumerate(ix_):
                            cs_[i_ % len(cs_)].metric(r_["name"], f"{r_['level']:,.2f}" if r_["name"] == "India VIX"
                                                      else f"{r_['level']:,.0f}", f"{r_['pct']:+.2%}",
                                                      delta_color="inverse" if r_["name"] == "India VIX" else "normal")
                    br_ = td_.get("breadth", {})
                    if br_.get("total"):
                        tot_ = max(1, br_["adv"] + br_["dec"])
                        st.markdown(f"**Stocks up vs down:** 🟢 {br_['adv']:,} up · 🔴 {br_['dec']:,} down"
                                    f" · out of {br_['total']:,} actively traded stocks")
                        st.progress(br_["adv"] / tot_)

                    st.markdown("#### 🤔 Why is the market moving?")
                    rd_, rn_ = td_.get("reasons_data", []), td_.get("reasons_news", [])
                    if rd_:
                        st.markdown("**What the numbers show**\n" + "\n".join(f"- {_md_safe(x_)}" for x_ in rd_))
                    if rn_:
                        st.markdown("**What today's news reports say**\n" + "\n".join(f"- {_md_safe(x_)}" for x_ in rn_))
                    if not rd_ and not rn_:
                        st.caption("No single big reason stands out yet. On many days the market simply drifts with "
                                   "normal buying and selling.")
                    gl_ = td_.get("global", [])
                    if gl_:
                        st.caption("Global cues: " + " · ".join(f"{g_['name']} {g_['pct']:+.1%}" for g_ in gl_))

                    st.markdown("#### 🏭 Sectors today")
                    sd_, su_ = td_.get("groups_down", []), td_.get("groups_up", [])
                    c1_, c2_ = st.columns(2)
                    with c1_:
                        st.markdown("**🔴 Falling most**")
                        for g_ in sd_[:5]:
                            st.markdown(f"- **{g_['group']}** {_pct_md(g_['pct'])}  \n  <small>{g_['leaders']}</small>",
                                        unsafe_allow_html=True)
                        if not sd_:
                            st.caption("No sector is falling.")
                    with c2_:
                        st.markdown("**🟢 Rising most**")
                        for g_ in su_[:5]:
                            st.markdown(f"- **{g_['group']}** {_pct_md(g_['pct'])}  \n  <small>{g_['leaders']}</small>",
                                        unsafe_allow_html=True)
                        if not su_:
                            st.caption("No sector is rising.")
                    st.caption("A sector's move is the middle (median) move of its stocks, so one big mover can't distort it.")

                    st.markdown("#### 📊 Biggest moves today, and the likely reason")
                    mv1_, mv2_, mv3_ = st.tabs([f"🔴 Falling ({len(td_.get('losers', []))})",
                                                f"🟢 Rising ({len(td_.get('gainers', []))})",
                                                f"💰 Yesterday's winners giving back ({len(td_.get('giveback', []))})"])
                    with mv1_:
                        for j_, m_ in enumerate(td_.get("losers", [])):
                            _today_mover(m_, f"td_l_{j_}")
                        if not td_.get("losers"):
                            st.caption("No big fallers right now.")
                    with mv2_:
                        for j_, m_ in enumerate(td_.get("gainers", [])):
                            _today_mover(m_, f"td_g_{j_}")
                        if not td_.get("gainers"):
                            st.caption("No big risers right now.")
                    with mv3_:
                        gb_ = td_.get("giveback", [])
                        if gb_:
                            st.markdown("These shares jumped 5% or more yesterday and are falling today. This is usually "
                                        "**profit booking**: people who bought on the jump sell to lock in the gain. It "
                                        "does not always mean the news was bad.")
                            st.markdown("\n".join(f"- **{g_['symbol']}**: yesterday {g_['prev_pct']:+.1%}, today "
                                                  f"{_pct_md(g_['pct'])} · {g_['name']}" for g_ in gb_))
                            for j_, m_ in enumerate(td_.get("reversals", [])):
                                _today_mover(m_, f"td_r_{j_}")
                        else:
                            st.caption("None of yesterday's big winners is falling sharply today.")
                    st.caption("Only stocks that trade at least ₹5 Cr a day are listed. Reasons are found from NSE/BSE "
                               "filings, news headlines, the stock's sector, yesterday's move and trading volume. When no "
                               "reason is found we say so instead of guessing.")

                    st.markdown("#### 📰 Today's news")
                    n1_, n2_, n3_ = st.tabs([f"📈 Market headlines ({len(td_.get('market_headlines', []))})",
                                             f"🏢 Company news ({len(td_.get('company_news', []))})",
                                             f"🌍 Economy ({len(td_.get('economy', []))})"])
                    with n1_:
                        for h_ in td_.get("market_headlines", []):
                            st.markdown(f"- {_md_safe(h_['title'])}  \n  <small>{h_['time']} · {h_['source']} · "
                                        f"<a href='{h_['link']}' target='_blank'>Open ↗</a></small>", unsafe_allow_html=True)
                        if not td_.get("market_headlines"):
                            st.caption("No market headlines yet today.")
                    with n2_:
                        icon_ = {"positive": "🟢", "negative": "🔴"}
                        for c_ in td_.get("company_news", []):
                            st.markdown(f"- {icon_.get(c_['tone'], '📰')} **{c_['symbol'] or c_['company']}**: "
                                        f"{_md_safe(c_['headline'])}" + (f"  \n  *{_md_safe(c_['verdict'])}*" if c_.get("verdict") else "")
                                        + f"  \n  <small>{c_['day']} {c_['time']} · {c_['source']}"
                                        + (f" · <a href='{c_['link']}' target='_blank'>Open ↗</a>" if c_.get("link") else "")
                                        + "</small>", unsafe_allow_html=True)
                        if not td_.get("company_news"):
                            st.caption("No important company filings or headlines yet today.")
                    with n3_:
                        for e_ in td_.get("economy", []):
                            st.markdown(f"- **{_md_safe(e_['headline'])}**  \n  {e_['verdict']}  \n  <small>{e_['time']} · "
                                        f"{e_['source']}" + (f" · <a href='{e_['link']}' target='_blank'>Open ↗</a>"
                                                            if e_.get("link") else "") + "</small>", unsafe_allow_html=True)
                        if not td_.get("economy"):
                            st.caption(f"No big economy news yet today. See the {_labels[5]} tab for the last few days.")

                    tl_ = td_.get("timeline", [])
                    if len(tl_) >= 2:
                        st.markdown("#### ⏱️ How the day has gone so far")
                        tdf_ = pd.DataFrame(tl_).set_index("time")
                        tdf_["Nifty 50 (%)"] = tdf_.nifty * 100
                        tdf_["Stocks up (%)"] = 100 * tdf_.adv / (tdf_.adv + tdf_.dec).clip(lower=1)
                        st.line_chart(tdf_[["Nifty 50 (%)"]], height=180)
                        st.caption("Nifty's change from yesterday's close at each update. Stocks up now: "
                                   f"{tdf_['Stocks up (%)'].iloc[-1]:.0f}% (it was {tdf_['Stocks up (%)'].iloc[0]:.0f}% "
                                   f"at {tl_[0]['time']}).")
                    st.caption("Our stock picks (Momentum and Swing tabs) are still made once a day after the close: a "
                               "half-finished day's candle can show a breakout that disappears by 3:30 PM. This tab is for "
                               "understanding the day, not for buy or sell calls. Educational only, not investment advice.")
                except Exception as e:
                    print("[today tab]", repr(e))
                    st.warning("Today's market picture can't be shown right now. Please refresh in a minute.")
        if not _closed_t:
            _day_wise_news_safe()


with tab_mkt:
    if _tab_open(tab_mkt):
        import market as market_mod

        try:
            import anna_video
            _now = dt.datetime.now(IST)
            if anna_video.is_weekend(_now):
                anna_video.show(st, i18n.LANG, _now)
                anna_video.show_class(st, i18n.LANG, _now)
            else:
                anna_video.show_class(st, i18n.LANG, _now)
                anna_video.show(st, i18n.LANG, _now)
        except Exception as e:  # the video section must never stop the page
            print("[anna video]", repr(e))

        with st.expander("🆕 What's new in Aasha Signals"):
            st.markdown(
                "- 📸 **Follow us on Instagram** (@ramidiandassociates) to get every new video in your feed\n"
                "- 📚 **Anna's Class**: Aasha Anna teaches little Aasha and her big brother Jai Veer the stock market "
                "from scratch, one topic per episode\n"
                "- 🎬 **Weekend Market Masala**: every weekend, Aasha Anna explains the week's market with Aasha and "
                "Jai Veer's questions, in English, Telugu-English or Hindi-English\n"
                "- 🕒 **Today's market** (new tab): updated every 15 minutes while the market is open, with which "
                "sectors and stocks are falling or rising and the likely reason for each, plus today's headlines\n"
                "- 🏋️ **Daily practice** (Learn tab): a 2-minute market story with reasons and numbers to quote, a "
                "daily quiz, swing practice on real past charts, a daily Nifty call, and a 30-day streak\n"
                "- 📊 **News verdicts**: results vs last year, order size vs yearly sales, and what each news means\n"
                "- 📰 **Company news**: new tab with important NSE/BSE filings and headlines, 🟢/🔴 news badges on "
                "swing picks, and *news-driven swing setups* (good news confirmed by price and volume)\n"
                "- 🎓 **Learn corner**: 14 short lessons, each with a narrated video and a quick quiz\n"
                "- ⚖️ **Compare 2-3 stocks** side by side (Stock search tab)\n"
                "- 🔔 **Price alerts by e-mail**: on any stock in Stock search; see yours in the Live tab\n"
                "- 📅 **Results & dividends coming up**: below on this tab, and on each stock\n"
                "- 🏆 **Track record**: how every signal actually did afterwards\n"
                "- 🎯 **Paper trading leaderboard** (opt-in, first name only)\n"
                "- 🧮 **Tax & money tools**: capital gains tax, SIP planner, SWP calculator, position size\n"
                "- 🌐 **English / తెలుగు / हिंदी** switch at the top\n"
                "- 🆕 **IPOs**: upcoming IPOs from NSE's official offer documents\n"
                "- 🌳 **Long-term ideas**: quality companies at a fair price\n"
                "- 💧 **SWP calculator** (Tax & money tools) and a new lesson: monthly income from your savings")

        try:
            today_banner()
        except Exception as e:
            print("[today banner]", repr(e))

        @st.cache_data(ttl=240, show_spinner="Loading indices and sectors...")
        def market_data():
            return market_mod.overview()[:2]

        try:
            idx_t, sec_t = market_data()
        except Exception as e:
            idx_t, sec_t = pd.DataFrame(), pd.DataFrame()
            st.warning("Market data is not available right now. Please check again in a few minutes."); print("[market]", e)
        try:
            _tk_rows = [(r["name"], r["level"], r["1D"]) for _, r in pd.concat([idx_t, sec_t]).iterrows()
                        if pd.notna(r.get("level"))]
            if _tk_rows:
                _ticker_slot.markdown(theme_mod.ticker_html(_tk_rows), unsafe_allow_html=True)
        except Exception:
            pass
        if not idx_t.empty:
            cols_ = st.columns(len(idx_t))
            # before the market opens, and on closed days, the change is the last trading day's, not today's
            chg_word_ = "today" if market_status().get("state") in ("open", "after_close") else "last trading day"
            for i, (_, r) in enumerate(idx_t.iterrows()):
                cols_[i].metric(r["name"], f"{r['level']:,.0f}", f"{r['1D']:+.2%} {chg_word_}" if pd.notna(r["1D"]) else None)
                cols_[i].caption(f"**{r['stage']}**: {r['detail']}")
        bfile = scanner.RESULTS_DIR / "breadth.json"
        if bfile.exists():
            b = json.loads(bfile.read_text())
            st.subheader(f"Market breadth ({b.get('stocks', 0):,} stocks, {b.get('date', '')})")
            bc = st.columns(5)
            bc[0].metric("Above 200-day avg", f"{b['pct_above_200']:.0%}")
            bc[1].metric("Above 50-day avg", f"{b['pct_above_50']:.0%}")
            bc[2].metric("Advancing / declining", f"{b['advancers']:,} / {b['decliners']:,}")
            bc[3].metric("New 52W highs", b["new_highs"])
            bc[4].metric("New 52W lows", b["new_lows"])
            mood = ("Healthy: most stocks are in uptrends, momentum setups work best" if b["pct_above_200"] >= 0.6 else
                    "Weak: most stocks are below their 200-day average, be selective and keep stops tight"
                    if b["pct_above_200"] < 0.4 else "Mixed: stick to the strongest sectors and stocks")
            st.info(f"**Market mood:** {mood}")
        if not sec_t.empty:
            st.subheader(T("Sector strength (sorted by 3-month return)"))
            figs = go.Figure(go.Bar(x=sec_t["name"], y=sec_t["3M"] * 100,
                                    marker_color=["#22c55e" if v >= 0 else "#ef4444" for v in sec_t["3M"]]))
            figs.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), yaxis_title="3M return %")
            show_chart(figs)
            st_ = sec_t[["name", "level", "1D", "1W", "1M", "3M", "6M", "1Y", "stage", "detail"]].copy()
            for c_ in ["1D", "1W", "1M", "3M", "6M", "1Y"]:
                st_[c_] = st_[c_] * 100
            st.dataframe(st_, hide_index=True, width="stretch",
                         column_config={c_: st.column_config.NumberColumn(c_, format="%+.1f%%")
                                        for c_ in ["1D", "1W", "1M", "3M", "6M", "1Y"]}
                         | {"level": st.column_config.NumberColumn("Index", format="%,.0f"),
                            "name": "Sector", "stage": "Trend", "detail": "Detail"})

            # ---- stocks inside each sector
            mem_f = scanner.RESULTS_DIR / "sector_members.json"

            @st.cache_data(ttl=24 * 3600, show_spinner="Loading sector members from NSE...")
            def sector_map(_mtime: float) -> dict:
                if mem_f.exists():
                    return json.loads(mem_f.read_text())
                try:
                    return market_mod.sector_members()
                except Exception:
                    return {}

            smap = sector_map(mem_f.stat().st_mtime if mem_f.exists() else 0)
            if smap and LATEST.exists():
                allr = pd.read_csv(LATEST)
                allr["symbol"] = allr.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
                st.subheader("Stocks in each sector (click a sector)")
                st.caption("Strongest first (RS rating = momentum rank vs all NSE stocks, 99 = best). Rating = "
                           "BUY / HOLD / SELL from the 9 chart checks (see the Technical analysis tab). Company check "
                           "is filled for the ~400 strongest stocks.")
                for _, srow in sec_t.iterrows():
                    syms = set(smap.get(srow["name"], []))
                    if not syms:
                        continue
                    sd = allr[allr.symbol.isin(syms)].sort_values("rs_rating", ascending=False)
                    if sd.empty:
                        continue
                    nb = int((sd.get("ta_rating") == "BUY").sum()) if "ta_rating" in sd else 0
                    ns = int((sd.get("ta_rating") == "SELL").sum()) if "ta_rating" in sd else 0
                    lab = (f"{srow['name']} — {srow['3M']:+.1%} in 3 months · {len(sd)} stocks"
                           + (f" · 🟢 {nb} BUY · 🔴 {ns} SELL" if "ta_rating" in sd else ""))
                    with st.expander(lab):
                        cols_s = [c_ for c_ in ["symbol", "name", "price", "chg_1d", "ret_1m", "ret_3m", "rs_rating",
                                                "ta_rating", "qualified", "genuine", "verdict", "turnover_cr"]
                                  if c_ in sd.columns]
                        if PHONE:
                            cols_s = [c_ for c_ in ["symbol", "chg_1d", "ret_3m", "rs_rating", "ta_rating"] if c_ in sd.columns]
                        vs = sd[cols_s].copy()
                        for c_ in ["chg_1d", "ret_1m", "ret_3m"]:
                            if c_ in vs:
                                vs[c_] = vs[c_] * 100
                        if "ta_rating" in vs:
                            vs["ta_rating"] = vs.ta_rating.map(
                                lambda r_: f"{RATING_STYLE.get(r_, (None, ''))[1]} {r_}" if isinstance(r_, str) else "-")
                        drill_df(vs, sd.ticker, f"sec_{srow['name']}", hide_index=True, width="stretch", column_config={
                            "symbol": "Symbol", "name": "Company",
                            "price": st.column_config.NumberColumn("Price", format="₹%,.2f"),
                            "chg_1d": st.column_config.NumberColumn("Today", format="%+.1f%%"),
                            "ret_1m": st.column_config.NumberColumn("1M", format="%+.1f%%"),
                            "ret_3m": st.column_config.NumberColumn("3M", format="%+.1f%%"),
                            "rs_rating": st.column_config.NumberColumn("RS rating", format="%.0f"),
                            "ta_rating": "Rating",
                            "qualified": st.column_config.CheckboxColumn("Momentum pick"),
                            "genuine": "Company check", "verdict": "Fundamentals",
                            "turnover_cr": st.column_config.NumberColumn("₹ Cr/day", format="%,.1f")})
                        missing = len(syms) - len(sd)
                        if missing > 0:
                            st.caption(f"{missing} sector members were not in today's scan (too little price history "
                                       "or not on NSE's equity list).")

        ev_file = scanner.RESULTS_DIR / "events.csv"
        with st.expander("📅 Results & dividends coming up (large companies and today's picks)"):
            evd = pd.read_csv(ev_file) if ev_file.exists() else pd.DataFrame()
            if evd.empty:
                st.caption("The calendar fills in after the next daily scan.")
            else:
                evd["date"] = pd.to_datetime(evd.date)
                evd = evd[evd.date >= pd.Timestamp(dt.date.today())].head(80)
                evd["symbol"] = evd.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
                evd["when"] = evd.date.dt.strftime("%a %d %b")
                drill_df(evd[["when", "symbol", "event"] if PHONE else ["when", "symbol", "name", "event"]], evd.ticker,
                         "events_tbl", hide_index=True, width="stretch",
                         column_config={"when": "Date", "symbol": "Stock", "name": "Company", "event": "Event"})
                st.caption("Dates from company announcements via Yahoo Finance; companies sometimes change them.")

        with st.expander("📧 Get the daily market update by e-mail"):
            email_signup("mkt")

with tab_comm:
    if _tab_open(tab_comm):
        import market as market_mod

        @st.cache_data(ttl=1800, show_spinner="Loading commodities...")
        def commodity_data():
            return market_mod.commodities()

        try:
            com_t, com_d = commodity_data()
        except Exception as e:
            com_t, com_d = pd.DataFrame(), {}
            st.warning("Commodity prices are not available right now. Please check again in a few minutes."); print("[commodities]", e)
        if not com_t.empty:
            st.caption("International futures prices converted to Indian units at today's USD/INR. MCX prices are a "
                       "few % higher because of import duty and GST; use these for direction and trend.")
            ct = com_t.copy()
            for c_ in ["1D", "1W", "1M", "3M", "6M", "1Y"]:
                ct[c_] = ct[c_] * 100
            st.dataframe(ct[["commodity", "price_inr", "unit", "1D", "1W", "1M", "3M", "1Y", "stage", "detail",
                             "swing_setup", "support", "resistance"]], hide_index=True, width="stretch",
                         column_config={c_: st.column_config.NumberColumn(c_, format="%+.1f%%")
                                        for c_ in ["1D", "1W", "1M", "3M", "6M", "1Y"]}
                         | {"price_inr": st.column_config.NumberColumn("Price ₹", format="%,.2f"),
                            "commodity": "Commodity", "unit": "Unit", "stage": "Trend", "detail": "Detail",
                            "swing_setup": "Swing setup today",
                            "support": st.column_config.NumberColumn("Support", format="%,.2f"),
                            "resistance": st.column_config.NumberColumn("Resistance", format="%,.2f")})
            if "plan_t1" in com_t:
                import swing as swing_mod
                st.markdown("#### Swing plan: stop-loss and targets")
                st.info(swing_mod.PLAN_TEXT)
                cp = com_t.copy()
                cp["plan_risk_pct"] = cp.plan_risk_pct * 100
                st.dataframe(cp[["commodity", "unit", "plan_basis", "plan_entry", "plan_stop", "plan_t1", "plan_t2",
                                 "plan_risk_pct"]], hide_index=True, width="stretch", column_config={
                    "commodity": "Commodity", "unit": "Unit", "plan_basis": "Based on",
                    "plan_entry": st.column_config.NumberColumn("Entry ₹", format="%,.2f"),
                    "plan_stop": st.column_config.NumberColumn("Stop-loss ₹", format="%,.2f"),
                    "plan_t1": st.column_config.NumberColumn("Target 1 ₹ (sell half)", format="%,.2f"),
                    "plan_t2": st.column_config.NumberColumn("Target 2 ₹ (sell rest)", format="%,.2f"),
                    "plan_risk_pct": st.column_config.NumberColumn("Risk %", format="%.1f%%")})
                st.caption("Where a tested swing setup fired today its own stop is used. Otherwise the stop is 2× the "
                           "average daily range (ATR) below today's close: these are the levels to use if you buy now, "
                           "not a buy signal. Check the trend column first: buying against a downtrend usually fails.")
            pick_c = st.selectbox("Chart", list(com_d.keys()))
            if pick_c:
                cdf = com_d[pick_c]
                row_c = com_t[com_t.commodity == pick_c].iloc[0]
                STAGE_BOX.get(row_c.stage, st.warning)(f"**{pick_c}: {row_c.stage}** — {row_c.detail}")
                show_chart(price_chart(cdf.iloc[-504:], f"{pick_c} ({row_c.unit})"))

with tab_mf:
    if _tab_open(tab_mf):
        import mf as mf_mod
        st.warning("**Disclaimer:** " + mf_mod.DISCLAIMER)

        @st.cache_data(ttl=6 * 3600, show_spinner="Loading all mutual fund schemes (first time takes a minute)...")
        def mf_table() -> pd.DataFrame:
            f_ = scanner.RESULTS_DIR / "mf_latest.csv"
            if f_.exists():
                t_ = pd.read_csv(f_, dtype={"code": str})
                if (dt.date.today() - dt.date.fromisoformat(str(t_['asof'].iloc[0]))).days <= 4:
                    return mf_mod.rank(t_)  # re-applies the latest category clean-up
            return mf_mod.build(save=True)

        @st.cache_data(ttl=6 * 3600, show_spinner=False)
        def mf_history(code: str):
            return mf_mod.history(code)

        def fund_details(row_f, peers_df):
            """Risk, rolling returns and NAV chart for one fund."""
            meta_f, nav_f = mf_history(str(row_f.code))
            if nav_f.empty:
                st.info("NAV history not available for this scheme.")
            else:
                rs_f = mf_mod.risk_stats(nav_f)
                cat_avg = peers_df[["1Y", "3Y", "5Y"]].mean()
                k_ = st.columns(5)
                for i, lab in enumerate(["1Y", "3Y", "5Y"]):
                    v_ = row_f[lab]
                    k_[i].metric(f"{lab} return", f"{v_:.1%}" if pd.notna(v_) else "-",
                                 f"{v_ - cat_avg[lab]:+.1%} vs category avg" if pd.notna(v_) and pd.notna(cat_avg[lab])
                                 else None)
                k_[3].metric("Volatility (3Y)", f"{rs_f.get('volatility_3y', np.nan):.1%}" if rs_f else "-")
                k_[4].metric("Worst fall", f"{rs_f.get('max_drawdown', np.nan):.1%}" if rs_f else "-",
                             help="Biggest fall from a peak over the fund's whole history (e.g. 2008 for older "
                                  "funds); the best-funds table shows the worst fall of the last 5 years only")
                k2 = st.columns(4)
                k2[0].metric("Sharpe ratio (3Y)", f"{rs_f.get('sharpe_3y', np.nan):.2f}" if rs_f else "-",
                             help="Return above 6.5% per unit of risk; above 1 is good")
                if "roll_3Y_median" in rs_f:
                    k2[1].metric("Rolling 3Y return (median)", f"{rs_f['roll_3Y_median']:.1%}")
                    k2[2].metric("Rolling 3Y worst / best", f"{rs_f['roll_3Y_min']:.1%} / {rs_f['roll_3Y_max']:.1%}")
                    k2[3].metric("3Y periods above 10% a year", f"{rs_f['roll_3Y_pct_above_10']:.0%}")
                fig_f = go.Figure(go.Scatter(x=nav_f.index, y=nav_f.values, line=dict(color="#facc15", width=1.5)))
                fig_f.update_layout(title=f"NAV — {row_f['name']}", height=320, margin=dict(l=10, r=10, t=40, b=10))
                show_chart(fig_f)
                rr_f = mf_mod.rolling_series(nav_f, 3)
                if not rr_f.empty:
                    fig_r = go.Figure(go.Scatter(x=rr_f.index, y=rr_f.values * 100, fill="tozeroy",
                                                 line=dict(color="#22c55e", width=1)))
                    fig_r.update_layout(title="Rolling 3-year return (% a year), every start date", height=280,
                                        margin=dict(l=10, r=10, t=40, b=10))
                    show_chart(fig_r)
                st.caption(f"Category: {meta_f.get('scheme_category', row_f.category)} · Fund house: "
                           f"{meta_f.get('fund_house', row_f.amc)}. Expense ratio isn't in the free AMFI NAV data; "
                           "check the scheme's factsheet.")


        try:
            mft = mf_table()
        except Exception as e:
            mft = pd.DataFrame()
            st.error("Mutual fund data is not available right now. Please check again in a few minutes."); print("[mf]", e)
        if not mft.empty:
            st.caption(f"{len(mft):,} open-ended growth schemes, NAVs as of {mft['asof'].iloc[0]} (source: AMFI). "
                       "Returns above 1 year are yearly (CAGR). Rank = position among funds in the same category and "
                       "plan. Consistency = average percentile rank over 1, 3 and 5 years (100 = best in category).")
            # ---------------- find any fund
            # old scheme names -> today's (SEBI renames); specific ones first. The search tries the typed words
            # and the renamed version, so 'kotak emerging' finds Kotak Midcap (was Emerging Equity)
            OLD_NAMES = {"emerging bluechip": "large mid", "kotak emerging": "kotak mid cap",
                         "standard multicap": "flexi", "equity & debt": "aggressive hybrid",
                         "equity and debt": "aggressive hybrid", "bluechip": "large cap", "emerging equity": "mid cap",
                         "top 100": "large cap", "tax saver": "elss", "long term equity": "elss",
                         "equity hybrid": "aggressive hybrid"}
            with st.container(border=True):
                st.subheader("🔎 Find any fund")
                q_ = st.text_input("Type part of the fund name, e.g. parag flexi, sbi small, hdfc balanced",
                                   key="mf_search")
                if q_.strip():
                    qq = q_.lower()
                    for o_, n_ in OLD_NAMES.items():
                        qq = qq.replace(o_, n_)
                    nm = mft.name.str.lower().str.replace("-", " ")
                    found_ = pd.Series(False, index=mft.index)
                    for variant_ in dict.fromkeys([q_.lower(), qq]):  # as typed, and with old names renamed
                        words = [w for w in re.split(r"\s+", variant_) if w]
                        found_ |= np.logical_and.reduce([nm.str.contains(re.escape(w)) for w in words])
                    hit = mft[found_]
                    if hit.empty:
                        st.warning("No open-ended growth fund matches. Try fewer words (e.g. just 'parag'). Funds "
                                   "renamed recently are listed under their new names (Axis Bluechip is now Axis "
                                   "Large Cap).")
                    else:
                        hs = hit.sort_values(["plan", "5Y"], ascending=[True, False]).copy()
                        hs["rank_txt"] = [f"{int(r_)} of {int(p_)}" if pd.notna(r_) else "-"
                                          for r_, p_ in zip(hs.rank_3Y, hs.peers)]
                        hshow = hs[["name", "category", "plan", "1Y", "3Y", "5Y", "rank_txt", "consistency"]].copy()
                        hshow["category"] = hshow.category.str.replace(r"^.*? - ", "", regex=True)
                        for c_ in ["1Y", "3Y", "5Y"]:
                            hshow[c_] = hshow[c_] * 100
                        if PHONE:
                            hshow = hshow[["name", "3Y", "5Y", "rank_txt"]]
                        st.dataframe(hshow.head(60), hide_index=True, width="stretch", column_config={
                            "name": st.column_config.TextColumn("Scheme", width="large"), "category": "Category",
                            "plan": "Plan", **{c_: st.column_config.NumberColumn(c_, format="%.1f%%")
                                               for c_ in ["1Y", "3Y", "5Y"]},
                            "rank_txt": st.column_config.TextColumn("3Y rank in category"),
                            "consistency": st.column_config.ProgressColumn("Consistency", min_value=0, max_value=100,
                                                                           format="%.0f")})
                        one_ = st.selectbox("Open full details", [""] + hs.name.head(60).tolist(), key="mf_search_pick")
                        if one_:
                            r_one = hs[hs.name == one_].iloc[0]
                            fund_details(r_one, mft[(mft.category == r_one.category) & (mft.plan == r_one.plan)])

            # ---------------- best funds by category
            with st.container(border=True):
                st.subheader("🏆 Best funds by category (long-term, risk-aware)")
                st.markdown("Only funds with **at least 5 years** of history. Each fund is scored against its own "
                            "category on: 5-year return (20%), 3-year return (10%), typical and worst 3-year return "
                            "for anyone who invested on any day in the last 10 years (20% + 15%), worst fall in 5 "
                            "years (15%), volatility (10%) and how often it beat the middle fund of its category "
                            "(10%). This rewards funds that are good *and* steady, not just last year's winners.")
                bf_f = scanner.RESULTS_DIR / "mf_best.csv"
                bf = pd.DataFrame()
                if bf_f.exists():
                    bf = pd.read_csv(bf_f, dtype={"code": str})
                    if bf.empty or (dt.date.today() - dt.date.fromisoformat(str(bf["asof"].iloc[0]))).days > 7:
                        bf = pd.DataFrame()
                if bf.empty and "bf_built" in st.session_state:
                    bf = st.session_state["bf_built"]
                if bf.empty:
                    st.info("This list is built every evening with the daily scan. You can also build it now "
                            "(checks the full history of about 900 funds, takes 3-6 minutes).")
                    if st.button("Build the best-funds list now"):
                        with st.spinner("Checking fund histories..."):
                            bf = mf_mod.best_funds(mft, progress=lambda *_: None)
                        st.session_state["bf_built"] = bf
                if not bf.empty:
                    b1, b2, b3 = st.columns([3, 1, 1])
                    cats_b = [c_[0] for c_ in mf_mod.BEST_CATEGORIES if c_[0] in set(bf.best_category)]
                    cat_b = b1.selectbox("Category", cats_b, index=cats_b.index("Flexi cap") if "Flexi cap" in cats_b else 0,
                                         key="bf_cat")
                    plan_b = b2.radio("Plan", ["Direct", "Regular"], horizontal=True, key="bf_plan",
                                      help="Direct: you invest yourself, lower cost. Regular: through a distributor.")
                    top_n = b3.selectbox("Show", [5, 10, "All"], key="bf_n")
                    bv = bf[(bf.best_category == cat_b) & (bf.plan == plan_b)].sort_values("rank")
                    if top_n != "All":
                        bv = bv.head(int(top_n))
                    bshow = bv[["rank", "name", "score", "ret_5y", "ret_3y", "roll3_median", "roll3_worst",
                                "worst_fall", "volatility", "beat_median", "years"]].copy()
                    for c_ in ["ret_5y", "ret_3y", "roll3_median", "roll3_worst", "worst_fall", "volatility",
                               "beat_median"]:
                        bshow[c_] = bshow[c_] * 100
                    if PHONE:
                        bshow = bshow[["rank", "name", "score", "ret_5y", "worst_fall"]]
                    st.dataframe(bshow, hide_index=True, width="stretch", column_config={
                        "rank": st.column_config.NumberColumn("#", format="%d"),
                        "name": st.column_config.TextColumn("Scheme", width="large"),
                        "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
                        "ret_5y": st.column_config.NumberColumn("5Y", format="%.1f%%"),
                        "ret_3y": st.column_config.NumberColumn("3Y", format="%.1f%%"),
                        "roll3_median": st.column_config.NumberColumn("Typical 3Y", format="%.1f%%",
                                                                      help="Median rolling 3-year return a year"),
                        "roll3_worst": st.column_config.NumberColumn("Worst 3Y", format="%.1f%%",
                                                                     help="Worst rolling 3-year return a year"),
                        "worst_fall": st.column_config.NumberColumn("Worst fall", format="%.1f%%"),
                        "volatility": st.column_config.NumberColumn("Volatility", format="%.1f%%"),
                        "beat_median": st.column_config.NumberColumn("Beat category", format="%.0f%%",
                                                                     help="Share of 1-year periods it beat the middle fund"),
                        "years": st.column_config.NumberColumn("Years", format="%.0f")})
                    n_peers = int(bf[(bf.best_category == cat_b) & (bf.plan == plan_b)].shape[0])
                    st.caption(f"Ranked among {n_peers} {cat_b.lower()} funds ({plan_b}) with 5+ years of history. "
                               "Newer funds are left out on purpose: too little history to judge. Fund size (AUM) and "
                               "expense ratio aren't in the free data; check the factsheet. Past performance does not "
                               "guarantee future returns.")
                    pick_b = st.selectbox("Open full details", [""] + bv.name.tolist(), key="bf_pick")
                    if pick_b:
                        rb_ = mft[mft.name == pick_b]
                        if not rb_.empty:
                            fund_details(rb_.iloc[0], mft[(mft.category == rb_.iloc[0].category)
                                                          & (mft.plan == plan_b)])

            # ---------------- low-risk / steady funds
            with st.container(border=True):
                st.subheader("Low-risk and steady funds (for clients who want less risk)")
                st.markdown("**No mutual fund is risk-free.** These are the steadiest funds in the lower-risk types, "
                            "picked on 3-year return *and* smoothness: smallest worst fall, lowest volatility and the "
                            "best worst-case 1-year return over the last 5 years, with at least 3 years of history. "
                            "Match the group to how long the client can stay invested.")
                lr_plan = st.radio("Plan", ["Regular", "Direct"], horizontal=True, key="lr_plan",
                                   help="Regular plans are what clients buy through a distributor; Direct plans cost less.")
                lr_f = scanner.RESULTS_DIR / "mf_lowrisk.csv"
                lr = pd.DataFrame()
                if lr_f.exists():
                    lr = pd.read_csv(lr_f, dtype={"code": str})
                    if lr.empty or (dt.date.today() - dt.date.fromisoformat(str(lr["asof"].iloc[0]))).days > 7:
                        lr = pd.DataFrame()
                if lr.empty and "lr_built" in st.session_state:
                    lr = st.session_state["lr_built"]
                if lr.empty:
                    st.info("The low-risk list is built each evening with the daily scan. You can also build it now "
                            "(checks about 150 funds' full history, takes 1-3 minutes).")
                    if st.button("Build the low-risk list now"):
                        with st.spinner("Checking fund histories..."):
                            lr = mf_mod.low_risk(mft, progress=lambda *_: None)
                        st.session_state["lr_built"] = lr
                if not lr.empty:
                    lv = lr[lr.plan == lr_plan]
                    for grp_name, gd in lv.groupby("group", sort=True):
                        st.markdown(f"#### {grp_name}")
                        st.caption("Risk: " + str(gd.risk_note.iloc[0]))
                        gshow = gd[["type", "name", "amc", "1Y", "3Y", "5Y", "worst_fall", "worst_1y", "volatility",
                                    "years", "code"]].copy()
                        for c_ in ["1Y", "3Y", "5Y", "worst_fall", "worst_1y", "volatility"]:
                            gshow[c_] = gshow[c_] * 100
                        if PHONE:
                            gshow = gshow[["name", "3Y", "worst_fall", "worst_1y"]]
                        st.dataframe(gshow, hide_index=True, width="stretch", column_config={
                            "type": "Type", "name": st.column_config.TextColumn("Scheme", width="large"),
                            "amc": "Fund house",
                            **{c_: st.column_config.NumberColumn(c_ + " return", format="%.1f%%")
                               for c_ in ["1Y", "3Y", "5Y"]},
                            "worst_fall": st.column_config.NumberColumn("Worst fall (5Y)", format="%.1f%%",
                                                                        help="Biggest drop from a peak in the last 5 years"),
                            "worst_1y": st.column_config.NumberColumn("Worst 1-year return", format="%.1f%%",
                                                                      help="Worst result for anyone who held exactly 1 "
                                                                           "year, any start date in the last 5 years"),
                            "volatility": st.column_config.NumberColumn("Volatility", format="%.1f%%"),
                            "years": st.column_config.NumberColumn("Years of history", format="%.0f"),
                            "code": "AMFI code"})
                    st.caption("Fund size (AUM) and expense ratio aren't in the free AMFI data: check them in the "
                               "factsheet before recommending (prefer bigger funds with lower costs). In liquid, "
                               "overnight and index funds, the higher return mostly reflects a lower expense ratio. "
                               "In India, recommending funds to clients generally needs an AMFI ARN (distributor) or "
                               "SEBI RIA registration.")

            st.subheader("All funds by category")
            cats = sorted(mft.category.dropna().unique())
            default_cat = next((i for i, c_ in enumerate(cats) if "Flexi Cap" in c_), 0)
            m1, m2, m3, m4 = st.columns([3, 1, 1, 1])
            cat = m1.selectbox("Category", cats, index=default_cat)
            plan = m2.radio("Plan", ["Direct", "Regular"], horizontal=True,
                            help="Direct plans have lower expenses; Regular plans pay distributor commission.")
            min_years = m3.selectbox("Min history", ["Any", "3 years", "5 years"], index=1)
            only_top = m4.checkbox("Top quartile on 1, 3 and 5Y", value=False)
            mv = mft[(mft.category == cat) & (mft.plan == plan)].copy()
            if min_years == "3 years":
                mv = mv[mv["3Y"].notna()]
            elif min_years == "5 years":
                mv = mv[mv["5Y"].notna()]
            if only_top:
                mv = mv[mv.top_quartile_all.astype(bool)]
            mv = mv.sort_values(["consistency", "3Y"], ascending=False)
            show_mf = mv[["name", "amc", "nav", "1M", "3M", "6M", "1Y", "3Y", "5Y", "rank_1Y", "rank_3Y", "rank_5Y",
                          "peers", "consistency", "code"]].copy()
            for c_ in ["1M", "3M", "6M", "1Y", "3Y", "5Y"]:
                show_mf[c_] = show_mf[c_] * 100
            mf_view = show_mf[["name", "1Y", "3Y", "5Y", "consistency"]] if PHONE else show_mf
            st.dataframe(mf_view, hide_index=True, width="stretch", height=430, column_config={
                "name": st.column_config.TextColumn("Scheme", width="large"), "amc": "Fund house",
                "nav": st.column_config.NumberColumn("NAV ₹", format="%.2f"),
                **{c_: st.column_config.NumberColumn(c_, format="%.1f%%") for c_ in ["1M", "3M", "6M", "1Y", "3Y", "5Y"]},
                "rank_1Y": st.column_config.NumberColumn("Rank 1Y", format="%.0f"),
                "rank_3Y": st.column_config.NumberColumn("Rank 3Y", format="%.0f"),
                "rank_5Y": st.column_config.NumberColumn("Rank 5Y", format="%.0f"),
                "peers": st.column_config.NumberColumn("Funds in category"),
                "consistency": st.column_config.ProgressColumn("Consistency", min_value=0, max_value=100, format="%.0f"),
                "code": "AMFI code"})
            st.download_button("Download this list (CSV)", show_mf.to_csv(index=False), "mutual_funds.csv")

            st.subheader("Fund details: risk and rolling returns")
            pick_f = st.selectbox("Choose a fund", [""] + mv.name.tolist())
            if pick_f:
                fund_details(mv[mv.name == pick_f].iloc[0], mv)

with tab_ta:
    if _tab_open(tab_ta):
        import technical as ta_mod

        @st.cache_data(ttl=3600, show_spinner=False)
        def ta_options() -> list[str]:
            lst = ROOT / "data" / "nse_equity_list.csv"
            if not lst.exists():
                lst = ROOT / "nse_equity_list.csv"
            if not lst.exists():
                return [""]
            u = pd.read_csv(lst)
            return [""] + sorted(f"{a} — {b}  [{a}.NS]" for a, b in zip(u.symbol, u.name))

        st.subheader(T("Technical analysis, explained simply"))
        st.caption("Pick any stock: you get a BUY / HOLD / SELL rating from 9 transparent chart checks, and each chart "
                   "below comes with a plain-language note on what it shows and what it says today.")
        a1, a2 = st.columns([3, 2])
        pick_ta = a1.selectbox("Type a company name or symbol", ta_options(), key="ta_pick")
        typed_ta = a2.text_input("...or any ticker (e.g. SGMART, 500325.BO)", key="ta_typed")
        tk_ta = norm_ticker(typed_ta) if typed_ta else (re.search(r"\[(.+)\]$", pick_ta).group(1) if pick_ta else None)
        if not tk_ta:
            st.info("Choose a stock to see its charts and rating.")
        else:
            dft = history(tk_ta, "5y")
            if dft.empty or len(dft) < 60:
                st.warning(f"No price data for {tk_ta}.")
            else:
                sym_ta = tk_ta.split(".")[0]
                r_ta = rating_card(dft, sym_ta, expanded=True)
                per_ta = st.radio("Chart period", ["3M", "6M", "1Y", "2Y", "5Y"], index=2, horizontal=True, key="ta_per")
                n_ta = {"3M": 63, "6M": 126, "1Y": 252, "2Y": 504, "5Y": len(dft)}[per_ta]
                xi = ta_mod.indicators(dft).iloc[-n_ta:]
                notes = ta_mod.chart_notes(dft)
                sup_ta, res_ta = ta_mod.support_resistance(dft)
                lay = dict(margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.08))

                st.markdown("#### 1. Price with moving averages, support and resistance")
                f1 = go.Figure()
                f1.add_trace(go.Candlestick(x=xi.index, open=xi.o, high=xi.h, low=xi.l, close=xi.c, name="Price",
                                            increasing_line_color="#16a34a", decreasing_line_color="#dc2626"))
                for col_, lab_, clr_ in [("ema20", "20-day EMA", "#f59e0b"), ("ema50", "50-day EMA", "#3b82f6"),
                                         ("sma200", "200-day average", "#a855f7")]:
                    f1.add_trace(go.Scatter(x=xi.index, y=xi[col_], name=lab_, line=dict(width=1.4, color=clr_)))
                for lv in sup_ta:
                    f1.add_hline(y=lv, line_dash="dot", line_color="#22c55e",
                                 annotation_text=f"support ₹{lv:,.0f}", annotation_position="bottom right")
                for lv in res_ta:
                    f1.add_hline(y=lv, line_dash="dot", line_color="#ef4444",
                                 annotation_text=f"resistance ₹{lv:,.0f}", annotation_position="top right")
                f1.update_layout(height=480, xaxis_rangeslider_visible=False, title=f"{sym_ta} daily", **lay)
                show_chart(f1)
                st.info(notes["price"])
                st.info(notes["sr"])

                st.markdown("#### 2. Volume")
                vclr = np.where(xi.c >= xi.c.shift(), "#16a34a", "#dc2626")
                f2 = go.Figure(go.Bar(x=xi.index, y=xi.v, marker_color=vclr, name="Volume"))
                f2.add_trace(go.Scatter(x=xi.index, y=xi.vol20, name="20-day average", line=dict(color="#facc15")))
                f2.update_layout(height=250, **lay)
                show_chart(f2)
                st.info(notes["volume"])

                st.markdown("#### 3. RSI (14-day)")
                f3 = go.Figure(go.Scatter(x=xi.index, y=xi.rsi14, name="RSI", line=dict(color="#a78bfa")))
                for lv, clr_ in ((70, "#ef4444"), (50, "#94a3b8"), (30, "#22c55e")):
                    f3.add_hline(y=lv, line_dash="dot", line_color=clr_)
                f3.update_layout(height=250, yaxis_range=[0, 100], **lay)
                show_chart(f3)
                st.info(notes["rsi"])

                st.markdown("#### 4. MACD")
                f4 = go.Figure(go.Bar(x=xi.index, y=xi.macd_hist, name="Gap (histogram)",
                                      marker_color=np.where(xi.macd_hist >= 0, "#16a34a", "#dc2626")))
                f4.add_trace(go.Scatter(x=xi.index, y=xi.macd, name="MACD", line=dict(color="#3b82f6")))
                f4.add_trace(go.Scatter(x=xi.index, y=xi.macd_sig, name="Signal", line=dict(color="#f59e0b")))
                f4.update_layout(height=250, **lay)
                show_chart(f4)
                st.info(notes["macd"])

                st.markdown("#### 5. Rating history")
                ser = r_ta.get("series")
                if isinstance(ser, pd.DataFrame):
                    sr_ = ser.iloc[-n_ta:]
                    f5 = go.Figure(go.Scatter(x=sr_.index, y=sr_.score, name="Score", line=dict(color="#facc15")))
                    f5.add_hline(y=ta_mod.BUY_AT, line_dash="dot", line_color="#22c55e", annotation_text="BUY line")
                    f5.add_hline(y=ta_mod.SELL_AT, line_dash="dot", line_color="#ef4444", annotation_text="SELL line")
                    f5.update_layout(height=250, yaxis_range=[-ta_mod.MAX_SCORE - 1, ta_mod.MAX_SCORE + 1], **lay)
                    show_chart(f5)
                    st.info("**What it shows:** the rating score for every past day. Above the green line it was a BUY, "
                            "below the red line a SELL. Look at how the price behaved after past crossings to judge how "
                            "well the rating fits this particular stock.")
                st.caption(ta_mod.DISCLAIMER)

with tab_fo:
    if _tab_open(tab_fo):
        import derivatives as fo_mod
        st.subheader("Options: chain picker and strategy helper")
        st.error(fo_mod.WARNING)
        fo_live = st.toggle("Live refresh every 30 seconds", value=True, key="fo_live",
                            help="Re-fetches the NSE option chain every 30 seconds while this tab is open. "
                                 "For tick-by-tick prices a broker API can be connected (see README).")

        @st.cache_data(ttl=25, show_spinner=False)
        def _fo_chain_ok(sym: str, expiry: str | None = None):
            return fo_mod.get_chain(sym, dict(st.secrets) if hasattr(st, "secrets") and _has_secrets() else {}, expiry)

        @st.cache_data(ttl=300, show_spinner=False)
        def _fo_chain_down(sym: str, _slot: int):  # remembers an NSE refusal for 5 minutes
            try:
                return _fo_chain_ok(sym), None
            except Exception as e:
                return None, f"{type(e).__name__}"

        def fo_chain(sym: str, expiry: str | None = None):
            slot = int(time.time() // 300)
            cached = _fo_chain_down(sym, slot)
            if cached[1]:          # NSE refused within the last 5 minutes: don't hammer it every 30 s
                return cached
            try:
                return _fo_chain_ok(sym, expiry), None
            except Exception as e:
                return None, f"{type(e).__name__}"

        def fo_picker(idx_name: str, nse_sym: str, step: int, lot: int, spot: float, iv_base: float,
                      data_: dict | None):
            """List every call and put in a strike range, with expiry and premium, to pick from."""
            st.markdown("#### Option chain picker: pick a call or put")
            st.caption("Choose an expiry and the strike range you think the index will be in. Every call and put in "
                       "that range is listed with its premium; tap a row to see what buying it costs and where it "
                       "starts to make money.")
            p1, p2 = st.columns([2, 3])
            if data_ and data_.get("expiries"):
                exp_opts = list(data_["expiries"])[:8]
                live_exp = True
            else:
                exp_opts = [d_.strftime("%d-%b-%Y") for d_ in fo_mod.estimated_expiries(nse_sym)]
                live_exp = False
            exp_pick = p1.selectbox("Expiry", exp_opts, key=f"fo_pick_exp_{nse_sym}",
                                    help=None if live_exp else "Estimated from NSE's usual rule (Nifty weekly on Tuesday, "
                                         "others the last Tuesday of the month). Holidays can move it a day earlier.")
            rng = p2.radio("Strike range", list(fo_mod.RANGES), horizontal=True, key="fo_pick_rng")
            lo_in = hi_in = None
            if fo_mod.RANGES[rng] is None:
                atm_ = round(spot / step) * step
                r1, r2 = st.columns(2)
                lo_in = r1.number_input("From strike", 0, None, int(atm_ - 5 * step), step, key=f"fo_pick_lo_{nse_sym}")
                hi_in = r2.number_input("To strike", 0, None, int(atm_ + 5 * step), step, key=f"fo_pick_hi_{nse_sym}")
            lo_k, hi_k = fo_mod.strike_range(spot, step, rng, lo_in, hi_in)
            if (hi_k - lo_k) / step > 80:
                hi_k = lo_k + 80 * step
                st.caption("Range trimmed to 80 strikes.")
            chain_p = None
            if live_exp:
                if exp_pick == data_.get("expiry"):
                    chain_p = data_["chain"]
                else:
                    d2_, _ = fo_chain(nse_sym, exp_pick)
                    chain_p = d2_["chain"] if d2_ else None
            exp_d = fo_mod.parse_expiry(exp_pick)
            days_p = max((exp_d - dt.date.today()).days, 0.5) if exp_d else 7
            tabs_p = st.tabs(["📈 Calls (CE): profit if the index rises", "📉 Puts (PE): profit if the index falls"])
            for tab_, kind_ in zip(tabs_p, ["CE", "PE"]):
                with tab_:
                    ol = fo_mod.option_list(kind_, spot, lo_k, hi_k, step, days_p, iv_base, lot, chain_p)
                    if ol.empty:
                        st.info("No strikes in that range.")
                        continue
                    ol["expiry"] = exp_pick
                    ol["move_needed"] *= 100
                    cols_p = ["option", "expiry", "moneyness", "premium", "lot_cost", "breakeven", "move_needed",
                              "oi", "chg_oi", "iv"]
                    if PHONE:
                        cols_p = ["option", "premium", "lot_cost", "breakeven", "moneyness"]
                    ev = st.dataframe(ol[cols_p], hide_index=True, width="stretch", on_select="rerun",
                                      selection_mode="single-row", key=f"fo_pick_tbl_{nse_sym}_{kind_}",
                                      height=min(560, 38 + 35 * len(ol)), column_config={
                        "option": "Option", "expiry": "Expiry",
                        "moneyness": st.column_config.TextColumn("Type", help="ITM = in the money, ATM = nearest the "
                                                                 "index, OTM = out of the money (cheaper, needs a bigger move)"),
                        "premium": st.column_config.NumberColumn("Premium ₹", format="%,.2f"),
                        "lot_cost": st.column_config.NumberColumn(f"Cost of 1 lot ₹ ({lot})", format="%,.0f"),
                        "breakeven": st.column_config.NumberColumn("Breakeven at expiry", format="%,.0f"),
                        "move_needed": st.column_config.NumberColumn("Move to breakeven", format="%.1f%%"),
                        "oi": st.column_config.NumberColumn("Open interest", format="%,.0f"),
                        "chg_oi": st.column_config.NumberColumn("OI change", format="%+,.0f"),
                        "iv": st.column_config.NumberColumn("IV %", format="%.1f")})
                    st.caption(("Live last-traded premiums from NSE." if ol.live.any() else
                                "Premiums are *estimates* from India VIX (NSE's live chain isn't reachable): check real "
                                "prices with your broker.") + " OI = open interest (contracts still open).")
                    sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
                    if sel:
                        r_ = ol.iloc[sel[0]]
                        leg_ = [{"side": 1, "kind": kind_, "strike": float(r_.strike), "premium": float(r_.premium)}]
                        lots_p = st.number_input("Lots", 1, 50, 1, key=f"fo_pick_lots_{nse_sym}_{kind_}")
                        q_ = lot * lots_p
                        sm_ = fo_mod.summary(leg_, spot, q_)
                        k_ = st.columns(4)
                        k_[0].metric("You pay", f"₹{r_.premium * q_:,.0f}")
                        k_[1].metric("Max loss", f"₹{r_.premium * q_:,.0f}", help="All of the premium, if it expires worthless")
                        k_[2].metric("Max profit", "Unlimited" if kind_ == "CE" else f"₹{(r_.strike - r_.premium) * q_:,.0f}")
                        k_[3].metric("Breakeven", f"{r_.breakeven:,.0f}")
                        side_ = "above" if kind_ == "CE" else "below"
                        st.info(f"**BUY {r_.option} ({exp_pick})** at ₹{r_.premium:,.2f} × {q_} units = "
                                f"₹{r_.premium * q_:,.0f}. At expiry it makes money only if {idx_name} is {side_} "
                                f"**{r_.breakeven:,.0f}** ({r_.move_needed:.1f}% from {spot:,.0f}). Each 100 points "
                                f"{side_} the breakeven is about ₹{100 * q_:,.0f}. Before expiry the premium also falls "
                                f"with time (time decay), so many traders exit early: e.g. at +50% on the premium, or "
                                f"cut at −30%.")
                        msk_ = (sm_["prices"] >= spot * 0.94) & (sm_["prices"] <= spot * 1.06)
                        px_, pl_ = sm_["prices"][msk_], sm_["pl"][msk_] * q_
                        fig_ = go.Figure()
                        fig_.add_trace(go.Scatter(x=px_, y=np.where(pl_ >= 0, pl_, np.nan), fill="tozeroy",
                                                  name="Profit", line=dict(color="#22c55e")))
                        fig_.add_trace(go.Scatter(x=px_, y=np.where(pl_ < 0, pl_, np.nan), fill="tozeroy",
                                                  name="Loss", line=dict(color="#ef4444")))
                        fig_.add_vline(x=spot, line_dash="dot", line_color="#facc15", annotation_text="today")
                        fig_.update_layout(height=280, title=f"{r_.option}: profit / loss at expiry",
                                           xaxis_title=f"{idx_name} at expiry", yaxis_title="₹",
                                           margin=dict(l=10, r=10, t=40, b=10))
                        show_chart(fig_)
                    else:
                        st.caption("Tap a row to see the cost, breakeven and payoff.")

        @st.fragment(run_every=30 if fo_live else None)
        def fo_panel():
            f1, f2 = st.columns([2, 3])
            idx_name = f1.selectbox("Index", list(fo_mod.INDEXES), key="fo_idx")
            nse_sym, yf_sym, step, lot_default = fo_mod.INDEXES[idx_name]

            data_, err_ = fo_chain(nse_sym)
            st.caption(f"Last updated {dt.datetime.now(IST):%d %b %Y, %I:%M:%S %p} IST"
                       + (" · refreshes every 30 seconds" if fo_live else ""))
            idx_hist = history(yf_sym, "10y")
            vix_hist = history("^INDIAVIX", "10y")
            vix_now = float(vix_hist.Close.iloc[-1]) if not vix_hist.empty else np.nan
            if data_:
                chain, spot, expiry, stats_ = data_["chain"], data_["spot"], data_["expiry"], None
                stats_ = fo_mod.chain_stats(chain, spot)
                src = f"Live option chain from NSE, expiry {expiry}"
            else:
                chain, stats_ = None, None
                spot = float(idx_hist.Close.iloc[-1]) if not idx_hist.empty else np.nan
                expiry = None
                src = ("NSE's option chain couldn't be reached from here (NSE often blocks cloud servers). Showing the "
                       "index level from Yahoo and *estimated* premiums from India VIX. Check real prices with your broker.")
            st.caption(src)
            if pd.isna(spot):
                st.warning("Index price not available right now.")
            else:
                iv_use = (stats_["atm_iv"] / 100 if stats_ and pd.notna(stats_["atm_iv"]) else
                          (vix_now / 100 if pd.notna(vix_now) else 0.14))
                if not (stats_ and pd.notna(stats_["atm_iv"])):
                    iv_use *= fo_mod.IV_FACTOR.get(nse_sym, 1.0)  # VIX is Nifty-based; other indexes run hotter
                m = st.columns(5)
                m[0].metric(idx_name, f"{spot:,.0f}")
                m[1].metric("India VIX", f"{vix_now:.1f}" if pd.notna(vix_now) else "-")
                m[2].metric("Put-call ratio (OI)", f"{stats_['pcr']:.2f}" if stats_ else "-",
                            help="Put open interest ÷ call open interest. Above 1: more puts written (traders see support).")
                m[3].metric("Max pain", f"{stats_['max_pain']:,.0f}" if stats_ else "-",
                            help="Expiry level at which option buyers as a group lose the most. Not a forecast.")
                m[4].metric("ATM implied volatility", f"{iv_use:.1%}")
                if stats_:
                    st.markdown(f"**Biggest call OI (resistance):** {', '.join(f'{k:,.0f}' for k in stats_['resistance'])}  \n"
                                f"**Biggest put OI (support):** {', '.join(f'{k:,.0f}' for k in stats_['support'])}")
                    near = chain[(chain.strike >= spot * 0.95) & (chain.strike <= spot * 1.05)]
                    fig_oi = go.Figure()
                    fig_oi.add_trace(go.Bar(x=near.strike, y=near.ce_oi, name="Call OI", marker_color="#ef4444"))
                    fig_oi.add_trace(go.Bar(x=near.strike, y=near.pe_oi, name="Put OI", marker_color="#22c55e"))
                    fig_oi.add_vline(x=spot, line_dash="dot", line_color="#facc15")
                    fig_oi.update_layout(barmode="group", height=300, title="Open interest by strike (±5%)",
                                         margin=dict(l=10, r=10, t=40, b=10))
                    show_chart(fig_oi)

                fo_picker(idx_name, nse_sym, step, int(st.session_state.get(f"fo_lot_{nse_sym}", lot_default)),
                          spot, iv_use, data_)
                st.divider()

                # ---- view and strategy
                if len(idx_hist) >= 50:
                    sug, why = fo_mod.suggest_view(idx_hist, vix_now, stats_["pcr"] if stats_ else None)
                else:
                    sug, why = "Range-bound (expect little movement)", ["index history not available"]
                st.markdown("#### 1. Your view")
                st.caption("Suggested from today's chart, VIX and PCR: " + "; ".join(why) + ". This describes the market "
                           "now; it is not a forecast. Change it to your own view.")
                views = list(fo_mod.VIEWS)
                view = st.radio("View", views, index=views.index(sug), key="fo_view")
                strat = fo_mod.VIEWS[view]
                if expiry:
                    try:
                        days_left = max((dt.datetime.strptime(expiry, "%d-%b-%Y").date() - dt.date.today()).days, 1)
                    except Exception:
                        days_left = 7
                else:   # next expiry: Nifty weekly (Tuesday), Bank Nifty monthly (last Tuesday)
                    today_ = dt.date.today()
                    later_ = [e_ for e_ in fo_mod.estimated_expiries(nse_sym, today_) if e_ > today_]
                    days_left = (later_[0] - today_).days
                g1, g2, g3 = st.columns(3)
                days_left = g1.number_input("Days to expiry", 1, 90, int(days_left), key="fo_days")
                lot = g2.number_input("Lot size", 1, 500, lot_default, key=f"fo_lot_{nse_sym}",
                                      help="Units per lot. NSE revises lot sizes from time to time; confirm with your broker.")
                lots = g3.number_input("Lots", 1, 50, 1, key="fo_lots")
                width = st.slider("Spread width (strikes)", 1, 10, 4, key="fo_width",
                                  help=f"Distance between bought and sold strikes, in steps of {step} points")
                legs = fo_mod.build_strategy(strat, spot, step, days_left, iv_use, chain, width)
                sm = fo_mod.summary(legs, spot, lot * lots)
                st.markdown(f"#### 2. Strategy: {strat}")
                st.info(fo_mod.STRATEGY_TEXT[strat])
                lt = pd.DataFrame([{"Action": "BUY" if l_["side"] > 0 else "SELL", "Option": f"{l_['strike']:,.0f} {l_['kind']}",
                                    "Premium ₹": l_["premium"]} for l_ in legs])
                st.dataframe(lt, hide_index=True, width="stretch")
                k = st.columns(4)
                net_ = sm["net_premium"] * lot * lots
                k[0].metric("You pay" if net_ < 0 else "You receive", f"₹{abs(net_):,.0f}")
                k[1].metric("Max profit", "Unlimited" if sm["max_profit"] is None else f"₹{sm['max_profit']:,.0f}")
                k[2].metric("Max loss", f"₹{abs(sm['max_loss']):,.0f}")
                k[3].metric("Breakeven", " / ".join(f"{b:,.0f}" for b in sm["breakevens"]) or "-")
                lo_, hi_ = spot * 0.9, spot * 1.1
                msk = (sm["prices"] >= lo_) & (sm["prices"] <= hi_)
                pxs, pls = sm["prices"][msk], sm["pl"][msk] * lot * lots
                fig_p = go.Figure()
                fig_p.add_trace(go.Scatter(x=pxs, y=np.where(pls >= 0, pls, np.nan), fill="tozeroy", name="Profit",
                                           line=dict(color="#22c55e")))
                fig_p.add_trace(go.Scatter(x=pxs, y=np.where(pls < 0, pls, np.nan), fill="tozeroy", name="Loss",
                                           line=dict(color="#ef4444")))
                fig_p.add_vline(x=spot, line_dash="dot", line_color="#facc15", annotation_text="today")
                fig_p.update_layout(height=320, title=f"Profit / loss at expiry ({lots} lot{'s' if lots > 1 else ''})",
                                    xaxis_title=f"{idx_name} at expiry", yaxis_title="₹",
                                    margin=dict(l=10, r=10, t=40, b=10))
                show_chart(fig_p)
                st.caption("Payoff at expiry, before brokerage, STT and taxes. Premiums are "
                           + ("live last-traded prices from NSE." if chain is not None else "estimates, not live prices.")
                           + " Selling options needs margin (ask your broker); you can exit before expiry at market prices.")

                # ---- history check
                if not idx_hist.empty and not vix_hist.empty and idx_name == "Nifty 50":
                    with st.expander("History check: how often did Nifty stay inside the range VIX expected?"):
                        hs_ = fo_mod.expected_move_stats(idx_hist, vix_hist, days=5)
                        st.markdown(f"Since {hs_['from']}, over {hs_['n']:,} five-trading-day periods (one starting every day, so they overlap): Nifty ended inside the "
                                    f"±1 standard-deviation range implied by India VIX **{hs_['inside_1sd']:.0%}** of the "
                                    f"time, and inside half that range {hs_['inside_half_sd']:.0%} of the time. The average "
                                    f"expected move was {hs_['avg_implied']:.1%} and the average actual move "
                                    f"{hs_['avg_actual']:.1%}.")
                        st.caption("Range strategies win often but lose big when the index breaks out, so a high win rate "
                                   "alone doesn't mean profit. This is a fact about the past, not an edge or a forecast.")

        fo_panel()

with tab_how:
    if _tab_open(tab_how):
        st.subheader(T("How Aasha Signals picks stocks"))
        st.markdown("""
**The idea in one line:** buy strong stocks that are already going up, in a healthy trend, that big money is
trading, and cut losers quickly. This is how many momentum investors work (William O'Neil, Mark Minervini).

#### 1. Momentum picks (for weeks to months)
Every weekday at 4:45 PM the app checks **every NSE stock** (about 2,200 with enough history).

**Step 1: How strong is it? (RS rating, 1-99)**
- Momentum = 40% × 3-month return + 20% × 6-month + 20% × 9-month + 20% × 12-month.
  Recent months count double, so stocks that are speeding up rank higher.
- Every stock is then ranked against all others: **RS 99 = stronger than 99% of NSE stocks.**
- A pick needs **RS 70 or more** (top 30%).

**Step 2: Is the trend healthy? (8 trend checks, need 6)**
1. Price above its 150-day and 200-day averages
2. 150-day average above the 200-day
3. 200-day average rising for a month
4. 50-day average above the 150-day
5. Price above the 50-day average
6. At least 30% above its 52-week low
7. Within 25% of its 52-week high
8. RS rating 70 or more

**Step 3: Can you actually trade it?** Price ₹1 or more and **₹0.5 crore or more traded a day** (avoids traps
you can't sell).

**Step 4: Ranking (Score 0-100)** = 35% RS rating + 25% trend checks + 15% closeness to the 52-week high +
10% volume pick-up (20-day vs 100-day) + 10% trend strength (ADX) + 5% share of up months.

**Signals** add colour: 52-week breakout, volume surge (2× normal on an up day), all 8 trend checks
("Stage-2 trend"), doubled in a year ("Multibagger pace"), up 5%+ this week ("Strong week"), and a warning
when a stock is more than 25% above its 50-day average ("Extended": better to wait for a pullback).

**Then the safety layer** (for the ~400 strongest): fundamentals (9 strict checks: ROE, ROCE, debt, growth,
promoter holding...), company red flags (pledging, NSE surveillance lists, cash flow vs profit), mutual fund
holding and bulk/block deals.

#### 2. Swing trades (for days to a few weeks)
A swing setup fires only on the day a tested pattern appears **and** all filters pass:
- **Market filters:** Nifty 50 above its 50-day average **and** at least half of liquid NSE stocks above their own
  50-day average. When most stocks are falling, breakouts fail far more often, so the app shows no trades.
- **Stock filters:** RS 90 or more (the strongest 10%), ₹5 crore or more traded a day, and calm enough for a sensible stop-loss
  (average daily range at most 3% of the price). Jumpy stocks hit any stop on noise alone: in a 6-year test this
  filter cut stop-outs more than anything else. Companies flagged High risk go to the watchlist.
- **Entry:** a buy-stop just above the signal day's high. You only buy if the next day confirms the move.
- **Stop-loss:** 3× the stock's average daily range below entry. **Targets:** Target 1 at 2× the risk (sell half,
  move the stop to your buy price), Target 2 at 3× the risk.
- **Momentum burst:** up 4%+ on 2× normal volume, closing near the day's high, above the 50-day average.
  Hold up to 15 days.
- **Base breakout:** closes above a tight 20-day range (15% wide or less) on 1.5× volume. Hold up to 25 days.
- **RSI bullish divergence** (your checklist, experimental): price makes a lower low while RSI makes a higher
  low, confirmed by a breakout on 1.5× volume. Hold up to 20 days.

Each setup gives entry, stop-loss, target, quantity for your capital and risk, and an exit-by date. The win
rates shown are from a 2-year test on all liquid NSE stocks, after costs.

#### 3. What we look at first, as an investor
1. **Market:** is the Nifty in an uptrend and are most stocks above their 200-day average? (Market tab)
2. **Strength:** RS rating and trend checks (Momentum picks)
3. **Quality:** fundamentals and red flags. Strong momentum + clean company is the sweet spot.
4. **Entry:** wait for a swing setup or a breakout instead of buying a stretched stock.
5. **Exit:** always a stop-loss; momentum stocks fall fast when the trend breaks.
""")
        mb = scanner.RESULTS_DIR / "momentum_backtest.csv"
        if mb.exists():
            st.markdown("#### Does it work? Back-test of the momentum picks")
            mbt = pd.read_csv(mb)
            for c_ in ["total_return", "cagr", "avg_month", "pct_months_up", "pct_months_beat_nifty", "worst_month",
                       "max_drawdown"]:
                mbt[c_] = mbt[c_] * 100
            st.dataframe(mbt, hide_index=True, width="stretch", column_config={
                "portfolio": "Portfolio", "months": "Months",
                "total_return": st.column_config.NumberColumn("Total", format="%+.0f%%"),
                "cagr": st.column_config.NumberColumn("Per year", format="%+.1f%%"),
                "avg_month": st.column_config.NumberColumn("Avg month", format="%+.1f%%"),
                "pct_months_up": st.column_config.NumberColumn("Months up", format="%.0f%%"),
                "pct_months_beat_nifty": st.column_config.NumberColumn("Beat Nifty", format="%.0f%%"),
                "worst_month": st.column_config.NumberColumn("Worst month", format="%+.1f%%"),
                "max_drawdown": st.column_config.NumberColumn("Worst fall", format="%+.1f%%")})
            st.caption("Each month-end the scanner's rules were applied using only data known on that day; the stocks "
                       "were held one month, equal weight, after 0.5% costs on the part that changed. Today's stock list "
                       "has no delisted companies, which flatters stock portfolios a little. Past results don't "
                       "guarantee future returns.")
            _top = mbt[mbt.portfolio == "Top 20 picks"]
            if len(_top):
                _t = _top.iloc[0]
                st.caption(f"**Read this with care:** the test covers only {int(_t.months)} months, which is short. The "
                           f"Top 20 picks beat the Nifty in {_t.pct_months_beat_nifty:.0f}% of months, so expect many "
                           f"months of trailing the index, and a worst fall of {_t.max_drawdown:.0f}% along the way.")
        st.caption("A screening tool, not investment advice.")

        st.markdown("#### Today's update (copy & forward)")
        st.caption("The same note the e-mail sends: market picture and counts only, no stock names. Press and hold "
                   "(or select all) to copy, then paste into WhatsApp.")
        try:
            import notify
            _note = _daily_note(_secret("APP_URL") or "")
            st.text_area("Today's update", _note, height=260, key="daily_note", label_visibility="collapsed")
        except Exception as e:
            st.info("Today's note isn't ready yet. It appears after the evening scan."); print("[note]", e)
        with st.expander("📧 Get it by e-mail every weekday"):
            email_signup("guide")

ABOUT_TEXT = """
<div style="padding:16px 18px;border-radius:14px;border:1px solid #475569;background:#0f172a;margin-bottom:12px">
  <div style="font-size:1.5rem;font-weight:800;color:#facc15">🧔🏽 Aasha Anna</div>
  <div style="font-size:1rem;color:#e2e8f0;font-weight:600;margin-top:2px">Your friendly guide to the Indian stock market</div>
  <div style="font-size:0.95rem;color:#cbd5e1;margin-top:2px">Explaining the market in simple, everyday words</div>
</div>

**What Aasha Anna does here**
- Explains what happened in the market today, and why, in plain language
- Turns company news, results and big orders into simple "what this means" notes
- Shows momentum and swing setups with the reasons behind them, so you learn how to read a chart
- Walks you through IPOs, mutual funds and derivatives step by step
- Every weekend, sums up the week in the 🎬 Weekend Market Masala video

**The idea:** not just stock picks. Aasha Anna wants you to *understand* what is happening, so you can make your own decisions with confidence.
"""

with tab_ipo:
    if _tab_open(tab_ipo):
        st.subheader(T("🆕 IPOs: open now, coming up and just listed"))
        st.warning("**About GMP (grey market premium):** it is an unofficial price from informal dealers, not from NSE "
                   "or BSE. It is unregulated, changes quickly, can be manipulated, and is often wrong on listing day. "
                   "SEBI has cautioned investors against relying on it. Read the company's RHP, check its business and "
                   "finances, and apply only with money you can keep invested.")
        _ipf = scanner.RESULTS_DIR / "ipo.csv"
        _nsef = scanner.RESULTS_DIR / "ipo_nse.csv"
        if not _ipf.exists() and _nsef.exists():
            st.markdown("#### 📄 Upcoming and recent IPOs (from NSE's official offer documents)")
            st.caption("A company files its Red Herring Prospectus (RHP) a few days before the issue opens; the price "
                       "band and dates follow. Read the document before applying.")
            nd_ = pd.read_csv(_nsef)
            nd_["published"] = pd.to_datetime(nd_.published, errors="coerce")
            nd_ = nd_.head(40)
            cols_n = ["company", "document", "published"] + ([] if PHONE else ["link"])
            st.dataframe(nd_[[c_ for c_ in cols_n if c_ in nd_.columns]], hide_index=True, width="stretch",
                         height=min(560, 38 + 35 * len(nd_)),
                         column_config={"company": "Company", "document": "Stage",
                                        "published": st.column_config.DatetimeColumn("Filed on", format="DD MMM YYYY"),
                                        "link": st.column_config.LinkColumn("Offer document", display_text="Open (NSE)")})
            st.caption("GMP is not shown: there is no official or permitted source for it.")
        elif not _ipf.exists():
            st.info("IPO data is being set up and will appear here soon.")
        else:
            ip_ = pd.read_csv(_ipf)
            for c_ in ("open_date", "close_date", "allotment_date", "listing_date"):
                ip_[c_] = pd.to_datetime(ip_[c_], errors="coerce").dt.date
            ip_["min_invest"] = ip_.lot_size * ip_.price_max
            ip_["listing_gain"] = np.where(ip_.price_max > 0, 100 * (ip_.listing_price / ip_.price_max - 1), np.nan)
            _kind = st.segmented_control("Type", ["All", "Mainboard", "SME"], default="Mainboard", key="ipo_kind")
            if _kind and _kind != "All":
                ip_ = ip_[ip_["type"].astype(str).str.lower() == _kind.lower()]
            if _kind == "SME":
                st.caption("SME IPOs are small companies with thin trading after listing; prices can swing sharply "
                           "and selling can be hard. Minimum investment is usually higher.")
            _cfg = {"name": "Company", "type": "Type",
                    "open_date": st.column_config.DateColumn("Opens", format="DD MMM"),
                    "close_date": st.column_config.DateColumn("Closes", format="DD MMM"),
                    "allotment_date": st.column_config.DateColumn("Allotment", format="DD MMM"),
                    "listing_date": st.column_config.DateColumn("Listing", format="DD MMM"),
                    "price_band": "Price band ₹",
                    "lot_size": st.column_config.NumberColumn("Lot (shares)", format="%.0f"),
                    "min_invest": st.column_config.NumberColumn("Min. investment ₹", format="%,.0f"),
                    "issue_size": "Issue size (₹ Cr)",
                    "gmp": st.column_config.NumberColumn("GMP ₹", format="%+.0f"),
                    "gmp_pct": st.column_config.NumberColumn("GMP %", format="%+.1f%%"),
                    "est_listing": st.column_config.NumberColumn("Est. listing ₹ (GMP based)", format="%.0f"),
                    "gmp_updated": "GMP updated",
                    "listing_price": st.column_config.NumberColumn("Listed at ₹", format="%.2f"),
                    "listing_gain": st.column_config.NumberColumn("Listing gain", format="%+.1f%%"),
                    "cmp": st.column_config.NumberColumn("Price now ₹", format="%.2f")}

            def _ipo_table(d_, cols_, empty_):
                cols_ = [c_ for c_ in cols_ if c_ in d_.columns]
                if d_.empty:
                    st.caption(empty_)
                else:
                    st.dataframe(d_[cols_], hide_index=True, width="stretch", column_config=_cfg,
                                 height=min(460, 38 + 35 * len(d_)))
            st.markdown("#### 🟢 Open now")
            _ipo_table(ip_[ip_.status == "Open"].sort_values("close_date"),
                       ["name", "close_date", "price_band", "gmp", "gmp_pct", "est_listing", "min_invest"] if PHONE else
                       ["name", "type", "open_date", "close_date", "price_band", "lot_size", "min_invest", "issue_size",
                        "gmp", "gmp_pct", "est_listing", "gmp_updated", "listing_date"], "No IPO is open today.")
            st.markdown("#### 📅 Coming up")
            _ipo_table(ip_[ip_.status == "Upcoming"].sort_values("open_date"),
                       ["name", "open_date", "price_band", "gmp"] if PHONE else
                       ["name", "type", "open_date", "close_date", "price_band", "lot_size", "min_invest", "issue_size",
                        "gmp", "gmp_pct", "est_listing", "listing_date"], "No upcoming IPO announced yet.")
            st.markdown("#### 🔔 Closed: waiting for allotment or listing, and recently listed")
            _cl = ip_[ip_.status.isin(["Closed", "Listed"])].sort_values("listing_date", ascending=False).head(25)
            _ipo_table(_cl, ["name", "listing_date", "gmp", "listing_gain"] if PHONE else
                       ["name", "type", "allotment_date", "listing_date", "price_band", "gmp", "est_listing",
                        "listing_price", "listing_gain", "cmp"], "Nothing here right now.")
            st.caption(f"Updated {ip_.fetched.iloc[0] if len(ip_) else ''} IST, twice a day. Estimated listing = upper "
                       "price band + GMP; it is a grey-market guess, not a forecast.")
        st.caption("For information only. Not investment advice.")

with tab_learn:
    if _tab_open(tab_learn):
        import learn as learn_mod
        import daily as daily_mod
        import practice as prac_mod
        import paper as _pt

        # ---------------------------------------------------------------- 🏋️ Daily practice
        @st.cache_data(ttl=1800, show_spinner="Loading the market diary...")
        def market_diary(_v: float = 0) -> pd.DataFrame:
            d_ = daily_mod.load_diary()
            try:  # add today's (and any missing) days from live prices
                d_ = daily_mod.merge(d_, daily_mod.add_breadth_and_news(
                    daily_mod.rows_from_prices(daily_mod._download("1y"))))
            except Exception as e:
                print("[daily] live:", e)
            return d_.dropna(subset=["nifty"]).sort_values("date").reset_index(drop=True)

        def _prac_key() -> str | None:
            em_ = st.session_state.get("user_email")
            return _pt.user_key(em_, "daily-practice", _secret("UNSUB_SECRET")) if em_ else None

        def _prac() -> dict:
            if "prac" not in st.session_state:
                p_, k_ = None, _prac_key()
                if k_:
                    try:
                        p_ = _pt.load(k_, _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"))
                    except Exception as e:
                        print("[practice] load:", e)
                st.session_state["prac"] = p_ or prac_mod.new_progress()
            return st.session_state["prac"]

        def _prac_save() -> None:
            k_ = _prac_key()
            if k_:
                try:
                    p_ = dict(_prac(), public=False)
                    _pt.save(k_, p_, _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"))
                except Exception as e:
                    print("[practice] save:", e)

        st.subheader(T("🏋️ Daily practice: 10 minutes a day"))
        st.caption("Read today's market story, answer the quiz, practise one swing trade on a real past chart and "
                   "make your call for tomorrow. Do it every trading day for a month and you will be able to explain "
                   "what the Indian market did, why, and back it with numbers.")
        try:
            diary_ = market_diary((daily_mod.DIARY.stat().st_mtime if daily_mod.DIARY.exists() else 0))
        except Exception as e:
            diary_ = pd.DataFrame(columns=daily_mod.DIARY_COLS); print("[daily]", e)
        prog_ = _prac()
        _today = dt.date.today().isoformat()
        _nact = len(prac_mod.active_days(prog_))
        _bdg, _nxt = prac_mod.badge(_nact)
        pc1, pc2, pc3 = st.columns(3)
        pc1.metric("🔥 Streak", f"{prac_mod.streak(prog_, _today)} day" + ("" if prac_mod.streak(prog_, _today) == 1 else "s"))
        pc2.metric("📅 Days practised", f"{_nact} of 30")
        pc3.metric("🏅 Badge", _bdg or "None yet", f"next at {_nxt[0]} days" if _nxt else "all earned!",
                   delta_color="off")
        st.progress(min(_nact, 30) / 30, text=f"30-day path: day {min(_nact, 30)} of 30")
        if not st.session_state.get("user_email"):
            st.caption("🔐 Sign in (top of the page) to keep your streak and scores. Without signing in they last "
                       "only until you close the app.")

        if diary_.empty:
            st.info("The market diary isn't available right now (prices couldn't be loaded). Please try again in a "
                    "few minutes.")
        else:
            _days = diary_.date.tolist()[::-1]
            _pick = st.selectbox("Market day", _days[:30], index=0, key="dp_day",
                                 format_func=lambda d: dt.date.fromisoformat(d).strftime("%a %d %b %Y")
                                 + (" (latest)" if d == _days[0] else ""),
                                 help="Missed a day? Pick it here to read that day's story and take its quiz.")
            _row = diary_[diary_.date == _pick].iloc[-1]
            dp1, dp2, dp3, dp4, dp5 = st.tabs(["📖 Market story", "❓ Quiz", "🎯 Swing practice", "🔮 My call",
                                               "📈 My progress"])

            with dp1:
                s_ = daily_mod.story(_row, diary_)
                st.markdown(f"#### {s_['headline']}")
                st.markdown("**What happened**\n\n" + "\n".join(f"- {x}" for x in s_["what"]))
                st.markdown("**Possible reasons** (likely drivers, not certainties)\n\n"
                            + "\n".join(f"- {x}" for x in s_["why"]))
                st.markdown("**The trend, and what it means for swing traders**\n\n"
                            + "\n".join(f"- {x}" for x in s_["trend"]))
                st.success("**🗣️ 3 numbers to quote today**\n\n" + "\n".join(f"- {x}" for x in s_["facts"]))
                _w = daily_mod.word_for(_pick)
                st.info(f"**📚 Word of the day: {_w[0]}**\n\n{_w[1]}\n\n**Why it matters:** {_w[2]}")
                wr_ = daily_mod.weekly_recap(diary_[diary_.date <= _pick])
                if wr_:
                    with st.expander("🗓️ This week in one minute"):
                        ln_ = [f"**Nifty:** {daily_mod.pct(wr_['nifty'])} from {wr_['from']} to {wr_['to']} "
                               f"({wr_['up_days']} up days out of {wr_['days']})",
                               f"**Best day:** {wr_['best_day'][0]} ({daily_mod.pct(wr_['best_day'][1])}); "
                               f"**worst day:** {wr_['worst_day'][0]} ({daily_mod.pct(wr_['worst_day'][1])})"]
                        if "best_sector" in wr_:
                            ln_.append(f"**Sector of the week:** {wr_['best_sector'][0]} "
                                       f"({daily_mod.pct(wr_['best_sector'][1])}); **weakest:** "
                                       f"{wr_['worst_sector'][0]} ({daily_mod.pct(wr_['worst_sector'][1])})")
                        if "usdinr" in wr_:
                            ln_.append(f"**Rupee:** {wr_['usdinr'][0]:.2f} → {wr_['usdinr'][1]:.2f} per dollar "
                                       f"({'weaker' if wr_['usdinr'][1] > wr_['usdinr'][0] else 'stronger'})")
                        if "crude" in wr_:
                            ln_.append(f"**Brent crude:** ${wr_['crude'][0]:.1f} → ${wr_['crude'][1]:.1f}")
                        if "vix" in wr_:
                            ln_.append(f"**India VIX:** {wr_['vix'][0]:.1f} → {wr_['vix'][1]:.1f}")
                        st.markdown("\n".join(f"- {x}" for x in ln_))
                if st.button("✅ I've read today's story", key=f"dp_read_{_pick}"):
                    prac_mod.record(prog_, _today, "story", 1, 1)
                    _prac_save()
                    st.toast("Story done. Now try the quiz!")
                st.caption("Story built automatically from index, sector, currency, commodity and company-filing "
                           "data. The 'possible reasons' are the usual drivers of such moves, not confirmed causes.")

            with dp2:
                qs_ = daily_mod.quiz(_row, diary_)
                _qk = f"dp_quiz_{_pick}"
                with st.form(_qk):
                    ans_ = [st.radio(f"{n_ + 1}. {q_[0]}", q_[1], index=None, key=f"{_qk}_{n_}")
                            for n_, q_ in enumerate(qs_)]
                    sub_ = st.form_submit_button("Check my answers")
                if sub_ or st.session_state.get(_qk + "_done"):
                    if None in ans_:
                        st.warning("Please answer every question first.")
                    else:
                        ok_ = [q_[1].index(a_) == q_[2] for a_, q_ in zip(ans_, qs_)]
                        if sub_ and not st.session_state.get(_qk + "_done"):
                            prac_mod.record(prog_, _today, "quiz", sum(ok_), len(ok_))
                            _prac_save()
                            st.session_state[_qk + "_done"] = True
                        st.metric("Your score", f"{sum(ok_)} / {len(ok_)}")
                        for n_, (q_, o_) in enumerate(zip(qs_, ok_)):
                            (st.success if o_ else st.error)(
                                f"**{n_ + 1}.** {'Correct' if o_ else 'Answer: ' + q_[1][q_[2]]}. {q_[3]}")

            with dp3:
                st.markdown("A real swing setup from the last few years on a large NSE stock, shown **up to the "
                            "signal day only**. The name and date stay hidden so you judge the chart, not the "
                            "company. Decide how it ends, then reveal the rest.")
                _rk = "dp_swing_round"
                _round = st.session_state.setdefault(_rk, 0)
                _seed = f"{_today}-{st.session_state.get('user_email', '')}-{_round}"
                _tk = prac_mod.round_ticker(_seed)
                try:
                    _hist = history(_tk, "5y")
                    case_ = prac_mod.make_case(_hist, _seed)
                except Exception as e:
                    case_ = None; print("[practice]", e)
                if case_ is None:
                    st.info("Couldn't load a practice chart right now.")
                    if st.button("Try another stock", key="dp_sw_retry"):
                        st.session_state[_rk] += 1
                        st.rerun()
                else:
                    import swing as _swm
                    _i = case_["i"]
                    _shown = _hist.iloc[max(0, _i - 160): _i + 1]
                    _revealed = st.session_state.get(f"dp_sw_rev_{_seed}", False)
                    _view = _hist.iloc[max(0, _i - 160): _i + case_["hold"] + 8] if _revealed else _shown

                    def _levels_fig(df_, title_):
                        f_ = price_chart(df_, title_)
                        for y_, lbl_, col_ in [(case_["entry"], "Entry", "#2563eb"), (case_["stop"], "Stop", "#dc2626"),
                                               (case_["t1"], "Target 1", "#16a34a"), (case_["t2"], "Target 2", "#15803d")]:
                            f_.add_hline(y=y_, line_dash="dash", line_color=col_, annotation_text=f"{lbl_} {y_:,.1f}",
                                         row=1, col=1)
                        if _revealed:
                            f_.add_vline(x=_hist.index[_i], line_dash="dot", line_color="#64748b")
                        f_.update_layout(height=520)
                        return f_
                    _name = _tk.replace(".NS", "") if _revealed else "Stock X"
                    show_chart(_levels_fig(_view, f"{_name}: {case_['setup']}"
                                           + (f" on {case_['date']}" if _revealed else " (date hidden)")))
                    st.markdown(f"**Setup:** {case_['setup']}. {_swm.DESCRIPTION.get(case_['setup'], '')}")
                    st.markdown("**Clues on the signal day**\n\n" + "\n".join(f"- {k_}: **{v_}**"
                                                                            for k_, v_ in case_["clues"].items()))
                    st.caption(f"Plan: buy only if the next day trades above the entry; half off at Target 1, stop "
                               f"then moves to the buy price; the rest at Target 2; closed after {case_['hold']} "
                               f"trading days at the latest.")
                    _g = st.radio("How will this trade end?", prac_mod.OUTCOMES, index=None, key=f"dp_sw_g_{_seed}",
                                  disabled=_revealed)
                    _why = st.multiselect("What did you base it on? (optional, helps you see your own habits)",
                                          ["Trend (above averages)", "Volume", "RSI", "Stop distance",
                                           "Chart pattern", "Gut feeling"], key=f"dp_sw_w_{_seed}",
                                          disabled=_revealed)
                    if not _revealed and st.button("Reveal what happened", key=f"dp_sw_btn_{_seed}",
                                                   disabled=_g is None):
                        st.session_state[f"dp_sw_rev_{_seed}"] = True
                        ok_ = prac_mod.OUTCOMES.index(_g) == case_["answer"]
                        prac_mod.record(prog_, _today, "swing", int(ok_), 1)
                        prog_.setdefault("swing_log", []).append(
                            {"d": _today, "ok": bool(ok_), "why": _why, "setup": case_["setup"],
                             "ans": case_["answer"]})
                        prog_["swing_log"] = prog_["swing_log"][-200:]
                        _prac_save()
                        st.rerun()
                    if _revealed:
                        ok_ = _g is not None and prac_mod.OUTCOMES.index(_g) == case_["answer"]
                        (st.success if ok_ else st.warning)(
                            ("✅ Right call! " if ok_ else f"❌ It was: {prac_mod.OUTCOMES[case_['answer']]}. ")
                            + prac_mod.explain(case_))
                        if not case_["trend_ok"]:
                            st.info("Note: this stock was below its 50- or 200-day average on the signal day. Live "
                                    "swing picks also need the stock in an uptrend, a strong market and RS 90+.")
                        if st.button("Next chart ➡️", key=f"dp_sw_next_{_seed}"):
                            st.session_state[_rk] += 1
                            st.rerun()

            with dp4:
                _last = diary_.date.iloc[-1]
                st.markdown(f"Will the **Nifty 50 close higher or lower** on the next trading day after **{_last}**? "
                            "Make your call and pick your main reason. The app checks it once that day's close is in.")
                st.caption("The Nifty rises on a bit more than half of all days, so being right 60% of the time over a "
                           "month is a real skill. Your reasons show which kind of analysis works best for you.")
                _have = prog_.get("calls", {}).get(_last)
                if _have:
                    st.success(f"Your call for the day after {_last}: **{_have['call']}** "
                               f"(reason: {_have.get('reason', '-')}). Come back after the next close.")
                else:
                    cc1, cc2 = st.columns(2)
                    _c = cc1.radio("My call", ["Up", "Down"], index=None, horizontal=True, key="dp_call")
                    _r = cc2.selectbox("Main reason", ["Global cues (US market, crude, rupee)",
                                                       "Trend (Nifty vs its averages)",
                                                       "Breadth (how many stocks are rising)", "News and events",
                                                       "Sector rotation", "Gut feeling"], key="dp_call_r")
                    if st.button("Lock my call", key="dp_call_btn", disabled=_c is None):
                        prog_.setdefault("calls", {})[_last] = {"call": _c, "reason": _r}
                        prog_.setdefault("days", {}).setdefault(_today, {})["call_made"] = 1
                        _prac_save()
                        st.rerun()
                sc_ = prac_mod.score_calls(prog_, diary_)
                done_ = [x for x in sc_ if "right" in x]
                if done_:
                    right_ = sum(x["right"] for x in done_)
                    st.metric("Calls right", f"{right_} / {len(done_)}", f"{right_ / len(done_):.0%}",
                              delta_color="off")
                    cdf_ = pd.DataFrame(done_)[["date", "call", "reason", "next_day", "move", "right"]].iloc[::-1]
                    cdf_["move"] = cdf_["move"] * 100
                    cdf_["right"] = np.where(cdf_["right"], "✅", "❌")
                    st.dataframe(cdf_, hide_index=True, width="stretch", column_config={
                        "date": "Called after", "call": "Call", "reason": "Reason", "next_day": "Day checked",
                        "move": st.column_config.NumberColumn("Nifty move", format="%+.2f%%"), "right": "Result"})
                    by_ = pd.DataFrame(done_).groupby("reason").right.agg(["mean", "count"])
                    if len(by_) > 1:
                        st.caption("Accuracy by reason: " + "; ".join(
                            f"{k_}: {v_['mean']:.0%} of {int(v_['count'])}" for k_, v_ in by_.iterrows()))

            with dp5:
                qc_, qt_ = prac_mod.totals(prog_, "quiz")
                sc1_, st1_ = prac_mod.totals(prog_, "swing")
                sc_all = [x for x in prac_mod.score_calls(prog_, diary_) if "right" in x]
                m1_, m2_, m3_ = st.columns(3)
                m1_.metric("Quiz", f"{qc_ / qt_:.0%}" if qt_ else "-", f"{qc_} of {qt_} right", delta_color="off")
                m2_.metric("Swing calls", f"{sc1_ / st1_:.0%}" if st1_ else "-", f"{sc1_} of {st1_} right",
                           delta_color="off")
                m3_.metric("Market calls", f"{sum(x['right'] for x in sc_all) / len(sc_all):.0%}" if sc_all else "-",
                           f"{sum(x['right'] for x in sc_all)} of {len(sc_all)} right", delta_color="off")
                log_ = pd.DataFrame(prog_.get("swing_log", []))
                if len(log_) >= 5:
                    ex_ = log_.explode("why").dropna(subset=["why"])
                    if len(ex_):
                        g_ = ex_.groupby("why").ok.agg(["mean", "count"]).sort_values("mean", ascending=False)
                        st.markdown("**Your swing calls by what you based them on**")
                        st.caption("; ".join(f"{k_}: {v_['mean']:.0%} right ({int(v_['count'])})"
                                             for k_, v_ in g_.iterrows()))
                days_ = prog_.get("days", {})
                if days_:
                    hdf_ = pd.DataFrame([{"Date": d_, "Story": "✅" if v_.get("story") else "",
                                          "Quiz": f"{v_['quiz'][0]}/{v_['quiz'][1]}" if v_.get("quiz") else "",
                                          "Swing": f"{v_['swing'][0]}/{v_['swing'][1]}" if v_.get("swing") else "",
                                          "Call": "✅" if v_.get("call_made") else ""}
                                         for d_, v_ in sorted(days_.items(), reverse=True)])
                    st.dataframe(hdf_, hide_index=True, width="stretch", height=min(400, 38 + 35 * len(hdf_)))
                else:
                    st.info("Your daily record will appear here once you start.")
                st.markdown("**The 30-day path**\n\n"
                            "- **Week 1, read the market:** do the story and quiz daily; learn the numbers people "
                            "quote (Nifty move, best/worst sector, breadth, VIX, rupee, crude).\n"
                            "- **Week 2, find the why:** before reading the story, guess why the market moved; then "
                            "check. Start daily market calls.\n"
                            "- **Week 3, practise swing trades:** 3 practice charts a day; note which clues you got "
                            "right; read the Swing trades tab's live setups with the same eyes.\n"
                            "- **Week 4, argue with numbers:** use the weekly recap and memory questions to explain "
                            "the month: what moved, why, and what it means next.")
        st.divider()
        st.subheader(T("🎓 Learn corner: 2-minute lessons"))
        st.caption(T("Short, plain-language lessons. Each ends with one quick question to check yourself."))
        st.caption("▶️ Each lesson has a short narrated video (about a minute). Tap play, or read the text below it.")
        _done = st.session_state.setdefault("learn_done", set())
        st.progress(len(_done) / len(learn_mod.LESSONS),
                    text=f"{len(_done)} of {len(learn_mod.LESSONS)} lessons answered correctly")
        for _i, _ls in enumerate(learn_mod.LESSONS):
            _tick = " ✅" if _i in _done else ""
            with st.expander(f"{_ls['icon']} {_i + 1}. {_ls['title']}{_tick}"):
                _vid = ROOT / "assets" / "learn" / f"lesson_{_i + 1:02d}.mp4"
                if _vid.exists():
                    st.video(str(_vid))
                st.markdown(_ls["body"])
                if _ls.get("try"):
                    st.info("👉 Try it in the app: " + _ls["try"])
                _qq, _qopts, _qans, _qwhy = _ls["quiz"]
                _ans = st.radio(_qq, _qopts, index=None, key=f"learn_q{_i}")
                if _ans is not None:
                    if _qopts.index(_ans) == _qans:
                        _done.add(_i)
                        st.success("Correct! " + _qwhy)
                    else:
                        st.warning("Not quite. " + _qwhy)
        st.caption("For learning only. Not investment advice.")

with tab_lt:
    if _tab_open(tab_lt):
        st.subheader(T("🌳 Long-term ideas: quality companies at a fair price"))
        st.caption("A transparent screen for patient investors (3-5 years), refreshed every evening. Each company "
                   "listed passes all nine checks below. It is a starting point for your own research, not a "
                   "recommendation: read the business, the annual report and the risks before investing.")
        with st.expander("The nine checks, in plain words"):
            st.markdown(
                "1. **Size ₹5,000 Cr+**: an established business, not a tiny company\n"
                "2. **ROCE 15%+**: earns at least ₹15 a year on every ₹100 used in the business\n"
                "3. **ROE 12%+**: good returns for shareholders\n"
                "4. **Low debt**: debt no more than half of equity (not applied to banks and finance companies)\n"
                "5. **Sales growth 8%+** a year over 3 years\n"
                "6. **Profit growth 10%+** a year over 3 years\n"
                "7. **Cash backs profit**: operating cash flow is at least 70% of reported profit (3 years)\n"
                "8. **P/E below 60**: not priced for perfection\n"
                "9. **No red flags**: not rated high-risk by the company check (pledging, surveillance, cash quality)\n\n"
                "**Quality score** (0-100) ranks the list: 35% returns on capital, 25% growth, 15% price (lower P/E "
                "scores higher), 15% cash conversion and 10% for being above its 200-day average.")
        _ltf = scanner.RESULTS_DIR / "longterm.csv"
        if not _ltf.exists():
            st.info("The long-term list is built with the evening scan (after 4:45 PM on weekdays). "
                    "Please check back after today's scan.")
        else:
            lt_ = pd.read_csv(_ltf)
            lt_["symbol"] = lt_.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
            lt_["size"] = lt_.mcap_cr.map(_size_bucket)
            lt_["business"] = lt_.industry.fillna(lt_.sector) if "industry" in lt_ else lt_.get("sector")
            lt_["ret_12m"] = lt_.ret_12m * 100 if lt_.ret_12m.abs().max() < 20 else lt_.ret_12m
            lt_["trend"] = np.where(lt_.above_200dma, "Above 200-day avg", "Below 200-day avg")
            listed_ = lt_[lt_.listed].copy()
            m1, m2, m3 = st.columns(3)
            m1.metric("Companies checked", f"{len(lt_):,}")
            m2.metric("Pass all 9 checks", f"{len(listed_):,}")
            m3.metric("List date", str(lt_.scan_date.iloc[0]))
            _sz = st.segmented_control("Size", ["All", "Large cap", "Mid cap", "Small cap"], default="All",
                                       key="lt_size")
            if _sz and _sz != "All":
                listed_ = listed_[listed_["size"] == _sz]
            if listed_.empty:
                st.info("No company in this size group passes all checks today.")
            else:
                cols_lt = (["symbol", "size", "what_they_do", "lt_score", "roce", "pe"] if PHONE else
                           ["symbol", "name", "business", "what_they_do", "size", "mcap_cr", "lt_score", "roce", "roe",
                            "sales_g3y", "profit_g3y", "de", "pe", "ret_12m", "trend"])
                cols_lt = [c_ for c_ in cols_lt if c_ in listed_.columns]
                drill_df(listed_[cols_lt], listed_.ticker, "lt_tbl", hide_index=True, width="stretch",
                         height=min(640, 38 + 35 * len(listed_)), column_config={
                             "symbol": "Symbol", "name": "Company", "business": "Business",
                             "what_they_do": st.column_config.TextColumn("What they do", width="large"),
                             "size": "Size", "mcap_cr": st.column_config.NumberColumn("Mkt cap ₹ Cr", format="%,.0f"),
                             "lt_score": st.column_config.ProgressColumn("Quality score", min_value=0, max_value=100,
                                                                         format="%.0f"),
                             "roce": st.column_config.NumberColumn("ROCE %", format="%.0f"),
                             "roe": st.column_config.NumberColumn("ROE %", format="%.0f"),
                             "sales_g3y": st.column_config.NumberColumn("Sales growth 3y %", format="%.0f"),
                             "profit_g3y": st.column_config.NumberColumn("Profit growth 3y %", format="%.0f"),
                             "de": st.column_config.NumberColumn("Debt/Equity", format="%.2f"),
                             "pe": st.column_config.NumberColumn("P/E", format="%.0f"),
                             "ret_12m": st.column_config.NumberColumn("1-year return", format="%+.0f%%"),
                             "trend": "Trend"})
                st.caption("Tap a row to open the company in Stock search (business, results, shareholding, chart).")
            with st.expander("Near misses: companies that fail just one check"):
                nm_ = lt_[(~lt_.listed) & (lt_.checks_passed == lt_.checks_total - 1)].head(30)
                if nm_.empty:
                    st.caption("None today.")
                else:
                    drill_df(nm_[["symbol", "name", "what_they_do", "fails", "lt_score"]], nm_.ticker, "lt_nm",
                             hide_index=True, width="stretch", column_config={
                                 "symbol": "Symbol", "name": "Company", "what_they_do": "What they do",
                                 "fails": "Fails", "lt_score": st.column_config.NumberColumn("Quality score",
                                                                                             format="%.0f")})
            st.caption("Data: company filings via Screener and Yahoo, refreshed daily; numbers can lag the latest "
                       "quarter. For learning only. Not investment advice.")

if tab_about is not None:
    with tab_about:
        st.markdown(ABOUT_TEXT, unsafe_allow_html=True)
        st.caption("Aasha Signals is a free learning project. It involves no fee, and nothing in it is investment advice "
                   "or a recommendation. Do your own research or talk to a SEBI-registered adviser before investing.")

with tab_news:
    if _tab_open(tab_news):
        st.subheader(T("📰 Company news that can move a stock"))
        st.caption("Important company news from the last 10 days: official NSE and BSE filings first, then headlines "
                   "from Economic Times and Moneycontrol. Only news that clearly matters is kept (orders, new plants, "
                   "results, fund raising, approvals, and warnings like fraud probes, auditor or CEO exits, promoter "
                   "pledges). Routine paperwork is left out. Refreshed before market open, at midday and after close.")
        st.info("**How to use it:** news is a reason to look, not a reason to buy. 🟢 Good news on a stock that also "
                "has a swing setup makes that setup stronger. 🔴 Bad news is a reason to skip, however good the chart. "
                "Good news where the price confirmed it shows up as a *News-driven setup* in the 🔁 Swing tab.\n\n"
                "**Verdicts:** results are compared with the same quarter last year (sales, profit, margin), because free "
                "analyst estimates aren't available. Orders are sized against the company's sales over the last 12 "
                "months (\"about 3 months of sales\" is big; a few days is small). Fund raises, plants, acquisitions, "
                "tax orders and penalties are sized against the company's market value.")
        try:
            _nf = scanner.RESULTS_DIR / "company_news.csv"
            nw_ = load_news(_nf.stat().st_mtime if _nf.exists() else 0).copy()
            if nw_.empty:
                st.info("No company news yet. It is collected a few times a day; please check back later.")
            else:
                _lists = {}
                for f_, lbl_ in (("swing_latest.csv", "⭐ Swing setup"), ("news_swing.csv", "📰 News setup")):
                    try:
                        _d = pd.read_csv(scanner.RESULTS_DIR / f_)
                        if "watch_only" in _d:
                            _d = _d[~_d.watch_only.astype(str).str.lower().eq("true")]
                        for t_ in _d.ticker.astype(str).str.split(".").str[0]:
                            _lists.setdefault(t_, lbl_)
                    except Exception:
                        pass
                nw_["in_lists"] = nw_.symbol.map(_lists).fillna("")
                f1, f2, f3 = st.columns([2, 1, 1])
                q_ = f1.text_input("Search company or news", key="news_q", placeholder="e.g. order, plant, TATAMOTORS")
                days_ = f2.selectbox("Period", [1, 3, 7, 10], index=1, format_func=lambda d_: f"Last {d_} day(s)",
                                     key="news_days")
                only_ = f3.checkbox("Only stocks in today's lists", key="news_only_lists")
                nw_ = nw_[nw_["when"] >= pd.Timestamp.now() - pd.Timedelta(days=days_)]
                if q_:
                    m_ = (nw_.symbol + " " + nw_.company + " " + nw_.headline + " " + nw_.what).str.contains(
                        re.escape(q_), case=False)
                    nw_ = nw_[m_]
                if only_:
                    nw_ = nw_[nw_.in_lists != ""]
                g_, b_, i_ = (nw_[nw_.tone == t_] for t_ in ("positive", "negative", "info"))
                m1, m2, m3 = st.columns(3)
                m1.metric("🟢 Good news", len(g_))
                m2.metric("🔴 Warnings", len(b_))
                m3.metric("🔵 Results & orders", len(i_))
                nt1, nt2, nt3 = st.tabs([f"🟢 Good news ({len(g_)})", f"🔴 Warnings ({len(b_)})",
                                         f"🔵 Results & orders ({len(i_)})"])
                for tab_x, d_x, k_x, empty_x in ((nt1, g_, "news_good", "No good news in this period."),
                                                 (nt2, b_, "news_bad", "No warnings in this period."),
                                                 (nt3, i_, "news_info", "No results, tax orders or court cases in this period.")):
                    with tab_x:
                        if d_x.empty:
                            st.caption(empty_x)
                        else:
                            _news_cards(d_x, k_x)
                            with st.expander(f"📋 Table view ({len(d_x)}): tap a row to open the stock"):
                                _show_news_table(d_x.head(300), k_x, height=min(600, 38 + 35 * min(len(d_x), 300)))
                st.caption("Labels are set by keywords in the filing or headline, so an occasional item can be "
                           "mislabelled: open the link before acting. Headlines are matched to companies by name. "
                           "For information only. Not investment advice.")
        except Exception as e:
            print("[news tab]", repr(e))
            st.warning("Company news can't be shown right now. Please refresh in a minute.")

if not LATEST.exists():
    for t_ in (tab_picks, tab_swing, tab_detail, tab_live, tab_hist):
        with t_:
            st.info("No scan yet. Click **Run scan now** in the sidebar. The full NSE scan takes about "
                    "10 minutes the first time (company data is then cached for 3 days).")
    st.stop()

def _set_picks_view(key_: str) -> None:
    st.session_state["picks_view"] = "live" if str(st.session_state.get(key_, "")).startswith("🔄") else "final"


def picks_status(where_: str) -> None:
    """Says in plain words which list is on screen and when it was made, with a switch between the two."""
    lp_ = live_picks()
    if lp_:
        opts_ = [f"🔄 Live, {_hhmm(lp_['updated'])} today", "✅ Last evening's final list"]
        cur_ = 0 if st.session_state.get("picks_view", "live") == "live" else 1
        st.radio("Which list", opts_, index=cur_, horizontal=True, key=f"pv_{where_}", label_visibility="collapsed",
                 on_change=_set_picks_view, args=(f"pv_{where_}",))
        if cur_ == 0:
            st.info(f"🔄 **Live list, updated at {_hhmm(lp_['updated'])} today** using prices so far. It is re-made "
                    "every 15 minutes while the market is open. The day isn't finished, so a stock can join or leave "
                    "the list by 3:30 PM. Today's volume is estimated for the full day. The final list comes from "
                    "the evening scan (about 4:45 PM).")
            return
    elif _picks_holder()["running"]:
        st.caption("🔄 The live list for today is being made (1 to 3 minutes). Refresh the page soon to see it.")
    st.caption(f"✅ Showing the {picks_when_text()}.")


_LIVE_ON = live_picks() is not None and st.session_state.get("picks_view", "live") == "live"
res = live_picks()["momentum"].copy() if _LIVE_ON else pd.read_csv(LATEST)
res["qualified"] = ((res.price >= min_price) & (res.turnover_cr >= min_turn)
                    & (res.rs_rating >= min_rs) & (res.trend_points >= min_tp))
if "new_today" not in res.columns:
    res["new_today"] = False
res["signals"] = res["signals"].fillna("")
res["symbol"] = res.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
picks = res[res.qualified].sort_values("score", ascending=False)

with tab_swing:
    if _tab_open(tab_swing):
        SW = scanner.RESULTS_DIR / "swing_latest.csv"
        if not SW.exists():
            st.info("No swing scan yet. Click **Run scan now** in the sidebar.")
        else:
            import swing as swing_mod
            _sw_live = _LIVE_ON and len(live_picks()["swing"]) > 0
            sw = swing_std_targets(live_picks()["swing"].copy() if _sw_live else pd.read_csv(SW))
            picks_status("swing")
            stats_f = scanner.RESULTS_DIR / "swing_stats.csv"
            stats = pd.read_csv(stats_f) if stats_f.exists() else pd.DataFrame()
            if _LIVE_ON and not _sw_live:
                st.caption("No swing setup has formed on today's prices so far, so last evening's setups are shown.")
            st.caption((f"Live setups at {_hhmm(live_picks()['updated'])} today. " if _sw_live else
                        f"Setups found at the close on {sw.scan_date.iloc[0] if len(sw) and 'scan_date' in sw else '-'}. ")
                       + "Entry ₹ is a buy-stop for the next trading day: buy only if the price trades above it. "
                       "Win rate = share of past signals (last 2 years) that ended in profit under the plan below, "
                       "after costs, counting a gap below the stop-loss as the bigger loss it really is. With only a few "
                       "dozen past trades per setup these numbers can change a lot; treat them as a rough guide.")
            st.info(swing_mod.PLAN_TEXT)
            # ---------------- check any stock
            with st.container(border=True):
                st.subheader("Is this stock OK for a swing trade?")

                @st.cache_data(ttl=3600, show_spinner=False)
                def stock_options() -> list[str]:
                    opts = {}
                    lst = ROOT / "data" / "nse_equity_list.csv"
                    if not lst.exists():
                        lst = ROOT / "nse_equity_list.csv"
                    if lst.exists():
                        u = pd.read_csv(lst)
                        opts.update({f"{a}.NS": f"{a} — {b}" for a, b in zip(u.symbol, u.name)})
                    for t_, n_ in zip(res.ticker, res.name):
                        opts.setdefault(t_, f"{t_.split('.')[0]} — {n_}")
                    return [""] + [f"{v_}  [{k_}]" for k_, v_ in sorted(opts.items(), key=lambda kv: kv[1])]

                @st.cache_data(ttl=6 * 3600, show_spinner=False)
                def company_check(tk_: str) -> dict:
                    import fundamentals as fm
                    return fm.get_fundamentals([tk_], progress=lambda *_: None).get(tk_, {})

                cc1, cc2 = st.columns([3, 2])
                ch = cc1.selectbox("Type a company name or symbol", stock_options(), key="swing_check_pick")
                typed_ = cc2.text_input("...or any ticker (e.g. TATASTEEL, 500325.BO)", key="swing_check_typed")
                tk_c = norm_ticker(typed_) if typed_ else (re.search(r"\[(.+)\]$", ch).group(1) if ch else None)
                if tk_c:
                    dfc = history(tk_c, "5y")
                    if dfc.empty:
                        st.warning(f"No price data for {tk_c}.")
                    else:
                        row_c = res[res.ticker == tk_c]
                        rs_c = float(row_c.rs_rating.iloc[0]) if not row_c.empty else None
                        regime_c = swing_mod.market_regime(history("^NSEI", "5y"))
                        try:
                            br_c = json.loads((scanner.RESULTS_DIR / "breadth.json").read_text()).get("swing_breadth_pct")
                        except Exception:
                            br_c = None
                        chk = swing_mod.check_stock(dfc, rs_c, regime_c, is_stock=not tk_c.endswith(".BO"),
                                                    breadth_today=br_c)
                        with st.spinner("Checking the company..."):
                            fc = company_check(tk_c)
                        # blunt verdict
                        risky = []
                        if fc.get("genuine") == "High risk":
                            risky.append(f"Company red flags: {fc.get('red_flags', '')}")
                        if "Avoid" in chk["verdict"]:
                            risky.append("It is in a downtrend (below its 200-day average). Swing buys against the trend "
                                         "usually fail.")
                        last_turn = float((dfc.Close.iloc[-20:] * dfc.Volume.iloc[-20:]).mean() / 1e7)
                        if not tk_c.endswith(".BO") and last_turn < 1:
                            risky.append(f"Very thinly traded (₹{last_turn:,.2f} Cr a day): hard to buy and sell at a fair "
                                         "price, and it can get stuck at circuit limits.")
                        if fc.get("verdict") == "Weak":
                            risky.append(f"Weak fundamentals: {fc.get('fund_notes', '')}")
                        sym_c = tk_c.split(".")[0]
                        try:  # recent company news: bad news is a warning, good news backs up a setup
                            _nfc = scanner.RESULTS_DIR / "company_news.csv"
                            _nbc = news_badges(load_news(_nfc.stat().st_mtime if _nfc.exists() else 0))
                            _nbc = _nbc[_nbc.symbol == sym_c]
                            if len(_nbc) and _nbc.news_bad.iloc[0]:
                                risky.append(f"Bad company news recently: {_nbc.news_text.iloc[0]}")
                            elif len(_nbc):
                                st.caption(f"📰 Recent company news: {_nbc.news_badge.iloc[0]} · {_nbc.news_text.iloc[0]}")
                        except Exception as e:
                            print("[swing check news]", repr(e))
                        import technical as ta_mod
                        rt_ = ta_mod.rating(dfc)
                        if risky and (fc.get("genuine") == "High risk" or "Avoid" in chk["verdict"] or last_turn < 1):
                            st.error(f"## ⚠️ {sym_c}: RISKY — avoid (rating: {rt_['rating']})\n" +
                                     "\n".join(f"- {r_}" for r_ in risky))
                        elif chk["setups"]:
                            st.success(f"## ✅ {sym_c}: BUY — swing setup today (rating: {rt_['rating']})\n"
                                       + ("\n".join(f"- Note: {r_}" for r_ in risky) if risky else
                                          "All rules pass and no company red flags."))
                        else:
                            notes_ = ("\n" + "\n".join(f"- Note: {r_}" for r_ in risky)) if risky else ""
                            if rt_["rating"] == "BUY":
                                st.success(f"## 🟢 {sym_c}: BUY — trend is up, but no swing trigger today\n"
                                           f"{rt_['summary']} For a swing trade, the better entry is one of the triggers "
                                           "below; buying now means a wider stop." + notes_)
                            elif rt_["rating"] == "SELL":
                                st.error(f"## 🔴 {sym_c}: SELL — the chart is weak\n{rt_['summary']}" + notes_)
                            else:
                                st.warning(f"## 🟡 {sym_c}: HOLD — no swing trade today\n{rt_['summary']} "
                                           "Not risky by our checks, but no tested entry signal yet." + notes_)
                        for name_, ok_, val_ in chk["checks"]:
                            st.markdown(f"{'✅' if ok_ else '❌'} **{name_}** — {val_}")
                        if rs_c is None:
                            st.caption("RS rating not available (stock not in today's scan), so that rule was skipped.")
                        if chk.get("context"):
                            st.markdown("**Context (not rules):**  \n" + "  \n".join(f"- {c_}" for c_ in chk["context"]))
                        with st.expander("BUY / HOLD / SELL rating: every check explained"):
                            rt2_ = rt_
                            st.markdown(f"**{RATING_STYLE.get(rt2_['rating'], (None, ''))[1]} {rt2_['rating']}**"
                                        + (f" (score {rt2_['score']:+d} of ±{rt2_['max']})" if rt2_.get('score') is not None else ""))
                            for name_, pts_, max_, why_ in rt2_["reasons"]:
                                st.markdown(f"{'✅' if pts_ > 0 else '❌' if pts_ < 0 else '➖'} **{name_}** ({pts_:+d}) — {why_}")
                            st.caption(ta_mod.DISCLAIMER)
                        if fc.get("genuine"):
                            st.markdown(f"{'✅' if fc['genuine'] == 'Clean' else '⚠️'} **Company check: "
                                        f"{fc['genuine']}** — {fc.get('red_flags', '')}")
                        statmap = {r_.setup: r_ for r_ in stats.itertuples()} if not stats.empty else {}
                        for z in chk["setups"]:
                            q_ = swing_mod.position_size(capital, risk_pct, z["entry"], z["stop"])
                            hold_ = swing_mod.HOLD_DAYS[z["setup"]]
                            exit_by = np.busday_offset(dt.date.today(), hold_, roll="forward")
                            typ = statmap.get(z["setup"])
                            typ_txt = (f" Winners usually reached the target in about {typ.days_to_target:.0f} trading days."
                                       if typ is not None and pd.notna(getattr(typ, "days_to_target", np.nan)) else "")
                            st.info(f"**{z['setup']}** — buy around ₹{z['entry']:,.2f}, stop-loss ₹{z['stop']:,.2f}, "
                                    f"**Target 1 ₹{z['target1']:,.2f}** (sell half, move stop to ₹{z['entry']:,.2f}), "
                                    f"**Target 2 ₹{z['target']:,.2f}** (sell the rest). Risk {z['risk_pct']:.1%}, "
                                    f"{q_:,} shares for your capital/risk.  \n**Hold:** up to {hold_} trading days — "
                                    f"exit by {exit_by} if neither target nor the stop is hit.{typ_txt}")
                        for z in chk["watch"]:
                            st.caption(f"Watchlist: {z['setup']} pattern formed, but {z['filtered']}.")
                        if not chk["setups"] and chk.get("next"):
                            st.markdown("**What would make it a setup:**  \n" + "  \n".join(f"- {n_}" for n_ in chk["next"]))
                        h_ = chk.get("history")
                        if isinstance(h_, pd.DataFrame) and not h_.empty:
                            h2 = h_.copy()
                            h2["win_rate"] *= 100
                            st.caption("How these setups worked on this stock in the last 2 years (market and liquidity "
                                       "filters applied, RS filter not applied):")
                            st.dataframe(h2, hide_index=True, width="stretch", column_config={
                                "win_rate": st.column_config.NumberColumn("Win rate", format="%.0f%%"),
                                "avg_r": st.column_config.NumberColumn("Avg R", format="%+.2f"),
                                "days_to_target": st.column_config.NumberColumn("Days to target", format="%.0f"),
                                "avg_days_held": st.column_config.NumberColumn("Avg days held", format="%.1f"),
                                "max_hold": st.column_config.NumberColumn("Max hold")})

            st.subheader(T("Today's swing setups (all NSE stocks)"))
            if not stats.empty:
                sc = st.columns(len(stats))
                for i, r in enumerate(stats.itertuples()):
                    dtt = getattr(r, "days_to_target", np.nan)
                    t1_ = getattr(r, "hit_t1", np.nan)
                    sc[i].metric(r.setup, f"{r.win_rate:.0%} win" + (f" · {t1_:.0%} hit T1" if pd.notna(t1_) else ""),
                                 f"avg {r.avg_r:+.2f}R over {r.trades:,} trades",
                                 delta_color="normal" if r.avg_r >= 0 else "inverse")
                    sc[i].caption(f"Hold up to {swing_mod.HOLD_DAYS.get(r.setup, '-')} days"
                                  + (f"; winners hit target in ~{dtt:.0f} days" if pd.notna(dtt) else ""))
            if "watch_only" not in sw.columns:
                sw["watch_only"] = False
            watch = sw[sw.watch_only.astype(bool)].copy()
            sw = sw[~sw.watch_only.astype(bool)].copy()
            if "ticker" not in sw.columns or sw.empty:
                st.info("No swing trades today. Setups only count when the market is healthy (Nifty above its 50-day "
                        f"average and at least {swing_mod.MIN_BREADTH:.0f}% of liquid stocks above theirs), the stock is "
                        f"among the strongest 10% (RS ≥ {swing_mod.MIN_RS}), calm enough for a sensible stop-loss and liquid. In a weak "
                        "market most breakouts fail, so standing aside IS the trade: patterns that formed anyway are "
                        "on the watchlist below with the reason.")
                sw = pd.DataFrame(columns=["ticker", "setup", "entry", "stop", "own_win_rate"])
            w1, w2, w3 = st.columns([3, 1, 1])
            setups = w1.multiselect("Setups", swing_mod.SETUPS, default=[])
            min_wr = w2.slider("Min win rate on this stock", 0, 100, 0, 5)
            hide_risky = w3.checkbox("Hide high-risk companies", value=True)
            hide_bad_news = w3.checkbox("Hide stocks with bad news", value=False,
                                        help="Hide setups where the company had bad news in the last "
                                             f"{NEWS_BADGE_DAYS} days (fraud probe, auditor quit, promoter pledge...)")
            v = sw.copy()
            _news = load_news((scanner.RESULTS_DIR / "company_news.csv").stat().st_mtime
                              if (scanner.RESULTS_DIR / "company_news.csv").exists() else 0)
            _badges = news_badges(_news)
            if setups:
                v = v[v.setup.isin(setups)]
            if min_wr:
                v = v[(v.own_win_rate.fillna(0) * 100 >= min_wr)]
            if hide_risky and "genuine" in v.columns:
                hidden = int((v.genuine.fillna("") == "High risk").sum())
                v = v[v.genuine.fillna("") != "High risk"]
                if hidden:
                    st.caption(f"{hidden} setup(s) hidden because the company is flagged High risk. "
                               "Untick 'Hide high-risk companies' to see them.")
            v["symbol"] = v.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
            v["qty"] = [swing_mod.position_size(capital, risk_pct, e, s_) for e, s_ in zip(v.entry, v.stop)]
            v["hold_days"] = v.setup.map(swing_mod.HOLD_DAYS)
            v["exit_by"] = [str(np.busday_offset(dt.date.today(), int(h_), roll="forward")) if pd.notna(h_) else ""
                            for h_ in v.hold_days]
            if "days_to_target" not in v.columns and not stats.empty and "days_to_target" in stats:
                v = v.merge(stats[["setup", "days_to_target"]], on="setup", how="left")
            v["capital_needed"] = v.qty * v.entry
            try:  # what the company does, kind of business and size
                import longterm as lt_mod
                _ci = company_info(LATEST.stat().st_mtime if LATEST.exists() else 0)
                if "brief" in v:
                    v["what_they_do"] = v.brief.map(lt_mod.short_brief).replace("", np.nan)
                v = v.merge(_ci.rename(columns={"what_they_do": "_w", "mcap_cr": "_m"}), on="ticker", how="left")
                v["what_they_do"] = (v["what_they_do"] if "what_they_do" in v else pd.Series(np.nan, index=v.index)).fillna(v._w)
                v["business"] = (v["industry"] if "industry" in v else pd.Series(np.nan, index=v.index)).fillna(v.business)
                v["business"] = v.business.fillna(v.get("sector"))
                v["mcap_cr"] = (v["mcap_cr"] if "mcap_cr" in v else pd.Series(np.nan, index=v.index)).fillna(v._m)
                v["size"] = v.mcap_cr.map(_size_bucket)
            except Exception:
                pass
            v = v.merge(_badges, on="symbol", how="left")
            v["news_badge"] = v.news_badge.fillna("")
            v["news_bad"] = v.news_bad.fillna(False).astype(bool)
            if hide_bad_news and v.news_bad.any():
                st.caption(f"{int(v.news_bad.sum())} setup(s) hidden because of bad company news. "
                           "Untick 'Hide stocks with bad news' to see them.")
                v = v[~v.news_bad]
            elif v.news_bad.any():
                st.warning(f"🔴 {int(v.news_bad.sum())} of today's setups had **bad company news** in the last "
                           f"{NEWS_BADGE_DAYS} days (see the News column). A good chart doesn't fix bad news: "
                           "most traders skip these.")
            for c_ in ["risk_pct", "chg_1d", "own_win_rate", "setup_win_rate"]:
                if c_ in v.columns:
                    v[c_] = v[c_] * 100
            cols_sw = [c_ for c_ in ["symbol", "news_badge", "name", "business", "what_they_do", "size", "mcap_cr", "setup", "price",
                                     "chg_1d", "entry", "stop", "target1", "target",
                                     "risk_pct", "qty", "capital_needed", "hold_days", "days_to_target", "exit_by", "own_trades", "own_win_rate",
                                     "setup_win_rate", "setup_avg_r", "rs", "vol_x", "rsi14", "sector", "genuine",
                                     "red_flags", "verdict"] if c_ in v.columns]
            if PHONE:
                cols_sw = [c_ for c_ in ["symbol", "size", "entry", "stop", "target1", "target", "hold_days", "news_badge",
                                         "business", "what_they_do"] if c_ in v.columns]
                st.caption("Mobile view: entry, stop-loss, target and days to hold, then the company's size and what it "
                           "does (swipe left). Tap a row for full details.")
            drill_df(v[cols_sw], v.ticker, "swing_tbl", hide_index=True, width="stretch", height=(min(420, 38 + 35 * len(v)) if PHONE else 520), column_config={
                "symbol": "Symbol", "name": "Company", "setup": "Setup",
                "news_badge": st.column_config.TextColumn(
                    "News", help=f"Important company news in the last {NEWS_BADGE_DAYS} days (NSE/BSE filings and "
                                 "headlines). 🟢 good news backs up the chart setup, 🔴 bad news is a reason to skip, "
                                 "🔵 results, a tax order or a court case: read the details. Details in the 📰 News tab."),
                "business": st.column_config.TextColumn("Business"),
                "what_they_do": st.column_config.TextColumn("What they do", width="large"),
                "size": st.column_config.TextColumn("Size", help="By market value: Large ₹1 lakh Cr+, Mid ₹33,000 Cr+, "
                                                              "Small ₹1,000 Cr+ (approximate)"),
                "mcap_cr": st.column_config.NumberColumn("Mkt cap ₹ Cr", format="%,.0f"),
                "price": st.column_config.NumberColumn("Close ₹", format="%.2f"),
                "chg_1d": st.column_config.NumberColumn("Day", format="%+.1f%%"),
                "stop": st.column_config.NumberColumn("Stop-loss ₹", format="%.2f"),
                "entry": st.column_config.NumberColumn("Entry ₹ (buy above)", format="%.2f",
                                                       help="Buy-stop for the next trading day, just above the signal "
                                                            "day's high. If the price never trades above it, skip the trade."),
                "target1": st.column_config.NumberColumn("Target 1 ₹", format="%.2f",
                                                         help="2× the risk (1:2): sell half here, then move the stop to entry"),
                "target": st.column_config.NumberColumn("Target 2 ₹", format="%.2f",
                                                        help="3× the risk (1:3): sell the rest here"),
                "risk_pct": st.column_config.NumberColumn("Risk %", format="%.1f%%"),
                "qty": st.column_config.NumberColumn("Qty", help="Shares to buy so a stop-out loses your risk %"),
                "capital_needed": st.column_config.NumberColumn("Capital ₹", format="%,.0f"),
                "hold_days": st.column_config.NumberColumn("Hold (max days)",
                                                           help="Exit after this many trading days if neither target nor stop is hit"),
                "days_to_target": st.column_config.NumberColumn("Days to target (typical)", format="%.0f",
                                                                help="Median trading days winners took to reach the target"),
                "exit_by": st.column_config.TextColumn("Exit by"),
                "own_trades": st.column_config.NumberColumn("Past signals"),
                "own_win_rate": st.column_config.NumberColumn("Win rate (this stock)", format="%.0f%%"),
                "setup_win_rate": st.column_config.NumberColumn("Win rate (all stocks)", format="%.0f%%"),
                "setup_avg_r": st.column_config.NumberColumn("Avg R (all)", format="%+.2f"),
                "vol_x": st.column_config.NumberColumn("Vol x avg", format="%.1fx"),
                "rsi14": st.column_config.NumberColumn("RSI", format="%.0f"),
                "rs": st.column_config.NumberColumn("RS", format="%.0f"),
                "genuine": "Company check", "red_flags": "Red flags", "verdict": "Fundamentals", "sector": "Sector"})
            st.download_button("Download swing list (CSV)", v[cols_sw].to_csv(index=False), "swing_setups.csv")
            _picks_news = _news[_news.symbol.isin(set(v.symbol))] if len(_news) else _news
            if len(_picks_news):
                with st.expander(f"📰 Company news on today's setups ({_picks_news.symbol.nunique()} stocks)"):
                    _show_news_table(_picks_news, "swing_picks_news")
            try:  # news-driven setups: good news confirmed by price and volume (news_swing.py)
                _news_setups(capital, risk_pct, swing_mod)
            except Exception as e:
                print("[news setups]", repr(e))
                st.caption("News-driven setups can't be shown right now. Please refresh in a minute.")
            try:  # a problem in this extra section must not stop the rest of the page (and every tab after it)
                _active_swings(sw)
            except Exception as e:
                print("[active swings]", repr(e))
                st.caption("Setups from earlier days can't be shown right now. Please refresh in a minute.")
            if not watch.empty:
                st.subheader(f"Watchlist ({len(watch)})")
                st.caption("The chart pattern formed today, but at least one filter failed, so these are not trade "
                           "setups. Keep an eye on them: they become setups if the filter clears.")
                watch["symbol"] = watch.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
                if "chg_1d" in watch:
                    watch["chg_1d"] = watch.chg_1d * 100
                wcols = [c_ for c_ in ["symbol", "name", "setup", "price", "chg_1d", "rs", "turnover_cr", "filtered",
                                       "sector", "genuine"] if c_ in watch.columns]
                drill_df(watch[wcols], watch.ticker, "swing_watch", hide_index=True, width="stretch", column_config={
                    "symbol": "Symbol", "name": "Company", "setup": "Pattern",
                    "price": st.column_config.NumberColumn("Close ₹", format="%.2f"),
                    "chg_1d": st.column_config.NumberColumn("Day", format="%+.1f%%"),
                    "rs": st.column_config.NumberColumn("RS", format="%.0f"),
                    "turnover_cr": st.column_config.NumberColumn("Traded ₹Cr/day", format="%.1f"),
                    "filtered": "Why not a setup", "sector": "Sector", "genuine": "Company check"})
            with st.expander("How the setups work"):
                st.markdown(swing_mod.FILTER_NOTE)
                for k_, d_ in swing_mod.DESCRIPTION.items():
                    st.markdown(f"- **{k_}** (hold up to {swing_mod.HOLD_DAYS[k_]} days): {d_}")
                st.markdown("Entry is a buy-stop just above the signal day's high: you only buy if the next day confirms "
                            "the move. Win rates and average R are from the last 2 years of daily data on stocks trading "
                            "at least ₹1 Cr a day, using that same entry, after 0.25% round-trip costs. Past results "
                            "don't guarantee future ones; the edge is modest, so position sizing and stop-losses matter "
                            "most.")

with tab_picks:
    if _tab_open(tab_picks):
        picks_status("picks")
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Updated", f"{_hhmm(live_picks()['updated'])} today" if _LIVE_ON else res.scan_date.iloc[0])
        c2.metric("Stocks scanned", f"{len(res):,}")
        c3.metric("Qualify", len(picks))
        c4.metric("New today", int(picks.new_today.sum()))
        c5.metric("52W breakouts", int(picks.signals.str.contains("52W").sum()))

        sig_opts = ["52W breakout", "Volume surge", "Stage-2 trend", "Multibagger pace", "Strong week"]
        f1, f2 = st.columns([3, 1])
        want = f1.multiselect("Only show stocks with these signals", sig_opts)
        only_new = f2.checkbox("Only new entries")
        has_fund = "verdict" in picks.columns
        if has_fund:
            g1, g2 = st.columns([3, 1])
            verdicts = g1.multiselect("Fundamental verdict", ["Strong", "Average", "Weak", "Insufficient data"])
            show_fund = g2.checkbox("Show fundamentals columns", value=True)
        else:
            verdicts, show_fund = [], False
            st.caption("Fundamentals not fetched yet. Run a scan with 'Fetch fundamentals for top N' above 0.")
        view = picks
        for s in want:
            view = view[view.signals.str.contains(s, regex=False)]
        if only_new:
            view = view[view.new_today]
        if verdicts:
            view = view[view.verdict.isin(verdicts)]
        if "genuine" in view.columns and st.checkbox("Hide high-risk companies (red flags)", value=False):
            view = view[view.genuine.fillna("") != "High risk"]
        if "deals_90d" in view.columns and st.checkbox("Only stocks with net bulk/block buying (90 days)"):
            view = view[view.deals_net_cr > 0]

        cols = ["symbol", "name", "price", "chg_1d", "score", "rs_rating", "trend_points", "ret_1m",
                "ret_3m", "ret_6m", "ret_12m", "ret_3y", "pct_from_high", "vol_ratio", "vol_spike",
                "adx14", "rsi14", "turnover_cr", "new_today", "signals"]
        if show_fund:
            cols = (["symbol", "name", "sector", "brief", "verdict", "fund_notes", "genuine", "red_flags"] + cols[2:-1]
                    + ["mcap_cr", "pe", "roe", "roce", "de", "sales_g3y", "profit_g3y", "promoter",
                       "promoter_chg_1y", "fii", "fii_chg_1y", "dii", "dii_chg_1y", "mf_pct", "mf_chg_1y",
                       "mf_schemes", "top_mf", "public", "deals_90d", "deals_net_cr", "last_deal",
                       "actions", "signals"])
            cols = [c for c in cols if c in view.columns]
        full_cols = [c for c in cols if c in view.columns]
        if PHONE:
            all_cols_m = st.toggle("Show all columns (swipe the table sideways)", key="picks_allcols")
            if not all_cols_m:
                cols = [c for c in ["symbol", "rs_rating", "ret_3m", "verdict"]
                        if c in view.columns and (show_fund or c != "verdict")]
            st.caption("👆 Tap a row (the box at its left edge) to see every detail of that stock below the table.")
        show = view[cols].copy()
        for p in [c for c in ["chg_1d", "ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_3y", "pct_from_high"] if c in show.columns]:
            show[p] = show[p] * 100
        pc = lambda label: st.column_config.NumberColumn(label, format="%.1f%%")
        pick_cfg = {
                "symbol": "Symbol", "name": "Company",
                "price": st.column_config.NumberColumn("Price ₹", format="%.2f"),
                "chg_1d": pc("Day"), "ret_1m": pc("1M"), "ret_3m": pc("3M"), "ret_6m": pc("6M"),
                "ret_12m": pc("12M"), "ret_3y": pc("3Y"), "pct_from_high": pc("From 52W high"),
                "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
                "rs_rating": st.column_config.NumberColumn("RS", help="Momentum rank vs all stocks, 1-99"),
                "trend_points": st.column_config.NumberColumn("Trend /8"),
                "vol_ratio": st.column_config.NumberColumn("Vol 20d/100d", format="%.2fx"),
                "vol_spike": st.column_config.NumberColumn("Vol today/20d", format="%.2fx"),
                "adx14": st.column_config.NumberColumn("ADX", format="%.0f"),
                "rsi14": st.column_config.NumberColumn("RSI", format="%.0f"),
                "turnover_cr": st.column_config.NumberColumn("Traded ₹Cr/day", format="%.1f"),
                "new_today": st.column_config.CheckboxColumn("New"),
                "signals": "Signals",
                "sector": "Sector", "brief": st.column_config.TextColumn("Business", width="medium"),
                "verdict": st.column_config.TextColumn("Fundamentals", help="Strict verdict, see below"),
                "fund_notes": st.column_config.TextColumn("Why", width="medium"),
                "mcap_cr": st.column_config.NumberColumn("MCap ₹Cr", format="%,.0f"),
                "pe": st.column_config.NumberColumn("P/E", format="%.1f"),
                "roe": st.column_config.NumberColumn("ROE %", format="%.1f"),
                "roce": st.column_config.NumberColumn("ROCE %", format="%.1f"),
                "de": st.column_config.NumberColumn("Debt/Eq", format="%.2f"),
                "sales_g3y": st.column_config.NumberColumn("Sales 3Y %", format="%.0f"),
                "profit_g3y": st.column_config.NumberColumn("Profit 3Y %", format="%.0f"),
                "promoter": st.column_config.NumberColumn("Promoter %", format="%.1f"),
                "promoter_chg_1y": st.column_config.NumberColumn("Prom Δ1Y", format="%+.1f"),
                "fii": st.column_config.NumberColumn("FII %", format="%.1f"),
                "fii_chg_1y": st.column_config.NumberColumn("FII Δ1Y", format="%+.1f"),
                "dii": st.column_config.NumberColumn("DII %", format="%.1f"),
                "dii_chg_1y": st.column_config.NumberColumn("DII Δ1Y", format="%+.1f"),
                "public": st.column_config.NumberColumn("Public %", format="%.1f"),
                "actions": st.column_config.TextColumn("Upcoming actions", width="medium"),
                "genuine": st.column_config.TextColumn("Company check", help="Clean / Caution / High risk"),
                "red_flags": st.column_config.TextColumn("Red flags", width="medium"),
                "mf_pct": st.column_config.NumberColumn("MF %", format="%.2f",
                                                        help="Mutual funds holding ≥1% each, latest quarter"),
                "mf_chg_1y": st.column_config.NumberColumn("MF Δ1Y", format="%+.2f"),
                "mf_schemes": st.column_config.NumberColumn("MF schemes"),
                "top_mf": st.column_config.TextColumn("Top funds", width="medium"),
                "deals_90d": st.column_config.NumberColumn("Bulk/block deals 90d"),
                "deals_net_cr": st.column_config.NumberColumn("Deals net ₹Cr", format="%+.1f",
                                                              help="Buy value minus sell value in bulk/block deals"),
                "last_deal": st.column_config.TextColumn("Latest deal", width="medium"),
            }
        if PHONE:
            sel_ = st.dataframe(show, hide_index=True, width="stretch", height=420, column_config=pick_cfg,
                                on_select="rerun", selection_mode="single-row", key="picks_table_m")
            rows_ = sel_.selection.rows if sel_ is not None else []
            if rows_:
                rec = view.iloc[rows_[0]]
                with st.container(border=True):
                    st.markdown(f"### {rec['symbol']}  \n{rec.get('name', '')}")
                    lines = []
                    for c_ in full_cols:
                        if c_ in ("symbol", "name"):
                            continue
                        v_ = rec[c_]
                        if v_ is None or (isinstance(v_, float) and pd.isna(v_)) or v_ == "":
                            continue
                        cfg_ = pick_cfg.get(c_, c_)
                        lab_ = cfg_ if isinstance(cfg_, str) else (cfg_.get("label") or c_)
                        if c_ in ("chg_1d", "ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_3y", "pct_from_high"):
                            txt_ = f"{v_ * 100:+.1f}%"
                        elif isinstance(v_, (bool, np.bool_)):
                            txt_ = "Yes" if v_ else "No"
                        elif isinstance(v_, (int, float, np.integer, np.floating)):
                            txt_ = f"{v_:,.2f}".rstrip("0").rstrip(".")
                        else:
                            txt_ = str(v_)
                        lines.append(f"**{lab_}:** {txt_}")
                    st.markdown("  \n".join(lines))
                    st.button(f"🔎 Full analysis of {rec['symbol']}", key="m_pick_full", type="primary",
                              on_click=go_stock, args=(rec["ticker"],))
        else:
            drill_df(show, view.ticker, "picks_tbl", hide_index=True, width="stretch", height=560, column_config=pick_cfg)
        st.download_button("Download CSV", view.to_csv(index=False), f"momentum_{res.scan_date.iloc[0]}.csv")

        with st.expander("How the score works"):
            st.markdown("""
- **RS rating (35%)**: weighted 3/6/9/12-month return, ranked against every stock scanned (99 = top 1%).
- **Trend checks (25%)**: price above 150 and 200 SMA, 150 > 200, 200 SMA rising, 50 EMA > 150 SMA,
  price above 50 EMA, at least 30% above 52-week low, within 25% of 52-week high, RS ≥ your minimum.
- **Near 52-week high (15%)**, **volume expansion 20d vs 100d (10%)**, **ADX trend strength (10%)**,
  **share of up months in the last year (5%)**.
- **Fundamentals verdict (strict)**: 9 checks: ROE ≥ 15%, ROCE ≥ 15%, Debt/Equity ≤ 0.5,
  3-year sales growth ≥ 12%, 3-year profit growth ≥ 12%, profitable, promoter holding ≥ 50%,
  promoter not cut by more than 2 points in a year, FII+DII not cut by more than 2 points in a year.
  **Strong** = at least 7 pass and at most one fails. **Weak** if any red flag: loss-making,
  Debt/Equity > 1, promoter sold more than 5 points, or 3-year profits shrinking.
  **Insufficient data** if fewer than 6 checks could be measured. Δ1Y = change in holding over 4 quarters.
- **Signals**: *52W breakout* (closed at a new 52-week high), *Volume surge* (volume ≥ 2x the 20-day
  average on an up day), *Stage-2 trend* (all 8 checks), *Multibagger pace* (12-month return ≥ 100% with
  trend intact), *Strong week* (up more than 5% this week, above 20 EMA).
""")

@st.cache_data(ttl=3600, show_spinner=False)
def search_options() -> list[str]:
    opts = {}
    lst = ROOT / "data" / "nse_equity_list.csv"
    if lst.exists():
        u = pd.read_csv(lst)
        opts.update({f"{s}.NS": f"{s} — {n}" for s, n in zip(u.symbol, u.name)})
    for t, n in zip(res.ticker, res.name):
        opts.setdefault(t, f"{t.split('.')[0]} — {n}" if n != t else t.split(".")[0])
    return [f"{v}  [{k}]" for k, v in sorted(opts.items(), key=lambda kv: kv[1])]


with tab_detail:
    if _tab_open(tab_detail):
        import fundamentals as fund_mod
        import stock_report as rep

        @st.cache_data(ttl=6 * 3600, show_spinner=False)
        def fund_for(tk: str) -> dict:
            return fund_mod.get_fundamentals([tk], progress=lambda *_: None).get(tk, {})

        @st.cache_data(ttl=6 * 3600, show_spinner=False)
        def extras_for(sym: str) -> dict:
            return rep.screener_extras(sym)

        @st.cache_data(ttl=3600, show_spinner=False)
        def news_for(sym: str) -> pd.DataFrame:
            return rep.announcements(sym)

        @st.cache_data(ttl=6 * 3600, show_spinner=False)
        def reaction_for(tk: str, _df: pd.DataFrame) -> pd.DataFrame:
            return rep.results_reaction(tk, _df)

        def _compare():
            opts = search_options()
            idx = {o.split("[")[-1].rstrip("]"): o for o in opts}
            dflt = [idx[t] for t in picks.ticker.head(2) if t in idx]
            chosen_c = st.multiselect("Pick 2 or 3 stocks to compare", opts, default=dflt, max_selections=3,
                                      key="cmp_pick")
            tks = [re.search(r"\[(.+)\]$", c).group(1) for c in chosen_c]
            if len(tks) < 2:
                st.info("Choose at least two stocks.")
                return
            per = st.radio("Chart period", ["3mo", "6mo", "1y", "3y"], index=2, horizontal=True, key="cmp_per")
            fig_c = go.Figure()
            rows_c = []
            for t in tks:
                h_ = history(t, per)
                if h_.empty:
                    continue
                fig_c.add_scatter(x=h_.index, y=h_.Close / h_.Close.iloc[0] * 100, name=t.split(".")[0], mode="lines")
                r_ = res[res.ticker == t]
                r_ = r_.iloc[0].to_dict() if not r_.empty else {}
                f_ = r_ if r_.get("pe") is not None and pd.notna(r_.get("pe")) else fund_for(t)
                inf_ = info(t)
                ts_ = rep.trend_stage(history(t, "2y"))
                pct = lambda v: f"{v:+.1%}" if v is not None and pd.notna(v) else "-"
                num = lambda v, fmt="{:,.1f}": fmt.format(v) if v is not None and pd.notna(v) else "-"
                rows_c.append({
                    "Stock": t.split(".")[0], "Company": (r_.get("name") or inf_.get("shortName") or "")[:30],
                    "Price ₹": num(h_.Close.iloc[-1], "{:,.2f}"),
                    "1 month": pct(h_.Close.iloc[-1] / h_.Close.iloc[max(0, len(h_) - 22)] - 1),
                    "3 months": pct(h_.Close.iloc[-1] / h_.Close.iloc[max(0, len(h_) - 64)] - 1),
                    f"{per} return": pct(h_.Close.iloc[-1] / h_.Close.iloc[0] - 1),
                    "Trend": ts_.get("stage", "-"), "Rating": r_.get("ta_rating") or "-",
                    "RS rating (99 best)": num(r_.get("rs_rating"), "{:.0f}"),
                    "Sector": f_.get("sector") or inf_.get("sector") or "-",
                    "Market cap ₹ Cr": num(f_.get("mcap_cr"), "{:,.0f}"),
                    "P/E": num(f_.get("pe")), "ROE %": num(f_.get("roe")), "ROCE %": num(f_.get("roce")),
                    "Debt / equity": num(f_.get("de"), "{:.2f}"), "Sales growth 3Y %": num(f_.get("sales_g3y")),
                    "Profit growth 3Y %": num(f_.get("profit_g3y")), "Promoter %": num(f_.get("promoter")),
                    "Fundamentals": f_.get("verdict") or "-", "Company check": f_.get("genuine") or "-",
                })
            fig_c.update_layout(height=380, margin=dict(l=10, r=10, t=30, b=10), yaxis_title="Growth of ₹100",
                                legend=dict(orientation="h", y=1.08), hovermode="x unified")
            show_chart(fig_c)
            if rows_c:
                cmp_df = pd.DataFrame(rows_c).set_index("Stock").T
                st.table(cmp_df)  # a fixed table: nothing moves when touched
                st.caption("P/E: lower is cheaper. ROE / ROCE: higher means the business earns more on its money. "
                           "Debt / equity under 1 is comfortable. Tap a stock name in any table to open its full page.")

        def _search():
            if st.radio("Mode", [T("🔍 One stock"), T("⚖️ Compare 2-3 stocks")], horizontal=True, key="search_mode",
                        label_visibility="collapsed").startswith("⚖️"):
                _compare()
                return
            opts = search_options()
            default = next((i for i, o in enumerate(opts) if picks.ticker.head(1).tolist()
                            and o.endswith(f"[{picks.ticker.iloc[0]}]")), 0)
            go_tk = st.session_state.pop("goto_ticker", None)
            if go_tk:
                match = next((o for o in opts if o.endswith(f"[{go_tk}]")), None)
                if match:
                    st.session_state["search_pick"], st.session_state["search_typed"] = match, ""
                else:
                    st.session_state["search_typed"] = go_tk
            if "search_pick" not in st.session_state and opts:
                st.session_state["search_pick"] = opts[default]
            back = st.session_state.get("drill_back")
            if back:
                def _go_back():
                    st.session_state["main_tab"] = st.session_state.pop("drill_back", None)
                st.button(f"← Back to {back}", on_click=_go_back, key="drill_back_btn")
            s1, s2 = st.columns([3, 2])
            chosen = s1.selectbox("Search a stock (type a name or symbol)", opts, key="search_pick")
            typed = s2.text_input("...or any ticker, e.g. SGMART or BSE code 512329.BO", key="search_typed")
            tk = norm_ticker(typed) if typed else re.search(r"\[(.+)\]$", chosen).group(1)
            sym = tk.split(".")[0]

            full = history(tk, "max")
            if full.empty:
                st.warning(f"No price data for {tk}. Check the symbol (BSE-only stocks need the BSE code + .BO).")
                return
            inf = info(tk)
            with st.spinner("Fetching fundamentals, peers and announcements..."):
                f = fund_for(tk)
                ex = extras_for(sym)

            last, prev = full.Close.iloc[-1], full.Close.iloc[-2]
            st.header(f"{inf.get('longName') or sym}  ({tk})")
            hdr = st.columns(5)
            hdr[0].metric("Price", f"₹{last:,.2f}", f"{last / prev - 1:+.2%}")
            hdr[1].metric("Sector", f.get("sector") or inf.get("sector") or "-")
            hdr[2].metric("Industry", (f.get("industry") or inf.get("industry") or "-")[:28])
            hdr[3].metric("Market cap", f"₹{f['mcap_cr']:,.0f} Cr" if f.get("mcap_cr") else fmt_cr(inf.get("marketCap")))
            if hdr[4].button("Add to live watchlist", width="stretch"):
                save_watchlist(load_watchlist() + [tk])
                st.toast(f"Added {tk}")
            company_simple_card(sym, inf.get("longName") or sym, f, inf, ex, compact=True)
            ev_f = scanner.RESULTS_DIR / "events.csv"
            if ev_f.exists():
                try:
                    evs = pd.read_csv(ev_f)
                    evs = evs[evs.ticker == tk]
                    for e_ in evs.itertuples():
                        st.info(f"📅 **{e_.event}:** {pd.Timestamp(e_.date):%d %b %Y}")
                except Exception:
                    pass
            if st.session_state.get("user_email") and _secret("SUBSCRIBERS_URL"):
                with st.expander(f"🔔 E-mail me when {sym} reaches a price"):
                    a1, a2, a3 = st.columns([1, 1, 1])
                    cond_ = a1.radio("When the price goes", ["above", "below"], horizontal=True, key=f"al_c_{tk}")
                    lp_ = float(full["Close"].iloc[-1])
                    apx = a2.number_input("Price ₹", 0.01, 1e7, round(lp_ * (1.05 if cond_ == "above" else 0.95), 2),
                                          key=f"al_p_{tk}")
                    a3.write("")
                    if a3.button("Set alert", key=f"al_b_{tk}", type="primary"):
                        import alerts as alerts_mod
                        try:
                            ok_ = alerts_mod.add(_secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"),
                                                 st.session_state["user_email"], tk, cond_, apx)
                        except Exception:
                            ok_ = False
                        (st.success if ok_ else st.error)(
                            f"Done. We'll e-mail {st.session_state['user_email']} once when {sym} goes {cond_} "
                            f"₹{apx:,.2f} (checked every 30 minutes in market hours)." if ok_ else
                            "Couldn't save the alert right now. Please try again later.")

            # ---- trend stage
            ts = rep.trend_stage(full)
            color = {"Uptrend": st.success, "Downtrend": st.error}.get(ts["stage"], st.warning)
            color(f"### Trend stage: {ts['stage']}\n{ts['detail']}")
            t = st.columns(6)
            t[0].metric("Short term (days)", ts.get("short_term", "-"))
            t[1].metric("Medium term (weeks)", ts.get("medium_term", "-"))
            t[2].metric("Long term (months)", ts.get("long_term", "-"))
            t[3].metric("Support (40d low)", f"₹{ts['support']:,.2f}" if "support" in ts else "-")
            t[4].metric("Resistance (40d high)", f"₹{ts['resistance']:,.2f}" if "resistance" in ts else "-")
            t[5].metric("RSI / ADX", f"{ts.get('rsi', 0):.0f} / {ts.get('adx', 0):.0f}")
            with st.expander("Why this stage, and how it changed over the last year"):
                for r_ in ts["reasons"]:
                    st.markdown(f"- {r_}")
                sh = rep.stage_history(full)
                if not sh.empty:
                    st.dataframe(sh.iloc[::-1], hide_index=True, width="stretch")

            rating_card(full, sym, title="Technical rating (medium term, weeks to months)")

            import swing as swing_mod
            today_sw, past_sw = swing_mod.analyze(
                    full, regime=swing_mod.market_regime(history("^NSEI", "5y")),
                    min_turnover=0 if tk.endswith(".BO") else swing_mod.MIN_TURNOVER_CR)
            if today_sw:
                for z in today_sw:
                    if z.get("filtered"):
                        st.caption(f"Watchlist: {z['setup']} pattern formed, but {z['filtered']}.")
                        continue
                    q_ = swing_mod.position_size(capital, risk_pct, z["entry"], z["stop"])
                    st.info(f"**Swing setup today: {z['setup']}** — entry ₹{z['entry']:,.2f}, stop ₹{z['stop']:,.2f}, "
                            f"Target 1 ₹{z['target1']:,.2f} (sell half), Target 2 ₹{z['target']:,.2f} "
                            f"(risk {z['risk_pct']:.1%}); {q_:,} shares for your capital/risk.")
            else:
                st.caption(f"No swing setup on this stock today (market, volatility and liquidity filters applied; the "
                           f"RS ≥ {swing_mod.MIN_RS} filter and the market-breadth check are applied in the Swing trades tab).")
            if past_sw:
                ps = swing_mod.summarize_trades(pd.DataFrame(past_sw))
                ps["win_rate"] *= 100
                with st.expander("How swing setups worked on this stock (last 2 years)"):
                    st.dataframe(ps, hide_index=True, width="stretch",
                                 column_config={"win_rate": st.column_config.NumberColumn("Win rate", format="%.0f%%"),
                                                "avg_r": st.column_config.NumberColumn("Avg R", format="%+.2f")})
            period = st.radio("Chart period", ["6M", "1Y", "2Y", "5Y", "Max"], index=1, horizontal=True)
            n = {"6M": 126, "1Y": 252, "2Y": 504, "5Y": 1260, "Max": len(full)}[period]
            fig = price_chart(full.iloc[-n:], f"{sym} daily")
            if "support" in ts:
                fig.add_hline(y=ts["support"], line_dash="dot", line_color="#22c55e", row=1, col=1)
                fig.add_hline(y=ts["resistance"], line_dash="dot", line_color="#ef4444", row=1, col=1)
            show_chart(fig)

            sec_bus, sec_fund, sec_peer, sec_deal, sec_past, sec_future = st.tabs(
                ["Business", "Fundamentals", "Peers", "Bulk & block deals", "Past performance", "Future & plans"])

            with sec_deal:
                try:
                    import deals as deals_mod
                    dd = deals_mod.for_symbol(sym, 365)
                except Exception as e:
                    dd = pd.DataFrame()
                    st.caption("Bulk and block deals are not available right now."); print("[deals]", e)
                if dd.empty:
                    st.info("No bulk or block deals on NSE in the last 12 months.")
                else:
                    churn = deals_mod.churn_mask(dd)
                    if churn.any():
                        st.caption(f"{int(churn.sum())} deals are same-day buy+sell by the same client (trading churn, "
                                   "usually high-frequency traders). They are shown but left out of the totals.")
                    raw_val = dd.qty.fillna(0) * dd.price.fillna(0) / 1e7
                    val = raw_val.where(~churn, 0)
                    b_, s_ = val[dd.side == "BUY"].sum(), val[dd.side == "SELL"].sum()
                    k_ = st.columns(3)
                    k_[0].metric("Deals (12 months)", len(dd))
                    k_[1].metric("Bought ₹Cr", f"{b_:,.1f}")
                    k_[2].metric("Sold ₹Cr", f"{s_:,.1f}", f"net {b_ - s_:+,.1f}")
                    show_d = dd.assign(value_cr=raw_val, churn=churn)
                    st.dataframe(show_d[["date", "kind", "side", "client", "qty", "price", "value_cr", "churn"]], hide_index=True,
                                 width="stretch",
                                 column_config={"qty": st.column_config.NumberColumn("Quantity", format="%,.0f"),
                                                "price": st.column_config.NumberColumn("Price ₹", format="%.2f"),
                                                "value_cr": st.column_config.NumberColumn("Value ₹Cr", format="%.2f"),
                                            "churn": st.column_config.CheckboxColumn("Same-day churn")})

            with sec_bus:
                company_simple_card(sym, inf.get("longName") or sym, f, inf, ex)
                if f.get("brief"):
                    st.markdown(f"**What it does:** {f['brief']}")
                if inf.get("longBusinessSummary"):
                    st.write(inf["longBusinessSummary"])
                elif ex.get("about"):
                    st.write(ex["about"])
                facts = {"Sector": inf.get("sector"), "Industry": inf.get("industry"),
                         "Employees": f"{inf['fullTimeEmployees']:,}" if inf.get("fullTimeEmployees") else None,
                         "Head office": ", ".join(x for x in [inf.get("city"), inf.get("state")] if x) or None}
                facts = {k: v for k, v in facts.items() if v}
                if facts:
                    st.markdown("  \n".join(f"**{k}:** {v}" for k, v in facts.items()))
                if ex.get("ratios"):
                    st.markdown("#### Key numbers")
                    rk = list(ex["ratios"].items())
                    for i0 in range(0, len(rk), 3 if PHONE else 5):
                        cc_ = st.columns(3 if PHONE else 5)
                        for c_, (k, v) in zip(cc_, rk[i0:i0 + (3 if PHONE else 5)]):
                            c_.metric(k, v)
                if ex.get("pros") or ex.get("cons"):
                    pc1, pc2 = st.columns(2)
                    with pc1:
                        st.markdown("#### 👍 Strengths")
                        st.markdown("\n".join(f"- {x}" for x in ex.get("pros", [])) or "-")
                    with pc2:
                        st.markdown("#### 👎 Weaknesses")
                        st.markdown("\n".join(f"- {x}" for x in ex.get("cons", [])) or "-")
                st.caption("Sources: company filings via NSE, Yahoo Finance and screener.in, compiled by Aasha Signals.")

            with sec_fund:
                company_simple_card(sym, inf.get("longName") or sym, f, inf, ex)
                if f.get("verdict"):
                    box = {"Strong": st.success, "Average": st.warning}.get(f["verdict"], st.error)
                    box(f"**Fundamentals: {f['verdict']}** ({f.get('fund_pass')}/{f.get('fund_checked')} strict checks). "
                        f"{f.get('fund_notes', '')}")
                if f.get("genuine"):
                    gbox = {"Clean": st.success, "Caution": st.warning}.get(f["genuine"], st.error)
                    gbox(f"**Company check: {f['genuine']}** — {f.get('red_flags', '')}")
                pct = lambda v: f"{v:.1f}%" if v is not None else "-"
                grid = [("P/E", f"{f['pe']:.1f}" if f.get("pe") else "-"), ("ROE", pct(f.get("roe"))),
                        ("ROCE", pct(f.get("roce"))), ("Debt/Equity", f"{f['de']:.2f}" if f.get("de") is not None else "-"),
                        ("Profit margin", pct(f.get("margin"))), ("Sales growth 3Y", pct(f.get("sales_g3y"))),
                        ("Profit growth 3Y", pct(f.get("profit_g3y"))), ("Dividend yield", pct(f.get("div_yield"))),
                        ("Book value", f"₹{f['book_value']:,.1f}" if f.get("book_value") else "-"),
                        ("P/B", f"{inf['priceToBook']:.1f}" if inf.get("priceToBook") else "-")]
                g = st.columns(5)
                for i, (lbl, val) in enumerate(grid):
                    g[i % 5].metric(lbl, val)
                st.subheader("Shareholding (latest quarter, change over 1 year)")
                h = st.columns(5)
                for i, (lbl, key) in enumerate([("Promoter", "promoter"), ("FII", "fii"), ("DII", "dii"), ("Public", "public")]):
                    if f.get(key) is not None:
                        chg = f.get(key + "_chg_1y")
                        h[i].metric(lbl, f"{f[key]:.2f}%", f"{chg:+.2f} pts" if chg is not None else None)
                if f.get("mf_pct") is not None:
                    m_ = st.columns(3)
                    m_[0].metric("Mutual funds", f"{f['mf_pct']:.2f}%",
                                 f"{f['mf_chg_1y']:+.2f} pts in 1Y" if f.get("mf_chg_1y") is not None else None)
                    m_[1].metric("MF schemes holding ≥1%", f.get("mf_schemes", 0))
                    if f.get("top_mf"):
                        m_[2].markdown("**Top funds**  \n" + f["top_mf"].replace(" | ", "  \n"))
                if f.get("shareholders"):
                    c_ = f.get("shareholders_chg_1y")
                    h[4].metric("Shareholders", f"{f['shareholders']:,.0f}", f"{c_:+.0%}" if c_ is not None else None)
                q = ex.get("quarters")
                if isinstance(q, pd.DataFrame) and not q.empty:
                    st.subheader("Quarterly results (₹ Cr)")
                    st.dataframe(q, width="stretch")
                p1, p2 = st.columns(2)
                if f.get("pros"):
                    p1.markdown("**Pros**\n" + "\n".join(f"- {x}" for x in f["pros"]))
                if f.get("cons"):
                    p2.markdown("**Cons**\n" + "\n".join(f"- {x}" for x in f["cons"]))

            with sec_peer:
                peers = ex.get("peers")
                if isinstance(peers, pd.DataFrame) and not peers.empty:
                    st.dataframe(peers, hide_index=True, width="stretch")
                else:
                    same = res[(res.get("industry") == f.get("industry"))] if "industry" in res.columns and f.get("industry") else pd.DataFrame()
                    if not same.empty:
                        st.caption("Peers from today's scan in the same industry:")
                        st.dataframe(same[["ticker", "price", "score", "ret_12m", "verdict"]], hide_index=True)
                    else:
                        st.info("Peer list not available for this stock.")

            with sec_past:
                perf = rep.performance(full)
                pm = st.columns(len(perf))
                for i, (k_, v_) in enumerate(perf.items()):
                    pm[i].metric(k_, f"{v_:+.0%}" if pd.notna(v_) else "-")
                yr = rep.yearly_returns(full)
                figy = go.Figure(go.Bar(x=yr.Year.astype(str), y=yr.Return * 100,
                                        marker_color=["#22c55e" if v >= 0 else "#ef4444" for v in yr.Return]))
                figy.update_layout(title="Calendar-year returns (%)", height=320, xaxis_type="category", xaxis_categoryorder="category ascending", margin=dict(l=10, r=10, t=40, b=10))
                show_chart(figy)
                st.subheader("How the stock reacted to quarterly results")
                rr = reaction_for(tk, full)
                if rr.empty:
                    st.info("No past result dates found.")
                else:
                    st.caption(f"Average next-day move {rr['Next day'].mean():+.1%}, next 20 days {rr['Next 20 days'].mean():+.1%}, "
                               f"up after {int((rr['Next 5 days'] > 0).sum())} of {len(rr)} results (5-day).")
                    show_rr = rr.copy()
                    for col in ["Next day", "Next 5 days", "Next 20 days"]:
                        show_rr[col] = show_rr[col] * 100
                    st.dataframe(show_rr, hide_index=True, width="stretch",
                                 column_config={c_: st.column_config.NumberColumn(c_, format="%+.1f%%")
                                                for c_ in ["Next day", "Next 5 days", "Next 20 days"]})

            with sec_future:
                if f.get("actions"):
                    st.info("**Upcoming:**  \n" + "  \n".join(f["actions"]))
                av = rep.analyst_view(inf)
                if av:
                    a_ = st.columns(len(av))
                    for i, (k_, v_) in enumerate(av.items()):
                        a_[i].metric(k_, f"{v_:,.0f}" if isinstance(v_, (int, float)) else str(v_).title())
                news = news_for(sym)
                if not news.empty:
                    strat = news[news.strategic]
                    st.subheader("Strategic moves and plans (last 6 months)")
                    st.caption("Announcements about expansion, capex, orders, acquisitions, fund raising, bonus/split, "
                               "investor presentations.")
                    if strat.empty:
                        st.write("None in the last 6 months.")
                    else:
                        st.dataframe(strat[["date", "subject", "details", "link"]], hide_index=True, width="stretch",
                                     column_config={"link": st.column_config.LinkColumn("Filing")})
                    with st.expander(f"All announcements ({len(news)})"):
                        st.dataframe(news[["date", "subject", "details", "link"]], hide_index=True, width="stretch",
                                     column_config={"link": st.column_config.LinkColumn("Filing")})
                else:
                    st.caption("NSE announcements not available for this stock.")
                if ex.get("documents"):
                    st.subheader("Management commentary")
                    st.caption("Concall transcripts and annual reports are where companies explain future strategy.")
                    for d in ex["documents"]:
                        st.markdown(f"- {d['type']}: [{d['title']}]({d['link']})")

        _search()

with tab_live:
    if _tab_open(tab_live):
        if st.session_state.get("user_email") and _secret("SUBSCRIBERS_URL"):
            with st.expander("🔔 My price alerts"):
                import alerts as alerts_mod
                try:
                    my_al = alerts_mod.mine(_secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"),
                                            st.session_state["user_email"])
                except Exception:
                    my_al = None
                if my_al is None:
                    st.caption("Alerts aren't available right now.")
                elif not my_al:
                    st.caption("No alerts yet. Open a stock in Stock search and use '🔔 E-mail me when...'.")
                for a_ in my_al or []:
                    c_a, c_b = st.columns([4, 1])
                    c_a.write(f"**{a_['ticker'].split('.')[0]}** {a_['cond']} ₹{float(a_['price']):,.2f}")
                    if c_b.button("Delete", key=f"al_del_{a_['id']}"):
                        alerts_mod.set_status(_secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"), a_["id"],
                                              "deleted", st.session_state["user_email"])
                        st.rerun()
        wl = load_watchlist()
        l1, l2 = st.columns([3, 1])
        add = l1.text_input("Add tickers to watchlist (comma separated)", placeholder="SGMART, RVNL, 512329.BO")
        if l2.button("Add", width="stretch") and add:
            save_watchlist(wl + [norm_ticker(x) for x in add.split(",") if x.strip()])
            st.rerun()
        include_top = st.checkbox("Also track today's top 10 picks", value=True)
        alert_pct = st.number_input("Highlight if up more than (%) today", 0.0, 20.0, 3.0, 0.5)
        if wl:
            rm = st.multiselect("Remove from watchlist", wl)
            if rm and st.button("Remove selected"):
                save_watchlist([w for w in wl if w not in rm])
                st.rerun()

        track = tuple(dict.fromkeys(wl + (picks.ticker.head(10).tolist() if include_top else [])))

        @st.fragment(run_every=60)
        def live_table():
            if not track:
                st.info("Add tickers above to start tracking.")
                return
            q = live_quotes(track)
            if q.empty or "price" not in q:
                st.warning("No live data right now.")
                return
            q = q.merge(res[["ticker", "price", "score"]].rename(columns={"price": "scan_price"}),
                        on="ticker", how="left")
            q["since_scan"] = q.price / q.scan_price - 1
            alerts = q[(q.change * 100 >= alert_pct) | q.new_52w_high.fillna(False)]
            for _, a in alerts.iterrows():
                why = "new 52-week high" if a.new_52w_high else f"up {a.change:.1%} today"
                st.success(f"**{a.ticker}** ₹{a.price:,.2f}: {why}")
            q["change"] *= 100
            q["since_scan"] *= 100
            drill_df(q[["ticker", "price", "change", "since_scan", "day_high", "day_low", "volume",
                            "high_52w", "new_52w_high", "score", "updated"]], q.ticker, "live_tbl",
                         hide_index=True, width="stretch",
                         column_config={"price": st.column_config.NumberColumn("Price ₹", format="%.2f"),
                                        "change": st.column_config.NumberColumn("Today", format="%+.2f%%"),
                                        "since_scan": st.column_config.NumberColumn("Since scan", format="%+.2f%%"),
                                        "day_high": st.column_config.NumberColumn("Day high", format="%.2f"),
                                        "day_low": st.column_config.NumberColumn("Day low", format="%.2f"),
                                        "high_52w": st.column_config.NumberColumn("52W high", format="%.2f"),
                                        "new_52w_high": st.column_config.CheckboxColumn("New 52W high"),
                                        "score": st.column_config.NumberColumn("Scan score", format="%.0f")})
            st.caption(f"Refreshes every 60 seconds. Last refresh {dt.datetime.now():%H:%M:%S}.")

        live_table()

with tab_hist:
    if _tab_open(tab_hist):
        import track as track_mod

        st.subheader(T("🏆 Live track record: how our signals did afterwards"))
        st.caption("Every swing setup and every new momentum pick is written down the day it appears and then "
                   "followed with real prices: did it hit the target, the stop-loss, or is it still open? Nothing is "
                   "edited later, so this is an honest forward test, not a back-test. Swing trades follow the "
                   "setup's own stop, target and maximum holding days; momentum picks are followed for about a month. "
                   "Note: a fault stopped the app from writing down new momentum picks from 15 to 24 Dec 2026. They were "
                   "added on 28 Dec from the lists the app had saved on each of those days, winners and losers alike.")
        tlog = pd.read_csv(track_mod.LOG) if track_mod.LOG.exists() else pd.DataFrame()
        if tlog.empty:
            st.info("The track record starts with the next daily scan.")
        else:
            try:
                _sw_ = tlog[tlog.kind.astype(str).str.startswith("Swing")
                            & (tlog.date >= (dt.date.today() - dt.timedelta(days=45)).isoformat())]
                _sw_tks = tuple(sorted(_sw_.ticker.unique()))
                closes_ = signal_prices(tuple(sorted(tlog.ticker.unique())), str(tlog.date.min()), live=_sw_tks)
                ev = track_mod.evaluate(tlog, closes_)
            except Exception as e:
                ev = pd.DataFrame()
                st.warning("Prices are not available right now. Please check again in a few minutes."); print("[prices]", e)
            if not ev.empty:
                nifty = closes_.get("^NSEI")
                def _nifty_ret(r_):
                    if nifty is None or nifty.empty:
                        return None
                    after = nifty[nifty.index.date > dt.date.fromisoformat(r_["date"])]
                    if after.empty:
                        return None
                    n_ = int(r_["days"] or len(after)) or 1
                    base = nifty[nifty.index.date <= dt.date.fromisoformat(r_["date"])].Close
                    return after.Close.iloc[min(n_, len(after)) - 1] / base.iloc[-1] - 1 if len(base) else None
                ev["nifty_ret"] = ev.apply(_nifty_ret, axis=1)
                ev.loc[ev.ret.isna(), "nifty_ret"] = np.nan   # compare only trades that were actually bought
                new_rules = (ev.get("entry_type", pd.Series("", index=ev.index)).astype(str) == "buy_stop")
                swing_ = ev.kind.str.startswith("Swing")
                groups_ = [("Swing setups, current rules (buy above the signal day's high)", swing_ & new_rules),
                           ("Swing setups, old rules (before 9 Dec 2026, bought at the signal day's close)",
                            swing_ & ~new_rules),
                           ("Momentum picks", ev.kind == "Momentum pick")]
                for title_, mask_ in groups_:
                    e_ = ev[mask_]
                    if e_.empty:
                        continue
                    since = dt.date.fromisoformat(str(e_.date.min())).strftime("%d %b %Y")
                    skipped = int((e_.status == "Not triggered").sum())
                    bought = e_[e_.status != "Not triggered"]
                    closed = bought[bought.status.isin(track_mod.CLOSED)]
                    open_n = int(bought.status.isin(track_mod.OPEN).sum())
                    wins = closed[closed.ret > 0]
                    st.markdown(f"#### {title_} (since {since})")
                    k_ = st.columns(5)
                    k_[0].metric("Signals", len(e_), f"{skipped} never triggered" if skipped else None,
                                 delta_color="off")
                    k_[1].metric("Finished", len(closed), f"{open_n} still open", delta_color="off")
                    k_[2].metric("Win rate (finished)", f"{len(wins) / len(closed):.0%}" if len(closed) else "-")
                    k_[3].metric("Average result (finished)", f"{closed.ret.mean():+.1%}" if closed.ret.notna().any()
                                 else "-")
                    k_[4].metric("Nifty, same days", f"{closed.nifty_ret.mean():+.1%}"
                                 if closed.nifty_ret.notna().any() else "-")
                st.caption("Win rate and average result count finished trades only; open trades change every day. "
                           "Signals that never triggered (the price never crossed the buy level) were never bought, "
                           "so they are not wins or losses.")
                show_ev = ev.sort_values(["date", "kind"], ascending=[False, True]).copy()
                show_ev["symbol"] = show_ev.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
                show_ev["ret"] = show_ev.ret * 100
                show_ev["nifty_ret"] = show_ev.nifty_ret * 100
                tcols = (["date", "symbol", "status", "ret"] if PHONE else
                         ["date", "symbol", "kind", "entry", "stop", "target", "status", "days", "ret", "nifty_ret"])
                drill_df(show_ev[tcols], show_ev.ticker, "track_tbl", hide_index=True, width="stretch", height=420,
                         column_config={
                             "date": "Signal date", "symbol": "Stock", "kind": "Signal", "status": "Result",
                             "entry": st.column_config.NumberColumn("Entry ₹", format="%,.2f"),
                             "stop": st.column_config.NumberColumn("Stop ₹", format="%,.2f"),
                             "target": st.column_config.NumberColumn("Target ₹", format="%,.2f"),
                             "days": st.column_config.NumberColumn("Days"),
                             "ret": st.column_config.NumberColumn("Result %", format="%+.1f%%"),
                             "nifty_ret": st.column_config.NumberColumn("Nifty %", format="%+.1f%%")})
                st.caption(f"Results are after about {track_mod.COST_PCT:.2%} round-trip costs (brokerage, STT, charges), "
                           "use the real buy price when a stock opened above the buy level, and the opening price when "
                           "a stock opened below its stop-loss. Past results don't guarantee future returns.")

        st.markdown("#### 📅 Consistency: stocks that keep qualifying")
        files = sorted(scanner.RESULTS_DIR.glob("scan_*.csv"))
        if len(files) < 2:
            st.info("Run the scan daily; after a few days this shows which stocks keep qualifying "
                    "(sustained momentum, like SG Mart's run, shows up here day after day).")
        else:
            frames = []
            for f in files[-30:]:
                d = pd.read_csv(f, usecols=["scan_date", "ticker", "qualified", "score"])
                frames.append(d[d.qualified])
            h = pd.concat(frames)
            days = h.scan_date.nunique()
            summary = (h.groupby("ticker").agg(days_qualified=("scan_date", "nunique"),
                                               avg_score=("score", "mean"), last_seen=("scan_date", "max"))
                       .sort_values(["days_qualified", "avg_score"], ascending=False).reset_index())
            summary["streak_pct"] = summary.days_qualified / days * 100
            st.write(f"Across the last {days} scans:")
            drill_df(summary, summary.ticker, "hist_tbl", hide_index=True, width="stretch",
                         column_config={"streak_pct": st.column_config.ProgressColumn(
                             "% of scans", min_value=0, max_value=100, format="%.0f%%"),
                             "avg_score": st.column_config.NumberColumn("Avg score", format="%.0f")})


# ============================================================================ paper trading
with tab_paper:
    if _tab_open(tab_paper):
        import paper as pt

        st.subheader(T("Paper trading: practise with virtual ₹10 lakh"))
        st.caption("Buy and sell real NSE stocks with pretend money at live prices (Yahoo, can lag a few minutes). "
                   "0.1% charges per trade are deducted. Set a stop-loss and target and the app closes the trade "
                   "for you when either is reached. No real money, no broker, and not investment advice.")
        pt_url, pt_skey, pt_salt = _secret("SUBSCRIBERS_URL"), _secret("SUBSCRIBERS_KEY"), _secret("UNSUB_SECRET")

        def _pt_save():
            try:
                pt.save(st.session_state["pt_key"], st.session_state["pt_pf"], pt_url, pt_skey)
            except Exception as e:
                st.error("Couldn't save your portfolio just now. Please try again in a minute."); print("[paper save]", e)

        def _pt_price(tk: str) -> float | None:
            try:
                q_ = live_quotes((tk,))
                if not q_.empty and pd.notna(q_.iloc[0].get("price")):
                    return float(q_.iloc[0]["price"])
            except Exception:
                pass
            try:
                h_ = history(tk, "5d")
                return float(h_["Close"].iloc[-1]) if not h_.empty else None
            except Exception:
                return None

        if "pt_pf" not in st.session_state and st.session_state.get("user_email"):
            k_ = pt.user_key(st.session_state["user_email"], "", pt_salt)
            try:
                pf_ = pt.load(k_, pt_url, pt_skey)
            except Exception as e:
                pf_ = None
                st.error("Couldn't open your saved portfolio right now; starting a fresh one for this visit."); print("[paper load]", e)
            st.session_state["pt_key"] = k_
            st.session_state["pt_pf"] = pf_ or pt.new_portfolio(st.session_state.get("user_name")
                                                                or st.session_state["user_email"].split("@")[0])
            if pf_ is None:
                _pt_save()
        if "pt_pf" not in st.session_state:
            with st.form("pt_login"):
                l1, l2 = st.columns(2)
                pt_name = l1.text_input("Your name", max_chars=40)
                pt_pin = l2.text_input("PIN (4 to 6 digits)", type="password", max_chars=6)
                pt_go = st.form_submit_button("Open my portfolio", type="primary")
            st.caption("First time? Pick a name and PIN and a fresh ₹10 lakh portfolio is created. Use the same name "
                       "and PIN on any phone or PC to continue. Keep your PIN to yourself: anyone with both can see "
                       "and trade your practice portfolio.")
            if pt_go:
                if len(pt_name.strip()) < 2 or not pt_pin.isdigit() or not 4 <= len(pt_pin) <= 6:
                    st.error("Enter your name and a PIN of 4 to 6 digits.")
                else:
                    k_ = pt.user_key(pt_name, pt_pin, pt_salt)
                    try:
                        pf_ = pt.load(k_, pt_url, pt_skey)
                    except Exception as e:
                        pf_, err_ = None, e
                        st.error("Couldn't open portfolios right now. Please try again in a minute."); print("[paper]", e)
                    else:
                        new_ = pf_ is None
                        st.session_state["pt_key"] = k_
                        st.session_state["pt_pf"] = pf_ or pt.new_portfolio(pt_name)
                        if new_:
                            _pt_save()
                        st.rerun()
        else:
            pf = st.session_state["pt_pf"]
            h1, h2 = st.columns([4, 1])
            h1.markdown(f"#### 👋 {pf['name']}'s practice portfolio")
            if not st.session_state.get("user_email") and h2.button("Log out", key="pt_logout"):
                for k_ in ("pt_pf", "pt_key"):
                    st.session_state.pop(k_, None)
                st.rerun()

            held = tuple(sorted(pf["positions"]))
            prices = {}
            if held:
                try:
                    q_ = live_quotes(held)
                    prices = {r_["ticker"]: float(r_["price"]) for _, r_ in q_.iterrows() if pd.notna(r_.get("price"))}
                except Exception:
                    prices = {}
            exits = pt.check_exits(pf, prices)
            if exits:
                _pt_save()
                for m_ in exits:
                    st.info("🔔 " + m_)
            sm = pt.summary(pf, prices)
            m_ = st.columns(5)
            m_[0].metric("Portfolio value", pt.inr(sm["equity"]), f"{sm['return_pct']:+.2%}")
            m_[1].metric("Total profit / loss", pt.inr(sm["total_pnl"], True))
            m_[2].metric("Open positions", pt.inr(sm["value"]), pt.inr(sm["unrealised"], True) if sm["value"] else None)
            m_[3].metric("Cash left", pt.inr(sm["cash"]))
            m_[4].metric("Win rate", f"{sm['win_rate']:.0%}" if sm["win_rate"] is not None else "-",
                         f"{sm['closed']} closed trades" if sm["closed"] else None, delta_color="off")

            st.markdown("#### 🛒 Buy")
            mode = st.radio("Pick from", ["Today's swing setups", "Any stock"], horizontal=True, key="pt_mode")
            stop_d = tgt_d = None
            tk_buy = None
            if mode == "Today's swing setups":
                swf = scanner.RESULTS_DIR / "swing_latest.csv"
                swd = swing_std_targets(pd.read_csv(swf)) if swf.exists() else pd.DataFrame()
                if not swd.empty and "watch_only" in swd:
                    swd = swd[~swd.watch_only.fillna(False).astype(bool)]
                if swd.empty:
                    st.info("No swing setups today. Switch to 'Any stock'.")
                else:
                    lab_ = [f"{r_.ticker.split('.')[0]} · {r_.setup} · entry ₹{r_.entry:,.2f} · stop ₹{r_.stop:,.2f} · "
                            f"T1 ₹{r_.target1:,.2f} · T2 ₹{r_.target:,.2f}" for r_ in swd.itertuples()]
                    i_ = st.selectbox("Setup", range(len(lab_)), format_func=lambda i: lab_[i], key="pt_setup")
                    r_ = swd.iloc[i_]
                    tk_buy, stop_d, tgt_d = r_.ticker, float(r_.stop), float(r_.target)
            else:
                opts_ = search_options()
                ch_ = st.selectbox("Stock", opts_, key="pt_stock")
                tk_buy = re.search(r"\[(.+)\]$", ch_).group(1) if ch_ else None
            if tk_buy:
                px_ = _pt_price(tk_buy)
                if not px_:
                    st.warning("No live price for this stock right now.")
                else:
                    risk_qty = (int(sm["equity"] * 0.01 / (px_ - stop_d)) if stop_d and px_ > stop_d else
                                int(sm["equity"] * 0.10 / px_))
                    b1, b2, b3, b4 = st.columns(4)
                    b1.metric("Live price", f"₹{px_:,.2f}")
                    qty_ = b2.number_input("Quantity", 1, 10_00_000, max(1, min(risk_qty, int(sm["cash"] / px_) or 1)),
                                           key=f"pt_qty_{tk_buy}",
                                           help="Suggested: risk 1% of the portfolio between price and stop-loss "
                                                "(or 10% of it without a stop).")
                    stop_ = b3.number_input("Stop-loss ₹ (optional)", 0.0, 1e7, float(stop_d or 0), key=f"pt_stop_{tk_buy}")
                    tgt_ = b4.number_input("Target ₹ (optional)", 0.0, 1e7, float(tgt_d or 0), key=f"pt_tgt_{tk_buy}")
                    st.caption(f"Costs about {pt.inr(qty_ * px_ * (1 + pt.COST_PCT))} of your {pt.inr(sm['cash'])} cash.")
                    if st.button(f"Buy {qty_:,} × {tk_buy.split('.')[0]}", type="primary", key="pt_buy"):
                        if stop_ and stop_ >= px_:
                            st.error("The price is already at or below the stop-loss, so this setup has failed "
                                     "for now. Lower the stop-loss or pick another stock.")
                        elif tgt_ and tgt_ <= px_:
                            st.error("The target must be above the price.")
                        else:
                            err_ = pt.buy(pf, tk_buy, qty_, px_, stop_ or None, tgt_ or None,
                                          "swing setup" if stop_d else "")
                            if err_:
                                st.error(err_)
                            else:
                                _pt_save()
                                st.success(f"Bought {qty_:,} {tk_buy.split('.')[0]} at ₹{px_:,.2f} (virtual).")
                                st.rerun()

            st.markdown("#### 📂 Open positions")
            if not pf["positions"]:
                st.caption("No open positions yet.")
            else:
                rows_ = []
                for tk, p_ in pf["positions"].items():
                    ltp = prices.get(tk, p_["avg"])
                    rows_.append({"ticker": tk, "symbol": tk.split(".")[0], "qty": p_["qty"], "avg": p_["avg"],
                                  "ltp": ltp, "value": ltp * p_["qty"], "pnl": (ltp - p_["avg"]) * p_["qty"],
                                  "pnl_pct": (ltp / p_["avg"] - 1) * 100, "stop": p_.get("stop"),
                                  "target": p_.get("target"), "since": p_.get("opened", "")})
                pos_df = pd.DataFrame(rows_)
                pcols = (["symbol", "qty", "ltp", "pnl", "pnl_pct"] if PHONE else
                         ["symbol", "qty", "avg", "ltp", "value", "pnl", "pnl_pct", "stop", "target", "since"])
                drill_df(pos_df[pcols], pos_df.ticker, "pt_pos", hide_index=True, width="stretch", column_config={
                    "symbol": "Stock", "qty": "Qty",
                    "avg": st.column_config.NumberColumn("Avg buy ₹", format="%,.2f"),
                    "ltp": st.column_config.NumberColumn("Now ₹", format="%,.2f"),
                    "value": st.column_config.NumberColumn("Value ₹", format="%,.0f"),
                    "pnl": st.column_config.NumberColumn("P&L ₹", format="%+,.0f"),
                    "pnl_pct": st.column_config.NumberColumn("P&L %", format="%+.1f%%"),
                    "stop": st.column_config.NumberColumn("Stop ₹", format="%,.2f"),
                    "target": st.column_config.NumberColumn("Target ₹", format="%,.2f"), "since": "Bought"})
                s1_, s2_, s3_ = st.columns([2, 1, 1])
                sel_tk = s1_.selectbox("Sell", list(pf["positions"]), format_func=lambda t: t.split(".")[0],
                                       key="pt_sell_tk")
                sell_q = s2_.number_input("Qty to sell", 1, int(pf["positions"][sel_tk]["qty"]),
                                          int(pf["positions"][sel_tk]["qty"]), key=f"pt_sell_q_{sel_tk}")
                s3_.write("")
                if s3_.button("Sell", key="pt_sell"):
                    spx = prices.get(sel_tk) or _pt_price(sel_tk)
                    if not spx:
                        st.error("No live price right now; try again in a minute.")
                    else:
                        err_ = pt.sell(pf, sel_tk, sell_q, spx, "Sold by you")
                        if err_:
                            st.error(err_)
                        else:
                            _pt_save()
                            st.rerun()

            st.markdown("#### 🏅 Leaderboard")
            pub = st.toggle("Show me on the leaderboard (first name and initial only)", value=pf.get("public", True),
                            key="pt_public")
            if pub != pf.get("public", True):
                pf["public"] = pub
                _pt_save()

            @st.cache_data(ttl=1800, show_spinner="Ranking everyone's practice portfolios...")
            def _leaderboard(_url: str, _key: str) -> pd.DataFrame:
                import yfinance as yf
                pfs = [p_ for p_ in pt.all_portfolios(_url, _key) if p_.get("public", True) and p_.get("trades")]
                held_all = sorted({t for p_ in pfs for t in p_.get("positions", {})})
                last = {}
                if held_all:
                    raw = yf.download(held_all, period="5d", interval="1d", group_by="ticker", auto_adjust=True,
                                      progress=False, threads=True)
                    for t in held_all:
                        try:
                            d_ = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
                            last[t] = float(d_.Close.iloc[-1])
                        except Exception:
                            pass
                rows_l = []
                for p_ in pfs:
                    sm_ = pt.summary(p_, last)
                    rows_l.append({"Trader": pt.display_name(p_.get("name", "")), "Return": sm_["return_pct"] * 100,
                                   "Value ₹": sm_["equity"], "Closed trades": sm_["closed"],
                                   "Win rate": (sm_["win_rate"] * 100) if sm_["win_rate"] is not None else None,
                                   "Since": p_.get("created", "")})
                lb = pd.DataFrame(rows_l)
                if not lb.empty:
                    lb = lb.sort_values("Return", ascending=False).head(20).reset_index(drop=True)
                    lb.insert(0, "Rank", ["🥇", "🥈", "🥉"][:min(3, len(lb))] + [str(i) for i in range(4, len(lb) + 1)])
                return lb

            if pt_url:
                try:
                    lb_ = _leaderboard(pt_url, pt_skey)
                except Exception as e:
                    lb_ = None
                    st.caption("The leaderboard is not available right now."); print("[leaderboard]", e)
                if lb_ is not None and lb_.empty:
                    st.caption("No one has traded yet. Make the first trade and top the board!")
                elif lb_ is not None:
                    st.dataframe(lb_, hide_index=True, width="stretch", column_config={
                        "Return": st.column_config.NumberColumn("Return", format="%+.2f%%"),
                        "Value ₹": st.column_config.NumberColumn("Value ₹", format="%,.0f"),
                        "Win rate": st.column_config.NumberColumn("Win rate", format="%.0f%%")})
                    st.caption("Top 20 by return since each person started, updated every 30 minutes. Practice money "
                               "only.")

            if pf["trades"]:
                with st.expander(f"🧾 Trade history ({len(pf['trades'])})"):
                    th = pd.DataFrame(pf["trades"]).iloc[::-1]
                    th["ticker"] = th.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
                    st.dataframe(th, hide_index=True, width="stretch", column_config={
                        "time": "When", "ticker": "Stock", "side": "Buy/Sell", "qty": "Qty",
                        "price": st.column_config.NumberColumn("Price ₹", format="%,.2f"),
                        "pnl": st.column_config.NumberColumn("Profit ₹", format="%+,.0f"), "note": "Note"})
            with st.expander("Start again"):
                st.caption("Sell everything and reset to ₹10 lakh. Your trade history is cleared too.")
                if st.checkbox("Yes, reset my practice portfolio", key="pt_reset_ok") and st.button("Reset", key="pt_reset"):
                    st.session_state["pt_pf"] = pt.new_portfolio(pf["name"])
                    _pt_save()
                    st.rerun()


# ============================================================================ tax & money tools
with tab_tools:
    if _tab_open(tab_tools):
        st.subheader(T("🧮 Tax & money tools"))
        st.caption("Quick calculators from a Chartered Accountant's desk. Estimates only: confirm with your own CA "
                   "before filing or investing.")
        tool = st.radio("Tool", ["Capital gains tax on shares / equity funds", "SIP & goal planner",
                                 "SWP (monthly income from savings)", "Position size (how many shares to buy)"], key="tool_pick",
                        horizontal=not PHONE)

        if tool.startswith("Capital"):
            st.markdown("For **listed shares and equity mutual funds** (STT paid) sold on or after **23 July 2024**: "
                        "held up to 12 months = short-term, taxed at **20%**; held over 12 months = long-term, "
                        "**12.5%** on gains above **₹1.25 lakh** a year. Plus 4% cess.")
            c1, c2, c3 = st.columns(3)
            buy_d = c1.date_input("Bought on", dt.date.today() - dt.timedelta(days=400), key="cg_bd")
            sell_d = c2.date_input("Sold on", dt.date.today(), key="cg_sd")
            qty_cg = c3.number_input("Quantity", 1, 10**9, 100, key="cg_q")
            c4, c5, c6 = st.columns(3)
            buy_p = c4.number_input("Buy price ₹", 0.0, 1e7, 500.0, key="cg_bp")
            sell_p = c5.number_input("Sell price ₹", 0.0, 1e7, 700.0, key="cg_sp")
            exp = c6.number_input("Brokerage & charges ₹ (total)", 0.0, 1e8, 0.0, key="cg_ex")
            fmv = None
            if buy_d < dt.date(2018, 2, 1):
                fmv = st.number_input("Price on 31 Jan 2018 (highest traded price that day) ₹ — grandfathering",
                                      0.0, 1e7, 0.0, key="cg_fmv",
                                      help="For shares bought before 1 Feb 2018, the cost is the higher of your actual "
                                           "cost and the lower of this price and your sale price.")
            used = st.number_input("Long-term gains already booked this financial year ₹", 0.0, 1e9, 0.0, key="cg_used",
                                   help="The ₹1.25 lakh exemption is per person per financial year, across all "
                                        "listed shares and equity funds.")
            cost_ps = buy_p
            if fmv:
                cost_ps = max(buy_p, min(fmv, sell_p))
            gain = (sell_p - cost_ps) * qty_cg - exp
            try:
                lt_from = buy_d.replace(year=buy_d.year + 1)
            except ValueError:  # bought on 29 Feb
                lt_from = dt.date(buy_d.year + 1, 3, 1)
            long_term = sell_d > lt_from  # held for more than 12 months
            if sell_d < dt.date(2024, 7, 23):
                st.warning("Sales before 23 July 2024 used the old rates (15% short-term, 10% long-term above ₹1 lakh). "
                           "This tool uses the new rates.")
            if gain <= 0:
                tax = 0.0
                st.info(f"Capital **loss** of ₹{-gain:,.0f} ({'long' if long_term else 'short'}-term). It can be set off "
                        "against capital gains and carried forward for 8 years if you file your return on time.")
            else:
                if long_term:
                    taxable = max(0.0, gain - max(0.0, 125000 - used))
                    rate = 0.125
                else:
                    taxable, rate = gain, 0.20
                tax = taxable * rate * 1.04
                r1, r2, r3, r4 = st.columns(4)
                r1.metric("Type", "Long-term" if long_term else "Short-term")
                r2.metric("Gain", f"₹{gain:,.0f}")
                r3.metric("Taxable gain", f"₹{taxable:,.0f}")
                r4.metric("Tax with cess", f"₹{tax:,.0f}")
                st.caption(f"Rate {rate:.1%} + 4% cess. Surcharge (for incomes above ₹50 lakh) is not included. If your "
                           "other income is below the basic exemption limit, residents can adjust these gains against "
                           "the unused part.")
                if not long_term:
                    wait = (lt_from + dt.timedelta(days=1) - sell_d).days
                    save_ = tax - max(0.0, gain - max(0.0, 125000 - used)) * 0.125 * 1.04
                    if 0 < wait <= 120 and save_ > 0:
                        st.success(f"💡 Holding **{wait} more days** would make this long-term and could save about "
                                   f"₹{save_:,.0f} in tax (if the price holds).")
            st.caption("Debt funds bought after 1 April 2023 are taxed at your slab rate whatever the holding period. "
                       "Rates as per the Finance (No. 2) Act, 2024; check for later changes.")

        elif tool.startswith("SIP"):
            mode_sip = st.radio("I want to", ["See what my SIP grows to", "Find the SIP for a goal"], horizontal=True,
                                key="sip_mode")
            g1, g2, g3 = st.columns(3)
            yrs = g1.number_input("Years", 1, 50, 15, key="sip_y")
            rate_ = g2.number_input("Expected return % a year", 1.0, 30.0, 12.0, 0.5, key="sip_r",
                                    help="Equity funds have averaged 11-13% a year over long periods, with big swings "
                                         "in between. Use a lower number to be safe.")
            step = g3.number_input("Increase SIP every year by %", 0.0, 50.0, 10.0, 1.0, key="sip_step")
            lump = st.number_input("One-time amount invested now ₹ (optional)", 0.0, 1e10, 0.0, key="sip_l")
            i_ = rate_ / 100 / 12

            def grow(sip0: float) -> tuple[pd.DataFrame, float, float]:
                bal, inv, rows_g = lump, lump, []
                sip_ = sip0
                for m in range(1, int(yrs) * 12 + 1):
                    bal = bal * (1 + i_) + sip_
                    inv += sip_
                    if m % 12 == 0:
                        rows_g.append({"year": m // 12, "invested": inv, "value": bal})
                        sip_ *= 1 + step / 100
                return pd.DataFrame(rows_g), bal, inv

            if mode_sip.startswith("See"):
                sip0 = st.number_input("Monthly SIP ₹", 100.0, 1e8, 10000.0, 500.0, key="sip_amt")
            else:
                goal = st.number_input("Goal amount ₹ (in today's money)", 10000.0, 1e11, 1e7, 100000.0, key="sip_goal")
                infl = st.number_input("Inflation % a year", 0.0, 15.0, 6.0, 0.5, key="sip_inf")
                goal_fut = goal * (1 + infl / 100) ** yrs
                lo, hi = 0.0, goal_fut
                for _ in range(60):
                    mid = (lo + hi) / 2
                    (lo, hi) = (mid, hi) if grow(mid)[1] < goal_fut else (lo, mid)
                sip0 = hi
                st.success(f"Start a SIP of **₹{sip0:,.0f} a month** (raised {step:.0f}% every year) to reach "
                           f"₹{goal_fut:,.0f} in {yrs} years (₹{goal:,.0f} in today's money).")
            tbl, fv, inv = grow(sip0)
            k1, k2, k3 = st.columns(3)
            k1.metric("You invest", f"₹{inv:,.0f}")
            k2.metric("Value after " + f"{yrs} years", f"₹{fv:,.0f}")
            k3.metric("Growth", f"₹{fv - inv:,.0f}", f"{fv / inv:.1f}× your money" if inv else None)
            fig_s = go.Figure()
            fig_s.add_bar(x=tbl.year, y=tbl.invested, name="Invested", marker_color="#38bdf8")
            fig_s.add_bar(x=tbl.year, y=tbl.value - tbl.invested, name="Growth", marker_color="#facc15")
            fig_s.update_layout(barmode="stack", height=340, margin=dict(l=10, r=10, t=30, b=10),
                                xaxis_title="Year", yaxis_title="₹", legend=dict(orientation="h", y=1.1))
            show_chart(fig_s)
            st.caption("Returns are not guaranteed; real returns go up and down. Long-term equity gains are taxed at "
                       "12.5% above ₹1.25 lakh a year.")

        elif tool.startswith("SWP"):
            st.markdown("A **Systematic Withdrawal Plan (SWP)** is the reverse of a SIP: you put a lump sum in a mutual "
                        "fund and take out a fixed amount every month. The money still invested keeps earning. "
                        "See how long your savings last.")
            w1, w2 = st.columns(2)
            corpus = w1.number_input("Amount invested ₹", 10000.0, 1e11, 5000000.0, 100000.0, key="swp_c")
            wd0 = w2.number_input("Monthly withdrawal ₹", 100.0, 1e9, 30000.0, 1000.0, key="swp_w")
            w3, w4, w5 = st.columns(3)
            r_swp = w3.number_input("Expected return % a year", 0.0, 20.0, 9.0, 0.5, key="swp_r",
                                    help="Balanced or hybrid funds often assume 8-10%, debt funds 6-7%. "
                                         "Use a lower number to be safe.")
            yrs_swp = w4.number_input("Years to check", 1, 50, 25, key="swp_y")
            stepw = w5.number_input("Raise withdrawal every year by %", 0.0, 20.0, 0.0, 1.0, key="swp_step",
                                    help="Set to 5-6% to keep up with rising prices.")
            kind_swp = st.radio("Fund type", ["Equity / equity-oriented", "Debt"], horizontal=True, key="swp_kind")
            i_w = r_swp / 100 / 12
            bal, cost, wd_, out, rows_w, ran_out = corpus, corpus, wd0, 0.0, [], None
            gains_y = {}
            for m in range(1, int(yrs_swp) * 12 + 1):
                bal *= 1 + i_w
                take = min(wd_, bal)
                if bal > 0:
                    part_cost = cost * take / bal          # each withdrawal is part your money, part growth
                    cost -= part_cost
                    gains_y[(m - 1) // 12 + 1] = gains_y.get((m - 1) // 12 + 1, 0.0) + take - part_cost
                bal -= take
                out += take
                if bal <= 1 and ran_out is None:
                    ran_out = m
                if m % 12 == 0:
                    rows_w.append({"year": m // 12, "balance": max(bal, 0.0), "withdrawn": out})
                    wd_ *= 1 + stepw / 100
                if bal <= 1:
                    break
            tbl_w = pd.DataFrame(rows_w)
            k1, k2, k3 = st.columns(3)
            k1.metric("Total you receive", f"₹{out:,.0f}")
            k2.metric("Left at the end",
                      f"₹{max(bal, 0):,.0f}")
            if ran_out is None:
                k3.metric("Money lasts", f"{int(yrs_swp)}+ years")
                st.success(f"Your money lasts the full **{int(yrs_swp)} years**, with ₹{bal:,.0f} still invested.")
            else:
                k3.metric("Money lasts", f"{ran_out // 12} yrs {ran_out % 12} mo")
                st.warning(f"At this withdrawal, the money runs out in about **{ran_out // 12} years "
                           f"{ran_out % 12} months**. A smaller withdrawal or a longer horizon helps.")
            safe = corpus * i_w
            st.caption(f"To leave the amount invested untouched (at {r_swp:.1f}% a year), you could take about "
                       f"₹{safe:,.0f} a month.")
            if not tbl_w.empty:
                fig_w = go.Figure()
                fig_w.add_scatter(x=tbl_w.year, y=tbl_w.balance, name="Money still invested", mode="lines+markers",
                                  line=dict(color="#38bdf8"))
                fig_w.add_scatter(x=tbl_w.year, y=tbl_w.withdrawn, name="Total withdrawn", mode="lines",
                                  line=dict(color="#facc15", dash="dot"))
                fig_w.update_layout(height=340, margin=dict(l=10, r=10, t=30, b=10), xaxis_title="Year",
                                    yaxis_title="₹", legend=dict(orientation="h", y=1.1))
                show_chart(fig_w)
            g1y = gains_y.get(2, gains_y.get(1, 0.0))
            if kind_swp.startswith("Equity"):
                st.markdown(f"**Tax, roughly:** only the *growth part* of each withdrawal is taxed, not the whole amount. "
                            f"In a typical year here that growth part is about **₹{g1y:,.0f}**. Units held over 12 "
                            f"months: 12.5% on gains above ₹1.25 lakh a year (so often little or no tax). Units sold "
                            f"within 12 months: 20%. Plus 4% cess.")
            else:
                st.markdown(f"**Tax, roughly:** only the *growth part* of each withdrawal is taxed, about "
                            f"**₹{g1y:,.0f}** in a typical year here. For debt funds bought after 1 April 2023 this is "
                            f"added to your income and taxed at your slab rate.")
            st.caption("Returns are not guaranteed and markets go up and down, so a fund can fall while you are "
                       "withdrawing. For learning only; plan your actual SWP with your CA or adviser.")

        else:
            p1, p2 = st.columns(2)
            cap_ = p1.number_input("Trading capital ₹", 1000.0, 1e10, 500000.0, 10000.0, key="ps_cap")
            risk_ = p2.number_input("Risk per trade % (most pros use 0.5-1%)", 0.1, 10.0, 1.0, 0.1, key="ps_risk")
            p3, p4, p5 = st.columns(3)
            ent = p3.number_input("Entry price ₹", 0.01, 1e7, 400.0, key="ps_ent")
            stp = p4.number_input("Stop-loss ₹", 0.0, 1e7, 380.0, key="ps_stp")
            tgt = p5.number_input("Target ₹ (optional)", 0.0, 1e7, 440.0, key="ps_tgt")
            if stp >= ent:
                st.error("The stop-loss must be below the entry price.")
            else:
                per = ent - stp
                q_ = int(cap_ * risk_ / 100 / per)
                q_ = min(q_, int(cap_ / ent))
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Buy", f"{q_:,} shares")
                k2.metric("Money needed", f"₹{q_ * ent:,.0f}", f"{q_ * ent / cap_:.0%} of capital", delta_color="off")
                k3.metric("Loss if stopped", f"₹{q_ * per:,.0f}")
                k4.metric("Reward : risk", f"{(tgt - ent) / per:.1f} : 1" if tgt > ent else "-")
                st.caption("Sizing by risk keeps every loss small and equal, so one bad trade never hurts much. "
                           "A reward:risk of 2:1 or better lets you profit even if only 4 in 10 trades work.")
