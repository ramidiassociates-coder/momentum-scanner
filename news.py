"""Important company news for swing traders (results/company_news.csv), built by GitHub Actions a few times a day.

Why: most swing setups are read from the chart alone. Big company news (a new plant, a large order, a fund raise,
a results jump) often starts or powers a swing move, and bad news (fraud probe, auditor quitting, promoter pledge)
often breaks one. The app uses this file as a CONFIRMATION on swing picks, never as a buy signal by itself.

Sources, most reliable first:
  1. NSE corporate announcements (official filings): NSE's API, else NSE's official RSS feed
  2. BSE corporate announcements (official filings)
  3. News headlines: Economic Times markets and Moneycontrol RSS feeds (on top, matched to companies by name)
Every source is optional: if one can't be read, the others are still used, and if none can be read the previous
file is kept. Nothing is guessed: an item is labelled good or bad only when its words clearly say so.

Columns: published, symbol, ticker, company, source, tone (positive / negative / info), what (short label),
         headline, details, link
Run: python news.py            (fetch, merge with the last 10 days, save)
     python news.py --test     (classify a few sample sentences, no network)
"""
from __future__ import annotations

import datetime as dt
import html
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "results" / "company_news.csv"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KEEP_DAYS = 10
COLS = ["published", "symbol", "ticker", "company", "source", "tone", "what", "headline", "details", "link",
        "verdict", "analysis"]
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept-Language": "en-US,en;q=0.9"}
RSS_UA = {"User-Agent": "AashaSignals/1.0 (RSS reader)"}

NSE_ANN_RSS = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
NSE_ANN_API = "https://www.nseindia.com/api/corporate-announcements"
BSE_ANN_API = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
HEADLINE_FEEDS = {
    "Economic Times": "https://economictimes.indiatimes.com/markets/stocks/news/rssfeeds/2146842.cms",
    "Moneycontrol": "https://www.moneycontrol.com/rss/buzzingstocks.xml",
}

