"""Visual theme: full-screen chart backdrops (a different one per tab), colourful cards, index ticker.

Everything is inline SVG/CSS (no images to download), so it stays fast on phones.
"""
from __future__ import annotations

import math
import random
from urllib.parse import quote

W, H = 1600, 1000


def _svg(body: str) -> str:
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' preserveAspectRatio='xMidYMid slice'>"
           f"{body}</svg>")
    return "url(\"data:image/svg+xml;utf8," + quote(svg, safe=" ='/:,.-()") + "\")"


def _walk(n: int, start: float, drift: float, vol: float, seed: int) -> list[float]:
    r = random.Random(seed)
    v, out = start, []
    for _ in range(n):
        v += drift + r.gauss(0, vol)
        out.append(v)
    return out


def _poly(xs, ys, color, width=3, op=0.5, dash=""):
    pts = " ".join(f"{x:.0f},{y:.0f}" for x, y in zip(xs, ys))
    d = f" stroke-dasharray='{dash}'" if dash else ""
    return (f"<polyline points='{pts}' fill='none' stroke='{color}' stroke-width='{width}' opacity='{op}' "
            f"stroke-linejoin='round'{d}/>")


def _area(xs, ys, color, op=0.12):
    pts = " ".join(f"{x:.0f},{y:.0f}" for x, y in zip(xs, ys))
    return f"<polygon points='{xs[0]:.0f},{H} {pts} {xs[-1]:.0f},{H}' fill='{color}' opacity='{op}'/>"


def _grid(color="#64748b", op=0.12, step=100):
    g = "".join(f"<line x1='0' y1='{y}' x2='{W}' y2='{y}'/>" for y in range(step, H, step))
    g += "".join(f"<line x1='{x}' y1='0' x2='{x}' y2='{H}'/>" for x in range(step, W, step))
    return f"<g stroke='{color}' stroke-width='1' opacity='{op}'>{g}</g>"


def _candles(n, x0, x1, ys, up="#22c55e", dn="#ef4444", op=0.4, seed=1):
    r = random.Random(seed)
    w = (x1 - x0) / n
    out = []
    for i in range(1, n):
        o, c = ys[i - 1], ys[i]
        hi, lo = min(o, c) - r.uniform(8, 30), max(o, c) + r.uniform(8, 30)
        col = up if c < o else dn  # screen y: smaller is higher
        x = x0 + i * w
        out.append(f"<line x1='{x:.0f}' y1='{hi:.0f}' x2='{x:.0f}' y2='{lo:.0f}' stroke='{col}' stroke-width='2'/>"
                   f"<rect x='{x - w * 0.3:.0f}' y='{min(o, c):.0f}' width='{w * 0.6:.0f}' "
                   f"height='{max(abs(c - o), 3):.0f}' fill='{col}' rx='2'/>")
    return f"<g opacity='{op}'>{''.join(out)}</g>"


