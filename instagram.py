"""Daily Instagram post: a ready-to-post carousel (1080 x 1350 images) plus caption, for new market learners.

Content rule (SEBI finfluencer rules): explain, never advise. The posts carry the market picture (indices,
breadth, sectors), counts of company news with what each kind of news means, the results calendar, and a short
lesson. They never name a stock to buy or sell, never give a price target, and never say where the market will
go next. Every image and caption carries "For learning only. Not investment advice."

    python instagram.py                 # today's market recap (weekdays, after the daily scan)
    python instagram.py --lesson        # a lesson carousel from learn.py (weekends); --lesson 3 picks lesson 3
    python instagram.py --send          # also e-mail the images and caption to INSTAGRAM_TO (uses SMTP_USER/PASS)

Output: instagram_out/<date>-<kind>/slide_1.png ... and caption.txt (not committed; the GitHub Action keeps
them as a downloadable artifact and e-mails them).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import textwrap
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
OUT = ROOT / "instagram_out"
W, H = 1080, 1350
HANDLE = os.environ.get("INSTAGRAM_HANDLE", "@aasha.signals").strip() or "@aasha.signals"
DISCLAIMER = "For learning only. Not investment advice."
HASHTAGS = "#StockMarketIndia #Nifty50 #LearnInvesting #FinancialLiteracy #AashaSignals"  # Instagram allows 5

NAVY, CARD, LINE = "#0b1222", "#131c33", "#24304d"
WHITE, MUTED, DIM = "#f8fafc", "#94a3b8", "#64748b"
GOLD, GREEN, RED, BLUE = "#facc15", "#22c55e", "#ef4444", "#38bdf8"

_FONT_DIRS = ["/usr/share/fonts/opentype/inter", "/usr/share/fonts/truetype/inter"]
_FALLBACK = {"Regular": "DejaVuSans.ttf", "Medium": "DejaVuSans.ttf", "SemiBold": "DejaVuSans-Bold.ttf",
             "Bold": "DejaVuSans-Bold.ttf", "ExtraBold": "DejaVuSans-Bold.ttf"}


def font(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    for d in _FONT_DIRS:
        for ext in ("otf", "ttf"):
            p = Path(d) / f"Inter-{weight}.{ext}"
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{_FALLBACK[weight]}", size)


# ------------------------------------------------------------------ plain-language explainers
NEWS_MEANING = {
    "Order win": "A company got a new contract. More orders can mean more sales in coming quarters.",
    "Results out": "A company shared its quarterly sales and profit, its report card for the last 3 months.",
    "Acquisition / merger": "One company buys or joins another. Watch the price paid and the debt taken on.",
    "Bonus / split / buyback": "More shares or a smaller price per share. Your total holding value stays the same.",
    "Fund raise": "A company raises money by selling new shares or borrowing. New shares can dilute owners.",
    "Partnership / JV": "Two companies agree to work together on a product, market or project.",
    "New plant / capacity": "A company adds factory or service capacity so it can sell more later.",
    "Tax / regulatory order": "A tax or government notice. Check the amount against the company's size.",
    "Default / insolvency": "A company could not repay a loan on time. A serious warning sign.",
    "Legal case": "A court or legal dispute involving the company.",
    "Approval / licence": "A regulator allowed a product, plant or business to go ahead.",
    "Regulator action": "SEBI, RBI or another regulator acted against the company.",
    "Top executive quit": "A CEO, CFO or other senior leader resigned.",
    "Rating upgrade": "A credit agency now sees the company's debt as safer than before.",
    "New launch": "A company launched a new product or service.",
    "Auditor quit": "The company's auditor resigned. Investors treat this as a red flag.",
    "Trading suspended": "The exchange stopped trading in the share, often for missed filings.",
}
MOOD_TEXT = {
    "Healthy": "Most stocks are in long-term uptrends. Buyers are broadly in control.",
    "Mixed": "Some stocks are rising, many are not. The market has no clear direction.",
    "Weak": "Fewer than 4 in 10 stocks are in long-term uptrends. Sellers have the upper hand.",
}


# ------------------------------------------------------------------ data
def _read_csv(name: str) -> pd.DataFrame:
    try:
        return pd.read_csv(RESULTS / name)
    except Exception:
        return pd.DataFrame()


def index_snapshot() -> dict:
    """Last close and 1-day change for the main indices and sectors (Yahoo Finance). Empty if unreachable."""
    try:
        from market import INDICES, SECTORS, _download
        names = {**{k: v for k, v in INDICES.items() if k in ("Nifty 50", "Bank Nifty", "Nifty Midcap 50",
                                                              "India VIX")}, **SECTORS}
        data = _download(list(dict.fromkeys(names.values())), period="3mo")
    except Exception as e:
        print(f"[instagram] index data unavailable: {e}")
        return {}
    out = {}
    for name, t in names.items():
        df = data.get(t)
        if df is None or len(df) < 2:
            continue
        c = df.Close
        out[name] = {"level": float(c.iloc[-1]), "chg": float(c.iloc[-1] / c.iloc[-2] - 1),
                     "date": str(c.index[-1].date()), "sector": name in SECTORS and name != "Bank"}
    return out


def gather(snapshot: dict | None = None) -> dict:
    s: dict = {"idx": snapshot if snapshot is not None else index_snapshot()}
    try:
        s["breadth"] = json.loads((RESULTS / "breadth.json").read_text())
        s["date"] = dt.date.fromisoformat(s["breadth"]["date"])
    except Exception:
        s["breadth"], s["date"] = {}, dt.date.today()
    news = _read_csv("company_news.csv")
    if not news.empty:
        news["day"] = pd.to_datetime(news.published, errors="coerce").dt.date
        last = news.day.max()
        s["news_day"] = last
        s["news"] = news[news.day == last].what.value_counts()
    ev = _read_csv("events.csv")
    if not ev.empty:
        ev["date"] = pd.to_datetime(ev.date, errors="coerce").dt.date
        ev = ev[(ev.date >= s["date"]) & (ev.date <= s["date"] + dt.timedelta(days=45))]
        s["events"] = ev[ev.event.str.contains("result", case=False, na=False)].sort_values("date")
    ipo = _read_csv("ipo_nse.csv")
    if not ipo.empty:
        s["ipo_docs"] = int(len(ipo))
    return s


def mood(b: dict) -> str:
    p = b.get("pct_above_200")
    if p is None:
        return "Mixed"
    return "Healthy" if p >= 0.6 else "Weak" if p < 0.4 else "Mixed"


# ------------------------------------------------------------------ drawing helpers
def canvas(accent: str = GOLD) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(11 + 12 * t), int(18 + 10 * t), int(40 - 6 * t)))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse([W - 420, -300, W + 260, 360], fill=accent)
    g.ellipse([-320, H - 300, 320, H + 260], fill="#4c1d95")
    img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(150)), 0.22)
    d = ImageDraw.Draw(img)
    for y in range(260, H - 160, 130):  # faint chart grid
        d.line([(60, y), (W - 60, y)], fill="#18223b", width=2)
    return img, d


_LOGO: Image.Image | None = None


def header(img: Image.Image, d: ImageDraw.ImageDraw, tag: str, page: int, total: int, accent: str = GOLD):
    global _LOGO
    if _LOGO is None:
        _LOGO = Image.open(ROOT / "assets" / "icon_512.png").convert("RGBA").resize((76, 76), Image.LANCZOS)
    img.paste(_LOGO, (60, 52), _LOGO)
    d.text((152, 58), "Aasha Signals", font=font(34, "Bold"), fill=WHITE)
    d.text((152, 100), "Indian market, made simple", font=font(22), fill=MUTED)
    tw = d.textlength(tag, font=font(22, "SemiBold"))
    d.rounded_rectangle([W - 60 - tw - 40, 64, W - 60, 112], 24, fill=CARD, outline=accent, width=2)
    d.text((W - 60 - tw / 2 - 20, 88), tag, font=font(22, "SemiBold"), fill=accent, anchor="mm")
    # footer: page dots, handle, disclaimer
    y = H - 70
    d.line([(60, y - 34), (W - 60, y - 34)], fill=LINE, width=2)
    d.text((60, y), HANDLE, font=font(24, "SemiBold"), fill=MUTED, anchor="lm")
    d.text((W - 60, y), DISCLAIMER, font=font(20), fill=DIM, anchor="rm")
    x0 = W / 2 - (total - 1) * 11
    for i in range(total):
        d.ellipse([x0 + i * 22 - 5, H - 30 - 5, x0 + i * 22 + 5, H - 30 + 5], fill=accent if i == page else LINE)


def wrap_text(d: ImageDraw.ImageDraw, xy, text: str, f, fill, width_px: int, spacing: int = 12) -> int:
    """Draw text wrapped to width_px; returns the y below it."""
    x, y = xy
    words, line = text.split(), ""
    lines = []
    for w in words:
        t = (line + " " + w).strip()
        if d.textlength(t, font=f) <= width_px:
            line = t
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)
    asc, desc = f.getmetrics()
    for ln in lines:
        d.text((x, y), ln, font=f, fill=fill)
        y += asc + desc + spacing
    return y


def title(d: ImageDraw.ImageDraw, y: int, kicker: str, head: str, accent: str = GOLD) -> int:
    d.text((60, y), kicker.upper(), font=font(24, "Bold"), fill=accent)
    return wrap_text(d, (60, y + 40), head, font(60, "ExtraBold"), WHITE, W - 120, 8) + 20


def explain_box(d: ImageDraw.ImageDraw, y: int, text: str, label: str = "What it means", accent: str = BLUE,
                bottom: int | None = None) -> int:
    f = font(30)
    tmp = wrap_text(ImageDraw.Draw(Image.new("RGB", (1, 1))), (0, 0), text, f, WHITE, W - 220, 10)
    h = 70 + tmp + 30
    if bottom:
        y = bottom - h
    d.rounded_rectangle([60, y, W - 60, y + h], 28, fill=CARD, outline=LINE, width=2)
    d.rounded_rectangle([60, y, 72, y + h], 6, fill=accent)
    d.text((100, y + 28), label, font=font(24, "Bold"), fill=accent)
    wrap_text(d, (100, y + 70), text, f, "#e2e8f0", W - 220, 10)
    return y + h


def pct(x: float, digits: int = 2) -> str:
    return f"{'+' if x >= 0 else ''}{x * 100:.{digits}f}%"


def arrow(d: ImageDraw.ImageDraw, x: int, y: int, up: bool, size: int = 18):
    col = GREEN if up else RED
    if up:
        d.polygon([(x, y + size), (x + size, y + size), (x + size / 2, y)], fill=col)
    else:
        d.polygon([(x, y), (x + size, y), (x + size / 2, y + size)], fill=col)


# ------------------------------------------------------------------ recap slides
def slide_cover(s: dict, n: int) -> Image.Image:
    img, d = canvas()
    header(img, d, "Daily recap", 0, n)
    date = s["date"].strftime("%A, %d %B %Y")
    d.text((60, 200), date, font=font(30, "SemiBold"), fill=MUTED)
    d.text((60, 250), "Market in", font=font(92, "ExtraBold"), fill=WHITE)
    d.text((60, 352), "60 seconds", font=font(92, "ExtraBold"), fill=GOLD)
    y = 500
    idx = s["idx"]
    rows = [k for k in ("Nifty 50", "Bank Nifty", "Nifty Midcap 50", "India VIX") if k in idx]
    for k in rows:
        v = idx[k]
        d.rounded_rectangle([60, y, W - 60, y + 104], 24, fill=CARD, outline=LINE, width=2)
        d.text((96, y + 52), k, font=font(34, "SemiBold"), fill=WHITE, anchor="lm")
        lvl = f"{v['level']:,.2f}"
        d.text((W - 330, y + 52), lvl, font=font(34, "Bold"), fill=WHITE, anchor="rm")
        up = v["chg"] >= 0
        col = GREEN if up else RED
        if k == "India VIX":  # fear gauge: show neutral colour
            col = BLUE
        arrow(d, W - 300, y + 41, up)
        d.text((W - 96, y + 52), pct(v["chg"]), font=font(34, "Bold"), fill=col, anchor="rm")
        y += 122
    b = s["breadth"]
    m = mood(b)
    mc = {"Healthy": GREEN, "Mixed": GOLD, "Weak": RED}[m]
    y += 20
    d.text((60, y), "Market mood:", font=font(36, "SemiBold"), fill=MUTED)
    tw = d.textlength("Market mood: ", font=font(36, "SemiBold"))
    d.text((60 + tw, y), m, font=font(36, "ExtraBold"), fill=mc)
    y = wrap_text(d, (60, y + 58), MOOD_TEXT[m], font(30), "#cbd5e1", W - 120, 10)
    if not rows:
        wrap_text(d, (60, y + 20), "Index levels were not available today; the slides use NSE breadth data.",
                  font(24), DIM, W - 120)
    d.text((W - 60, H - 150), "Swipe to learn what moved  →", font=font(30, "Bold"), fill=GOLD, anchor="rm")
    return img


def slide_breadth(s: dict, page: int, n: int) -> Image.Image:
    img, d = canvas(GREEN)
    header(img, d, "Breadth", page, n, GREEN)
    b = s["breadth"]
    adv, dec = b.get("advancers", 0), b.get("decliners", 0)
    tot = max(adv + dec, 1)
    y = title(d, 190, "How many stocks rose?", f"{adv:,} rose, {dec:,} fell", GREEN)
    # bar
    y += 10
    split = 60 + (W - 120) * adv / tot
    d.rounded_rectangle([60, y, W - 60, y + 56], 28, fill=RED)
    d.rounded_rectangle([60, y, max(split, 120), y + 56], 28, fill=GREEN)
    d.text((84, y + 28), f"{adv / tot:.0%} up", font=font(26, "Bold"), fill=NAVY, anchor="lm")
    d.text((W - 84, y + 28), f"{dec / tot:.0%} down", font=font(26, "Bold"), fill=WHITE, anchor="rm")
    y += 96
    stats = [(f"{b.get('new_highs', 0)}", "hit a 52-week high", GREEN),
             (f"{b.get('new_lows', 0)}", "hit a 52-week low", RED),
             (f"{b.get('pct_above_200', 0):.0%}", "are above their 200-day average", GOLD)]
    for big, small, col in stats:
        d.text((60, y), big, font=font(64, "ExtraBold"), fill=col)
        d.text((260, y + 22), small, font=font(32, "Medium"), fill="#e2e8f0")
        y += 100
    txt = (f"We checked {b.get('stocks', tot):,} NSE shares. The Nifty shows only 50 big companies; breadth shows "
           f"the whole market. Today {'more stocks rose than fell' if adv > dec else 'more stocks fell than rose'}. "
           "The 200-day average is a stock's average price over about 10 months: above it means a long-term "
           "uptrend.")
    explain_box(d, y + 10, txt, bottom=H - 130)
    return img


def slide_sectors(s: dict, page: int, n: int) -> Image.Image:
    img, d = canvas(BLUE)
    header(img, d, "Sectors", page, n, BLUE)
    sec = sorted(((k, v["chg"]) for k, v in s["idx"].items() if v.get("sector")), key=lambda x: -x[1])
    y = title(d, 190, "Which industries moved?", "Sectors today", BLUE)
    show = sec[:4] + [x for x in sec[-4:] if x not in sec[:4]]
    mx = max((abs(c) for _, c in show), default=0.01) or 0.01
    mid = W / 2 + 150
    for name, c in show:
        d.text((60, y + 26), name, font=font(30, "SemiBold"), fill=WHITE, anchor="lm")
        bw = (W / 2 - 290) * abs(c) / mx
        col = GREEN if c >= 0 else RED
        d.line([(mid, y), (mid, y + 52)], fill=LINE, width=2)
        if c >= 0:
            d.rounded_rectangle([mid, y + 8, mid + max(bw, 6), y + 44], 10, fill=col)
            d.text((mid + max(bw, 6) + 12, y + 26), pct(c, 1), font=font(26, "Bold"), fill=col, anchor="lm")
        else:
            d.rounded_rectangle([mid - max(bw, 6), y + 8, mid, y + 44], 10, fill=col)
            d.text((mid - max(bw, 6) - 12, y + 26), pct(c, 1), font=font(26, "Bold"), fill=col, anchor="rm")
        y += 68
    txt = ("A sector index tracks one industry, like IT or banks. Companies in the same industry often move "
           "together because the same things affect them: interest rates for banks, the US economy and the dollar "
           "for IT, crude oil for energy and paint makers.")
    explain_box(d, y + 20, txt, bottom=H - 130)
    return img


def slide_news(s: dict, page: int, n: int) -> Image.Image:
    img, d = canvas("#a855f7")
    acc = "#c084fc"
    header(img, d, "News explained", page, n, acc)
    news = s.get("news", pd.Series(dtype=int))
    total = int(news.sum()) if len(news) else 0
    day = s.get("news_day") or s["date"]
    y = title(d, 190, f"Company news · {day:%d %b}", f"{total} company updates on NSE and BSE", acc)
    shown = [(k, int(v)) for k, v in news.items() if k in NEWS_MEANING][:4]
    for what, cnt in shown:
        h_txt = font(28)
        tmp = wrap_text(ImageDraw.Draw(Image.new("RGB", (1, 1))), (0, 0), NEWS_MEANING[what], h_txt, WHITE,
                        W - 330, 6)
        h = max(tmp + 70, 130)
        d.rounded_rectangle([60, y, W - 60, y + h], 24, fill=CARD, outline=LINE, width=2)
        d.text((150, y + h / 2), str(cnt), font=font(56, "ExtraBold"), fill=acc, anchor="mm")
        d.text((250, y + 22), what, font=font(30, "Bold"), fill=WHITE)
        wrap_text(d, (250, y + 64), NEWS_MEANING[what], h_txt, "#cbd5e1", W - 330, 6)
        y += h + 18
    d.text((60, y + 10), "Companies must tell the exchange about big events. These filings are public and free.",
           font=font(24), fill=MUTED)
    return img


def slide_lesson(lesson: dict, num: int, page: int, n: int) -> Image.Image:
    img, d = canvas("#14b8a6")
    acc = "#2dd4bf"
    header(img, d, f"Lesson {num}", page, n, acc)
    y = title(d, 190, "Learn one thing today", lesson["title"], acc)
    key = key_idea(lesson)
    y = wrap_text(d, (60, y + 10), key, font(36, "Medium"), "#e2e8f0", W - 120, 14)
    q, opts, ans, why = lesson["quiz"]
    box_top = y + 40
    d.rounded_rectangle([60, box_top, W - 60, box_top + 120 + 52 * len(opts) + 90], 28, fill=CARD, outline=acc,
                        width=2)
    yy = wrap_text(d, (96, box_top + 30), "Quick quiz: " + q, font(32, "Bold"), "#fde68a", W - 192, 8) + 14
    for i, o in enumerate(opts):
        d.text((96, yy), f"{chr(65 + i)}.  {o}", font=font(30), fill=WHITE)
        yy += 52
    d.text((96, yy + 10), "Answer in the caption. Comment yours first!", font=font(24, "SemiBold"), fill=acc)
    import learn
    explain_box(d, 0, f"This is one of {len(learn.LESSONS)} short lessons, each with a quiz, in the free "
                "Aasha Signals app. Link in bio.", label="Keep learning", accent=acc, bottom=H - 130)
    return img


def slide_coming(s: dict, page: int, n: int) -> Image.Image:
    img, d = canvas("#f59e0b")
    acc = "#fbbf24"
    header(img, d, "Coming up", page, n, acc)
    ev = s.get("events", pd.DataFrame())
    y = title(d, 190, "Mark your calendar", f"{len(ev)} big companies share results in the next 6 weeks", acc)
    for _, r in ev.head(5).iterrows():
        nm = re.sub(r"\s+(Limited|Ltd\.?)$", "", str(r["name"]).strip())
        d.rounded_rectangle([60, y, W - 60, y + 76], 20, fill=CARD, outline=LINE, width=2)
        d.text((96, y + 38), r["date"].strftime("%d %b"), font=font(30, "Bold"), fill=acc, anchor="lm")
        d.text((250, y + 38), nm[:38], font=font(30, "Medium"), fill=WHITE, anchor="lm")
        y += 90
    txt = ("Every listed company reports sales and profit every 3 months. Share prices can move sharply on "
           "results day, up or down, because the numbers are compared with what people expected. "
           "This is a calendar, not a list of stocks to buy.")
    explain_box(d, y + 16, txt, label="Why results matter", accent=acc, bottom=H - 130)
    return img


def slide_outro(page: int, n: int, line: str = "Learn the market. Skip the tips.") -> Image.Image:
    img, d = canvas()
    header(img, d, "Follow", page, n)
    logo = Image.open(ROOT / "assets" / "icon_512.png").convert("RGBA").resize((300, 300), Image.LANCZOS)
    img.paste(logo, ((W - 300) // 2, 200), logo)
    y = 540
    for ln in textwrap.wrap(line, 22):
        d.text((W / 2, y), ln, font=font(64, "ExtraBold"), fill=WHITE, anchor="mt")
        y += 80
    pts = ["A daily market recap in plain words", "Big news and results explained",
           "One short lesson every day", "No buy or sell calls. Ever."]
    y += 30
    for p in pts:
        d.text((W / 2, y), p, font=font(32, "Medium"), fill="#cbd5e1", anchor="mt")
        y += 54
    d.rounded_rectangle([W / 2 - 300, y + 30, W / 2 + 300, y + 120], 45, fill=GOLD)
    d.text((W / 2, y + 75), f"Follow {HANDLE}", font=font(36, "ExtraBold"), fill=NAVY, anchor="mm")
    d.text((W / 2, H - 140), "Free app link in bio. Educational content, not investment advice.",
           font=font(24), fill=MUTED, anchor="mm")
    return img


# ------------------------------------------------------------------ lessons
def key_idea(lesson: dict) -> str:
    body = re.sub(r"\*\*(.+?)\*\*", r"\1", lesson["body"])
    m = re.search(r"Key idea:\s*(.+)", body)
    if m:
        return m.group(1).strip()
    para = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip() and not p.strip().startswith("-")]
    return re.sub(r"\s+", " ", para[0]) if para else lesson["title"]


def lesson_of_day(day: dt.date) -> tuple[int, dict]:
    import learn
    i = day.toordinal() % len(learn.LESSONS)
    return i + 1, learn.LESSONS[i]


def _items(block: str) -> list[tuple[bool, str]]:
    """Split a markdown block into (is_bullet, text) items, joining wrapped lines."""
    items: list[tuple[bool, str]] = []
    for ln in block.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if re.match(r"^([-*]|\d+\.)\s+", ln):
            items.append((True, re.sub(r"^([-*]|\d+\.)\s+", "", ln)))
        elif items:
            items[-1] = (items[-1][0], items[-1][1] + " " + ln)
        else:
            items.append((False, ln))
    return items


def lesson_slides(num: int, lesson: dict) -> list[Image.Image]:
    """Weekend carousel: cover, body slides, quiz, follow."""
    blocks = [re.sub(r"\*\*(.+?)\*\*", r"\1", b.strip())
              for b in re.split(r"\n\s*\n", lesson["body"].strip()) if b.strip()]
    blocks = [b for b in blocks if not b.startswith("Key idea")]
    pages, cur, size = [], [], 0
    for b in blocks:
        items = _items(b)
        chars = sum(len(t) + 60 for _, t in items)
        if cur and size + chars > 520:
            pages.append(cur)
            cur, size = [], 0
        cur, size = cur + items, size + chars
    if cur:
        pages.append(cur)
    pages = pages[:5]
    n = len(pages) + 3
    acc = "#2dd4bf"
    out = []
    img, d = canvas("#14b8a6")
    header(img, d, f"Lesson {num}", 0, n, acc)
    d.text((60, 260), "WEEKEND LESSON", font=font(30, "Bold"), fill=acc)
    y = wrap_text(d, (60, 320), lesson["title"], font(88, "ExtraBold"), WHITE, W - 120, 10)
    wrap_text(d, (60, y + 30), key_idea(lesson), font(36, "Medium"), "#cbd5e1", W - 120, 12)
    d.text((W - 60, H - 150), "Swipe to learn  →", font=font(30, "Bold"), fill=GOLD, anchor="rm")
    out.append(img)
    for i, items in enumerate(pages, 1):
        img, d = canvas("#14b8a6")
        header(img, d, f"Lesson {num}", i, n, acc)
        d.text((60, 200), lesson["title"].upper()[:44], font=font(24, "Bold"), fill=acc)
        f = font(44, "Medium")
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        h = sum(wrap_text(probe, (0, 0), t, f, WHITE, W - (180 if bl else 120), 14) + 26 for bl, t in items)
        y = max(270, int(250 + (H - 420 - h) / 2))
        for bullet, t in items:
            if bullet:
                d.ellipse([64, y + 20, 82, y + 38], fill=acc)
            y = wrap_text(d, (110 if bullet else 60, y), t, f, WHITE if bullet else "#e2e8f0",
                          W - (180 if bullet else 120), 14) + 26
        out.append(img)
    q, opts, ans, why = lesson["quiz"]
    img, d = canvas("#14b8a6")
    header(img, d, "Quiz", n - 2, n, acc)
    y = title(d, 200, "Quick check", q, acc)
    for i, o in enumerate(opts):
        d.rounded_rectangle([60, y, W - 60, y + 96], 24, fill=CARD, outline=LINE, width=2)
        d.text((100, y + 48), f"{chr(65 + i)}.  {o}", font=font(36, "SemiBold"), fill=WHITE, anchor="lm")
        y += 116
    d.text((60, y + 20), "Comment your answer. It's in the caption.", font=font(30, "SemiBold"), fill=acc)
    out.append(img)
    out.append(slide_outro(n - 1, n))
    return out


# ------------------------------------------------------------------ captions
def recap_caption(s: dict, lesson: tuple[int, dict]) -> str:
    b, idx = s["breadth"], s["idx"]
    lines = [f"Market in 60 seconds · {s['date']:%d %b %Y}", ""]
    if "Nifty 50" in idx:
        nf = idx["Nifty 50"]
        lines.append(f"Nifty 50 closed at {nf['level']:,.0f} ({pct(nf['chg'])}).")
    if "Bank Nifty" in idx:
        lines.append(f"Bank Nifty: {pct(idx['Bank Nifty']['chg'])}.")
    if b:
        lines.append(f"{b['advancers']:,} NSE stocks rose and {b['decliners']:,} fell. "
                     f"Market mood: {mood(b)}. {MOOD_TEXT[mood(b)]}")
    sec = sorted(((k, v["chg"]) for k, v in idx.items() if v.get("sector")), key=lambda x: -x[1])
    if sec:
        lines.append(f"Best sector: {sec[0][0]} ({pct(sec[0][1], 1)}). Weakest: {sec[-1][0]} ({pct(sec[-1][1], 1)}).")
    if len(s.get("news", [])):
        top = s["news"].index[0]
        lines.append(f"Most common company news today: {top.lower()} ({int(s['news'].iloc[0])} filings).")
    num, ls = lesson
    q, opts, ans, why = ls["quiz"]
    lines += ["", f"Today's lesson: {ls['title']}", f"Quiz answer: {chr(65 + ans)}. {why}", "",
              "New to the market? Save this post and follow for a simple recap every evening.", "",
              "Educational content only. Not investment advice or a recommendation to buy or sell any security. "
              "We are not SEBI-registered advisers. Please do your own research or consult a SEBI-registered "
              "adviser before investing.", "", HASHTAGS]
    return "\n".join(lines)


def lesson_caption(num: int, lesson: dict) -> str:
    q, opts, ans, why = lesson["quiz"]
    return "\n".join([f"Weekend lesson {num}: {lesson['title']}", "", key_idea(lesson), "",
                      f"Quiz: {q}", *[f"{chr(65 + i)}. {o}" for i, o in enumerate(opts)], "",
                      f"Answer: {chr(65 + ans)}. {why}", "",
                      "Save this to read again, and share it with a friend who is starting out.", "",
                      "Educational content only. Not investment advice. We are not SEBI-registered advisers.", "",
                      HASHTAGS])


# ------------------------------------------------------------------ build
def build_recap(snapshot: dict | None = None) -> Path:
    s = gather(snapshot)
    num, ls = lesson_of_day(s["date"])
    makers = [lambda p, n: slide_cover(s, n), lambda p, n: slide_breadth(s, p, n)]
    if any(v.get("sector") for v in s["idx"].values()):
        makers.append(lambda p, n: slide_sectors(s, p, n))
    if len(s.get("news", [])):
        makers.append(lambda p, n: slide_news(s, p, n))
    makers.append(lambda p, n: slide_lesson(ls, num, p, n))
    if len(s.get("events", [])):
        makers.append(lambda p, n: slide_coming(s, p, n))
    makers.append(lambda p, n: slide_outro(p, n))
    n = len(makers)
    folder = OUT / f"{s['date']:%Y-%m-%d}-recap"
    return _save(folder, [m(i, n) for i, m in enumerate(makers)], recap_caption(s, (num, ls)))


def build_lesson(num: int | None = None) -> Path:
    import learn
    day = dt.date.today()
    if num is None:
        num = (day.toordinal() * 5) % len(learn.LESSONS) + 1   # a different lesson each weekend day
    ls = learn.LESSONS[num - 1]
    return _save(OUT / f"{day:%Y-%m-%d}-lesson-{num:02d}", lesson_slides(num, ls), lesson_caption(num, ls))


def _save(folder: Path, slides: list[Image.Image], caption: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("slide_*.png"):
        old.unlink()
    for i, im in enumerate(slides, 1):
        im.save(folder / f"slide_{i}.png", optimize=True)
    (folder / "caption.txt").write_text(caption, encoding="utf-8")
    print(f"[instagram] {len(slides)} slides + caption -> {folder}")
    return folder


def send(folder: Path) -> bool:
    """E-mail the slides and caption to INSTAGRAM_TO so they can be posted from a phone."""
    import smtplib
    from email.message import EmailMessage
    to = os.environ.get("INSTAGRAM_TO", "").strip()
    user, pw = os.environ.get("SMTP_USER", "").strip(), os.environ.get("SMTP_PASS", "").strip()
    if not (to and user and pw):
        print("[instagram] INSTAGRAM_TO / SMTP_USER / SMTP_PASS not set: not e-mailed")
        return False
    caption = (folder / "caption.txt").read_text(encoding="utf-8")
    msg = EmailMessage()
    msg["Subject"] = f"Instagram post ready · {folder.name}"
    msg["From"], msg["To"] = f"Aasha Signals <{user}>", to
    msg.set_content("Today's post is attached. Save the images in order (slide_1 first), create a carousel "
                    "post in Instagram, and paste the caption below.\n\n---- CAPTION ----\n\n" + caption)
    for p in sorted(folder.glob("slide_*.png"), key=lambda p: int(p.stem.split("_")[1])):
        msg.add_attachment(p.read_bytes(), maintype="image", subtype="png", filename=p.name)
    host, port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=60) as smtp:
        smtp.starttls()
        smtp.login(user, pw)
        smtp.send_message(msg)
    print("[instagram] e-mailed")
    return True


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--lesson" in args:
        i = args.index("--lesson")
        nxt = args[i + 1] if i + 1 < len(args) and args[i + 1].isdigit() else None
        out = build_lesson(int(nxt) if nxt else None)
    else:
        out = build_recap()
    if "--send" in args:
        try:
            send(out)
        except Exception as e:
            print(f"[instagram] e-mail failed: {e}")
