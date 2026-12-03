"""Fundamentals, shareholding, upcoming corporate actions and a strict verdict.

Sources (all free, public pages):
  * screener.in company page: business brief, ROE, ROCE, P/E, 3-year sales/profit growth,
    quarterly shareholding (Promoters, FIIs, DIIs, Public), pros & cons
  * Yahoo Finance: sector, industry, debt/equity, profit margin, next results date
  * NSE: upcoming corporate actions (dividend, bonus, split, rights) and board meetings

Results are cached in data/fundamentals.json for 3 days (fundamentals change quarterly).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

import requests

DATA_DIR = Path(__file__).parent / "data"
CACHE = DATA_DIR / "fundamentals.json"
CACHE_DAYS = 3
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


# --------------------------------------------------------------------------- helpers
def _num(s) -> float | None:
    if s is None:
        return None
    s = str(s).replace(",", "").replace("₹", "").replace("%", "").strip()
    m = re.search(r"-?\d+(\.\d+)?", s)
    return float(m.group()) if m else None


def _load_cache() -> dict:
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(c: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(c, default=str), encoding="utf-8")


# --------------------------------------------------------------------------- screener.in
_SCREENER_KEYS = ("roe", "roce", "pe", "sales_g3y", "profit_g3y", "promoter", "brief")


def screener(symbol: str, session: requests.Session) -> dict:
    """Consolidated page first, then standalone to fill any blanks."""
    out: dict = {}
    for path in (f"{symbol}/consolidated/", f"{symbol}/"):
        r = session.get(f"https://www.screener.in/company/{path}", headers=UA, timeout=20)
        if r.status_code != 200 or "top-ratios" not in r.text:
            continue
        for k, v in _parse_screener(r.text).items():
            if out.get(k) in (None, "", []):
                out[k] = v
        if all(out.get(k) not in (None, "", []) for k in _SCREENER_KEYS):
            break
    if out.get("company_id"):
        try:
            out.update(screener_mf(out["company_id"], session))
        except Exception as e:
            print(f"[fundamentals] {symbol} mutual funds: {e}")
    return out


def _parse_screener(html: str) -> dict:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    out: dict = {}

    about = soup.select_one(".company-profile .about p") or soup.select_one(".about p")
    if about:
        brief = re.sub(r"\s*\[\d+\]", "", about.get_text(" ", strip=True))
        out["brief"] = re.sub(r"\s{2,}", " ", brief).strip()

    for li in soup.select("#top-ratios li"):
        name = li.select_one(".name")
        val = li.select_one(".number")
        if not (name and val):
            continue
        n = name.get_text(strip=True).lower()
        v = _num(val.get_text())
        if n.startswith("market cap"):
            out["mcap_cr"] = v
        elif n.startswith("stock p/e"):
            out["pe"] = v
        elif n == "roce":
            out["roce"] = v
        elif n == "roe":
            out["roe"] = v
        elif n.startswith("dividend yield"):
            out["div_yield"] = v
        elif n.startswith("book value"):
            out["book_value"] = v

    # compounded growth tables
    for tbl in soup.select("table.ranges-table"):
        head = tbl.select_one("th")
        if not head:
            continue
        h = head.get_text(strip=True).lower()
        key = ("sales_g" if "sales" in h else "profit_g" if "profit" in h else
               "roe_hist" if "return on equity" in h else None)
        if not key:
            continue
        for tr in tbl.select("tr"):
            tds = [td.get_text(strip=True) for td in tr.select("td")]
            if len(tds) == 2 and tds[0].lower().startswith("3 years"):
                out[key + "3y"] = _num(tds[1])
            if len(tds) == 2 and tds[0].lower().startswith("ttm"):
                out[key + "ttm"] = _num(tds[1])

    # quarterly shareholding
    sec = soup.select_one("#quarterly-shp") or soup.select_one("#shareholding")
    if sec:
        tbl = sec.select_one("table")
        if tbl:
            for tr in tbl.select("tbody tr"):
                cells = tr.select("td")
                if len(cells) < 2:
                    continue
                label = re.sub(r"[^a-z]", "", cells[0].get_text().lower())
                vals = [_num(c.get_text()) for c in cells[1:]]
                vals = [v for v in vals if v is not None]
                if not vals:
                    continue
                last = vals[-1]
                yr_ago = vals[-5] if len(vals) >= 5 else vals[0]
                for k in ("promoters", "fiis", "diis", "public", "government"):
                    if label.startswith(k):
                        out[k[:-1] if k.endswith("s") else k] = last
                        out[(k[:-1] if k.endswith("s") else k) + "_chg_1y"] = round(last - yr_ago, 2)
                if label.startswith("noofshareholders"):
                    out["shareholders"] = last
                    out["shareholders_chg_1y"] = (last / yr_ago - 1) if yr_ago else None

    # cash flow quality: operating cash flow vs net profit, last 3 years
    def _row(section: str, label: str) -> dict[str, float]:
        tbl = soup.select_one(f"#{section} table")
        if not tbl:
            return {}
        heads = [th.get_text(strip=True) for th in tbl.select("thead th")][1:]
        for tr in tbl.select("tbody tr"):
            cells = tr.select("td")
            if cells and cells[0].get_text(" ", strip=True).lower().startswith(label):
                vals = [_num(c.get_text()) for c in cells[1:]]
                return {h: v for h, v in zip(heads, vals) if v is not None and "TTM" not in h.upper()}
        return {}
    cfo, pat = _row("cash-flow", "cash from operating"), _row("profit-loss", "net profit")
    years = [h for h in pat if h in cfo][-3:]  # same financial years in both tables
    if len(years) == 3 and sum(pat[y] for y in years) > 0:
        out["cfo_pat_3y"] = round(sum(cfo[y] for y in years) / sum(pat[y] for y in years), 2)
    pros_cons = " ".join(li.get_text(" ", strip=True) for li in soup.select(".cons li"))
    m = re.search(r"pledged\s+(\d+(?:\.\d+)?)\s*%", pros_cons, re.I)
    if m:
        out["pledge_pct"] = float(m.group(1))
    out["pros"] = [li.get_text(" ", strip=True) for li in soup.select(".pros li")][:4]
    out["cons"] = [li.get_text(" ", strip=True) for li in soup.select(".cons li")][:4]
    ci = soup.select_one("#company-info") or soup.select_one("[data-company-id]")
    if ci and ci.get("data-company-id"):
        out["company_id"] = ci.get("data-company-id")
    return out


# --------------------------------------------------------------------------- mutual funds
_MF_RE = re.compile(r"mutual fund|trustee|\bmf\b|\bfund\b|scheme", re.I)
_NOT_MF = re.compile(r"insurance|provident|pension|alternative investment|\baif\b|bank\b", re.I)


def _qdate(q: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(q.strip(), "%b %Y").date()
    except Exception:
        return None


def screener_mf(company_id: str, session: requests.Session) -> dict:
    """Mutual fund holding from screener.in's DII breakdown (named holders with ≥1%)."""
    r = session.get(f"https://www.screener.in/api/3/{company_id}/investors/domestic_institutions/quarterly/",
                    headers={**UA, "X-Requested-With": "XMLHttpRequest"}, timeout=20)
    if not r.ok:
        return {}
    data = r.json()
    funds = []
    for name, series in (data.items() if isinstance(data, dict) else []):
        if not isinstance(series, dict) or not _MF_RE.search(name) or _NOT_MF.search(name):
            continue
        pts = sorted((d, _num(v)) for q, v in series.items() if (d := _qdate(q)) and _num(v) is not None)
        if pts:
            funds.append((name, pts))
    if not funds:
        return {"mf_pct": 0.0, "mf_schemes": 0, "top_mf": ""}
    latest_q = max(p[-1][0] for _, p in funds)
    year_ago = latest_q.replace(year=latest_q.year - 1)
    now = {n: dict(p).get(latest_q, 0.0) for n, p in funds}
    then = {n: dict(p).get(year_ago, 0.0) for n, p in funds}
    top = sorted(((v, n) for n, v in now.items() if v), reverse=True)[:3]
    return {
        "mf_pct": round(sum(now.values()), 2),
        "mf_chg_1y": round(sum(now.values()) - sum(then.values()), 2),
        "mf_schemes": sum(1 for v in now.values() if v),
        "top_mf": " | ".join(f"{n.split(' - ')[-1][:45]} {v:.2f}%" for v, n in top),
    }


