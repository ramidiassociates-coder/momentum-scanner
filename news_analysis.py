"""Plain-language reading of results and order announcements, for the Company news tab.

Results: free analyst estimates for Indian stocks aren't available, so each result is compared with the same quarter
last year (YoY) and the quarter before (QoQ), using the quarterly table on Screener.in:
    sales growth, net profit growth and the operating margin  ->  Strong / Good / Mixed / Weak, and one sentence.
Orders: the order value is read from the filing (its text, else the attached PDF) and compared with the company's
    sales over the last 12 months and its market value  ->  "about 4 months of sales", Big / Medium / Small.
Results are cached in results/news_analysis.json so each filing is read once. Nothing is guessed: when a number
can't be found the item keeps its plain headline.

Test: python news_analysis.py --test      (no network)
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
CACHE = ROOT / "results" / "news_analysis.json"
MAX_RESULTS_PER_RUN = 80
MAX_PDFS_PER_RUN = 40
USD_INR_FALLBACK = 88.0
RESULT_WHATS = {"Results out", "Strong results", "Weak results"}
ORDER_WHATS = {"Order win"}

# ------------------------------------------------------------------ order value from text
_AMT = re.compile(
    r"(?P<cur>rs\.?|inr|₹|usd|us\$|\$|eur|€)\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>lakh\s*crore|lac\s*crore|crores?|cr\.?|lakhs?|lacs?|million|mn|billion|bn)?"
    r"|(?P<num2>\d[\d,]*(?:\.\d+)?)\s*(?P<unit2>crores?|cr\.?|lakhs?|lacs?|million|mn|billion|bn)\s*"
    r"(?P<cur2>rupees|inr|usd|dollars)?",
    re.I)
_ORDER_CTX = re.compile(r"order|contract|loa|letter of (award|intent|acceptance)|worth|valued|value|aggregat|"
                        r"consideration|project|bid|tender|award", re.I)


def _to_crore(num: float, unit: str, cur: str, usd_inr: float) -> float | None:
    unit = (unit or "").lower().replace(".", "").strip()
    cur = (cur or "").lower()
    foreign = cur in ("usd", "us$", "$", "dollars", "eur", "€")
    if "lakh crore" in unit or "lac crore" in unit:
        v = num * 1e5
    elif unit.startswith(("crore", "cr")):
        v = num
    elif unit.startswith(("lakh", "lac")):
        v = num / 100
    elif unit in ("million", "mn"):
        v = num * 10 / 100 if not foreign else num * 1e6 * usd_inr / 1e7
    elif unit in ("billion", "bn"):
        v = num * 100 if not foreign else num * 1e9 * usd_inr / 1e7
    elif not unit and cur in ("rs", "rs.", "inr", "₹") and num >= 1e5:
        v = num / 1e7  # plain rupees, e.g. Rs 12,50,00,000
    else:
        return None
    if foreign and unit.startswith(("crore", "cr", "lakh", "lac")):
        v = v * usd_inr  # rare, e.g. "USD 2 crore"
    return v if 0.05 <= v <= 5e5 else None


def order_value_cr(text: str, usd_inr: float = USD_INR_FALLBACK, ctx_rx: re.Pattern | None = None) -> float | None:
    """Largest amount mentioned near order words (or ctx_rx words), in ₹ crore. None when no clear amount."""
    ctx_rx = ctx_rx or _ORDER_CTX
    t = re.sub(r"\s+", " ", str(text or ""))
    best = None
    for m in _AMT.finditer(t):
        num = float((m.group("num") or m.group("num2")).replace(",", ""))
        unit = m.group("unit") or m.group("unit2") or ""
        cur = m.group("cur") or m.group("cur2") or ""
        if not cur and not unit:
            continue
        ctx = t[max(0, m.start() - 160): m.end() + 80]
        if not ctx_rx.search(ctx):
            continue
        if re.search(r"(turnover|revenue|net worth|paid[- ]up|share capital|face value|per share|penalt|fine)",
                     t[max(0, m.start() - 60): m.start()], re.I):
            continue
        v = _to_crore(num, unit, cur, usd_inr)
        if v is not None and (best is None or v > best):
            best = v
    return best


def order_size(order_cr: float, sales_ttm_cr: float | None, mcap_cr: float | None) -> dict:
    """Size of one order in words."""
    out = {"order_cr": round(order_cr, 2)}
    sales_ttm_cr, mcap_cr = _good(sales_ttm_cr), _good(mcap_cr)
    parts = [f"Order worth about ₹{order_cr:,.0f} Cr" if order_cr >= 1 else f"Order worth about ₹{order_cr * 100:,.0f} lakh"]
    if sales_ttm_cr and sales_ttm_cr > 0:
        pct = order_cr / sales_ttm_cr * 100
        months = order_cr / sales_ttm_cr * 12
        out["order_pct_sales"] = round(pct, 1)
        size = ("Very big" if pct >= 25 else "Big" if pct >= 10 else "Medium" if pct >= 3 else "Small")
        out["verdict"] = f"{'🟢' if pct >= 3 else '⚪'} {size} order"
        mtxt = (f"{months:.1f} months" if months >= 1 else f"{months * 30:.0f} days") if months >= 0.1 else "less than 3 days"
        parts.append(f"= {pct:.0f}% of a year's sales (about {mtxt} of sales)")
        parts.append({"Very big": "a very large win for this company: can change its growth for the year.",
                      "Big": "a meaningful win: can lift sales and profit noticeably.",
                      "Medium": "a useful win: adds to the order book but won't change the picture alone.",
                      "Small": "small compared with the company's size: unlikely to move the stock by itself."}[size])
    else:
        out["verdict"] = "🟢 Order win"
        parts.append("(company's yearly sales not available to compare)")
    if mcap_cr and mcap_cr > 0:
        out["order_pct_mcap"] = round(order_cr / mcap_cr * 100, 2)
        parts.append(f"It is {order_cr / mcap_cr * 100:.1f}% of the company's market value.")
    out["analysis"] = " ".join(parts[:2]) + (": " + " ".join(parts[2:]) if len(parts) > 2 else "")
    return out


# ------------------------------------------------------------------ results from the quarterly table
_QDATE = re.compile(r"([A-Z][a-z]{2})\s+(\d{4})")


def _qend(col: str) -> dt.date | None:
    m = _QDATE.search(str(col))
    if not m:
        return None
    try:
        d = dt.datetime.strptime(f"1 {m.group(1)} {m.group(2)}", "%d %b %Y").date()
        return (pd.Timestamp(d) + pd.offsets.MonthEnd(0)).date()
    except ValueError:
        return None


def _row(q: pd.DataFrame, *names: str) -> pd.Series | None:
    for n in names:
        hit = [i for i in q.index if str(i).lower().startswith(n.lower())]
        if hit:
            return pd.to_numeric(q.loc[hit[0]], errors="coerce")
    return None


def _chg(a, b) -> float | None:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if pd.isna(a) or pd.isna(b) or b == 0:
        return None
    return (a - b) / abs(b) * 100


def results_verdict(q: pd.DataFrame, news_day: dt.date | None = None) -> dict | None:
    """Read the latest quarter from a Screener quarterly table (rows: Sales/Revenue, Operating Profit, OPM %,
    Net Profit; columns: 'Sep 2025' ...). None if the table is missing or not yet updated for this result."""
    if q is None or q.empty or q.shape[1] < 2:
        return None
    cols = list(q.columns)
    last_end = _qend(cols[-1])
    if news_day and last_end and (news_day - last_end).days > 100:
        return None  # Screener hasn't added the quarter that was just announced; try again on the next run
    sales = _row(q, "Sales", "Revenue")
    profit = _row(q, "Net Profit")
    opm = _row(q, "OPM", "Financing Margin")
    if sales is None or profit is None:
        return None
    yo = len(cols) - 5 if len(cols) >= 5 else None
    s_y = _chg(sales.iloc[-1], sales.iloc[yo]) if yo is not None else None
    p_y = _chg(profit.iloc[-1], profit.iloc[yo]) if yo is not None else None
    s_q = _chg(sales.iloc[-1], sales.iloc[-2])
    p_q = _chg(profit.iloc[-1], profit.iloc[-2])
    p_now = float(profit.iloc[-1]) if pd.notna(profit.iloc[-1]) else None
    p_then = float(profit.iloc[yo]) if yo is not None and pd.notna(profit.iloc[yo]) else None
    m_now = float(opm.iloc[-1]) if opm is not None and pd.notna(opm.iloc[-1]) else None
    m_then = float(opm.iloc[yo]) if opm is not None and yo is not None and pd.notna(opm.iloc[yo]) else None
    if p_now is None:
        return None
    # the verdict, from year-on-year (seasonal businesses make quarter-on-quarter misleading)
    if p_now < 0 and (p_then is None or p_then >= 0):
        v, tone = "🔴 Weak: slipped into a loss", "negative"
    elif p_now < 0:
        v, tone = ("🟡 Mixed: still in loss, but smaller" if p_then is not None and p_now > p_then
                   else "🔴 Weak: loss got bigger"), ("info" if p_then is not None and p_now > p_then else "negative")
    elif p_then is not None and p_then < 0:
        v, tone = "🟢 Strong: back to profit", "positive"
    elif p_y is None or s_y is None:
        v, tone = "⚪ Not enough history to compare", "info"
    elif p_y >= 15 and s_y >= 5:
        v, tone = "🟢 Strong: sales and profit both up well", "positive"
    elif p_y <= -10 and s_y < 5:
        v, tone = "🔴 Weak: profit down", "negative"
    elif p_y <= -10:
        v, tone = "🟡 Mixed: sales up but profit down", "info"
    elif p_y > 0 and s_y > 0:
        v, tone = "🟢 Good: steady growth", "positive"
    elif s_y <= -10 and p_y > 0:
        v, tone = "🟡 Mixed: profit up but sales down", "info"
    else:
        v, tone = "🟡 Flat: little change from last year", "info"

    def pct(x):
        return "n/a" if x is None else f"{'up' if x >= 0 else 'down'} {abs(x):.0f}%"
    q_name = cols[-1]
    bits = [f"{q_name} quarter vs a year ago: sales {pct(s_y)}, net profit {pct(p_y)}"
            if p_then is not None and p_then > 0 and p_now > 0 else
            f"{q_name} quarter: {_pl(p_now)} (a year ago {_pl(p_then)}), sales {pct(s_y)}"
            if p_then is not None else f"{q_name} quarter: sales {pct(s_q)} and profit {pct(p_q)} vs last quarter"]
    if m_now is not None and m_then is not None:
        bits.append(f"operating margin {m_now:.0f}% (was {m_then:.0f}%)"
                    + (": more profit on each ₹100 of sales" if m_now - m_then >= 2 else
                       ": less profit on each ₹100 of sales" if m_then - m_now >= 2 else ""))
    p_prevq = float(profit.iloc[-2]) if pd.notna(profit.iloc[-2]) else None
    if s_q is not None and p_q is not None and p_prevq is not None and (p_prevq > 0) == (p_now > 0):
        bits.append(f"vs last quarter: sales {pct(s_q)}, profit {pct(p_q)}")
    elif s_q is not None:
        bits.append(f"vs last quarter: sales {pct(s_q)}")
    return {"verdict": v, "tone_hint": tone, "quarter": q_name,
            "sales_yoy": None if s_y is None else round(s_y, 1), "profit_yoy": None if p_y is None else round(p_y, 1),
            "sales_qoq": None if s_q is None else round(s_q, 1), "profit_qoq": None if p_q is None else round(p_q, 1),
            "margin": m_now, "margin_prev_year": m_then,
            "analysis": "; ".join(bits) + ". Compared with the company's own past numbers (free analyst estimates "
                                          "aren't available), not with what the market expected."}


def _cr(x: float) -> str:
    return f"₹{x:,.0f} Cr" if abs(x) >= 10 else f"₹{x:,.1f} Cr" if abs(x) >= 0.1 else f"₹{x * 100:,.0f} lakh"


def _pl(x: float | None) -> str:
    if x is None:
        return "n/a"
    return f"profit {_cr(x)}" if x >= 0 else f"loss {_cr(-x)}"


def _good(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if pd.notna(x) and x > 0 else None


# ------------------------------------------------------------------ every other kind of news, in plain words
MEANING = {  # label -> what it means for the company / the stock
    "New plant / capacity": "More capacity means the company can sell more in the coming years; the benefit usually "
                            "shows up 1-3 years later, once the plant is running fully.",
    "Acquisition / merger": "Buying another business can add sales and new markets quickly; the market likes it when "
                            "the price paid is sensible and it fits the main business.",
    "Fund raise": "Fresh money for growth or to cut debt. New shares slightly reduce each existing holder's share "
                  "(dilution), so the market watches what the money is for and the issue price.",
    "Bonus / split / buyback": "A buyback returns cash and shows the company thinks its shares are cheap. A bonus or "
                               "split changes the share count, not the company's value, but often brings in more buyers.",
    "Approval / licence": "A needed approval removes a hurdle (for example, a US FDA nod lets a pharma plant keep or "
                          "start selling in the US).",
    "Partnership / JV": "A tie-up can open new business, but MoUs are often non-binding: the real impact comes only "
                        "if it turns into orders.",
    "New launch": "New products can add sales; the effect is usually gradual.",
    "Rating upgrade": "A better credit rating means lenders see less risk: borrowing gets cheaper.",
    "Pledge released": "Promoters freed shares they had pledged for loans: less risk of forced selling.",
    "Promoter buying": "Owners buying more shares usually signals confidence in the business.",
    "Strong results": "Profit grew well: this is what moves stocks most over time.",
    "Fraud / forensic audit": "Serious: questions about whether the accounts can be trusted. Stocks often fall sharply.",
    "Raid / probe": "An investigation by tax or enforcement agencies: uncertainty until it is resolved.",
    "Regulator action": "A regulator has acted against the company or its people: can bring penalties or restrictions.",
    "Auditor quit": "A red flag: auditors rarely resign without a reason. Read the resignation letter.",
    "Top executive quit": "A senior leader leaving can signal trouble, or just a career move: check the reason given.",
    "Promoter pledge": "Promoters borrowed against their shares. If the price falls, lenders may sell them, which "
                       "pushes the price down further.",
    "Promoter selling": "Owners reducing their stake: the market often reads it as a lack of confidence.",
    "Default / insolvency": "Trouble repaying debt. Shareholders can lose most or all of their money in insolvency.",
    "Rating downgrade": "Lenders see more risk: borrowing gets costlier and it can point to weaker finances.",
    "US FDA warning": "A US FDA warning can stop sales from that plant to the US until it is fixed: often a big hit "
                      "for pharma companies.",
    "Plant shut / accident": "A plant stoppage cuts production and sales until it restarts.",
    "Penalty / tax demand": "A penalty or tax demand is a one-time cost; it matters only if it is large compared with "
                            "the company's profit.",
    "Weak results": "Profit fell: stocks often drift lower after weak results.",
    "Order cancelled": "An order the company was counting on is gone: future sales will be lower than planned.",
    "Licence withdrawn": "A licence or approval was withdrawn: the business that depends on it may stop.",
    "Trading suspended": "Shares can't be traded on the exchange: your money can be stuck.",
    "Tax / regulatory order": "Usually a routine tax or GST order; it matters only if the amount is large. Check the "
                              "amount and whether the company will appeal.",
    "Legal case": "A court case or dispute: it matters only if the amount or the business at stake is large.",
}
_AMOUNT_CTX = re.compile(r"capex|invest|capacity|plant|acqui|consideration|stake|raise|qip|issue|preferential|"
                         r"rights|buy[- ]?back|penalt|fine|demand|tax|order|worth|value|amount|aggregat|cost|outlay", re.I)
SIZE_AGAINST_MCAP = {"New plant / capacity", "Acquisition / merger", "Fund raise", "Bonus / split / buyback",
                     "Penalty / tax demand", "Tax / regulatory order", "Legal case", "Order cancelled"}


def explain(what: str, tone: str, amount_cr: float | None, mcap_cr: float | None, sales_cr: float | None) -> dict:
    """Verdict and plain-language analysis for news other than results and order wins."""
    meaning = MEANING.get(what, "")
    mcap_cr, sales_cr = _good(mcap_cr), _good(sales_cr)
    icon = {"positive": "🟢", "negative": "🔴"}.get(tone, "🔵")
    verdict, size = f"{icon} {what}", ""
    if amount_cr and what in SIZE_AGAINST_MCAP:
        amt = f"₹{amount_cr:,.0f} Cr" if amount_cr >= 1 else f"₹{amount_cr * 100:,.0f} lakh"
        base, base_name = (mcap_cr, "market value") if mcap_cr else (sales_cr, "yearly sales")
        if base:
            pct = amount_cr / base * 100
            big = "big" if pct >= 10 else "meaningful" if pct >= 3 else "small"
            size = f"Amount about {amt} = {pct:.1f}% of the company's {base_name}: {big} for its size."
            verdict = f"{icon} {what} ({big})"
            if tone == "info" and pct >= 3:  # a large tax order or court case deserves a red flag
                verdict = f"🔴 {what} (large: {pct:.0f}% of {base_name})"
        else:
            size = f"Amount about {amt}."
    return {"verdict": verdict, "analysis": " ".join(x for x in (size, meaning) if x),
            **({"amount_cr": round(amount_cr, 2)} if amount_cr else {})}


def sales_ttm(q: pd.DataFrame) -> float | None:
    s = _row(q, "Sales", "Revenue") if q is not None and not q.empty else None
    if s is None:
        return None
    s = s.dropna()
    return float(s.iloc[-4:].sum()) if len(s) >= 4 else (float(s.iloc[-1]) * 4 if len(s) else None)


# ------------------------------------------------------------------ network helpers (GitHub Actions)
_QCACHE: dict[str, pd.DataFrame] = {}


def quarters(symbol: str) -> pd.DataFrame:
    if symbol not in _QCACHE:
        try:
            import stock_report
            _QCACHE[symbol] = stock_report.screener_extras(symbol).get("quarters", pd.DataFrame())
        except Exception as e:
            print(f"[news-analysis] {symbol}: screener not readable ({e.__class__.__name__})")
            _QCACHE[symbol] = pd.DataFrame()
        time.sleep(1.0)
    return _QCACHE[symbol]


def pdf_text(url: str, max_pages: int = 3) -> str:
    if not url or not str(url).lower().endswith(".pdf"):
        return ""
    try:
        import requests
        from pypdf import PdfReader
        from news import BROWSER
        r = requests.get(url, headers={**BROWSER, "Referer": "https://www.nseindia.com/"}, timeout=40)
        if not r.ok or len(r.content) > 15e6:
            return ""
        rd = PdfReader(io.BytesIO(r.content))
        return " ".join((p.extract_text() or "") for p in rd.pages[:max_pages])
    except Exception as e:
        print(f"[news-analysis] pdf not readable ({e.__class__.__name__}): {url[:90]}")
        return ""


def _usd_inr() -> float:
    try:
        import yfinance as yf
        v = float(yf.Ticker("INR=X").history(period="5d").Close.dropna().iloc[-1])
        return v if 60 < v < 150 else USD_INR_FALLBACK
    except Exception:
        return USD_INR_FALLBACK


def _mcaps() -> dict[str, float]:
    try:
        lt = pd.read_csv(ROOT / "results" / "latest.csv", usecols=["ticker", "mcap_cr"])
        return dict(zip(lt.ticker.str.split(".").str[0], lt.mcap_cr))
    except Exception:
        return {}


def key(r) -> str:
    return f"{r['symbol'] or r['company']}|{r['what']}|{str(r['published'])[:16]}"


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Add verdict / analysis columns to the news table (results and orders), reading each item once."""
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    mc = _mcaps()
    usd = None
    n_res = n_pdf = 0
    order_first = df.what.isin(ORDER_WHATS).map({True: 0, False: 1}) if len(df) else []
    for i in (df.assign(_o=order_first).sort_values("_o").index if len(df) else []):
        r = df.loc[i]
        k = key(r)
        if k in cache:
            continue
        if r["what"] not in RESULT_WHATS | ORDER_WHATS:
            # plain words for every other item; amounts sized against the company's market value
            amt = order_value_cr(f"{r['headline']} {r['details']}", usd or USD_INR_FALLBACK, _AMOUNT_CTX)
            if amt is None and r["what"] in SIZE_AGAINST_MCAP and r["symbol"] and n_pdf < MAX_PDFS_PER_RUN \
                    and str(r.get("link", "")).lower().endswith(".pdf"):
                n_pdf += 1
                amt = order_value_cr(pdf_text(r["link"]), usd or USD_INR_FALLBACK, _AMOUNT_CTX)
            m_ = _good(mc.get(r["symbol"]))
            st_ = sales_ttm(quarters(r["symbol"])) if amt and not m_ and r["symbol"] else None
            cache[k] = explain(r["what"], r["tone"], amt, m_, st_)
            continue
        if not r["symbol"]:
            continue
        try:
            day = pd.Timestamp(str(r["published"])[:10]).date()
        except Exception:
            day = None
        if r["what"] in RESULT_WHATS and n_res < MAX_RESULTS_PER_RUN:
            n_res += 1
            z = results_verdict(quarters(r["symbol"]), day)
            if z:
                cache[k] = z
        elif r["what"] in ORDER_WHATS:
            if usd is None:
                usd = _usd_inr()
            text = f"{r['headline']} {r['details']}"
            v = order_value_cr(text, usd)
            if v is None and n_pdf < MAX_PDFS_PER_RUN and str(r.get("link", "")).lower().endswith(".pdf"):
                n_pdf += 1
                v = order_value_cr(pdf_text(r["link"]), usd)
            q = quarters(r["symbol"])
            z = order_size(v, sales_ttm(q), mc.get(r["symbol"])) if v else \
                {"verdict": "🟢 Order win", "analysis": "Order value not stated in the filing."}
            cache[k] = z
    # keep the cache small: only items still in the news file
    keys = set(df.apply(key, axis=1)) if len(df) else set()
    cache = {k: v for k, v in cache.items() if k in keys}
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"[news-analysis] {len(cache)} items explained ({n_res} results checked, {n_pdf} PDFs read this run)")
    df = df.copy()
    got = df.apply(lambda r: cache.get(key(r), {}), axis=1) if len(df) else pd.Series(dtype=object)
    df["verdict"] = [g.get("verdict", "") for g in got]
    df["analysis"] = [g.get("analysis", "") for g in got]
    # a large tax order or court case turns red
    for i, g in zip(df.index, got):
        if df.at[i, "tone"] == "info" and str(g.get("verdict", "")).startswith("🔴"):
            df.at[i, "tone"] = "negative"
    # a clear results verdict decides the colour of a plain "Results out" item
    for i, g in zip(df.index, got):
        if df.at[i, "what"] == "Results out" and g.get("tone_hint") in ("positive", "negative"):
            df.at[i, "tone"] = g["tone_hint"]
            df.at[i, "what"] = "Strong results" if g["tone_hint"] == "positive" else "Weak results"
    return df