# ------------------------------------------------------------------ what counts as important news
# Checked in order; the first match wins. Bad news is checked first, so "SEBI order" is never read as an order win.
NEGATIVE = [
    ("Fraud / forensic audit", r"\bfraud|forensic audit|misappropriat|siphon|embezzl|diversion of funds"),
    ("Raid / probe", r"\b(income[- ]tax|\bit\b|gst|dgg?i|ed|enforcement directorate|cbi|sfio)\b.{0,40}"
                     r"\b(search|raid|survey|probe|investigat|summons)|\braid(s|ed)?\b|search and seizure"),
    ("Regulator action", r"\bsebi\b.{0,60}\b(order|show[- ]cause|penalt|bar|ban|debar|interim|adjudicat)|"
                         r"show[- ]cause notice|debarred|\bimpounded\b|adjudication order"),
    ("Auditor quit", r"resignation of (the )?(statutory |secretarial |internal )?auditor|auditors? (has |have )?resign"),
    ("Top executive quit", r"resignation of .{0,40}\b(md|ceo|cfo|managing director|chief executive|"
                           r"chief financial|whole[- ]time director)\b|\b(ceo|cfo|md)\b.{0,20}\b(resigns|quits|steps down)"),
    ("Promoter pledge", r"(creation|invocation) of (pledge|encumbrance)|pledge (created|invoked)|"
                        r"shares? pledged|encumbrance (created|invoked)"),
    ("Promoter selling", r"promoters?.{0,40}\b(sell|sells|sold|sale|offload|trim|pare|divest)|"
                         r"(stake sale|block deal).{0,40}promoter"),
    ("Default / insolvency", r"\bdefault(ed|s)?\b.{0,40}(payment|interest|principal|loan|debenture|ncd)|"
                             r"delay in (payment|servicing)|insolvency|\bnclt\b.{0,40}(admit|petition|cirp)|"
                             r"\bcirp\b|winding up|liquidation"),
    ("Rating downgrade", r"(rating|outlook).{0,40}\b(downgrad|revised downward|negative|watch with negative)|"
                         r"downgrad"),
    ("US FDA warning", r"warning letter|import alert|\boai\b|official action indicated|form 483|"
                       r"483 observations?|\bobservations\b.{0,20}\busfda\b"),
    ("Plant shut / accident", r"\b(fire|explosion|blast|accident)\b.{0,40}\b(plant|factory|unit|facility|site)|"
                              r"(plant|factory|unit|facility).{0,30}\b(shut|closure|closed|suspend|halt)|\bstrike\b|lock[- ]?out"),
    ("Penalty / tax demand", r"\bpenalt(y|ies) of|\bfine of|tax demand|demand (order|notice) of|"
                             r"\b(levied|imposed) (a )?(penalty|fine)"),
    ("Weak results", r"(profit|earnings|pat|ebitda|revenue|sales).{0,30}\b(falls?|fell|drops?|dropped|declines?|"
                     r"declined|plunges?|plunged|slumps?|slumped|tanks?|down \d)|"
                     r"\bloss(es)? (widen|widens|widened)|swings? to (a )?loss|net loss of"),
    ("Order cancelled", r"order.{0,30}\b(cancel|terminat|withdrawn)|contract.{0,30}\b(cancel|terminat)|"
                        r"letter of termination|terminat\w* (of )?(the )?(contract|agreement|order)"),
    ("Licence withdrawn", r"(withdrawal|cancellation|suspension|surrender) of .{0,30}(licen[cs]e|approval|registration)"),
]
POSITIVE = [
    ("Order win", r"\b(bag|bags|bagged|win|wins|won|secur\w*|receiv\w*|award\w*|bags?)\b.{0,60}\b(orders?|contracts?|"
                  r"projects?|mandate|deal)\b|\b(order|contract)s? (win|inflow|worth|of rs|valued|aggregating)|"
                  r"letter of (award|intent|acceptance)|\bloa\b|work orders?|purchase orders?|"
                  r"lowest bidder|\bl-?1 bidder"),
    ("New plant / capacity", r"new (plant|factory|facility|unit|manufacturing)|capacity (expansion|addition|enhancement)|"
                             r"(expand|expands|expanded|expansion of).{0,40}capacity|commence\w* (commercial|production|operations)|"
                             r"commercial (production|operations?)|commission\w*.{0,40}(plant|unit|facility|line|capacity)|"
                             r"greenfield|brownfield|\bcapex\b|foundation stone|bhoomi ?pujan"),
    ("Acquisition / merger", r"\bacqui(re|res|red|ring|sition)\b|\bmerger\b|amalgamation|takeover of|"
                             r"strategic (stake|investment)"),
    ("Fund raise", r"fund[- ]?rais|\bqip\b|qualified institutions? placement|preferential (issue|allotment)|"
                   r"rights issue|raise[sd]? (rs|₹|inr|usd|\$)"),
    ("Bonus / split / buyback", r"\bbonus\b|stock split|sub[- ]?division|split of (equity )?shares|buy[- ]?back|"
                                r"special dividend"),
    ("Approval / licence", r"(usfda|fda|dcgi|cdsco|eir|anda).{0,40}(approv|nod|clearance|final)|"
                           r"(approv|nod|clearance).{0,30}(usfda|fda|dcgi|anda)|\beir\b|"
                           r"(receives?|received|gets?|got|grant\w*).{0,30}(approval|licen[cs]e|nod|clearance|patent)"),
    ("Partnership / JV", r"joint venture|\bjv\b|partnership with|ties? up with|tie[- ]up|collaborat\w* with|"
                         r"\bmou\b|memorandum of understanding|strategic alliance|teams? up"),
    ("New launch", r"\blaunch(es|ed)?\b.{0,40}(product|plant|brand|drug|vehicle|model|service|platform)"),
    ("Rating upgrade", r"(rating|outlook).{0,40}\b(upgrad|revised upward|positive)|upgrad\w* .{0,20}rating"),
    ("Strong results", r"(profit|earnings|pat|ebitda|revenue|sales).{0,30}\b(jumps?|jumped|rises?|rose|surges?|surged|"
                       r"soars?|soared|climbs?|climbed|grows?|grew|doubles?|doubled|up \d|zooms?|zoomed|beats?)|"
                       r"record (profit|revenue|sales|quarter)|turns? profitable|returns? to profit"),
    ("Pledge released", r"(release|revocation) of (pledge|encumbrance)|pledge (released|revoked)"),
    ("Promoter buying", r"promoters?.{0,40}\b(buy|buys|bought|acquir\w*|increase\w* stake|raise\w* stake|hike\w* stake)"),
]
INFO = [
    ("Results out", r"financial results|quarterly results|outcome of board meeting.{0,80}results|"
                    r"\bq[1-4]\s?(fy)?\s?\d{0,4}\s(results|earnings)"),
]
# routine filings that are never news, whatever words they contain
ROUTINE = re.compile(
    r"trading window|newspaper (publication|advertisement)|loss of share certificate|duplicate share|"
    r"74\s?\(5\)|certificate under|compliance certificate|esop|esos|esps|allotment of .{0,20}employee|"
    r"investor (meet|conference)|analyst.{0,30}(meet|call)|con\.? ?call|earnings call|schedule of|"
    r"record date|book closure|postal ballot|e-?voting|scrutini[sz]er|annual report|annual general meeting|"
    r"\bagm\b|closure of trading|intimation of (board )?meeting|prior intimation|board meeting intimation|"
    r"change in (registered office|rta|registrar)|secretarial compliance|reconciliation of share capital|"
    r"statement of deviation|integrated filing|copy of newspaper|disclosure of related party|"
    r"credit rating.{0,20}reaffirm|reaffirm|machine[- ]readable|legible copy|re-?submi|sought clarification|"
    r"typographical|substantial acquisition of shares|regulation 29\s?\(|regulation 31\s?\(|"
    r"incorporation of (a )?(wholly|subsidiary|step)|in (its|our) wholly[- ]owned subsidiary|"
    r"amalgamation .{0,80}wholly[- ]owned|spurt in volume|price movement|news verification",
    re.I)