# --------------------------------------------------------------------------- yahoo
def yahoo(ticker: str) -> dict:
    import yfinance as yf
    out: dict = {}
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        out.update(
            sector=info.get("sector"), industry=info.get("industry"),
            de=(info["debtToEquity"] / 100) if info.get("debtToEquity") is not None else None,
            margin=(info["profitMargins"] * 100) if info.get("profitMargins") is not None else None,
            brief_yf=(info.get("longBusinessSummary") or "")[:400],
            mcap_yf_cr=(info["marketCap"] / 1e7) if info.get("marketCap") else None,
            pe_yf=info.get("trailingPE"),
        )
        try:
            cal = t.calendar or {}
            ed = cal.get("Earnings Date")
            if ed:
                out["next_results"] = str(ed[0] if isinstance(ed, list) else ed)
        except Exception:
            pass
    except Exception:
        pass
    return out


# --------------------------------------------------------------------------- NSE events
def surveillance_lists(nse: "NSE") -> set[str]:
    """Symbols currently in NSE's ASM (additional surveillance) or GSM (graded) frameworks."""
    nse._warm()
    syms: set[str] = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.lower() in ("symbol", "sym") and isinstance(v, str):
                    syms.add(v.strip().upper())
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for url in ("https://www.nseindia.com/api/reportASM", "https://www.nseindia.com/api/reportGSM"):
        try:
            r = nse.s.get(url, timeout=20)
            if r.ok:
                walk(r.json())
        except Exception as e:
            print(f"[fundamentals] surveillance list {url}: {e}")
    return syms