# ------------------------------------------------------------------ test
def _selftest() -> None:
    ok = True

    def check(name, got, want):
        nonlocal ok
        good = (got is None and want is None) or (got is not None and want is not None and abs(got - want) < 0.01)
        ok &= good
        print("ok  " if good else "FAIL", name, got)
    check("rs crore", order_value_cr("bagged an order worth Rs. 572.5 crore from NHAI"), 572.5)
    check("₹ crore", order_value_cr("Secures Purchase Order Worth ₹3.39 Crore (Inclusive of GST)"), 3.39)
    check("lakh", order_value_cr("received work order of Rs 85 lakh"), 0.85)
    check("usd million", order_value_cr("contract valued at USD 12 million", 88), 105.6)
    check("INR million", order_value_cr("order of INR 250 million"), 25.0)
    check("crore without Rs", order_value_cr("an order of 1,200 crore from Indian Railways"), 1200.0)
    check("turnover ignored", order_value_cr("Company turnover Rs 5,000 crore. Order received."), None)
    check("no amount", order_value_cr("Bagging/Receiving of orders/contracts"), None)
    s = order_size(100, 1200, 5000)
    print(s["verdict"], "|", s["analysis"])
    ok &= s["verdict"].endswith("Medium order")
    q = pd.DataFrame({"Sep 2025": [1000, 150, 15, 100], "Dec 2025": [1050, 160, 15, 105], "Mar 2026": [1100, 170, 15, 110],
                      "Jun 2026": [1150, 190, 16, 120], "Sep 2026": [1200, 220, 18, 130]},
                     index=["Sales", "Operating Profit", "OPM %", "Net Profit"])
    z = results_verdict(q, dt.date(2026, 11, 10))
    print(z["verdict"], "|", z["analysis"])
    ok &= z["verdict"].startswith("🟢 Strong")
    q2 = q.copy()
    q2["Sep 2026"] = [980, 80, 8, -20]
    z2 = results_verdict(q2, dt.date(2026, 11, 10))
    print(z2["verdict"], "|", z2["analysis"])
    ok &= z2["verdict"].startswith("🔴 Weak")
    ok &= results_verdict(q, dt.date(2027, 2, 10)) is None  # Dec quarter not on the table yet
    print("all ok" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    if "--test" in sys.argv:
        _selftest()