_TAX_ORDER = re.compile(r"\border\b.{0,60}\b(commissioner|appeals?|appellate|customs|gst|cgst|sgst|income[- ]tax|"
                        r"tax officer|assessing officer|tribunal|nclt|court|deputy commissioner|adjudicating|"
                        r"directorate|epfo)\b|\b(assessment|demand|penalty) order", re.I)
_NEG = [(lab, re.compile(p, re.I)) for lab, p in NEGATIVE]
_POS = [(lab, re.compile(p, re.I)) for lab, p in POSITIVE]
_INFO = [(lab, re.compile(p, re.I)) for lab, p in INFO]


def classify(text: str) -> tuple[str, str]:
    """('positive' | 'negative' | 'info' | '', short label) for one announcement or headline."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return "", ""
    for lab, rx in _NEG:
        if rx.search(t):
            return "negative", lab
    # routine paperwork can mention "bonus" or "acquisition" in passing; only skip it when nothing bad matched
    if ROUTINE.search(t[:400]):
        return "", ""
    if _TAX_ORDER.search(t):  # "received an order from the Commissioner (Appeals)" is not an order win
        return "info", "Tax / regulatory order"
    for lab, rx in _POS:
        if rx.search(t):
            return "positive", lab
    for lab, rx in _INFO:
        if rx.search(t):
            return "info", lab
    return "", ""


# NSE files every announcement under a category ("desc"). Some categories are the news; some are never news;
# the rest ("General Updates", "Press Release"...) are read by their text.
NSE_CATEGORY = [  # (category words, tone, label); tone None = decide from the text, label is the fallback
    (r"bagging/receiving of orders", "positive", "Order win"),
    (r"awarding of order", None, "Order win"),
    (r"commencement of commercial production", "positive", "New plant / capacity"),
    (r"capacity addition", "positive", "New plant / capacity"),
    (r"^buyback|public announcement - buyback|stock split|^bonus", "positive", "Bonus / split / buyback"),
    (r"arrangements for strategic", "positive", "Partnership / JV"),
    (r"granting/withdrawal", None, "Approval / licence"),
    (r"corporate insolvency", "negative", "Default / insolvency"),
    # mostly routine tax / GST / EPFO orders: shown as "check this" (blue), red only if the text says something bad
    (r"action\(s\) (taken|initiated) or orders passed", "info", "Tax / regulatory order"),
    (r"pendency of litigation", "info", "Legal case"),
    (r"suspension of trading", "negative", "Trading suspended"),
    (r"fraud|default", "negative", "Fraud / default"),
    (r"analysts/institutional|newspaper|shareholders meeting|clarification - financial|reply to clarification|"
     r"spurt in volume|price movement|news verification|esop|^appointment|allotment of securities|trading window|"
     r"certificate under|registrar|amendment to aoa|committee meeting|cessation|change in director|"
     r"change in management|giving guarantees|investor presentation|loss of share|record date|"
     r"credit rating- new|credit rating- others|^credit rating$|addendum|conversion|demise|post buyback", "", ""),
]
_NSE_CAT = [(re.compile(p, re.I), tone, lab) for p, tone, lab in NSE_CATEGORY]


def classify_filing(category: str, text: str) -> tuple[str, str]:
    """Tone and label for an exchange filing: the category first, then the words of the filing."""
    cat = str(category or "").strip()
    for rx, tone, lab in _NSE_CAT:
        if rx.search(cat):
            if tone == "":
                return "", ""
            t2, l2 = classify(text)  # the text only: category names list both outcomes ("grant/withdrawal")
            if tone is None:  # e.g. "Awarding of order" can be a termination letter
                return (t2, l2) if t2 in ("negative", "positive") else ("positive", lab)
            if t2 == tone and l2:
                return t2, l2
            if tone == "info" and t2 == "negative":
                return t2, l2
            return tone, lab
    return classify(f"{cat}. {text}")


_INFORMED = re.compile(r"^.{0,120}?has (informed|submitted to) the exchange (about|regarding|that)?\s*[:'\"]*\s*", re.I)


def filing_headline(category: str, text: str) -> str:
    """'PTC Industries Limited has informed the Exchange regarding a press release ... titled "X"' -> 'X'."""
    t = re.sub(r"\s+", " ", html.unescape(str(text or ""))).strip()
    m = re.search(r"titled\s*[\"']?(.+?)[\"']?\s*(\.|is attached|$)", t, re.I)
    if m and len(m.group(1)) > 15:
        return m.group(1).strip(" '\"")
    t = _INFORMED.sub("", t).strip(" '\".")
    if not t or t.lower().startswith(str(category or "").lower()[:20]) and len(t) < len(category or "") + 5:
        return str(category or "").strip()
    return t[:1].upper() + t[1:]


# ------------------------------------------------------------------ company names -> NSE symbols
_SUFFIX = re.compile(r"\b(limited|ltd|the|co|company|corporation|corp|inc|plc|pvt|private)\b\.?", re.I)


def norm(name: str) -> str:
    s = html.unescape(str(name or "")).lower().replace("&", " and ")
    s = _SUFFIX.sub(" ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def symbol_map() -> dict[str, str]:
    """Normalised company name -> NSE symbol, from nse_equity_list.csv (plus the scan's own names)."""
    m: dict[str, str] = {}
    try:
        eq = pd.read_csv(ROOT / "nse_equity_list.csv")
        m.update({norm(n): s for s, n in zip(eq.symbol, eq.name)})
    except Exception as e:
        print(f"[news] no NSE equity list ({e})")
    try:
        lt = pd.read_csv(ROOT / "results" / "latest.csv", usecols=["ticker", "name"])
        for t, n in zip(lt.ticker, lt.name):
            m.setdefault(norm(n), str(t).split(".")[0])
    except Exception:
        pass
    m.pop("", None)
    return m


def _big_companies(n: int = 400) -> set[str]:
    try:
        lt = pd.read_csv(ROOT / "results" / "latest.csv", usecols=["ticker", "mcap_cr"])
        return set(lt.dropna().sort_values("mcap_cr", ascending=False).head(n).ticker.str.split(".").str[0])
    except Exception:
        return set()


def _watch_symbols() -> set[str]:
    """Today's swing setups and momentum picks: headlines about these matter most."""
    out: set[str] = set()
    for f, col in (("swing_latest.csv", "ticker"), ("latest.csv", "ticker")):
        try:
            d = pd.read_csv(ROOT / "results" / f)
            if "qualified" in d.columns:
                d = d[d.qualified.astype(bool)]
            out |= set(d[col].astype(str).str.split(".").str[0])
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ helpers
def _tag(block: str, name: str) -> str:
    m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S | re.I)
    if not m:
        return ""
    s = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s)))
    return re.sub(r"\s+", " ", s).strip()