def red_flags(f: dict, surveillance: set[str], symbol: str) -> tuple[str, str]:
    """'Clean' / 'Caution' / 'High risk' with the list of flags."""
    flags, severe = [], False
    if symbol in surveillance:
        flags.append("on NSE ASM/GSM surveillance list")
        severe = True
    p = f.get("pledge_pct")
    if p is not None and p > 5:
        flags.append(f"promoters pledged {p:.0f}% of holding")
        severe = severe or p > 25
    c = f.get("cfo_pat_3y")
    if c is not None and c < 0.5:
        flags.append(f"profits not turning into cash (3Y cash flow/profit {c:.2f})")
        severe = severe or c < 0
    pc = f.get("promoter_chg_1y")
    if pc is not None and pc < -3:
        flags.append(f"promoters sold {abs(pc):.1f} pts in 1Y")
    inst = (f.get("fii") or 0) + (f.get("dii") or 0)
    if f.get("fii") is not None and inst < 1:
        flags.append("almost no institutional investors")
    m = f.get("mcap_cr")
    if m is not None and m < 300:
        flags.append(f"micro-cap (₹{m:,.0f} Cr)")
    if f.get("pe") is not None and f["pe"] > 150:
        flags.append(f"very high P/E ({f['pe']:.0f})")
    label = "High risk" if severe or len(flags) >= 3 else "Caution" if flags else "Clean"
    return label, "; ".join(flags) or "no red flags found"


class NSE:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({**UA, "Accept": "application/json", "Referer": "https://www.nseindia.com/"})
        self.ok = False

    def _warm(self):
        if not self.ok:
            try:
                self.s.get("https://www.nseindia.com/", timeout=15)
                self.ok = True
            except Exception:
                pass

    def upcoming(self, symbol: str) -> list[str]:
        self._warm()
        today = dt.date.today()
        events = []
        try:
            r = self.s.get("https://www.nseindia.com/api/corporates-corporateActions",
                           params={"index": "equities", "symbol": symbol}, timeout=15)
            for a in r.json() if r.ok else []:
                d = _parse_date(a.get("exDate"))
                if d and d >= today:
                    events.append(f"{d:%d %b}: {a.get('subject', '').strip()}")
        except Exception:
            pass
        try:
            r = self.s.get("https://www.nseindia.com/api/corporate-board-meetings",
                           params={"index": "equities", "symbol": symbol}, timeout=15)
            for m in r.json() if r.ok else []:
                d = _parse_date(m.get("bm_date"))
                if d and d >= today:
                    purpose = (m.get("bm_purpose") or "Board meeting").strip()
                    events.append(f"{d:%d %b}: Board meeting - {purpose}")
        except Exception:
            pass
        return sorted(set(events))[:5]


def _parse_date(s) -> dt.date | None:
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(s).strip(), fmt).date()
        except Exception:
            continue
    return None


