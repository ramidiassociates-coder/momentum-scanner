"""Today's market, updated every 15 minutes while NSE is open (results/today.json).

Why: the daily scan runs after the close, so in the morning the app still shows yesterday. When the market is
falling (or rising) hard during the day, people want to know right away WHAT is moving and WHY, in simple words:
  - how the market is doing right now (Nifty, Bank Nifty, small and midcaps, how many stocks are up or down)
  - which sectors are falling or rising today
  - the biggest fallers and risers, each with the likely reason: a company filing or news headline, its whole
    sector moving, profit booking after a big jump yesterday, unusual volume, results or ex-dividend today
  - what the news says about the market today, and global cues (Asian markets, US futures, crude, rupee)

Run by GitHub Actions (.github/workflows/intraday.yml) every 15 minutes, 9:30 AM to 3:45 PM IST on weekdays.
Prices come from Yahoo Finance and can be about 15 minutes behind NSE. Nothing here is a buy or sell signal.

Run: python intraday.py            (build results/today.json)
     python intraday.py --test     (check the reasons logic on made-up data, no network)
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
OUT = RESULTS / "today.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
LIVE_URL = "https://raw.githubusercontent.com/ramidiassociates-coder/momentum-scanner/live-data/today.json"

MIN_TURNOVER_CR = 2      # stocks traded less than ₹2 Cr a day are skipped (their % moves are noise)
MOVER_TURNOVER_CR = 5    # biggest fallers / risers lists: at least ₹5 Cr traded a day
FLAT = 0.3               # Nifty within ±0.3% = a quiet day
N_MOVERS = 12
NEWS_LOOKUPS = 14        # headline searches per run, for movers without a filing (results are reused all day)

INDICES = {"Nifty 50": "^NSEI", "Sensex": "^BSESN", "Bank Nifty": "^NSEBANK", "Nifty Midcap 50": "^NSEMDCP50",
           "Smallcaps (ETF)": "HDFCSML250.NS", "India VIX": "^INDIAVIX"}
GLOBAL = {"US futures (Dow)": "YM=F", "Japan (Nikkei)": "^N225", "Hong Kong (Hang Seng)": "^HSI",
          "Brent crude": "BZ=F", "Gold": "GC=F", "US dollar in ₹": "USDINR=X"}
NSE_IDX = "https://nsearchives.nseindia.com/content/indices/"
INDUSTRY_LISTS = ["ind_niftytotalmarket_list.csv", "ind_niftymicrocap250_list.csv"]
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
_GN = "https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q="
MARKET_FEEDS = {
    "Economic Times": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "Moneycontrol": "https://www.moneycontrol.com/rss/marketreports.xml",
    "Google News": _GN + "(Sensex+OR+Nifty)+today+when:1d",
}

# What market headlines say is behind the move: (words in the headline, plain reason shown to the user)
MARKET_REASONS = [
    (r"\b(fii|fpi|foreign (investors?|funds?|portfolio))s?\b.{0,40}\b(sell|selling|outflow|pull|dump|exit)",
     "Foreign investors (FIIs) are selling Indian shares. Their big orders pull prices down."),
    (r"\b(fii|fpi|foreign (investors?|funds?))s?\b.{0,40}\b(buy|buying|inflow|return)",
     "Foreign investors (FIIs) are buying Indian shares. Their big orders push prices up."),
    (r"\b(crude|oil prices?|brent)\b.{0,40}\b(jump|surge|rise|rises|rising|spike|soar|climb|high)",
     "Crude oil is getting costlier. India buys most of its oil abroad, so this hurts companies and the rupee."),
    (r"\b(crude|oil prices?|brent)\b.{0,40}\b(fall|falls|drop|slide|slump|cool|ease|eases|low)",
     "Crude oil is getting cheaper. That is good for India, which imports most of its oil."),
    (r"\brupee\b.{0,40}\b(fall|falls|fell|slump|weak|record low|lifetime low|hits? low|depreciat|slips?)",
     "The rupee is weak against the dollar. Foreign investors earn less in dollars, so some of them sell."),
    (r"\b(fed|federal reserve|powell|us rate|us inflation|us jobs|treasury yields?|bond yields?)\b",
     "US interest rates are in focus. When US rates stay high, money flows out of markets like India."),
    (r"\b(tariffs?|trade war|trade deal|trade talks?|import dut(y|ies))\b",
     "Trade and tariff news. Taxes on exports change how much Indian companies can earn abroad."),
    (r"\b(war|attack|missile|strikes? on|border|geopolitic\w*|tensions?|conflict|ceasefire)\b",
     "War or border tension. Fear makes investors sell shares and buy safe things like gold."),
    (r"\bprofit[- ](booking|taking)\b",
     "Profit booking: after a rise, traders sell to lock in their gains."),
    (r"\b(asian|global|world|wall street|us) (markets?|stocks|cues|peers|indices)\b.{0,30}\b(fall|weak|drop|slump|sell|lower|red|tumble)|"
     r"\bweak global cues\b",
     "Weak global markets. Indian shares often follow Asia and the US."),
    (r"\b(asian|global|world|wall street|us) (markets?|stocks|cues|peers|indices)\b.{0,30}\b(rise|strong|gain|rally|higher|green)|"
     r"\b(positive|strong) global cues\b",
     "Strong global markets. Indian shares often follow Asia and the US."),
    (r"\b(rbi|repo rate|monetary policy)\b",
     "RBI interest-rate news. Lower rates help banks, real estate and auto; higher rates hurt them."),
    (r"\b(cpi|wpi|inflation)\b", "Inflation data. High inflation means interest rates stay high for longer."),
    (r"\bgdp\b|\bgrowth (data|numbers|slows|slowdown)\b", "Economic growth (GDP) data."),
    (r"\b(expiry|f&o expiry)\b", "F&O expiry day: traders closing their positions can make prices swing more."),
    (r"\b(q[1-4]|quarterly|earnings|results)\b", "Company results are coming out and moving their shares."),
    (r"\b(sebi)\b", "SEBI (the market regulator) news."),
    (r"\b(budget)\b", "Budget news: government spending and tax plans."),
]
_MKT_RX = [(re.compile(p, re.I), txt) for p, txt in MARKET_REASONS]
_MARKET_WORDS = re.compile(r"\b(sensex|nifty|dalal street|stock market|markets? (today|live|close|open|crash|fall|rally)|"
                           r"share market|equities|midcaps?|smallcaps?|bank nifty|investors? (lose|richer|poorer))\b", re.I)


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


# ------------------------------------------------------------------ prices
def _download(tickers: list[str], period: str = "1mo") -> dict[str, pd.DataFrame]:
    import yfinance as yf
    out: dict[str, pd.DataFrame] = {}
    for i in range(0, len(tickers), 400):  # chunks, so one bad batch doesn't lose everything
        chunk = tickers[i:i + 400]
        try:
            raw = yf.download(chunk, period=period, interval="1d", auto_adjust=False, group_by="ticker",
                              progress=False, threads=True)
        except Exception as e:
            print(f"[today] download failed for {len(chunk)} tickers ({e.__class__.__name__})")
            continue
        for t in chunk:
            try:
                d = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw).dropna(subset=["Close"])
                if len(d) >= 2:
                    out[t] = d[["Open", "High", "Low", "Close", "Volume"]]
            except KeyError:
                pass
    return out


def _bar_date(d: pd.DataFrame) -> dt.date:
    t = pd.Timestamp(d.index[-1])
    return t.date()


def day_change(d: pd.DataFrame, today: dt.date) -> dict | None:
    """Today's % change vs yesterday's close, yesterday's % change, and volume vs normal (pro-rated for the
    part of the day that has passed). None if there is no bar for today yet."""
    if d is None or len(d) < 3 or _bar_date(d) != today:
        return None
    c = d.Close.astype(float)
    v = d.Volume.astype(float)
    prev, last = c.iloc[-2], c.iloc[-1]
    if not prev or not np.isfinite(prev) or not np.isfinite(last):
        return None
    return {"price": float(last), "pct": float(last / prev - 1),
            "prev_pct": float(prev / c.iloc[-3] - 1) if c.iloc[-3] else np.nan,
            "high": float(d.High.iloc[-1]), "low": float(d.Low.iloc[-1]),
            "vol": float(v.iloc[-1]), "avg_vol": float(v.iloc[-21:-1].mean()) if len(v) > 5 else np.nan}


def session_fraction(t: dt.datetime) -> float:
    """Share of the 9:15 AM to 3:30 PM session that has passed (0.05 to 1)."""
    mins = (t.hour * 60 + t.minute) - (9 * 60 + 15)
    return float(min(1.0, max(0.05, mins / 375)))


# ------------------------------------------------------------------ the list of stocks and their industry
def universe() -> pd.DataFrame:
    """Stocks from the last daily scan with their name, industry and normal turnover."""
    d = pd.read_csv(RESULTS / "latest.csv", usecols=lambda c: c in {
        "ticker", "name", "turnover_cr", "industry", "sector", "chg_1d", "mcap_cr"})
    d = d[pd.to_numeric(d.turnover_cr, errors="coerce").fillna(0) >= MIN_TURNOVER_CR].copy()
    d["symbol"] = d.ticker.str.replace(r"\.(NS|BO)$", "", regex=True)
    d["group"] = d.get("industry", pd.Series(index=d.index, dtype=str))
    try:  # NSE's own industry names (Textiles, Capital Goods, ...) for about 1,000 stocks
        import io
        import requests
        frames = []
        for f in INDUSTRY_LISTS:
            r = requests.get(NSE_IDX + f, headers=BROWSER, timeout=30)
            r.raise_for_status()
            x = pd.read_csv(io.StringIO(r.text))
            x.columns = [c.strip() for c in x.columns]
            frames.append(x[["Symbol", "Industry"]])
        ind = pd.concat(frames).drop_duplicates("Symbol")
        nse = dict(zip(ind.Symbol.str.strip(), ind.Industry.str.strip()))
        d["group"] = d.symbol.map(nse).fillna(d["group"])
    except Exception as e:
        print(f"[today] NSE industry lists not readable ({e.__class__.__name__}); using the scan's industry")
    d["group"] = d["group"].fillna("")
    return d.reset_index(drop=True)


# ------------------------------------------------------------------ news
def _rss(url: str) -> list[dict]:
    import news as news_mod
    return news_mod._rss(url, BROWSER)


def _publisher(item: dict, fallback: str) -> str:
    if fallback == "Google News" and " - " in item["title"]:
        return item["title"].rsplit(" - ", 1)[1].strip()
    return fallback


def market_headlines(today: dt.date) -> list[dict]:
    """Today's headlines about the overall market (Sensex / Nifty), newest first, duplicates removed."""
    seen, rows = set(), []
    for src, url in MARKET_FEEDS.items():
        try:
            items = _rss(url)
        except Exception as e:
            print(f"[today] {src} not readable ({e.__class__.__name__})")
            continue
        for it in items:
            title = it["title"].strip()
            if not title or not it["published"].startswith(today.isoformat()) or not _MARKET_WORDS.search(title):
                continue
            pub = _publisher(it, src)
            clean = title.rsplit(" - ", 1)[0] if src == "Google News" else title
            key = re.sub(r"[^a-z0-9]", "", clean.lower())[:60]
            if key in seen:
                continue
            seen.add(key)
            rows.append({"title": clean, "source": pub, "time": it["published"][11:16], "link": it["link"]})
    rows.sort(key=lambda r: r["time"], reverse=True)
    return rows[:25]