def _ist(when) -> str:
    try:
        t = pd.Timestamp(when)
        t = t.tz_convert(IST) if t.tzinfo else t.tz_localize(IST)
        return t.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _rss(url: str, headers: dict | None = None) -> list[dict]:
    import requests
    r = requests.get(url, headers=headers or RSS_UA, timeout=40)
    r.raise_for_status()
    return [{"title": _tag(it, "title"), "description": _tag(it, "description"), "link": _tag(it, "link"),
             "published": _ist(_tag(it, "pubDate"))}
            for it in re.findall(r"<item[ >](.*?)</item>", r.text, re.S | re.I)]


def _row(published, symbol, company, source, headline, details, link, text_for_tone=None,
         tone_what: tuple[str, str] | None = None) -> dict | None:
    tone, what = tone_what or classify(text_for_tone if text_for_tone is not None else f"{headline} {details}")
    if not tone:
        return None
    symbol = str(symbol or "").strip().upper()
    return {"published": published, "symbol": symbol, "ticker": f"{symbol}.NS" if symbol else "",
            "company": str(company or "").strip(), "source": source, "tone": tone, "what": what,
            "headline": str(headline or "").strip()[:220], "details": str(details or "").strip()[:400],
            "link": str(link or "").strip()}


# ------------------------------------------------------------------ 1. NSE announcements
def nse_announcements(days: int = 3) -> list[dict]:
    rows: list[dict] = []
    try:  # NSE's own API has the symbol and the full subject; it needs a browser-like visit first
        import requests
        s = requests.Session()
        s.headers.update({**BROWSER, "Accept": "application/json", "Referer": "https://www.nseindia.com/"})
        s.get("https://www.nseindia.com/companies-listing/corporate-filings-announcements", timeout=20)
        to = dt.datetime.now(IST).date()
        r = s.get(NSE_ANN_API, params={"index": "equities", "from_date": f"{to - dt.timedelta(days=days):%d-%m-%Y}",
                                       "to_date": f"{to:%d-%m-%Y}"}, timeout=40)
        items = r.json() if r.ok else []
        items = items.get("data", []) if isinstance(items, dict) else items
        for a in items or []:
            subj, text = (a.get("desc") or "").strip(), (a.get("attchmntText") or "").strip()
            x = _row(_ist(a.get("an_dt") or a.get("sort_date")), a.get("symbol"), a.get("sm_name"), "NSE filing",
                     filing_headline(subj, text), html.unescape(f"{subj}: {text}"), a.get("attchmntFile"),
                     tone_what=classify_filing(subj, text))
            if x:
                rows.append(x)
        print(f"[news] NSE API: {len(items or [])} announcements, {len(rows)} important")
    except Exception as e:
        print(f"[news] NSE API not readable ({e.__class__.__name__}: {e})")
    if rows:
        return rows
    try:  # official RSS feed: company name in the title, subject and summary in the description
        names = symbol_map()
        items = _rss(NSE_ANN_RSS)
        for it in items:
            company = re.sub(r"\s*-\s*(announcement|ann).*$", "", it["title"], flags=re.I)
            x = _row(it["published"], names.get(norm(company), ""), company, "NSE filing",
                     it["description"].split("|")[0], it["description"], it["link"])
            if x:
                rows.append(x)
        print(f"[news] NSE RSS: {len(items)} announcements, {len(rows)} important"
              + (f"; sample: {items[0]}" if items else ""))
    except Exception as e:
        print(f"[news] NSE RSS not readable ({e.__class__.__name__}: {e})")
    return rows