# --------------------------------------------------------------------------- verdict
def verdict(f: dict) -> tuple[str, int, int, str]:
    """Strict fundamental check. Returns (verdict, passed, checked, reasons)."""
    checks = [
        ("ROE ≥ 15%", f.get("roe"), lambda v: v >= 15),
        ("ROCE ≥ 15%", f.get("roce"), lambda v: v >= 15),
        ("Debt/Equity ≤ 0.5", f.get("de"), lambda v: v <= 0.5),
        ("3Y sales growth ≥ 12%", f.get("sales_g3y"), lambda v: v >= 12),
        ("3Y profit growth ≥ 12%", f.get("profit_g3y"), lambda v: v >= 12),
        ("Profitable (P/E > 0)", f.get("pe"), lambda v: v > 0),
        ("Promoter ≥ 50%", f.get("promoter"), lambda v: v >= 50),
        ("Promoter not cut > 2 pts in 1Y", f.get("promoter_chg_1y"), lambda v: v >= -2),
        ("FII+DII not cut > 2 pts in 1Y",
         None if f.get("fii_chg_1y") is None and f.get("dii_chg_1y") is None
         else (f.get("fii_chg_1y") or 0) + (f.get("dii_chg_1y") or 0), lambda v: v >= -2),
    ]
    passed, checked, fails = 0, 0, []
    for name, v, rule in checks:
        if v is None:
            continue
        checked += 1
        if rule(v):
            passed += 1
        else:
            fails.append(name)

    hard = []
    if f.get("pe") is not None and f["pe"] <= 0:
        hard.append("loss-making")
    if f.get("de") is not None and f["de"] > 1.0:
        hard.append("high debt (D/E > 1)")
    if f.get("promoter_chg_1y") is not None and f["promoter_chg_1y"] < -5:
        hard.append("promoter sold > 5 pts")
    if f.get("profit_g3y") is not None and f["profit_g3y"] < 0:
        hard.append("profits shrinking")

    if checked < 6:
        v = "Insufficient data"
    elif hard:
        v = "Weak"
    elif passed >= checked - 1 and passed >= 7:
        v = "Strong"
    elif passed / checked >= 0.6:
        v = "Average"
    else:
        v = "Weak"
    reasons = "; ".join(hard + [f"fails {x}" for x in fails if x not in hard])
    if checked < 6:
        reasons = f"only {checked} of 9 checks measurable" + (f"; {reasons}" if reasons else "")
    return v, passed, checked, reasons or "passes all checks"


# --------------------------------------------------------------------------- main entry
def get_fundamentals(tickers: list[str], refresh: bool = False, pause: float = 1.0,
                     progress=print) -> dict[str, dict]:
    cache = _load_cache()
    today = dt.date.today()
    s = requests.Session()
    nse = NSE()
    surveillance: set[str] | None = None
    out = {}
    for i, t in enumerate(tickers):
        c = cache.get(t)
        if c and not refresh:
            age = (today - dt.date.fromisoformat(c.get("fetched", "2000-01-01"))).days
            if age < CACHE_DAYS:
                out[t] = c
                continue
        progress(f"[fundamentals] {i + 1}/{len(tickers)} {t}")
        sym = t.split(".")[0]
        f: dict = {}
        try:
            f.update(screener(sym, s))
        except Exception as e:
            f["error"] = f"screener: {e}"
        f.update({k: v for k, v in yahoo(t).items() if v is not None})
        if t.endswith(".NS"):
            f["actions"] = nse.upcoming(sym)
        else:
            f["actions"] = []
        if f.get("next_results"):
            f["actions"] = f["actions"] + [f"Results expected {f['next_results']}"]
        f.setdefault("pe", f.get("pe_yf"))
        f.setdefault("mcap_cr", f.get("mcap_yf_cr"))
        f["brief"] = f.get("brief") or f.get("brief_yf") or ""
        f["verdict"], f["fund_pass"], f["fund_checked"], f["fund_notes"] = verdict(f)
        if surveillance is None:
            surveillance = surveillance_lists(nse) if t.endswith(".NS") else set()
        f["genuine"], f["red_flags"] = red_flags(f, surveillance, sym)
        f["fetched"] = today.isoformat()
        out[t] = cache[t] = f
        time.sleep(pause)
        if (i + 1) % 10 == 0:
            _save_cache(cache)
    _save_cache(cache)
    return out


FUND_COLS = ["sector", "industry", "brief", "mcap_cr", "pe", "roe", "roce", "de", "margin",
             "sales_g3y", "profit_g3y", "promoter", "promoter_chg_1y", "fii", "fii_chg_1y",
             "dii", "dii_chg_1y", "mf_pct", "mf_chg_1y", "mf_schemes", "top_mf", "public", "shareholders", "verdict", "fund_pass",
             "fund_checked", "fund_notes", "genuine", "red_flags", "pledge_pct", "cfo_pat_3y",
             "actions", "pros", "cons"]


def to_columns(f: dict) -> dict:
    row = {k: f.get(k) for k in FUND_COLS}
    for k in ("actions", "pros", "cons"):
        row[k] = " | ".join(f.get(k) or [])
    return row


if __name__ == "__main__":
    import sys
    tick = sys.argv[1:] or ["SGMART.NS"]
    for t, f in get_fundamentals(tick, refresh=True).items():
        print(t, json.dumps(to_columns(f), indent=1, ensure_ascii=False))