def reasons_from_headlines(heads: list[dict], mood: str) -> list[str]:
    """Plain reasons that today's market headlines point to, most mentioned first."""
    count: dict[str, int] = {}
    for h in heads:
        for rx, txt in _MKT_RX:
            if rx.search(h["title"]):
                count[txt] = count.get(txt, 0) + 1
    out = sorted(count, key=lambda k: -count[k])
    # drop the reason that points the other way from today's move (e.g. "FIIs buying" on a falling day)
    mood = {"mixed_up": "down", "mixed_down": "up"}.get(mood, mood)
    flip = {"down": ("buying", "cheaper", "Strong global"), "up": ("selling", "costlier", "Weak global", "weak against")}
    return [r for r in out if not any(w in r for w in flip.get(mood, ()))][:5]


def company_news_today(today: dt.date) -> pd.DataFrame:
    """Company filings and headlines from today and yesterday evening (results/company_news.csv, refreshed by
    news.py just before this runs)."""
    try:
        d = pd.read_csv(RESULTS / "company_news.csv", dtype=str).fillna("")
    except Exception:
        return pd.DataFrame()
    since = (dt.datetime.combine(today, dt.time(0)) - dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    return d[d.published >= since].sort_values("published", ascending=False)


def economy_today(today: dt.date) -> list[dict]:
    try:
        d = pd.read_csv(RESULTS / "market_news.csv", dtype=str).fillna("")
    except Exception:
        return []
    if "lead" in d:
        d = d[d.lead.isin(["yes", ""])]
    d = d[d.published.str.startswith(today.isoformat())].sort_values("published", ascending=False)
    return [{"headline": r.headline, "verdict": r.verdict, "mood": r.mood, "time": r.published[11:16],
             "source": r.source, "link": r.link} for r in d.head(12).itertuples()]


def stock_headlines(name: str, symbol: str, today: dt.date) -> list[dict]:
    """Today's news headlines that name this company (Google News search)."""
    import urllib.parse
    short = re.sub(r"\b(limited|ltd|the|india|industries|corporation|company)\b\.?", "", name, flags=re.I).strip()
    short = re.sub(r"\s+", " ", short) or symbol
    q = urllib.parse.quote(f'"{short}" (share OR shares OR stock) when:1d')
    try:
        items = _rss(_GN + q)
    except Exception:
        return []
    first = short.split()[0].lower()
    out = []
    for it in items:
        if not it["published"].startswith(today.isoformat()) or first not in it["title"].lower():
            continue
        out.append({"title": it["title"].rsplit(" - ", 1)[0], "source": _publisher(it, "Google News"),
                    "link": it["link"], "time": it["published"][11:16]})
        if len(out) == 2:
            break
    return out


# ------------------------------------------------------------------ reasons for one stock
def explain_move(s: dict, grp: dict, nifty_pct: float, filings: list[dict], events: list[str]) -> list[str]:
    """Simple reasons a stock is moving today, most likely first. s has pct, prev_pct, vol_x, group."""
    up = s["pct"] > 0
    why = []
    for f in filings[:2]:
        tone = {"positive": "🟢 Good news", "negative": "🔴 Bad news"}.get(f.get("tone"), "📰 News")
        line = f"{tone}: {f['headline']}"
        if f.get("verdict"):
            line += f" ({f['verdict']})"
        why.append(line)
    for e in events:
        why.append(e)
    pp = s.get("prev_pct")
    if pp is not None and np.isfinite(pp):
        if not up and pp >= 0.05 and s["pct"] <= -0.02:
            why.append(f"💰 Profit booking: it jumped {pp:+.1%} yesterday, so traders who bought are selling to lock "
                       "in their gains. A fall after a big jump is common and does not always mean bad news.")
        elif up and pp <= -0.05 and s["pct"] >= 0.02:
            why.append(f"↩️ Bounce back: it fell {pp:+.1%} yesterday, and bargain hunters are buying it back today.")
    g = grp.get(s.get("group") or "")
    if g and g["n"] >= 4 and abs(g["pct"]) >= 0.012 and np.sign(g["pct"]) == np.sign(s["pct"]):
        why.append(f"🏭 Its whole sector is {'rising' if up else 'falling'}: {s['group']} stocks are "
                   f"{g['pct']:+.1%} on average today, so this is a sector move, not only this company.")
    if abs(nifty_pct) >= 0.008 and np.sign(nifty_pct) == np.sign(s["pct"]):
        why.append(f"📊 The whole market is {'up' if up else 'down'} today (Nifty {nifty_pct:+.1%})"
                   + (", and smaller stocks usually move more than the index." if abs(s["pct"]) > 2 * abs(nifty_pct)
                      else "."))
    vx = s.get("vol_x")
    if vx is not None and np.isfinite(vx) and vx >= 2.5:
        why.append(f"🔊 Very heavy trading: about {vx:.0f}x its normal volume for this time of day. Big buyers or "
                   f"sellers are active, which usually means news or a large deal.")
    if not filings and not any(w.startswith(("🟢", "🔴", "📰", "📅", "💸")) for w in why):
        if not why:
            why.append("❓ No clear reason found yet: no company filing or news headline, and its sector is not "
                       "moving the same way. Moves without news can come from rumours, block deals or operators, "
                       "so be careful.")
        else:
            why.append("No company filing or news headline found yet.")
    return why


def events_today(today: dt.date) -> dict[str, list[str]]:
    """{ticker: ['📅 Results ...', '💸 Ex-dividend ...']} for results and ex-dates today or yesterday."""
    out: dict[str, list[str]] = {}
    try:
        ev = pd.read_csv(RESULTS / "events.csv", dtype=str).fillna("")
    except Exception:
        return out
    days = {today.isoformat(): "today", (today - dt.timedelta(days=1)).isoformat(): "yesterday"}
    for r in ev.itertuples():
        when = days.get(r.date)
        if not when:
            continue
        e = str(r.event).lower()
        if "result" in e:
            out.setdefault(r.ticker, []).append(f"📅 Results came out {when}: the share is reacting to the numbers.")
        elif "dividend" in e or e.startswith("ex"):
            out.setdefault(r.ticker, []).append(
                f"💸 Ex-dividend {when}: the price drops by about the dividend amount. That money goes to the "
                "shareholders, so it is not a real loss.")
    return out


# ------------------------------------------------------------------ the summary at the top
def mood_of(nifty: float | None, adv: int, dec: int) -> str:
    if nifty is None or not np.isfinite(nifty):
        return "flat"
    if abs(nifty) < FLAT:
        tot = max(1, adv + dec)
        if dec / tot >= 0.68:
            return "down"   # index flat but most stocks falling: a weak day for most people's portfolios
        if adv / tot >= 0.68:
            return "up"
        return "flat"
    tot = max(1, adv + dec)
    if nifty > 0 and dec / tot >= 0.6:
        return "mixed_up"     # big companies holding the index up while most shares fall
    if nifty < 0 and adv / tot >= 0.6:
        return "mixed_down"   # index pulled down by a few big names while most shares rise
    return "up" if nifty > 0 else "down"


_PAST = [("The market is falling today", "The market fell {w}"), ("The market is rising today", "The market rose {w}"),
         ("A quiet day so far: the market is mostly flat", "A quiet day: the market ended mostly flat {w}"),
         ("Nifty is up, but most shares are falling today", "Nifty ended up {w}, but most shares fell"),
         ("Nifty is down, but most shares are rising today", "Nifty ended down {w}, but most shares rose"),
         ("Nifty 50 is ", "Nifty 50 closed "), (" stocks are down and ", " stocks fell and "), (" are up", " rose"),
         (" have fallen 5% or more", " fell 5% or more"), (" have risen 5% or more", " rose 5% or more"),
         ("Small companies are doing ", "Small companies did "), ("Falling most:", "Fell most:"),
         ("Rising most:", "Rose most:"), ("are moving the index, while most other shares go the other way",
                                          "moved the index, while most other shares went the other way"),
         ("does not show how most portfolios are doing today", "does not show how most portfolios did"),
         ("'fear gauge', is ", "'fear gauge', moved ")]


def past_tense(line: str, when: str) -> str:
    """A line of summary_lines() reworded for a day that is over: 'The market fell on Thursday'."""
    for now_, then in _PAST:
        line = line.replace(now_, then.format(w=when))
    return line


def summary_lines(mood: str, idx: dict, br: dict, groups_up: list, groups_down: list, glob: dict) -> tuple[str, list[str]]:
    n = idx.get("Nifty 50")
    tot = max(1, br["adv"] + br["dec"])
    head = {"down": "📉 The market is falling today", "up": "📈 The market is rising today",
            "flat": "😐 A quiet day so far: the market is mostly flat",
            "mixed_up": "⚠️ Nifty is up, but most shares are falling today",
            "mixed_down": "⚠️ Nifty is down, but most shares are rising today"}[mood]
    lines = []
    if n is not None:
        lines.append(f"Nifty 50 is {n:+.2%}" + (f" and Sensex {idx['Sensex']:+.2%}" if "Sensex" in idx else "") + ".")
    lines.append(f"{br['dec']:,} of {tot:,} stocks are down and {br['adv']:,} are up"
                 + (f"; {br['down5']} have fallen 5% or more" if br["down5"] else "")
                 + (f" and {br['up5']} have risen 5% or more" if br["up5"] else "") + ".")
    if mood.startswith("mixed"):
        lines.append("A few very large companies are moving the index, while most other shares go the other way. "
                     "So the Nifty number alone does not show how most portfolios are doing today.")
    sm, mid = idx.get("Smallcaps (ETF)"), idx.get("Nifty Midcap 50")
    if n is not None and sm is not None and abs(sm - n) >= 0.005:
        lines.append(f"Small companies are {'doing worse' if sm < n else 'doing better'} than big ones "
                     f"(smallcaps {sm:+.1%}" + (f", midcaps {mid:+.1%}" if mid is not None else "") + ").")
    if groups_down and groups_down[0]["pct"] <= -0.01:
        lines.append("Falling most: " + ", ".join(f"{g['group']} {g['pct']:+.1%}" for g in groups_down[:3]) + ".")
    if groups_up and groups_up[0]["pct"] >= 0.01:
        lines.append("Rising most: " + ", ".join(f"{g['group']} {g['pct']:+.1%}" for g in groups_up[:3]) + ".")
    vix = idx.get("India VIX")
    if vix is not None and abs(vix) >= 0.05:
        lines.append(f"India VIX, the 'fear gauge', is {vix:+.0%}: traders expect {'bigger' if vix > 0 else 'smaller'} "
                     "swings ahead.")
    return head, lines


def data_reasons(idx: dict, glob: dict, mood: str) -> list[str]:
    """Reasons we can see in the numbers themselves (not from headlines)."""
    out = []
    asia = [glob[k] for k in ("Japan (Nikkei)", "Hong Kong (Hang Seng)") if glob.get(k) is not None]
    if asia and np.mean(asia) <= -0.008:
        out.append(f"🌏 Asian markets are down too (Japan {glob.get('Japan (Nikkei)', 0):+.1%}, Hong Kong "
                   f"{glob.get('Hong Kong (Hang Seng)', 0):+.1%}). Indian shares often follow Asia.")
    elif asia and np.mean(asia) >= 0.008:
        out.append(f"🌏 Asian markets are up (Japan {glob.get('Japan (Nikkei)', 0):+.1%}, Hong Kong "
                   f"{glob.get('Hong Kong (Hang Seng)', 0):+.1%}). Indian shares often follow Asia.")
    us = glob.get("US futures (Dow)")
    if us is not None and abs(us) >= 0.005:
        out.append(f"🇺🇸 US share futures are {us:+.1%}, a hint of how Wall Street may open tonight.")
    oil = glob.get("Brent crude")
    if oil is not None and oil >= 0.015:
        out.append(f"🛢️ Crude oil is up {oil:+.1%}. India buys most of its oil abroad, so costlier oil is bad news "
                   "for the economy, paint, airline and tyre companies.")
    elif oil is not None and oil <= -0.015:
        out.append(f"🛢️ Crude oil is down {oil:+.1%}. Cheaper oil is good for India.")
    fx = glob.get("US dollar in ₹")
    if fx is not None and fx >= 0.002:
        out.append(f"💱 The rupee is weaker today (dollar {fx:+.2%} in rupees). A falling rupee makes foreign "
                   "investors sell.")
    elif fx is not None and fx <= -0.002:
        out.append(f"💱 The rupee is stronger today (dollar {fx:+.2%} in rupees). That attracts foreign investors.")
    vix = idx.get("India VIX")
    if vix is not None and vix >= 0.05:
        out.append(f"😨 Fear is rising: India VIX is {vix:+.0%}.")
    return out


# ------------------------------------------------------------------ build
def _prev_snapshot() -> dict:
    import requests
    try:
        r = requests.get(LIVE_URL, timeout=20)
        if r.ok:
            return r.json()
    except Exception:
        pass
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception:
        return {}


def build(prev: dict | None = None) -> dict | None:
    t = now_ist()
    today = t.date()
    uni = universe()
    print(f"[today] {len(uni)} stocks with at least ₹{MIN_TURNOVER_CR} Cr traded a day")
    tick = list(INDICES.values()) + list(GLOBAL.values()) + uni.ticker.tolist()
    data = _download(list(dict.fromkeys(tick)))
    nifty = data.get("^NSEI")
    if nifty is None or _bar_date(nifty) != today:
        print("[today] no Nifty bar for today: market closed (holiday or weekend) or Yahoo not updated yet")
        return None

    idx = {}
    idx_rows = []
    for name, tk in INDICES.items():
        ch = day_change(data.get(tk), today)
        if ch:
            idx[name] = ch["pct"]
            idx_rows.append({"name": name, "level": round(ch["price"], 2), "pct": round(ch["pct"], 5)})
    glob, glob_rows = {}, []
    for name, tk in GLOBAL.items():
        d = data.get(tk)
        if d is None or len(d) < 2 or (today - _bar_date(d)).days > 3:
            continue
        c = d.Close.astype(float)
        glob[name] = float(c.iloc[-1] / c.iloc[-2] - 1)
        glob_rows.append({"name": name, "level": round(float(c.iloc[-1]), 2), "pct": round(glob[name], 5)})

    frac = session_fraction(t)
    rows = []
    for r in uni.itertuples():
        ch = day_change(data.get(r.ticker), today)
        if not ch:
            continue
        vol_x = ch["vol"] / (ch["avg_vol"] * frac) if ch["avg_vol"] and np.isfinite(ch["avg_vol"]) else np.nan
        rows.append({"ticker": r.ticker, "symbol": r.symbol, "name": r.name, "group": r.group,
                     "turnover_cr": float(r.turnover_cr), **ch, "vol_x": vol_x})
    st = pd.DataFrame(rows)
    if st.empty:
        print("[today] no stock prices for today yet")
        return None
    adv, dec = int((st.pct > 0.0005).sum()), int((st.pct < -0.0005).sum())
    br = {"adv": adv, "dec": dec, "unch": int(len(st) - adv - dec), "total": int(len(st)),
          "up5": int((st.pct >= 0.05).sum()), "down5": int((st.pct <= -0.05).sum())}

    g = st[st.group != ""].groupby("group").agg(pct=("pct", "median"), n=("pct", "size"))
    g = g[g.n >= 4]
    grp = {k: {"pct": float(v.pct), "n": int(v.n)} for k, v in g.iterrows()}

    def leaders(name: str, up: bool) -> str:
        x = st[st.group == name].sort_values("pct", ascending=not up).head(3)
        return ", ".join(f"{s.symbol} {s.pct:+.1%}" for s in x.itertuples())
    gs = g.sort_values("pct")
    groups_down = [{"group": k, "pct": round(float(v.pct), 5), "n": int(v.n), "leaders": leaders(k, False)}
                   for k, v in gs.head(6).iterrows() if v.pct < 0]
    groups_up = [{"group": k, "pct": round(float(v.pct), 5), "n": int(v.n), "leaders": leaders(k, True)}
                 for k, v in gs[::-1].head(6).iterrows() if v.pct > 0]

    nifty_pct = idx.get("Nifty 50", 0.0)
    mood = mood_of(nifty_pct * 100 if nifty_pct is not None else None, adv, dec)
    head, lines = summary_lines(mood, idx, br, groups_up, groups_down, glob)

    heads = market_headlines(today)
    reasons = data_reasons(idx, glob, mood)
    news_reasons = reasons_from_headlines(heads, mood)

    cn = company_news_today(today)
    by_sym = {s: grp_.to_dict("records") for s, grp_ in cn.groupby("symbol")} if not cn.empty else {}
    evs = events_today(today)
    prev = prev if prev is not None else _prev_snapshot()
    cached = {}
    if prev.get("date") == today.isoformat():
        for m in prev.get("losers", []) + prev.get("gainers", []) + prev.get("reversals", []):
            if m.get("news"):
                cached[m["symbol"]] = m["news"]
    lookups = 0

    def mover(s) -> dict:
        nonlocal lookups
        sd = s._asdict() if hasattr(s, "_asdict") else dict(s)
        filings = by_sym.get(sd["symbol"], [])
        news_ = cached.get(sd["symbol"], [])
        if not filings and not news_ and lookups < NEWS_LOOKUPS and abs(sd["pct"]) >= 0.03:
            lookups += 1
            news_ = stock_headlines(sd["name"], sd["symbol"], today)
        why = explain_move(sd, grp, nifty_pct, filings, evs.get(sd["ticker"], []))
        if news_ and why and why[-1].startswith(("❓", "No company filing")):
            why = why[:-1] if why[-1].startswith("No company") else []
        if news_:
            why.insert(0, "📰 In the news today: " + news_[0]["title"])
        return {"symbol": sd["symbol"], "ticker": sd["ticker"], "name": sd["name"], "group": sd["group"],
                "price": round(sd["price"], 2), "pct": round(sd["pct"], 5),
                "prev_pct": None if not np.isfinite(sd["prev_pct"]) else round(sd["prev_pct"], 5),
                "vol_x": None if not np.isfinite(sd["vol_x"]) else round(sd["vol_x"], 1),
                "why": why, "news": news_,
                "filings": [{"headline": f["headline"], "tone": f["tone"], "what": f["what"], "verdict": f.get("verdict", ""),
                             "link": f["link"], "source": f["source"]} for f in filings[:2]]}

    big = st[st.turnover_cr >= MOVER_TURNOVER_CR]
    losers = [mover(s) for s in big.sort_values("pct").head(N_MOVERS).itertuples(index=False) if s.pct < -0.01]
    gainers = [mover(s) for s in big.sort_values("pct", ascending=False).head(N_MOVERS).itertuples(index=False)
               if s.pct > 0.01]
    shown = {m["symbol"] for m in losers + gainers}
    rev = big[(big.prev_pct >= 0.05) & (big.pct <= -0.02)].sort_values("pct").head(8)
    reversals = [mover(s) for s in rev.itertuples(index=False) if s.symbol not in shown]
    # yesterday's big winners that are giving back gains (shown even if they are already in the fallers list)
    giveback = [{"symbol": s.symbol, "ticker": s.ticker, "name": s.name, "prev_pct": round(s.prev_pct, 5),
                 "pct": round(s.pct, 5)} for s in rev.itertuples(index=False)]

    tl = prev.get("timeline", []) if prev.get("date") == today.isoformat() else []
    stamp = t.strftime("%H:%M")
    tl = [x for x in tl if x.get("time") != stamp] + [{"time": stamp, "nifty": round(nifty_pct, 5), "adv": adv, "dec": dec}]

    news_today = [{"symbol": r.symbol, "company": r.company, "tone": r.tone, "what": r.what, "headline": r.headline,
                   "verdict": r.verdict, "source": r.source, "link": r.link, "time": r.published[11:16],
                   "day": "today" if r.published.startswith(today.isoformat()) else "last evening"}
                  for r in cn.head(40).itertuples()] if not cn.empty else []

    snap = {"date": today.isoformat(), "updated": t.strftime("%Y-%m-%d %H:%M"),
            "status": "open" if (t.hour, t.minute) < (15, 30) else "closed",
            "mood": mood, "headline": head, "summary": lines,
            "indices": idx_rows, "global": glob_rows, "breadth": br,
            "groups_down": groups_down, "groups_up": groups_up,
            "reasons_data": reasons, "reasons_news": news_reasons, "market_headlines": heads,
            "losers": losers, "gainers": gainers, "reversals": reversals, "giveback": giveback,
            "company_news": news_today, "economy": economy_today(today), "timeline": tl[-40:]}
    return snap


def save(snap: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(snap, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


# ------------------------------------------------------------------ self-test (no network)
def _selftest() -> None:
    bad = 0

    def check(name, cond):
        nonlocal bad
        bad += not cond
        print(("ok  " if cond else "FAIL"), name)

    grp = {"Textiles": {"pct": -0.031, "n": 12}, "IT": {"pct": 0.004, "n": 30}}
    w = explain_move({"pct": -0.05, "prev_pct": 0.10, "vol_x": 1.2, "group": "Textiles"}, grp, -0.011, [], [])
    check("profit booking after a 10% jump", any("Profit booking" in x for x in w))
    check("sector move named", any("Textiles stocks are -3.1%" in x for x in w))
    check("market move named", any("Nifty -1.1%" in x for x in w))
    w = explain_move({"pct": 0.06, "prev_pct": 0.0, "vol_x": 4.0, "group": "IT"}, grp, -0.011,
                     [{"tone": "positive", "headline": "Wins ₹500 Cr order", "verdict": "big order"}], [])
    check("filing comes first", w[0].startswith("🟢 Good news: Wins ₹500 Cr order"))
    check("heavy volume noted", any("4x its normal volume" in x for x in w))
    check("no market line when the stock moves against it", not any("whole market" in x for x in w))
    w = explain_move({"pct": -0.04, "prev_pct": 0.0, "vol_x": 1.0, "group": "IT"}, grp, 0.001, [], [])
    check("unknown reason is said plainly", w[0].startswith("❓"))
    check("quiet day", mood_of(0.1, 900, 1000) == "flat")
    check("flat index but most stocks down", mood_of(-0.2, 400, 1500) == "down")
    check("falling day", mood_of(-1.2, 400, 1500) == "down")
    check("index up but most shares down = mixed", mood_of(0.4, 394, 863) == "mixed_up")
    check("index down but most shares up = mixed", mood_of(-0.5, 1200, 500) == "mixed_down")
    r = reasons_from_headlines([{"title": "Sensex crashes 900 pts as FIIs continue selling; rupee hits record low"},
                                {"title": "Nifty ends lower on profit booking, weak global cues"}], "down")
    check("headline reasons found", any("FIIs" in x for x in r) and any("Profit booking" in x for x in r)
          and any("rupee" in x for x in r) and any("Weak global" in x for x in r))
    check("opposite reason dropped", not any("buying" in x for x in
                                                 reasons_from_headlines([{"title": "Nifty falls even as FIIs buying"}], "down")))
    h, lines = summary_lines("down", {"Nifty 50": -0.012, "Sensex": -0.011, "Smallcaps (ETF)": -0.025, "India VIX": 0.08},
                             {"adv": 400, "dec": 1500, "down5": 60, "up5": 5}, [],
                             [{"group": "Textiles", "pct": -0.031}], {})
    check("summary headline", h.startswith("📉"))
    check("past tense after the day is over", past_tense(h, "on Thursday") == "📉 The market fell on Thursday"
          and past_tense(lines[0], "on Thursday").startswith("Nifty 50 closed -1.20%")
          and " fell and 400 rose; 60 fell 5% or more and 5 rose 5% or more." in past_tense(lines[1], "on Thursday"))
    check("summary mentions small caps", any("Small companies are doing worse" in x for x in lines))
    check("summary mentions VIX", any("fear gauge" in x for x in lines))
    d = pd.DataFrame({"Open": [1, 1, 1.0], "High": [1, 1, 1.0], "Low": [1, 1, 1.0], "Close": [100, 110, 104.5],
                      "Volume": [10, 10, 30.0]}, index=pd.to_datetime(["2026-12-09", "2026-12-10", "2026-12-11"]))
    ch = day_change(d, dt.date(2026, 12, 11))
    check("day change", abs(ch["pct"] + 0.05) < 1e-9 and abs(ch["prev_pct"] - 0.10) < 1e-9)
    check("no bar for today = None", day_change(d, dt.date(2026, 12, 12)) is None)
    print("all ok" if not bad else f"{bad} failed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    if "--test" in sys.argv:
        _selftest()
    s = build()
    if s is None:
        sys.exit(0)
    save(s)
    print(f"[today] {s['updated']}: {s['headline']}")
    for ln in s["summary"]:
        print("   ", ln)
    print(f"[today] {len(s['losers'])} fallers, {len(s['gainers'])} risers, {len(s['market_headlines'])} market headlines")