# ------------------------------------------------------------------ 2. BSE announcements
def bse_announcements(days: int = 2, pages: int = 6) -> list[dict]:
    import requests
    rows: list[dict] = []
    names = symbol_map()
    to = dt.datetime.now(IST).date()
    h = {**BROWSER, "Accept": "application/json", "Referer": "https://www.bseindia.com/",
         "Origin": "https://www.bseindia.com"}
    seen = 0
    try:
        for day in (to - dt.timedelta(days=k) for k in range(days)):  # BSE answers one day at a time
            for p in range(1, pages + 1):
                r = requests.get(BSE_ANN_API, headers=h, timeout=30, params={
                    "pageno": p, "strCat": "-1", "strPrevDate": f"{day:%Y%m%d}", "strScrip": "",
                    "strSearch": "P", "strToDate": f"{day:%Y%m%d}", "strType": "C", "subcategory": "-1"})
                r.raise_for_status()
                table = (r.json() or {}).get("Table") or []
                if not table:
                    if p == 1:
                        print(f"[news] BSE gave no rows for {day}: {r.text[:120]!r}")
                    break
                seen += len(table)
                for a in table:
                    company = (a.get("SLONGNAME") or "").strip()
                    # "Progrex Ventures Ltd - 531265 - Announcement under Regulation 30 (LODR)-Resignation of Director"
                    subj = re.sub(r"^.*?-\s*\d{6}\s*-\s*", "", (a.get("NEWSSUB") or "").strip())
                    subj = re.sub(r"^Announcement under Regulation 30 \(LODR\)\s*-\s*", "", subj, flags=re.I)
                    text = (a.get("HEADLINE") or "").strip()
                    att = (a.get("ATTACHMENTNAME") or "").strip()
                    link = f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{att}" if att else \
                        (a.get("NSURL") or "https://www.bseindia.com/corporates/ann.html")
                    sym = names.get(norm(company), "")
                    x = _row(_ist(a.get("NEWS_DT") or a.get("DT_TM")), sym, company, "BSE filing",
                             filing_headline(subj, subj), text, link,
                             tone_what=classify_filing(a.get("SUBCATNAME") or a.get("CATEGORYNAME") or "", f"{subj} {text}"))
                    if x:
                        if not sym and a.get("SCRIP_CD"):  # BSE-only company: keep it with its BSE code
                            x["ticker"] = f"{a['SCRIP_CD']}.BO"
                        rows.append(x)
        print(f"[news] BSE: {seen} announcements, {len(rows)} important")
    except Exception as e:
        print(f"[news] BSE not readable ({e.__class__.__name__}: {e}); got {len(rows)} before that")
    return rows


