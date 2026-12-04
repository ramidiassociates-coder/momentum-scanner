"""NSE's official RSS feeds (https://www.nseindia.com/static/rss-feed), read the way feed readers do.

Used for: upcoming / recent IPOs (offer documents feed) and bonus / split / buyback news (corporate actions feed).
Run by GitHub Actions: python nse_rss.py  -> results/ipo_nse.csv and results/corp_actions_nse.csv
"""
from __future__ import annotations

import datetime as dt
import html
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
FEEDS = {
    "offer_docs": "https://nsearchives.nseindia.com/content/RSS/Offer_Documents.xml",
    "corp_actions": "https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml",
}
UA = {"User-Agent": "AashaSignals/1.0 (RSS reader)"}
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S | re.I)
    if not m:
        return ""
    s = m.group(1)
    s = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", s, flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s)))
    return re.sub(r"\s+", " ", s).strip()


def fetch(feed: str) -> pd.DataFrame:
    import requests
    r = requests.get(FEEDS[feed], headers=UA, timeout=40)
    r.raise_for_status()
    rows = []
    for it in re.findall(r"<item>(.*?)</item>", r.text, re.S | re.I):
        pub = _tag(it, "pubDate")
        try:
            when = pd.Timestamp(pub)
            when = (when.tz_convert(IST) if when.tzinfo else when.tz_localize(IST)).strftime("%Y-%m-%d %H:%M")
        except Exception:
            when = ""
        rows.append({"title": _tag(it, "title"), "description": _tag(it, "description"),
                     "link": _tag(it, "link"), "published": when})
    return pd.DataFrame(rows, columns=["title", "description", "link", "published"])


DOC_KIND = {  # codes NSE uses in "<Company> has filled <CODE> for its IPO"
    "DP_DRHP": (1, "Draft filed: IPO planned (dates not fixed yet)"),
    "DRHP": (1, "Draft filed: IPO planned (dates not fixed yet)"),
    "RHP": (2, "Red Herring Prospectus: opening soon, price band coming"),
    "ADV": (3, "Issue advertisement: opening soon or open now"),
    "PROSP": (4, "Final prospectus: issue open or just closed"),
}


def offer_docs() -> pd.DataFrame:
    """One row per company that has filed for an IPO, with its latest stage."""
    df = fetch("offer_docs")
    if df.empty:
        return df
    m = df.description.str.extract(r"^(?P<company>.+?)\s+has\s+fil+ed\s+(?P<code>[A-Z_]+)\s+for\s+its\s+IPO", flags=re.I)
    df = df.join(m).dropna(subset=["company"])
    df["company"] = df.company.str.strip()
    df["code"] = df.code.str.upper()
    df["stage_no"] = df.code.map(lambda c: DOC_KIND.get(c, (0, ""))[0])
    df["document"] = df.code.map(lambda c: DOC_KIND.get(c, (0, f"Offer document ({c})"))[1])
    df = df.sort_values(["company", "stage_no", "published"]).groupby("company", as_index=False).last()
    return df.sort_values(["stage_no", "published"], ascending=[False, False])[
        ["published", "company", "document", "stage_no", "link"]]


ACTION = re.compile(r"bonus|split|sub[\s-]*division|buy\s*-?back|special dividend|rights issue", re.I)


def corp_actions() -> pd.DataFrame:
    df = fetch("corp_actions")
    if df.empty:
        return df
    return df[(df.title + " " + df.description).str.contains(ACTION)].reset_index(drop=True)


def main() -> None:
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    for name, fn in (("ipo_nse.csv", offer_docs), ("corp_actions_nse.csv", corp_actions)):
        try:
            d = fn()
            if d is not None and not d.empty:
                d.to_csv(out / name, index=False)
                print(f"[nse_rss] {name}: {len(d)} items; sample: {d.iloc[0].to_dict()}")
            else:
                print(f"[nse_rss] {name}: feed empty; keeping the old file")
        except Exception as e:
            print(f"[nse_rss] {name}: feed not readable ({e.__class__.__name__}: {e})")


if __name__ == "__main__":
    main()
