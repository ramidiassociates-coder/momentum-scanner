"""Automatic pop-up notices (results/auto_notices.json), built by GitHub Actions a few times a day.

At most 3 notices a day, and only when there is something worth saying:
  --morning  results due today and ex-dividend dates today, for the largest listed companies (results/events.csv)
  --actions  bonus, split, buyback and special-dividend announcements (NSE's official corporate actions RSS feed)
  --rbi      RBI monetary policy decision, read from RBI's official press-release RSS feed on the day it is published
  --evening  a short market wrap, only on unusual days (Nifty 50 moved 1.5% or more, or very lopsided breadth)
Each item is checked against the previous ones so nobody sees the same news twice. Nothing is guessed: if a source
can't be read or parsed, no notice is made.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "results" / "auto_notices.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
MAX_PER_DAY = 3
RBI_RSS = "https://www.rbi.org.in/pressreleases_rss.xml"
FOOT = "\n\nFor information only. Not investment advice."


def today() -> dt.date:
    return dt.datetime.now(IST).date()


def load() -> list[dict]:
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception:
        return []


def add(item: dict) -> bool:
    items = load()
    d = today().isoformat()
    if any(i["id"] == item["id"] for i in items):
        print(f"[notices] already sent: {item['id']}")
        return False
    if sum(i.get("date") == d for i in items) >= MAX_PER_DAY:
        print("[notices] daily limit reached")
        return False
    item.setdefault("date", d)
    item.setdefault("until", d)
    item["body"] = item["body"].rstrip() + FOOT
    items = (items + [item])[-30:]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[notices] added: {item['title']}")
    return True


# ------------------------------------------------------------------ morning: results and dividends today
def morning() -> None:
    try:
        ev = pd.read_csv(ROOT / "results" / "events.csv", parse_dates=["date"])
        lat = pd.read_csv(ROOT / "results" / "latest.csv", usecols=["ticker", "mcap_cr"])
    except Exception as e:
        print(f"[notices] no events data: {e}")
        return
    big = set(lat.dropna().sort_values("mcap_cr", ascending=False).head(60).ticker)
    t = pd.Timestamp(today())
    ev = ev[(ev.date == t) & ev.ticker.isin(big)]
    res = sorted(set(ev[ev.event == "Quarterly results"].name))
    div = sorted(set(ev[ev.event.str.startswith("Ex-dividend")].name))
    if not res and not div:
        print("[notices] nothing notable this morning")
        return
    lines = []
    if res:
        lines.append("**Quarterly results expected today** (large companies):\n" + "\n".join(f"- {n}" for n in res))
    if div:
        lines.append("**Ex-dividend today** (you needed to own the shares before today to get the dividend):\n"
                     + "\n".join(f"- {n}" for n in div))
    lines.append("Results days often bring big moves in these shares. Open any company in Stock search for its "
                 "past results reactions.")
    add({"id": f"morning-{today()}", "title": "📅 Today in the market: results and dividends",
         "body": "\n\n".join(lines)})


# ------------------------------------------------------------------ bonus / split / buyback (NSE's official RSS feed)
def actions() -> None:
    try:
        import nse_rss
        df = nse_rss.corp_actions()
    except Exception as e:
        print(f"[notices] NSE corporate actions feed not readable: {e}")
        return
    if df.empty:
        print("[notices] no bonus / split / buyback news")
        return
    since = (dt.datetime.now(IST) - dt.timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    df = df[df.published.astype(str) >= since]
    if df.empty:
        print("[notices] no new bonus / split / buyback news in the last day")
        return
    def _line(t, d):
        name = t.split(" - Ex-Date")[0].strip()
        ex = (re.search(r"Ex-Date:\s*([^|]+)", t) or [None, ""])[1].strip()
        what = (re.search(r"PURPOSE:\s*([^|]+)", d or "") or [None, ""])[1].strip().capitalize()
        return f"- **{name}**: {what or 'corporate action'}" + (f" (ex-date {ex})" if ex else "")
    lines = [_line(t, d) for t, d in zip(df.title, df.description)][:8]
    add({"id": f"actions-{today()}", "title": "🎁 Bonus, split and buyback news",
         "body": "Announced on NSE in the last day:\n\n" + "\n".join(lines) +
                 "\n\nA bonus or split doesn't change what your holding is worth; it changes the number of shares "
                 "and the price per share. Check the record date if you want to be eligible."})


# ------------------------------------------------------------------ RBI policy (official RSS feed)
def _rate(text: str, name: str) -> str | None:
    m = re.search(name + r"[^.]{0,160}?(\d{1,2}\.\d{1,2})\s*(?:per cent|%)", text, re.I)
    return m.group(1) if m else None


def rbi() -> None:
    import requests
    try:
        r = requests.get(RBI_RSS, timeout=30, headers={"User-Agent": "AashaSignals/1.0 (RSS reader)"})
        r.raise_for_status()
    except Exception as e:
        print(f"[notices] RBI feed not reachable: {e}")
        return
    items = re.findall(r"<item>(.*?)</item>", r.text, re.S)
    for it in items[:40]:
        title = html.unescape(re.sub(r"<.*?>", "", (re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1]))
        if not re.search(r"monetary policy statement|resolution of the monetary policy committee", title, re.I):
            continue
        pub = (re.search(r"<pubDate>(.*?)</pubDate>", it, re.S) or [None, ""])[1]
        try:
            pd_ = pd.Timestamp(pub).tz_convert(IST).date() if pub else None
        except Exception:
            pd_ = None
        if pd_ != today():
            continue
        desc = html.unescape(re.sub(r"<.*?>", " ", (re.search(r"<description>(.*?)</description>", it, re.S)
                                                      or [None, ""])[1]))
        desc = re.sub(r"\s+", " ", desc)
        repo = _rate(desc, r"policy repo rate")
        if not repo:
            print("[notices] RBI policy found but the repo rate could not be read; no notice made")
            return
        sent = re.search(r"[^.]*policy repo rate[^.]*\.", desc, re.I)
        sent = sent.group(0) if sent else ""
        move = ("raised" if re.search(r"increase|hike|raise", sent, re.I) else
                "cut" if re.search(r"reduce|cut|lower", sent, re.I) else
                "kept" if re.search(r"keep|unchanged|retain|hold", sent, re.I) else "")
        if not move:
            print("[notices] RBI policy found but the decision could not be read; no notice made")
            return
        sdf, msf = _rate(desc, r"standing deposit facility"), _rate(desc, r"marginal standing facility")
        verb = {"raised": "raised the policy repo rate to", "cut": "cut the policy repo rate to",
                "kept": "kept the policy repo rate unchanged at"}[move]
        body = f"The RBI's Monetary Policy Committee today **{verb} {repo}%**."
        if sdf or msf:
            body += "\n\n**Other rates:** " + ", ".join(x for x in [f"SDF {sdf}%" if sdf else "",
                                                                    f"MSF {msf}%" if msf else ""] if x) + "."
        body += ("\n\n**What it can mean for you (in general):** loan EMIs linked to the repo rate and new FD rates "
                 "usually move in the same direction over the next few months; banks, finance, autos and real "
                 "estate shares usually react the most on policy days.")
        add({"id": f"rbi-{today()}", "title": f"🏦 RBI policy today: repo rate {repo}%", "body": body,
             "until": (today() + dt.timedelta(days=3)).isoformat()})
        return
    print("[notices] no RBI policy statement today; latest titles:",
          [html.unescape(re.sub(r"<.*?>", "", (re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1]))[:90]
           + " | " + (re.search(r"<pubDate>(.*?)</pubDate>", it, re.S) or [None, ""])[1] for it in items[:6]])


# ------------------------------------------------------------------ evening: unusual-day market wrap
def evening() -> None:
    import yfinance as yf
    try:
        h = yf.download("^NSEI", period="10d", interval="1d", auto_adjust=False, progress=False)
        close = h["Close"].squeeze().dropna()
        if close.index[-1].date() != today():
            print("[notices] no Nifty close for today (holiday?)")
            return
        chg = float(close.iloc[-1] / close.iloc[-2] - 1)
        lvl = float(close.iloc[-1])
    except Exception as e:
        print(f"[notices] Nifty data not available: {e}")
        return
    try:
        b = json.loads((ROOT / "results" / "breadth.json").read_text())
        adv, dec = int(b.get("advancers", 0)), int(b.get("decliners", 0))
        if b.get("date") != today().isoformat():
            adv = dec = 0
    except Exception:
        adv = dec = 0
    lopsided = adv + dec > 0 and max(adv, dec) / max(1, min(adv, dec)) >= 3
    if abs(chg) < 0.015 and not lopsided:
        print(f"[notices] ordinary day (Nifty {chg:+.2%}); no wrap")
        return
    word = "rose" if chg > 0 else "fell"
    body = f"The **Nifty 50 {word} {abs(chg):.1%}** today to **{lvl:,.0f}**."
    if adv + dec:
        body += f" Across all NSE stocks, **{adv:,} rose and {dec:,} fell**."
    body += ("\n\nOn big days, check the Market tab for which sectors moved most, and the Live tracker for your "
             "watchlist. Avoid acting on one day's move alone; stick to your stop-loss and plan.")
    add({"id": f"wrap-{today()}", "title": f"📈 Big day in the market: Nifty {chg:+.1%}" if chg > 0 else
         f"📉 Big day in the market: Nifty {chg:+.1%}", "body": body})


if __name__ == "__main__":
    for flag, fn in (("--morning", morning), ("--actions", actions), ("--rbi", rbi), ("--evening", evening)):
        if flag in sys.argv:
            try:
                fn()
            except Exception as e:  # never break the workflow
                print(f"[notices] {flag} failed: {e}")