# ------------------------------------------------------------------ 3. headlines
def _headline_matcher() -> list[tuple[re.Pattern, str, str]]:
    """Company names worth looking for in a headline. Short or generic names only for the largest companies or
    today's picks, so a word like 'Bharat' or 'Gold' doesn't tag the wrong company."""
    pri = _big_companies() | _watch_symbols()
    try:
        eq = pd.read_csv(ROOT / "nse_equity_list.csv")
    except Exception:
        return []
    pats = []
    for sym, name in zip(eq.symbol, eq.name):
        n = norm(name)
        n = re.sub(r"\b(india|industries|industry|enterprises|technologies|holdings)$", "", n).strip() or n
        words = n.split()
        if sym not in pri and (len(words) < 2 or len(n) < 10):
            continue
        if len(n) < 4:
            continue
        pats.append((re.compile(rf"\b{re.escape(n)}\b", re.I), sym, name))
        if sym in pri and len(sym) >= 3 and not sym.isdigit():  # e.g. "HAL", "BEL", "TCS" in capitals
            pats.append((re.compile(rf"\b{re.escape(sym)}\b"), sym, name))
    pats.sort(key=lambda p: -len(p[0].pattern))
    return pats


def headlines() -> list[dict]:
    rows: list[dict] = []
    pats = None
    for src, url in HEADLINE_FEEDS.items():
        try:
            items = _rss(url, BROWSER)
        except Exception as e:
            print(f"[news] {src} not readable ({e.__class__.__name__}: {e})")
            continue
        if pats is None:
            pats = _headline_matcher()
        n0 = len(rows)
        for it in items:
            title = it["title"]
            hit = next(((sym, name) for rx, sym, name in pats if rx.search(title)), None)
            if not hit:
                continue
            x = _row(it["published"], hit[0], hit[1], src, title, it["description"], it["link"], text_for_tone=title)
            if x and x["tone"] != "info":
                rows.append(x)
        print(f"[news] {src}: {len(items)} headlines, {len(rows) - n0} matched to a company with clear news")
    return rows


