"""Everything for the "Stock search" page: trend stage, past performance, reaction to results,
peers, quarterly results, company documents and recent announcements.

Test from the command line:  python stock_report.py SGMART
"""
from __future__ import annotations

import datetime as dt
import re

import numpy as np
import pandas as pd
import requests

from fundamentals import NSE, UA, _num, _parse_date
from scanner import adx, rsi


# --------------------------------------------------------------------------- trend stage
def _slope(s: pd.Series, n: int) -> float:
    """% change of a series over the last n bars."""
    s = s.dropna()
    if len(s) <= n:
        return np.nan
    return s.iloc[-1] / s.iloc[-1 - n] - 1


def trend_stage(df: pd.DataFrame) -> dict:
    """Classify the current stage: Uptrend, Downtrend or Consolidation (with sub-type).

    Uses 50 EMA / 200 SMA alignment and slope, the 40-day price range, ADX and
    higher-highs / lower-lows structure. Returns label, sub-label, reasons and key levels.
    """
    c, h, l = df["Close"], df["High"], df["Low"]
    if len(c) < 60:
        return {"stage": "Not enough data", "detail": "Needs at least 60 trading days", "reasons": []}
    last = c.iloc[-1]
    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    sma200 = c.rolling(200, min_periods=120).mean()
    s50 = _slope(ema50, 20)
    s200 = _slope(sma200, 20)
    a = adx(df).iloc[-1]

    win = 40
    rng_hi, rng_lo = h.iloc[-win - 1:-1].max(), l.iloc[-win - 1:-1].min()
    rng_pct = rng_hi / rng_lo - 1
    # swing structure over the last ~6 months, in 3 blocks of 40 days
    blocks = [df.iloc[-120 + i * 40: -120 + (i + 1) * 40 if i < 2 else None] for i in range(3)] \
        if len(df) >= 120 else []
    hh = len(blocks) == 3 and blocks[2].High.max() > blocks[1].High.max() > blocks[0].High.max()
    hl = len(blocks) == 3 and blocks[2].Low.min() > blocks[1].Low.min() > blocks[0].Low.min()
    lh = len(blocks) == 3 and blocks[2].High.max() < blocks[1].High.max() < blocks[0].High.max()
    ll = len(blocks) == 3 and blocks[2].Low.min() < blocks[1].Low.min() < blocks[0].Low.min()

    above200 = pd.notna(sma200.iloc[-1]) and last > sma200.iloc[-1]
    up_align = last > ema50.iloc[-1] and (pd.isna(sma200.iloc[-1]) or ema50.iloc[-1] > sma200.iloc[-1])
    dn_align = last < ema50.iloc[-1] and (pd.isna(sma200.iloc[-1]) or ema50.iloc[-1] < sma200.iloc[-1])
    s20 = _slope(ema20, 20)
    # base = the 40 days before today moved sideways (narrow range, little net change)
    base_flat = rng_pct <= 0.20 and abs(c.iloc[-2] / c.iloc[-win - 1] - 1) < 0.06
    tight = rng_pct <= 0.18 and abs(s20) < 0.03 and abs(s50) < 0.04

    reasons = [
        f"Price ₹{last:,.2f} is {'above' if last > ema50.iloc[-1] else 'below'} 50 EMA ₹{ema50.iloc[-1]:,.2f}",
        f"200 SMA {'rising' if s200 > 0.005 else 'falling' if s200 < -0.005 else 'flat'}"
        + (f" ({s200:+.1%} in 20 days)" if pd.notna(s200) else " (not enough history)"),
        f"Last 40 days range ₹{rng_lo:,.2f} – ₹{rng_hi:,.2f} ({rng_pct:.0%} wide)",
        f"ADX {a:.0f} ({'strong trend' if a >= 25 else 'weak / no trend' if a < 20 else 'moderate'})",
    ]
    if hh and hl:
        reasons.append("Higher highs and higher lows over 6 months")
    if lh and ll:
        reasons.append("Lower highs and lower lows over 6 months")

    if last > rng_hi and base_flat:
        stage, detail = "Uptrend", "Breaking out of a base: closed above the 40-day range high"
    elif last < rng_lo and base_flat:
        stage, detail = "Downtrend", "Breaking down: closed below the 40-day range low"
    elif tight:
        stage = "Consolidation"
        if above200 and (s200 > 0):
            detail = "Base inside an uptrend (Stage 2 pause): watch for a breakout above the range high"
        elif not above200 and s200 < 0:
            detail = "Base after a decline (Stage 1 bottoming): not yet an uptrend"
        else:
            detail = "Sideways range: no clear direction yet"
    elif up_align and s50 > 0 and (s200 > 0 or pd.isna(s200)):
        stage = "Uptrend"
        detail = "Strong uptrend (Stage 2)" if (a >= 25 and (hh or hl)) else "Uptrend"
        if last > ema20.iloc[-1] * 1.15:
            detail += ", but stretched more than 15% above 20 EMA"
    elif dn_align and s50 < 0:
        stage = "Downtrend"
        detail = "Strong downtrend (Stage 4)" if (a >= 25 and (lh or ll)) else "Downtrend"
    else:
        stage = "Consolidation"
        detail = ("Pullback / topping zone: trend is weakening" if above200
                  else "Bottoming attempt: still below the 200 SMA")

    # medium and short term direction for the multi-timeframe view
    def direction(fast, slow_slope):
        return "Up" if fast > 0.01 and slow_slope >= 0 else "Down" if fast < -0.01 and slow_slope <= 0 else "Sideways"

    return dict(
        stage=stage, detail=detail, reasons=reasons,
        short_term=direction(_slope(ema20, 5), _slope(ema20, 10)),
        medium_term=direction(s50, s50),
        long_term=direction(s200, s200) if pd.notna(s200) else "n/a",
        support=round(float(rng_lo), 2), resistance=round(float(rng_hi), 2),
        ema20=float(ema20.iloc[-1]), ema50=float(ema50.iloc[-1]),
        sma200=float(sma200.iloc[-1]) if pd.notna(sma200.iloc[-1]) else None,
        adx=float(a), rsi=float(rsi(c).iloc[-1]), range_pct=float(rng_pct),
    )


