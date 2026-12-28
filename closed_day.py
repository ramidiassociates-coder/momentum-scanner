"""Market-closed day page: weekends and NSE holidays (results/closed_day.json).

Why: on Saturday, Sunday and exchange holidays the app used to show the last trading day's picture as if nothing
had happened. But news does not stop: RBI, the government, wars, oil, the US market and companies keep making
news, and all of it shows up in prices when the market opens again. So on a closed day this builds, in simple words:
  - a clear note that the market is closed today (and which other days around it are closed), and when it opens
  - a short summary: how the last trading day and the week went, how the world markets closed
  - the news of each closed day, day by day: India economy and policy, world events, company announcements,
    and market headlines, each with what it may mean for shares
  - a look ahead to the next trading day: results and ex-dividend dates due, global cues, what to watch

Run by GitHub Actions (.github/workflows/closed-day.yml) a few times a day; on trading days it does nothing.
It reads results/market_news.csv and results/company_news.csv, so run macro_news.py and news.py first.

Run: python closed_day.py           (build results/closed_day.json; nothing on a trading day)
     python closed_day.py --force   (build even on a trading day, for testing)
     python closed_day.py --test    (check the summary logic on made-up data, no network)
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

import pandas as pd

import market_calendar as cal

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
OUT = RESULTS / "closed_day.json"
IST = cal.IST

INDIA = {"Nifty 50": "^NSEI", "Sensex": "^BSESN", "Bank Nifty": "^NSEBANK", "Smallcaps (ETF)": "HDFCSML250.NS"}
WORLD = {"US: S&P 500": "^GSPC", "US: Nasdaq": "^IXIC", "Japan (Nikkei)": "^N225", "Hong Kong (Hang Seng)": "^HSI",
         "Brent crude": "BZ=F", "Gold": "GC=F", "US dollar in ₹": "USDINR=X"}
# macro_news.py themes that are about the world rather than India's own economy
WORLD_THEMES = {"fed", "war", "sanctions", "trade", "crude", "gold"}
_GN = "https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q="
OUTLOOK_FEED = _GN + "(Sensex+OR+Nifty+OR+%22stock+market%22)+(%22next+week%22+OR+%22week+ahead%22+OR+outlook+OR+Monday)+when:3d"


# ------------------------------------------------------------------ prices
def _closes(tickers: dict[str, str]) -> dict[str, pd.Series]:
    import yfinance as yf
    out = {}
    try:
        raw = yf.download(list(tickers.values()), period="1mo", interval="1d", auto_adjust=False,
                          group_by="ticker", progress=False, threads=True)
    except Exception as e:
        print(f"[closed] price download failed ({e.__class__.__name__})")
        return out
    for name, t in tickers.items():
        try:
            s = (raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw)["Close"].dropna()
            if len(s) >= 2:
                out[name] = s
        except KeyError:
            pass
    return out


def moves(closes: dict[str, pd.Series], last_day: dt.date) -> dict[str, dict]:
    """{name: {level, day (last session's % change), week (% change over that week), date}}."""
    monday = last_day - dt.timedelta(days=last_day.weekday())
    out = {}
    for name, s in closes.items():
        s = s[[pd.Timestamp(i).date() <= last_day for i in s.index]] if name in INDIA else s
        if len(s) < 2:
            continue
        before_week = s[[pd.Timestamp(i).date() < monday for i in s.index]]
        out[name] = {"level": float(s.iloc[-1]), "day": float(s.iloc[-1] / s.iloc[-2] - 1),
                     "week": float(s.iloc[-1] / before_week.iloc[-1] - 1) if len(before_week) else None,
                     "date": pd.Timestamp(s.index[-1]).date().isoformat()}
    return out


# ------------------------------------------------------------------ news, day by day
def _read(name: str) -> pd.DataFrame:
    try:
        return pd.read_csv(RESULTS / name, dtype=str).fillna("")
    except Exception:
        return pd.DataFrame()


def economy_news(mn: pd.DataFrame, day: dt.date) -> tuple[list[dict], list[dict]]:
    """(India economy and policy, world events) from macro_news.py's file for one day, newest first."""
    if mn.empty:
        return [], []
    d = mn[mn.published.str.startswith(day.isoformat())]
    if "lead" in d:
        d = d[d.lead.isin(["yes", ""])]
    d = d.sort_values("published", ascending=False)
    india, world = [], []
    for r in d.itertuples():
        row = {"headline": r.headline, "topic": r.topic, "mood": r.mood, "verdict": r.verdict,
               "simple": getattr(r, "simple", ""), "time": r.published[11:16], "source": r.source, "link": r.link}
        (world if r.theme in WORLD_THEMES else india).append(row)
    return india[:10], world[:10]


def company_news(cn: pd.DataFrame, day: dt.date) -> list[dict]:
    if cn.empty:
        return []
    d = cn[cn.published.str.startswith(day.isoformat())].sort_values("published", ascending=False)
    d = d.assign(_o=d.tone.map({"negative": 0, "positive": 1}).fillna(2)).sort_values(["_o", "published"],
                                                                                    ascending=[True, False])
    return [{"symbol": r.symbol, "company": r.company, "tone": r.tone, "what": r.what, "headline": r.headline,
             "verdict": r.verdict, "analysis": getattr(r, "analysis", ""), "time": r.published[11:16],
             "source": r.source, "link": r.link} for r in d.head(25).itertuples()]


def market_headlines(days: list[dt.date]) -> dict[str, list[dict]]:
    """Market headlines (Sensex / Nifty, 'what to expect next week') for each of these days."""
    import intraday
    feeds = dict(intraday.MARKET_FEEDS)
    feeds["Google News"] = intraday._GN + "(Sensex+OR+Nifty)+when:3d"
    feeds["Google News (outlook)"] = OUTLOOK_FEED
    want = {d.isoformat() for d in days}
    seen, out = set(), {d: [] for d in want}
    for src, url in feeds.items():
        try:
            items = intraday._rss(url)
        except Exception as e:
            print(f"[closed] {src} not readable ({e.__class__.__name__})")
            continue
        for it in items:
            day, title = it["published"][:10], it["title"].strip()
            if day not in want or not title or not intraday._MARKET_WORDS.search(title):
                continue
            google = src.startswith("Google News")
            clean = title.rsplit(" - ", 1)[0] if google else title
            key = re.sub(r"[^a-z0-9]", "", clean.lower())[:60]
            if key in seen:
                continue
            seen.add(key)
            out[day].append({"title": clean, "source": intraday._publisher(it, "Google News") if google else src,
                             "time": it["published"][11:16], "link": it["link"]})
    for d in out:
        out[d] = sorted(out[d], key=lambda r: r["time"], reverse=True)[:15]
    return out


# ------------------------------------------------------------------ the words
PAST_MOOD = {"down": "the market fell", "up": "the market rose", "flat": "a quiet day, the market was mostly flat",
             "mixed_up": "Nifty rose, but most shares fell", "mixed_down": "Nifty fell, but most shares rose"}

def _pct(x: float | None, digits: int = 1) -> str:
    return "-" if x is None else f"{x:+.{digits}%}"


def news_mood(india: list[dict], world: list[dict], comp: list[dict]) -> tuple[str, str]:
    """('pos'|'neg'|'mixed'|'quiet', one plain sentence) for a day's news."""
    pos = sum(r["mood"] == "pos" for r in india + world) + sum(r["tone"] == "positive" for r in comp) * 0.25
    neg = sum(r["mood"] == "neg" for r in india + world) + sum(r["tone"] == "negative" for r in comp) * 0.25
    if pos + neg < 1:
        return "quiet", "A quiet news day: nothing big for the market came out."
    if pos >= 1.5 * neg:
        return "pos", "Most of the news looks good for the market."
    if neg >= 1.5 * pos:
        return "neg", "Most of the news looks worrying for the market."
    return "mixed", "The news is mixed: some good, some worrying."


def summary(st: dict, last_snap: dict, india_m: dict, world_m: dict, today_mood: tuple[str, str],
            n_today: int) -> list[str]:
    """Plain-language summary of the closed day."""
    last = dt.date.fromisoformat(st["last_trading_day"])
    lines = [f"🏖️ {st['line']}"]
    head = PAST_MOOD.get(last_snap.get("mood", "")) if last_snap.get("date") == last.isoformat() else None
    if head:
        lines.append(f"📊 Last trading day ({last:%A}, {last.day} {last:%b}): {head}.")
    n = india_m.get("Nifty 50")
    if n:
        line = f"📈 Nifty 50 closed at {n['level']:,.0f} on {last:%A} ({_pct(n['day'], 2)} that day)"
        if n.get("week") is not None:
            word = "gained" if n["week"] > 0 else "lost"
            line += f". Over the week it {word} {abs(n['week']):.1%}"
        sm = india_m.get("Smallcaps (ETF)")
        if sm and sm.get("week") is not None and n.get("week") is not None and abs(sm["week"] - n["week"]) >= 0.01:
            line += f", while small companies {'did better' if sm['week'] > n['week'] else 'did worse'} ({_pct(sm['week'])})"
        lines.append(line + ".")
    us = [f"{k[4:]} {_pct(v['day'])}" for k, v in world_m.items() if k.startswith("US:")]
    if us:
        lines.append(f"🌎 US markets at their last close: {', '.join(us)}.")
    if n_today:
        lines.append(f"📰 {n_today} news item{'s' if n_today != 1 else ''} so far today. {today_mood[1]}")
    else:
        lines.append("📰 No big market news yet today. We check again a few times during the day.")
    return lines


def look_ahead(st: dict, events: pd.DataFrame, world_m: dict, india_now: list[dict], world_now: list[dict]) -> list[str]:
    today = dt.date.fromisoformat(st["date"])
    nxt = dt.date.fromisoformat(st["next_trading_day"])
    out = [f"📅 The market opens {cal.day_name(nxt, today)} at 9:15 AM (the pre-open session, where opening "
           "prices are set, starts at 9:00 AM)."]
    out.append("🔔 News that came out while the market was shut is priced in at the opening bell: good news can make "
               "a share open higher (a 'gap up'), bad news lower (a 'gap down'). The first 15 minutes are often "
               "jumpy, so many careful traders wait for prices to settle before buying or selling.")
    if not events.empty:
        due = events[(events.date > today.isoformat()) & (events.date <= nxt.isoformat())]
        res = due[due.event.str.contains("result", case=False)]
        div = due[due.event.str.contains("dividend|ex", case=False) & ~due.event.str.contains("result", case=False)]
        if len(res):
            names = ", ".join(res.name.str.replace(r"\s+(Limited|Ltd\.?)$", "", regex=True).head(8))
            out.append(f"📊 Results due {cal.day_name(nxt, today)}: {names}"
                       + (f" and {len(res) - 8} more" if len(res) > 8 else "")
                       + ". A share can move sharply when its results come out.")
        if len(div):
            names = ", ".join(div.name.str.replace(r"\s+(Limited|Ltd\.?)$", "", regex=True).head(8))
            out.append(f"💸 Ex-dividend {cal.day_name(nxt, today)}: {names}. On the ex-date the price drops by about the "
                       "dividend; that money goes to shareholders, so it is not a real loss.")
    spx = world_m.get("US: S&P 500")
    if spx and abs(spx["day"]) >= 0.005:
        out.append(f"🇺🇸 The US market (S&P 500) {'rose' if spx['day'] > 0 else 'fell'} {abs(spx['day']):.1%} at its last "
                   f"close. Indian shares often take a {'positive' if spx['day'] > 0 else 'weak'} cue from that, but it "
                   "is a hint, not a rule.")
    oil = world_m.get("Brent crude")
    if oil and oil.get("week") is not None and abs(oil["week"]) >= 0.03:
        out.append(f"🛢️ Crude oil {'rose' if oil['week'] > 0 else 'fell'} {abs(oil['week']):.0%} this week. "
                   + ("Costlier oil is bad for India (we import most of our oil): watch paint, airline and tyre shares."
                      if oil["week"] > 0 else "Cheaper oil is good for India: paint, airline and tyre companies gain."))
    big = [r for r in india_now + world_now if r["mood"] in ("pos", "neg")][:3]
    for r in big:
        out.append(f"👀 Watch: {r['topic']}: {r['headline']}. {r['verdict']}")
    out.append("Educational only, not investment advice.")
    return out


# ------------------------------------------------------------------ build
def build(now: dt.datetime | None = None, force: bool = False) -> dict | None:
    import intraday
    now = now or cal.now_ist()
    st = cal.status(now)
    if st["state"] != "closed_day" and not force:
        print(f"[closed] {now:%a %d %b}: a trading day, nothing to do")
        return None
    today = now.date()
    last = dt.date.fromisoformat(st["last_trading_day"])
    days = [d for d, _ in cal.closed_stretch(today) if d <= today] or [today]
    days = sorted(days, reverse=True)                       # newest first: today, then yesterday...
    mn, cn, ev = _read("market_news.csv"), _read("company_news.csv"), _read("events.csv")
    heads = market_headlines(days)
    by_day = []
    for d in days:
        india, world = economy_news(mn, d)
        comp = company_news(cn, d)
        mood = news_mood(india, world, comp)
        by_day.append({"date": d.isoformat(), "label": f"{d:%A}, {d.day} {d:%b}",
                       "reason": cal.closed_reason(d) or "trading day", "mood": mood[0], "mood_line": mood[1],
                       "india": india, "world": world, "company": comp, "headlines": heads.get(d.isoformat(), [])})
    india_m = moves(_closes(INDIA), last)
    world_m = moves(_closes(WORLD), today)
    t0 = by_day[0]
    n_today = len(t0["india"]) + len(t0["world"]) + len(t0["company"]) + len(t0["headlines"])
    snap = intraday._prev_snapshot()
    out = {"date": today.isoformat(), "updated": now.strftime("%Y-%m-%d %H:%M"),
           "reason": st.get("reason") or "", "title": st.get("title", ""), "line": st.get("line", ""),
           "last_trading_day": st["last_trading_day"], "next_trading_day": st["next_trading_day"],
           "stretch": st.get("stretch", []),
           "summary": summary(st, snap, india_m, world_m, (t0["mood"], t0["mood_line"]), n_today),
           "india_markets": [{"name": k, **v} for k, v in india_m.items()],
           "world_markets": [{"name": k, **v} for k, v in world_m.items()],
           "last_day": {"headline": intraday.past_tense(snap.get("headline", ""), f"on {last:%A}"),
                        "summary": [intraday.past_tense(x, f"on {last:%A}") for x in snap.get("summary", [])[:4]]}
           if snap.get("date") == last.isoformat() else {},
           "days": by_day,
           "look_ahead": look_ahead(st, ev, world_m, t0["india"], t0["world"])}
    return out


def save(d: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


# ------------------------------------------------------------------ self-test (no network)
def _selftest() -> None:
    bad = 0

    def check(name, cond):
        nonlocal bad
        bad += not cond
        print(("ok  " if cond else "FAIL"), name)

    sun = dt.datetime(2026, 12, 13, 10, 0, tzinfo=IST)
    st = cal.status(sun)
    check("Sunday is closed", st["state"] == "closed_day" and st["reason"] == "Sunday")
    check("says Saturday was also a holiday", "Saturday, was also a holiday" in st["line"])
    check("next trading day is Monday", st["next_trading_day"] == "2026-12-14")
    sat = cal.status(dt.datetime(2026, 12, 12, 10, 0, tzinfo=IST))
    check("Saturday says Sunday is also a holiday", "Sunday, is also a holiday" in sat["line"])
    xmas = cal.status(dt.datetime(2026, 12, 25, 10, 0, tzinfo=IST))
    check("Christmas named", xmas["reason"] == "Christmas" and "Saturday and Sunday are also holidays" in xmas["line"])
    check("long weekend opens Monday 28th", xmas["next_trading_day"] == "2026-12-28")
    fri = cal.status(dt.datetime(2026, 12, 11, 17, 0, tzinfo=IST))
    check("Friday evening warns about the weekend", "Saturday and Sunday" in fri.get("coming_holidays", ""))
    check("trading day not closed", cal.status(dt.datetime(2026, 12, 14, 11, 0, tzinfo=IST))["state"] == "open")

    c = pd.Series([100.0, 101, 102, 103, 104, 105, 106],
                  index=pd.to_datetime(["2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09",
                                        "2026-12-10", "2026-12-11"]))
    m = moves({"Nifty 50": c}, dt.date(2026, 12, 11))["Nifty 50"]
    check("week change from last Friday", abs(m["week"] - (106 / 101 - 1)) < 1e-9)
    check("day change", abs(m["day"] - (106 / 105 - 1)) < 1e-9)

    mn = pd.DataFrame([{"published": "2026-12-13 09:00", "theme": "fed", "topic": "🇺🇸 US Fed", "mood": "neg",
                        "verdict": "🔴 Negative", "simple": "", "headline": "Fed hints at hike", "source": "X",
                        "link": "", "lead": "yes"},
                       {"published": "2026-12-13 08:00", "theme": "gst", "topic": "🧾 Tax", "mood": "pos",
                        "verdict": "🟢 Positive", "simple": "", "headline": "GST cut", "source": "Y", "link": "",
                        "lead": "yes"},
                       {"published": "2026-12-12 08:00", "theme": "gst", "topic": "🧾 Tax", "mood": "pos",
                        "verdict": "", "simple": "", "headline": "old", "source": "Y", "link": "", "lead": "yes"}])
    india, world = economy_news(mn, dt.date(2026, 12, 13))
    check("world and India split", [r["headline"] for r in world] == ["Fed hints at hike"]
          and [r["headline"] for r in india] == ["GST cut"])
    check("mixed day", news_mood(india, world, [])[0] == "mixed")
    check("quiet day", news_mood([], [], [])[0] == "quiet")
    lines = summary(st, {"date": "2026-12-11", "mood": "up"},
                    {"Nifty 50": m}, {"US: S&P 500": {"day": 0.004, "level": 1, "week": None}}, ("pos", "Good."), 3)
    check("summary starts with the holiday note", lines[0].startswith("🏖️ NSE and BSE are closed"))
    check("last day in past tense", any("(Friday, 11 Dec): the market rose" in x for x in lines))
    check("week move in words", any("Over the week it gained" in x for x in lines))
    ev = pd.DataFrame([{"ticker": "A.NS", "name": "Alpha Limited", "event": "Quarterly results", "date": "2026-12-14"},
                       {"ticker": "B.NS", "name": "Beta Ltd", "event": "Quarterly results", "date": "2026-12-20"}])
    la = look_ahead(st, ev, {}, [], world)
    check("results due on Monday listed", any("Results due tomorrow" in x and "Alpha" in x and "Beta" not in x for x in la))
    check("watch line from today's news", any(x.startswith("👀 Watch") for x in la))
    print("all ok" if not bad else f"{bad} failed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    if "--test" in sys.argv:
        _selftest()
    d = build(force="--force" in sys.argv)
    if d is None:
        sys.exit(0)
    save(d)
    print(f"[closed] {d['updated']}: {d['title']}")
    for ln in d["summary"]:
        print("   ", ln)
    for day in d["days"]:
        print(f"[closed] {day['label']}: {len(day['india'])} India, {len(day['world'])} world, "
              f"{len(day['company'])} company, {len(day['headlines'])} headlines. {day['mood_line']}")