# ------------------------------------------------------------------ build
def build() -> pd.DataFrame:
    new = nse_announcements() + bse_announcements() + headlines()
    old = pd.DataFrame(columns=COLS)
    try:
        old = pd.read_csv(OUT, dtype=str).fillna("")
    except Exception:
        pass
    if not new:
        print("[news] no source readable; keeping the old file")
        return old
    df = pd.concat([pd.DataFrame(new, columns=COLS), old], ignore_index=True).fillna("")
    cutoff = (dt.datetime.now(IST) - dt.timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    df = df[df.published.astype(str) >= cutoff]
    # the same filing appears on NSE and BSE, and the same story in several feeds: keep the first (official) copy
    df["_k"] = df.symbol.where(df.symbol != "", df.company.map(norm)) + "|" + df.what + "|" + df.published.str[:10]
    df["_rank"] = df.source.map({"NSE filing": 0, "BSE filing": 1}).fillna(2)
    df = df.sort_values(["_rank", "published"], ascending=[True, False]).drop_duplicates("_k")
    df = df.drop(columns=["_k", "_rank"]).sort_values("published", ascending=False)
    try:  # plain-language verdicts: results vs last year, order size vs sales, amounts vs market value
        import news_analysis
        df = news_analysis.enrich(df[[c for c in COLS if c not in ("verdict", "analysis")]])
    except Exception as e:
        print(f"[news] analysis skipped ({e.__class__.__name__}: {e})")
    for c in ("verdict", "analysis"):
        if c not in df.columns:
            df[c] = ""
    OUT.parent.mkdir(exist_ok=True)
    df[COLS].to_csv(OUT, index=False)
    return df[COLS]


def _selftest() -> None:
    cases = {
        "Bharat Electronics bags orders worth Rs 572 crore": ("positive", "Order win"),
        "Receipt of Letter of Award from NHAI for road project": ("positive", "Order win"),
        "SEBI passes interim order against company and promoters": ("negative", "Regulator action"),
        "Commencement of commercial production at new plant in Gujarat": ("positive", "New plant / capacity"),
        "Resignation of Statutory Auditor": ("negative", "Auditor quit"),
        "Disclosure of creation of pledge by promoter group": ("negative", "Promoter pledge"),
        "Income Tax department conducts search at company premises": ("negative", "Raid / probe"),
        "Q2 results: net profit jumps 48% YoY": ("positive", "Strong results"),
        "Net profit falls 30% on weak demand": ("negative", "Weak results"),
        "Board approves fund raising via QIP up to Rs 1,000 crore": ("positive", "Fund raise"),
        "Closure of Trading Window": ("", ""),
        "Copy of Newspaper Publication": ("", ""),
        "USFDA issues warning letter for Halol plant": ("negative", "US FDA warning"),
        "Outcome of Board Meeting - Financial Results for quarter ended September 2026": ("info", "Results out"),
        "Promoter sells 2% stake via block deal": ("negative", "Promoter selling"),
        "Credit rating reaffirmed at AA": ("", ""),
        "The Company has received Order from Office of the Commissioner (Appeals), Customs": ("info", "Tax / regulatory order"),
        "Hindustan Aeronautics bags order from Indian Air Force": ("positive", "Order win"),
    }
    bad = 0
    for text, want in cases.items():
        got = classify(text)
        ok = got == want
        bad += not ok
        print(("ok  " if ok else "FAIL"), got, "<-", text)
    print(f"{len(cases) - bad}/{len(cases)} correct")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    if "--test" in sys.argv:
        _selftest()
    d = build()
    print(f"[news] saved {len(d)} items (last {KEEP_DAYS} days)")
    if len(d):
        print(d.groupby(["source", "tone"]).size().to_string())
        print(d.head(15)[["published", "symbol", "source", "tone", "what", "headline"]].to_string(index=False))