def stage_history(df: pd.DataFrame, step: int = 21, lookback: int = 12) -> pd.DataFrame:
    """Stage at month-end points over the last year (how the trend evolved)."""
    rows = []
    for k in range(lookback, -1, -1):
        end = len(df) - k * step
        if end < 130:
            continue
        sub = df.iloc[:end]
        t = trend_stage(sub)
        rows.append({"date": sub.index[-1].date(), "price": round(float(sub.Close.iloc[-1]), 2),
                     "stage": t["stage"], "detail": t["detail"]})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- past performance
def performance(df: pd.DataFrame) -> dict:
    c = df["Close"]
    out = {}
    for lbl, n in [("1W", 5), ("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 252), ("3Y", 756), ("5Y", 1260)]:
        out[lbl] = c.iloc[-1] / c.iloc[-1 - n] - 1 if len(c) > n else np.nan
    yrs = len(c) / 252
    out["CAGR (all data)"] = (c.iloc[-1] / c.iloc[0]) ** (1 / yrs) - 1 if yrs >= 1 else np.nan
    dd = c / c.cummax() - 1
    out["Max drawdown"] = dd.min()
    out["Current drawdown"] = dd.iloc[-1]
    out["Volatility (1Y)"] = c.pct_change().iloc[-252:].std() * np.sqrt(252)
    return out


def yearly_returns(df: pd.DataFrame) -> pd.DataFrame:
    y = df["Close"].resample("YE").last()
    first = df["Close"].iloc[0]
    r = y.pct_change()
    r.iloc[0] = y.iloc[0] / first - 1
    return pd.DataFrame({"Year": y.index.year, "Return": r.values, "Close": y.values}).iloc[::-1]


def past_result_dates(symbol: str) -> list[dt.date]:
    """Past board meetings on financial results, from NSE."""
    nse = NSE()
    nse._warm()
    try:
        r = nse.s.get("https://www.nseindia.com/api/corporate-board-meetings",
                      params={"index": "equities", "symbol": symbol}, timeout=15)
        items = r.json() if r.ok else []
    except Exception:
        return []
    out = set()
    for m in items or []:
        txt = f"{m.get('bm_purpose', '')} {m.get('bm_desc', '')}".lower()
        d = _parse_date(m.get("bm_date"))
        if d and d <= dt.date.today() and "result" in txt:
            out.add(d)
    return sorted(out)


def results_reaction(ticker: str, df: pd.DataFrame, dates: list[dt.date] | None = None) -> pd.DataFrame:
    """Price move on the day after each quarterly result and over the next 5 days."""
    if not dates:
        try:
            import yfinance as yf
            ed = yf.Ticker(ticker).get_earnings_dates(limit=16)
            dates = sorted({d.date() for d in ed.index if d.date() <= dt.date.today()})
        except Exception:
            dates = []
    if not dates and ticker.endswith(".NS"):
        dates = past_result_dates(ticker.split(".")[0])
    rows = []
    idx = df.index.date
    for d in dates[-10:]:
        pos = np.searchsorted(idx, d)  # first trading day on/after the announcement
        if pos == 0 or pos >= len(df):
            continue
        prev = df.Close.iloc[pos - 1]
        rows.append({
            "Result date": d,
            "Next day": df.Close.iloc[pos] / prev - 1,
            "Next 5 days": df.Close.iloc[min(pos + 4, len(df) - 1)] / prev - 1,
            "Next 20 days": df.Close.iloc[min(pos + 19, len(df) - 1)] / prev - 1,
        })
    return pd.DataFrame(rows).iloc[::-1]


# --------------------------------------------------------------------------- screener extras
def screener_extras(symbol: str) -> dict:
    """Peers, quarterly results, documents (annual reports, concalls) and result dates."""
    from bs4 import BeautifulSoup

    s = requests.Session()
    out: dict = {"peers": pd.DataFrame(), "quarters": pd.DataFrame(), "documents": [], "url": None,
                 "about": "", "key_points": [], "pros": [], "cons": [], "ratios": {}}
    html = None
    for path in (f"{symbol}/consolidated/", f"{symbol}/"):
        try:
            r = s.get(f"https://www.screener.in/company/{path}", headers=UA, timeout=20)
        except Exception:
            continue
        if r.status_code == 200 and "top-ratios" in r.text:
            html, out["url"] = r.text, r.url
            q = BeautifulSoup(html, "html.parser").select_one("#quarters table")
            if q and q.select("tbody tr td.text"):
                break
    if not html:
        return out
    soup = BeautifulSoup(html, "html.parser")

    # quarterly results table
    tbl = soup.select_one("#quarters table")
    if tbl:
        head = [th.get_text(strip=True) for th in tbl.select("thead th")]
        rows = {}
        for tr in tbl.select("tbody tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.select("td")]
            if not cells:
                continue
            name = re.sub(r"\s*\+$", "", cells[0]).strip()
            if name.lower().startswith("raw pdf"):
                continue
            rows[name] = [_num(x) for x in cells[1:]]
        if rows and len(head) > 1:
            q = pd.DataFrame(rows, index=head[1:len(next(iter(rows.values()))) + 1]).T
            keep = [r for r in q.index if re.match(r"(Sales|Revenue|Operating Profit|OPM|Financing Profit|Financing Margin|Net Profit|EPS)", r)]
            out["quarters"] = q.loc[keep, q.columns[-8:]] if keep else q.iloc[:, -8:]

    # company profile, key ratios, pros / cons (shown inside the app)
    try:
        ab = soup.select_one(".company-profile .about") or soup.select_one(".about")
        if ab:
            out["about"] = re.sub(r"\s+", " ", ab.get_text(" ", strip=True)).strip()
        # "Key Points" box (often lists the brand portfolio and revenue split)
        kp = soup.select_one(".company-profile .commentary")
        if kp is None:
            t_ = soup.find(lambda tag: tag.name in ("div", "h3", "p", "span") and tag.get_text(strip=True) == "Key Points")
            kp = t_.find_next_sibling("div") if t_ else None
        if kp:
            pts = [re.sub(r"\s+", " ", p_.get_text(" ", strip=True)) for p_ in kp.find_all(["p", "li"])]
            out["key_points"] = [x for x in pts if x] or [re.sub(r"\s+", " ", kp.get_text(" ", strip=True))]
        for li in soup.select("#top-ratios li"):
            k = li.select_one(".name")
            v = li.select_one(".value")
            if k and v:
                out["ratios"][k.get_text(" ", strip=True)] = re.sub(r"\s+", " ", v.get_text(" ", strip=True))
        out["pros"] = [li.get_text(" ", strip=True) for li in soup.select(".pros li")][:6]
        out["cons"] = [li.get_text(" ", strip=True) for li in soup.select(".cons li")][:6]
    except Exception:
        pass

    # documents: annual reports, concall transcripts / PPTs, announcements
    for sec_id, kind in (("annual-reports", "Annual report"), ("concalls", "Concall")):
        box = soup.select_one(f".documents.{sec_id}") or soup.select_one(f"#{sec_id}")
        if not box:
            continue
        for li in box.select("li")[:4]:
            links = [a for a in li.select("a[href]") if a.get_text(" ", strip=True)]
            if not links:
                continue
            if kind == "Concall":
                # "Oct 2026 | Transcript | AI Summary | PPT | REC": one entry per real link
                period = li.select_one("div") or li
                period = re.split(r"\s{2,}|Transcript|PPT|REC|Notes|AI Summary",
                                  period.get_text("  ", strip=True))[0].strip()
                for a in links:
                    label = a.get_text(" ", strip=True)
                    if label.lower() == "ai summary" or "screener.in" in a["href"] or a["href"].startswith("/"):
                        continue
                    out["documents"].append({"type": kind, "title": f"{period} {label}".strip(),
                                             "link": a["href"]})
            else:
                a = links[0]
                if "screener.in" in a["href"] or a["href"].startswith("/"):
                    continue
                title = re.sub(r"\s*AI Summary\s*$", "", a.get_text(" ", strip=True)).strip()
                out["documents"].append({"type": kind, "title": title[:60], "link": a["href"]})

    # peers: screener's /api/company/<id>/peers/ endpoint now answers GET with 405, so try it
    # and fall back to the public industry page linked in the Peers section (same columns)
    peers = pd.DataFrame()
    info = soup.select_one("#company-info") or soup.select_one("[data-warehouse-id]")
    wid = info.get("data-warehouse-id") if info else None
    if wid:
        try:
            r = s.get(f"https://www.screener.in/api/company/{wid}/peers/", headers=UA, timeout=20)
            if r.ok:
                peers = _peer_table(r.text)
        except Exception:
            pass
    if peers.empty:
        ind = soup.select("#peers p.sub a[href^='/market/']")
        if ind:
            try:
                r = s.get("https://www.screener.in" + ind[-1]["href"], headers=UA, timeout=20)
                if r.ok:
                    peers = _peer_table(r.text, limit=15)
            except Exception:
                pass
    out["peers"] = peers
    return out


def _peer_table(html: str, limit: int | None = None) -> pd.DataFrame:
    """Parse a screener peers / industry table (S.No., Company, CMP, P/E, Mar Cap, ...)."""
    from bs4 import BeautifulSoup

    p = BeautifulSoup(html, "html.parser").select_one("table")
    if not p:
        return pd.DataFrame()
    head_tr = next((tr for tr in p.select("tr") if tr.select("th")), None)
    if not head_tr:
        return pd.DataFrame()
    heads = [th.get_text(" ", strip=True) for th in head_tr.select("th")]  # first header row only
    data = []
    for tr in p.select("tr"):
        tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(tds) == len(heads) and tds[0].rstrip(".").isdigit():
            data.append(tds)
    if not data:
        return pd.DataFrame()
    peers = pd.DataFrame(data[:limit] if limit else data, columns=heads).drop(columns=heads[0])
    for col in peers.columns[1:]:
        peers[col] = peers[col].map(_num)
    return peers


# --------------------------------------------------------------------------- announcements / plans
STRATEGY_WORDS = re.compile(
    r"expansion|capex|capacity|acquisition|acquire|merger|amalgamation|order|contract|"
    r"fund ?rais|qip|preferential|rights|bonus|split|buyback|joint venture|subsidiary|"
    r"new plant|commission|launch|investor presentation|analyst|guidance|demerger|warrant",
    re.I)


def announcements(symbol: str, days: int = 180) -> pd.DataFrame:
    """Recent NSE announcements; flags the ones about expansion, orders, fund raising etc."""
    nse = NSE()
    nse._warm()
    to = dt.date.today()
    frm = to - dt.timedelta(days=days)
    try:
        r = nse.s.get("https://www.nseindia.com/api/corporate-announcements",
                      params={"index": "equities", "symbol": symbol,
                              "from_date": f"{frm:%d-%m-%Y}", "to_date": f"{to:%d-%m-%Y}"}, timeout=20)
        items = r.json() if r.ok else []
    except Exception:
        items = []
    rows = []
    for a in items or []:
        subj = (a.get("desc") or "").strip()
        text = (a.get("attchmntText") or "").strip()
        rows.append({
            "date": str(a.get("an_dt") or a.get("sort_date") or "")[:11],
            "subject": subj,
            "details": text[:300],
            "strategic": bool(STRATEGY_WORDS.search(subj + " " + text)),
            "link": a.get("attchmntFile"),
        })
    return pd.DataFrame(rows)


def analyst_view(info: dict) -> dict:
    keys = {"recommendationKey": "Analyst consensus", "numberOfAnalystOpinions": "Analysts",
            "targetMeanPrice": "Avg target ₹", "targetHighPrice": "High target ₹",
            "targetLowPrice": "Low target ₹"}
    return {v: info.get(k) for k, v in keys.items() if info.get(k) not in (None, "none")}


if __name__ == "__main__":
    import sys
    import yfinance as yf
    sym = (sys.argv[1] if len(sys.argv) > 1 else "SGMART").upper()
    tk = sym if "." in sym else sym + ".NS"
    df = yf.download(tk, period="max", auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    print(trend_stage(df))
    print(stage_history(df).tail(6).to_string(index=False))
    print({k: round(v, 3) for k, v in performance(df).items() if pd.notna(v)})
    ex = screener_extras(tk.split(".")[0])
    print("peers:\n", ex["peers"].head())
    print("quarters:\n", ex["quarters"])
    print("documents:", ex["documents"][:3])
    print(results_reaction(tk, df).head())
    a = announcements(tk.split(".")[0])
    print(a[a.strategic].head() if not a.empty else "no announcements")