def _glow(cx, cy, r, color, op=0.35):
    return (f"<radialGradient id='g{cx}{cy}'><stop offset='0' stop-color='{color}' stop-opacity='{op}'/>"
            f"<stop offset='1' stop-color='{color}' stop-opacity='0'/></radialGradient>"
            f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='url(#g{cx}{cy})'/>")


def _xs(n, x0=0, x1=W):
    return [x0 + (x1 - x0) * i / (n - 1) for i in range(n)]


# ------------------------------------------------------------------ one backdrop per tab
def bd_market():
    ys = _walk(60, 800, -6, 20, 3)
    xs = _xs(60)
    return _svg(_glow(1250, 200, 520, "#3b82f6") + _glow(250, 850, 480, "#facc15", 0.22) + _grid()
                + _candles(60, 0, W, ys, seed=4) + _area(xs, [y - 40 for y in ys], "#38bdf8", 0.08)
                + _poly(xs, [y - 40 for y in ys], "#facc15", 4, 0.55))


def bd_picks():
    body = _glow(1300, 150, 560, "#22c55e", 0.3) + _glow(200, 300, 400, "#a855f7", 0.22) + _grid(op=0.08)
    for k, col in enumerate(["#22c55e", "#4ade80", "#facc15", "#38bdf8"]):
        ys = _walk(40, 900 - k * 60, -16 - 3 * k, 18, 10 + k)
        body += _poly(_xs(40), ys, col, 3, 0.45)
    for i in range(9):
        x, y = 150 + i * 170, 820 - i * 75
        body += (f"<polygon points='{x},{y} {x - 22},{y + 34} {x + 22},{y + 34}' fill='#22c55e' opacity='0.3'/>")
    return _svg(body)


def bd_swing():
    xs = _xs(200)
    ys = [520 - 190 * math.sin(i / 13) - 50 * math.sin(i / 4.3) - i * 0.9 for i in range(200)]
    body = _glow(300, 200, 500, "#06b6d4", 0.3) + _glow(1300, 800, 500, "#8b5cf6", 0.25) + _grid(op=0.08)
    body += _area(xs, ys, "#06b6d4", 0.08) + _poly(xs, ys, "#22d3ee", 4, 0.55)
    for y, col in ((330, "#ef4444"), (700, "#22c55e")):
        body += _poly([0, W], [y, y], col, 2, 0.4, "14 10")
    for i in range(6, 200, 41):
        body += f"<circle cx='{xs[i]:.0f}' cy='{ys[i]:.0f}' r='12' fill='#facc15' opacity='0.45'/>"
    return _svg(body)


def bd_search():
    ys = _walk(50, 700, -6, 25, 21)
    body = _glow(1100, 450, 600, "#a855f7", 0.3) + _glow(200, 150, 400, "#3b82f6", 0.25) + _grid(op=0.1)
    body += _poly(_xs(50), ys, "#c084fc", 3, 0.45)
    body += ("<circle cx='1120' cy='420' r='210' fill='#a855f7' fill-opacity='0.08' stroke='#e9d5ff' "
             "stroke-width='18' opacity='0.4'/><line x1='1270' y1='570' x2='1460' y2='760' stroke='#e9d5ff' "
             "stroke-width='44' stroke-linecap='round' opacity='0.4'/>")
    body += _candles(10, 960, 1280, _walk(10, 460, -14, 30, 5), op=0.55, seed=8)
    return _svg(body)


def bd_technical():
    xs = _xs(120)
    p = _walk(120, 360, -2, 14, 31)
    rsi = [800 - 90 * math.sin(i / 7) - 30 * math.sin(i / 2.7) for i in range(120)]
    body = _glow(1350, 300, 500, "#14b8a6", 0.3) + _glow(250, 700, 450, "#f59e0b", 0.2) + _grid(op=0.08)
    body += _poly(xs, p, "#2dd4bf", 4, 0.5) + _poly(xs, [y + 30 for y in _walk(120, 360, -2, 4, 31)],
                                                     "#f59e0b", 2, 0.4)
    body += _poly([0, W], [710, 710], "#ef4444", 2, 0.35, "10 8") + _poly([0, W], [890, 890], "#22c55e", 2, 0.35,
                                                                         "10 8")
    body += _poly(xs, rsi, "#a78bfa", 3, 0.5)
    for i in range(0, 120, 2):
        h = 40 * math.sin(i / 6)
        col = "#22c55e" if h > 0 else "#ef4444"
        body += f"<rect x='{xs[i]:.0f}' y='{600 - max(h, 0):.0f}' width='9' height='{abs(h):.0f}' fill='{col}' " \
                f"opacity='0.3'/>"
    return _svg(body)


def bd_fo():
    body = _glow(800, 500, 650, "#ec4899", 0.25) + _glow(1400, 150, 400, "#facc15", 0.2) + _grid(op=0.08)
    body += _poly([0, W], [560, 560], "#94a3b8", 2, 0.35, "12 8")
    body += f"<polygon points='0,560 500,560 800,260 1100,560 {W},560 {W},560' fill='#22c55e' opacity='0.1'/>"
    body += _poly([0, 700, 1000, W], [700, 700, 400, 100], "#22c55e", 5, 0.5)           # long call
    body += _poly([0, 600, 900, W], [100, 400, 700, 700], "#ef4444", 5, 0.45)           # long put
    body += _poly([0, 500, 800, 1100, W], [760, 760, 260, 760, 760], "#f472b6", 4, 0.5)  # straddle-ish
    body += _poly([0, 400, 600, 1000, 1200, W], [700, 700, 470, 470, 700, 700], "#facc15", 4, 0.5)  # condor
    return _svg(body)


def bd_commodities():
    body = _glow(400, 300, 600, "#f59e0b", 0.32) + _glow(1300, 700, 450, "#78716c", 0.25) + _grid(op=0.07)
    for row in range(3):
        for k in range(4 - row):
            x, y = 980 + k * 140 + row * 70, 840 - row * 80
            body += (f"<polygon points='{x},{y} {x + 120},{y} {x + 100},{y - 70} {x + 20},{y - 70}' "
                     f"fill='#facc15' opacity='0.35' stroke='#fde68a' stroke-width='3'/>")
    body += ("<path d='M330 480 C 330 480 230 610 230 680 A 100 100 0 0 0 430 680 C 430 610 330 480 330 480 Z' "
             "fill='#0f172a' stroke='#94a3b8' stroke-width='6' opacity='0.5'/>")
    body += _poly(_xs(50), _walk(50, 420, -3, 20, 41), "#fbbf24", 4, 0.5)
    body += "".join(f"<circle cx='{120 + i * 60}' cy='{900 - (i % 3) * 18}' r='26' fill='#d97706' opacity='0.25'/>"
                    for i in range(10))
    return _svg(body)


def bd_funds():
    body = _glow(1300, 250, 550, "#10b981", 0.3) + _glow(300, 700, 500, "#3b82f6", 0.25) + _grid(op=0.08)
    for k, (col, g) in enumerate([("#34d399", 1.9), ("#60a5fa", 1.6), ("#facc15", 1.35)]):
        xs = _xs(80)
        ys = [920 - 120 * (g ** (i / 18) - 1) - 15 * math.sin(i / 3 + k) for i in range(80)]
        body += _poly(xs, ys, col, 4, 0.5)
    for s, (x, n) in enumerate([(220, 3), (320, 5), (420, 7), (520, 9)]):
        for j in range(n):
            body += (f"<ellipse cx='{x}' cy='{930 - j * 22}' rx='40' ry='12' fill='#facc15' opacity='0.3' "
                     f"stroke='#fde68a' stroke-width='2'/>")
    return _svg(body)


def bd_live():
    body = _glow(800, 500, 600, "#ef4444", 0.22) + _glow(1400, 200, 400, "#22c55e", 0.18) + _grid(op=0.1, step=50)
    xs, ys, x = [], [], 0
    beat = [0, 0, -20, 0, 0, 60, -260, 180, 0, 0, -40, 0]
    while x < W:
        for b in beat:
            xs.append(x)
            ys.append(500 + b)
            x += 14
    body += _poly(xs, ys, "#f87171", 4, 0.55)
    return _svg(body)


def bd_history():
    body = _glow(1200, 300, 550, "#6366f1", 0.3) + _glow(300, 800, 450, "#22c55e", 0.18)
    r = random.Random(7)
    for wk in range(26):
        for d in range(7):
            v = r.random()
            col = "#22c55e" if v > 0.45 else "#ef4444"
            body += (f"<rect x='{120 + wk * 52}' y='{260 + d * 52}' width='44' height='44' rx='6' fill='{col}' "
                     f"opacity='{0.08 + abs(v - 0.45) * 0.45:.2f}'/>")
    body += _poly(_xs(40), _walk(40, 860, -4, 14, 9), "#818cf8", 3, 0.5)
    return _svg(body)


def bd_guide():
    body = _glow(300, 250, 500, "#3b82f6", 0.3) + _glow(1300, 750, 500, "#facc15", 0.2) + _grid(op=0.08)
    for i, t in enumerate(["RS = rank(return 3M,6M,12M)", "price > 50 DMA > 150 DMA > 200 DMA",
                           "stop = entry - 1.5 x ATR", "target = entry + 2 x risk", "CAGR = (end/start)^(1/n) - 1"]):
        body += (f"<text x='{140 + (i % 2) * 520}' y='{220 + i * 150}' font-family='monospace' font-size='40' "
                 f"fill='#93c5fd' opacity='0.28'>{t}</text>")
    body += _poly(_xs(40), _walk(40, 900, -5, 12, 13), "#60a5fa", 3, 0.45)
    return _svg(body)


def bd_paper():
    body = _glow(1250, 250, 560, "#f59e0b", 0.28) + _glow(250, 750, 480, "#22c55e", 0.22) + _grid(op=0.08)
    ys = _walk(50, 760, -9, 18, 77)
    body += _area(_xs(50), ys, "#22c55e", 0.08) + _poly(_xs(50), ys, "#4ade80", 4, 0.5)
    # banknotes and a target
    for i in range(5):
        x, y = 1050 + i * 22, 620 - i * 26
        body += (f"<rect x='{x}' y='{y}' width='300' height='140' rx='14' fill='#065f46' opacity='0.35' "
                 f"stroke='#6ee7b7' stroke-width='3'/><circle cx='{x + 150}' cy='{y + 70}' r='34' fill='none' "
                 f"stroke='#6ee7b7' stroke-width='3' opacity='0.6'/>")
    for k, op in ((150, 0.3), (105, 0.35), (60, 0.4), (18, 0.6)):
        body += f"<circle cx='300' cy='260' r='{k}' fill='none' stroke='#facc15' stroke-width='10' opacity='{op}'/>"
    return _svg(body)


def bd_tools():
    body = _glow(350, 300, 520, "#8b5cf6", 0.28) + _glow(1300, 700, 480, "#facc15", 0.2) + _grid(op=0.08)
    # calculator keys and a rupee sign
    for r in range(4):
        for c in range(3):
            x, y = 1080 + c * 120, 300 + r * 120
            body += (f"<rect x='{x}' y='{y}' width='96' height='96' rx='18' fill='#4c1d95' opacity='0.3' "
                     f"stroke='#c4b5fd' stroke-width='3'/>")
    body += ("<text x='260' y='620' font-family='Arial' font-weight='900' font-size='420' fill='#facc15' "
             "opacity='0.16'>₹</text>")
    xs = _xs(60)
    body += _poly(xs, [900 - 260 * (1.6 ** (i / 15) - 1) for i in range(60)], "#a78bfa", 4, 0.5)
    return _svg(body)


def bd_longterm():
    body = _glow(1150, 320, 620, "#34d399", 0.22) + _glow(250, 850, 420, "#facc15", 0.16)
    # a slow, steady compounding curve and a tree
    xs = _xs(80)
    body += _poly(xs, [900 - 520 * (1.035 ** i - 1) / (1.035 ** 79 - 1) for i in range(80)], "#34d399", 5, 0.5)
    body += ("<g opacity='0.3'><rect x='1235' y='470' width='30' height='230' rx='8' fill='#a16207'/>"
             "<circle cx='1250' cy='400' r='120' fill='#059669'/><circle cx='1160' cy='450' r='80' fill='#10b981'/>"
             "<circle cx='1340' cy='450' r='80' fill='#10b981'/></g>")
    return _svg(body)


def bd_ipo():
    body = _glow(1100, 300, 600, "#f472b6", 0.2) + _glow(250, 800, 420, "#22d3ee", 0.18)
    # a bell and a rising launch line
    body += ("<g opacity='0.3'><path d='M1250 230 Q1170 230 1160 340 L1150 470 L1110 520 L1390 520 L1350 470 "
             "L1340 340 Q1330 230 1250 230 Z' fill='#f472b6'/><circle cx='1250' cy='560' r='34' fill='#f9a8d4'/></g>")
    body += _poly(_xs(50), [880 if i < 30 else 880 - (i - 30) ** 1.7 * 6 for i in range(50)], "#22d3ee", 4, 0.5)
    return _svg(body)


def bd_learn():
    body = _glow(1200, 300, 600, "#22d3ee", 0.2) + _glow(300, 800, 450, "#a855f7", 0.2)
    # an open book and a mortar board
    body += ("<g fill='none' stroke='#67e8f9' stroke-width='6' opacity='0.33' stroke-linejoin='round'>"
             "<path d='M1000 420 Q1130 360 1250 420 L1250 720 Q1130 660 1000 720 Z'/>"
             "<path d='M1500 420 Q1370 360 1250 420 L1250 720 Q1370 660 1500 720 Z'/></g>")
    body += ("<g fill='#a855f7' opacity='0.3'><path d='M1250 160 L1420 230 L1250 300 L1080 230 Z'/>"
             "<rect x='1180' y='255' width='140' height='70' rx='10'/></g>")
    for k in range(5):
        body += (f"<line x1='1040' y1='{470 + k * 45}' x2='1210' y2='{470 + k * 45}' stroke='#cffafe' "
                 f"stroke-width='3' opacity='0.2'/>")
    body += _poly(_xs(50), [880 - 8 * i - 30 * ((i % 7) > 3) for i in range(50)], "#22d3ee", 3, 0.45)
    return _svg(body)


def bd_news():
    body = _glow(1150, 350, 600, "#f97316", 0.2) + _glow(300, 850, 420, "#3b82f6", 0.2)
    # a folded newspaper: headline bar, columns of text, a small chart
    body += ("<g fill='none' stroke='#fdba74' stroke-width='5' opacity='0.32' stroke-linejoin='round'>"
             "<rect x='980' y='200' width='520' height='560' rx='14'/><line x1='980' y1='300' x2='1500' y2='300'/></g>")
    body += "<rect x='1020' y='228' width='300' height='40' rx='8' fill='#f97316' opacity='0.28'/>"
    for k in range(7):
        body += (f"<line x1='1020' y1='{350 + k * 42}' x2='1220' y2='{350 + k * 42}' stroke='#fed7aa' "
                 f"stroke-width='3' opacity='0.22'/>")
    body += _poly([1260 + 30 * i for i in range(8)], [640, 610, 625, 570, 585, 520, 470, 430], "#fb923c", 5, 0.45)
    body += _poly(_xs(45), _walk(45, 900, -4, 12, 23), "#f97316", 3, 0.4)
    return _svg(body)


def bd_about():
    body = _glow(800, 400, 650, "#facc15", 0.22) + _glow(200, 900, 400, "#3b82f6", 0.2)
    for k in range(7):
        body += (f"<circle cx='1250' cy='480' r='{120 + k * 70}' fill='none' stroke='#facc15' stroke-width='2' "
                 f"opacity='{0.28 - k * 0.03:.2f}'/>")
    body += ("<g stroke='#fde68a' stroke-width='8' fill='none' opacity='0.35' stroke-linecap='round'>"
             "<line x1='1250' y1='300' x2='1250' y2='680'/><line x1='1080' y1='360' x2='1420' y2='360'/>"
             "<line x1='1170' y1='680' x2='1330' y2='680'/>"
             "<path d='M1080 360 L1030 500 Q1080 540 1130 500 Z'/><path d='M1420 360 L1370 500 Q1420 540 1470 500 Z'/>"
             "</g>")
    body += _poly(_xs(40), _walk(40, 880, -3, 10, 17), "#facc15", 3, 0.4)
    return _svg(body)


BACKDROPS = [bd_market, bd_picks, bd_swing, bd_news, bd_longterm, bd_search, bd_technical, bd_fo, bd_commodities, bd_funds, bd_ipo, bd_live,
             bd_history, bd_guide, bd_paper, bd_tools, bd_learn, bd_about]

OVERLAY = "linear-gradient(180deg, rgba(6,10,24,0.50) 0%, rgba(8,12,28,0.62) 45%, rgba(6,10,24,0.74) 100%)"

CARD_COLORS = [("#2563eb", "#1e1b4b"), ("#7c3aed", "#2e1065"), ("#0d9488", "#042f2e"), ("#d97706", "#3b1d02"),
               ("#db2777", "#3f0a24"), ("#059669", "#022c22")]


def backdrop_css(n_tabs: int) -> str:
    """Full-screen backdrop that switches with the selected main tab."""
    rules = [f".stApp {{background-image:{OVERLAY}, {bd_market()} !important; background-size:cover !important; "
             f"background-position:center !important; background-attachment:fixed !important}}"]
    for i in range(min(n_tabs, len(BACKDROPS))):
        sel = (f"[role='tab']:nth-child({i + 1} of [role='tab'])"
               f":nth-last-child({n_tabs - i} of [role='tab'])[aria-selected='true']")
        rules.append(f".stApp:has({sel}) {{background-image:{OVERLAY}, {BACKDROPS[i]()} !important}}")
    return "\n".join(rules)


def cards_css() -> str:
    out = []
    for k, (c1, c2) in enumerate(CARD_COLORS):
        out.append(
            f"[data-testid='stColumn']:nth-child(6n+{k + 1}) [data-testid='stMetric'] {{"
            f"background:linear-gradient(145deg, {c1}55 0%, {c2}cc 70%) !important; border-color:{c1}aa !important;"
            f"box-shadow:0 6px 24px {c1}33, inset 0 1px 0 rgba(255,255,255,0.08) !important}}"
            f"[data-testid='stColumn']:nth-child(6n+{k + 1}) [data-testid='stMetric']:hover {{"
            f"box-shadow:0 10px 34px {c1}66 !important; border-color:{c1} !important}}")
    return "\n".join(out)


def ticker_html(rows: list[tuple[str, float, float | None]]) -> str:
    """Scrolling strip of index levels: rows of (name, level, 1-day change as a fraction)."""
    items = []
    for name, level, chg in rows:
        if chg is None or chg != chg:
            items.append(f"<span class='tk'><b>{name}</b> {level:,.0f}</span>")
            continue
        cls, arrow = ("up", "▲") if chg >= 0 else ("down", "▼")
        items.append(f"<span class='tk'><b>{name}</b> {level:,.0f} <i class='{cls}'>{arrow} {chg:+.2%}</i></span>")
    strip = "".join(items)
    return (f"<div class='aasha-ticker'><div class='tk-track'>{strip}{strip}</div></div>")


def sparkles_html(n: int = 14) -> str:
    r = random.Random(5)
    out = []
    for i in range(n):
        out.append(f"<i class='spark' style='left:{r.uniform(2, 98):.1f}%;top:{r.uniform(5, 90):.1f}%;"
                   f"animation-delay:{r.uniform(0, 4):.2f}s;transform:scale({r.uniform(0.5, 1.3):.2f})'></i>")
    return "".join(out)


EXTRA_CSS = """
/* invisible helper frames (home-screen branding, remember-me) take no space */
[data-testid="stElementContainer"]:has(iframe[height="0"]) {position:absolute; width:0; height:0; overflow:hidden}

.st-key-restore_box {position:absolute !important; left:-9999px; width:1px; height:1px; overflow:hidden; opacity:0}

/* vivid hero */
.aasha-hero {background:linear-gradient(120deg,#1e3a8a 0%,#4c1d95 45%,#7c2d12 85%,#a16207 110%) !important;
    border:1px solid rgba(253,224,71,0.6) !important;
    box-shadow:0 0 0 1px rgba(253,224,71,0.15), 0 14px 50px rgba(124,58,237,0.35),
               0 0 60px rgba(250,204,21,0.15) !important}
.aasha-hero::after {content:""; position:absolute; inset:-2px; border-radius:20px; pointer-events:none;
    background:conic-gradient(from var(--ang,0deg), transparent 0 70%, rgba(253,224,71,0.55) 80%, transparent 90%);
    -webkit-mask:linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); -webkit-mask-composite:xor;
    mask-composite:exclude; padding:2px; animation:aasha-spin 6s linear infinite}
@property --ang {syntax:'<angle>'; inherits:false; initial-value:0deg}
@keyframes aasha-spin {to {--ang:360deg}}
.aasha-title {background:linear-gradient(90deg,#fff7ae 0%,#fde047 30%,#fb923c 65%,#f472b6 100%) !important;
    -webkit-background-clip:text !important; background-clip:text !important;
    filter:drop-shadow(0 2px 12px rgba(250,204,21,0.35))}
.spark {position:absolute; width:6px; height:6px; border-radius:50%; background:#fff7ae; z-index:1;
    box-shadow:0 0 10px 3px rgba(253,224,71,0.8); opacity:0; animation:aasha-twinkle 3.2s ease-in-out infinite}
@keyframes aasha-twinkle {0%,100% {opacity:0} 50% {opacity:0.95}}

/* index ticker */
.aasha-ticker {overflow:hidden; white-space:nowrap; border-radius:12px; margin:0 0 0.7rem 0; padding:7px 0;
    background:linear-gradient(90deg,rgba(30,58,138,0.55),rgba(76,29,149,0.55),rgba(30,58,138,0.55));
    border:1px solid rgba(129,140,248,0.45); box-shadow:0 0 22px rgba(99,102,241,0.25);
    -webkit-mask:linear-gradient(90deg,transparent,#000 4%,#000 96%,transparent)}
.tk-track {display:inline-block; animation:aasha-scroll 45s linear infinite}
.aasha-ticker:hover .tk-track {animation-play-state:paused}
.tk {display:inline-block; margin:0 22px; font-size:0.92rem; color:#e0e7ff; font-weight:600}
.tk b {color:#fde047; font-weight:700; margin-right:4px}
.tk i {font-style:normal; font-weight:700; margin-left:4px}
.tk i.up {color:#4ade80; text-shadow:0 0 10px rgba(74,222,128,0.6)}
.tk i.down {color:#fb7185; text-shadow:0 0 10px rgba(251,113,133,0.6)}
@keyframes aasha-scroll {from {transform:translateX(0)} to {transform:translateX(-50%)}}

/* vivid up / down */
[data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Up"]) {color:#4ade80 !important;
    background:rgba(34,197,94,0.18) !important}
[data-testid="stMetricDelta"]:has([data-testid="stMetricDeltaIcon-Down"]) {color:#fb7185 !important;
    background:rgba(244,63,94,0.18) !important}
[data-testid="stMetric"] {backdrop-filter:blur(6px); container-type:inline-size; height:100%}
/* never cut off amounts or labels: wrap and shrink to fit the card */
[data-testid="stMetricValue"], [data-testid="stMetricValue"] *, [data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] * {white-space:normal !important; overflow:visible !important;
    text-overflow:clip !important; overflow-wrap:anywhere}
[data-testid="stMetricValue"] {font-size:clamp(1rem, 13cqi, 1.85rem) !important; line-height:1.15 !important}
[data-testid="stMetricLabel"] p {font-size:clamp(0.62rem, 6cqi, 0.76rem) !important; line-height:1.25}
[data-testid="stColumn"]:has(> div > [data-testid="stMetric"]), [data-testid="stColumn"]:has([data-testid="stMetric"])
    {min-width:0}
[data-testid="stMetricValue"] {text-shadow:0 2px 14px rgba(0,0,0,0.4)}
[data-testid="stMetricLabel"] p {color:#e0e7ff !important}

/* gradient section headings */
h2, h3 {background:linear-gradient(90deg,#fde047 0%,#fb923c 35%,#f472b6 70%,#a78bfa 100%);
    -webkit-background-clip:text; background-clip:text; color:transparent !important; width:fit-content}
h3 {border-left:none !important; padding-left:0 !important}
h3::before {content:""; display:inline-block; width:6px; height:0.9em; margin-right:10px; border-radius:3px;
    vertical-align:-0.08em; background:linear-gradient(180deg,#fde047,#f472b6)}
h4 {color:#fde68a !important}

/* tabs: colourful */
.stTabs [role="tablist"] {background:linear-gradient(90deg,rgba(30,58,138,0.55),rgba(76,29,149,0.5),
    rgba(124,45,18,0.45)) !important; border:1px solid rgba(165,180,252,0.3) !important;
    box-shadow:0 6px 24px rgba(0,0,0,0.3)}
.stTabs [role="tab"] p {color:#e0e7ff}
.stTabs [aria-selected="true"] {background:linear-gradient(135deg,#fde047,#fb923c 60%,#f472b6) !important;
    box-shadow:0 4px 18px rgba(251,146,60,0.45) !important}

/* glassy surfaces over the backdrop */
[data-testid="stExpander"] details, [data-testid="stForm"], [data-testid="stPlotlyChart"],
[data-testid="stDataFrame"] {background:rgba(10,16,34,0.72) !important; backdrop-filter:blur(6px)}
[data-testid="stSidebar"] {background:linear-gradient(180deg,#1e1b4b 0%,#111a2e 50%,#0b1222 100%) !important}
"""
