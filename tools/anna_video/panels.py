"""On-screen info cards (HTML -> transparent PNG) and emoji sprites."""
import json, os, subprocess
from episode import EPISODE

W, H = 1000, 760
CSS = """
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:Inter,'Noto Color Emoji',sans-serif;color:#f8fafc;width:%dpx;height:%dpx;display:flex;align-items:center;justify-content:center}
.card{width:960px;max-height:740px;background:linear-gradient(160deg,rgba(25,36,66,.97),rgba(12,19,38,.97));border:5px solid #facc15;
 border-radius:40px;padding:38px 44px;box-shadow:0 18px 0 rgba(0,0,0,.35)}
.kick{font-size:30px;font-weight:800;letter-spacing:3px;color:#facc15;text-transform:uppercase}
.big{font-size:104px;font-weight:900;line-height:1.05;letter-spacing:-2px}
.mid{font-size:52px;font-weight:800;line-height:1.15}
.txt{font-size:38px;font-weight:600;line-height:1.35;color:#e2e8f0}
.small{font-size:28px;color:#94a3b8;font-weight:600}
.chip{display:inline-block;padding:10px 26px;border-radius:999px;font-size:40px;font-weight:800;margin:8px 10px 0 0}
.g{background:#14532d;color:#4ade80}.r{background:#7f1d1d;color:#fca5a5}.y{background:#713f12;color:#fde047}.b{background:#0c4a6e;color:#7dd3fc}
.box{margin-top:24px;background:rgba(56,189,248,.12);border-left:10px solid #38bdf8;border-radius:18px;padding:20px 26px}
.row{display:flex;align-items:center;gap:22px;margin-top:20px}
.e{font-size:70px}
.green{color:#4ade80}.red{color:#f87171}.gold{color:#facc15}
</style>""" % (W, H)


def nifty_chart():
    pts = EPISODE["closes"]
    vals = [v for _, v in pts]
    lo, hi = min(vals) - 60, max(vals) + 60
    x0, x1, y0, y1 = 60, 840, 300, 30
    xs = [x0 + i * (x1 - x0) / (len(pts) - 1) for i in range(len(pts))]
    ys = [y0 - (v - lo) / (hi - lo) * (y0 - y1) for v in vals]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.0f},{y:.0f}" for i, (x, y) in enumerate(zip(xs, ys)))
    area = path + f" L{xs[-1]:.0f},{y0} L{xs[0]:.0f},{y0} Z"
    dots = "".join(
        f'<circle cx="{x:.0f}" cy="{y:.0f}" r="11" fill="{"#f87171" if l == "Thu" else "#facc15"}" stroke="#0b1222" stroke-width="4"/>'
        f'<text x="{x:.0f}" y="{y0 + 44}" fill="#94a3b8" font-size="28" font-weight="700" text-anchor="middle">{l}</text>'
        for (l, _), x, y in zip(pts, xs, ys))
    lab = (f'<text x="{xs[4]:.0f}" y="{ys[4] + 50:.0f}" fill="#f87171" font-size="30" font-weight="800" '
           f'text-anchor="middle">Thursday dip</text>')
    return (f'<svg width="880" height="360"><defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#facc15" stop-opacity=".45"/><stop offset="1" stop-color="#facc15" stop-opacity="0"/>'
            f'</linearGradient></defs><path d="{area}" fill="url(#ga)"/><path d="{path}" stroke="#facc15" stroke-width="9" '
            f'fill="none" stroke-linejoin="round" stroke-linecap="round"/>{dots}{lab}</svg>')


def panels():
    c = EPISODE["closes"]
    wk = c[-1][1] / c[0][1] - 1
    day = lambda i: c[i][1] / c[i - 1][1] - 1
    P = {}
    P["title"] = f"""<div class=card style="text-align:center;border-width:7px">
      <div class=e style="font-size:110px">🌶️☕📈</div>
      <div class=big style="font-size:92px;color:#facc15">WEEKEND<br>MARKET MASALA</div>
      <div class=mid style="margin-top:14px">with Aasha Anna</div>
      <div class=chip style="background:#facc15;color:#0b1222;margin-top:22px">{EPISODE['week']}</div></div>"""
    P["nifty"] = f"""<div class=card><div class=kick>Nifty 50 · this week</div>
      <div class=row style="margin-top:6px"><div class=big>25,922</div><div class="chip g">▲ {wk*100:.2f}% week</div></div>
      {nifty_chart()}</div>"""
    rows = [("Mon", "🚀", "ZOOM!", day(1)), ("Tue–Wed", "🐢", "slow slow", c[3][1] / c[1][1] - 1),
            ("Thu", "🛑", "BRAKE!", day(4)), ("Fri", "🏎️", "full speed", day(5))]
    P["auto"] = "<div class=card><div class=kick>The week, auto-rickshaw style 🛺</div>" + "".join(
        f'<div class=row><div class=e>{e}</div><div class=mid style="width:300px">{d}</div>'
        f'<div class=mid style="flex:1">{w}</div><div class="chip {"g" if v >= 0 else "r"}">{v*100:+.2f}%</div></div>'
        for d, e, w, v in rows) + "</div>"
    P["thursday"] = """<div class=card style="border-color:#f87171"><div class=kick style="color:#f87171">Thursday · 10 Dec</div>
      <div class="big red">−244 pts</div><div class=mid>Nifty fell 0.94% in one day</div>
      <div style="display:flex;height:70px;border-radius:20px;overflow:hidden;margin-top:28px;font-size:34px;font-weight:800">
        <div style="flex:1483;background:#dc2626;display:flex;align-items:center;padding-left:22px">1,483 fell</div>
        <div style="flex:735;background:#16a34a;display:flex;align-items:center;padding-left:18px">735 rose</div></div>
      <div class=txt style="margin-top:20px">🌶️ 2 out of every 3 NSE stocks went red</div></div>"""
    P["fed"] = """<div class=card><div class=kick>Why? 🇺🇸 America's central bank</div>
      <div class=mid style="margin-top:8px">US Fed raised interest rates</div>
      <div class=row><div class="chip r">+0.25%</div><div class=mid>now 4.00–4.25%</div></div>
      <div class=txt style="margin-top:10px">and hinted at more hikes in 2027</div>
      <div class=box><div class=txt><b>What it means:</b> higher US rates → foreign investors can earn more, safely, in the US → some money leaves Indian shares.</div></div></div>"""
    P["it"] = """<div class=card><div class=kick>Tough week for IT stocks 💻</div>
      <div class=row><div class=e style="font-size:120px">🤖</div><div class=mid>World worry: companies spending <span class=gold>huge money on AI</span></div></div>
      <div class=box><div class=txt><b>What it means:</b> if AI spending slows or doesn't pay off, tech companies (and their Indian IT partners) may earn less.</div></div></div>"""
    P["friday"] = f"""<div class=card style="border-color:#4ade80"><div class=kick style="color:#4ade80">Friday comeback 🦸</div>
      <div class=row style="margin-top:4px"><div class="big green">+{day(5)*100:.2f}%</div><div class=mid>Nifty<br>25,922</div></div>
      <div class=row><div class=e>🛢️</div><div class=mid>Crude oil <span class=green>−4.5%</span> to ~$86</div></div>
      <div class=txt style="margin-top:8px">Cheaper oil = lower costs for India Inc.</div>
      <div style="margin-top:12px"><span class="chip g">🏦 Banks</span><span class="chip g">🚗 Autos</span><span class="chip g">🏠 Realty</span></div></div>"""
    P["lesson"] = """<div class=card style="text-align:center"><div class=kick>💡 Anna's lesson of the week</div>
      <div class=big style="font-size:84px;margin-top:20px">One bad day<br><span class=gold>≠</span> a bad week</div>
      <div class=txt style="margin-top:26px">Panic selling on Thursday would have missed Friday's bounce.</div></div>"""
    P["crystal"] = """<div class=card style="text-align:center;border-color:#c084fc;background:linear-gradient(160deg,rgba(59,7,100,.97),rgba(12,19,38,.97))">
      <div style="font-size:170px">🔮</div><div class=big style="font-size:86px;color:#e9d5ff">ANNA'S<br>CRYSTAL BALL</div>
      <div class=txt style="margin-top:18px">Not a prediction. <b>What to watch next week.</b></div></div>"""
    P["watch1"] = """<div class=card><div class=kick>① India's inflation number (November)</div>
      <div class=row><div class=e>❄️</div><div class=txt><b class=green>Cools down</b> → less fear of rate hikes → market may feel relief</div></div>
      <div class=row><div class=e>🔥</div><div class=txt><b class=red>Stays hot</b> → rate-hike worries can come back</div></div>
      <div class=box><div class=txt><b>Inflation</b> = how fast prices of daily things are rising.</div></div></div>"""
    P["watch23"] = """<div class=card><div class=kick>② Crude oil 🛢️</div>
      <div class=mid style="margin-top:6px">Below <span class=green>$90</span> = good news for India</div>
      <div class=kick style="margin-top:36px">③ The 26,000 door 🚪</div>
      <div class=mid style="margin-top:6px">Nifty has knocked many times.</div>
      <div class=txt>Will it open, or bonk the nose again? 👃</div></div>"""
    P["outro"] = """<div class=card style="text-align:center"><div style="font-size:150px">🍛</div>
      <div class=mid>The market is like biryani.</div><div class=big style="font-size:72px;color:#facc15">Patience gives the best taste!</div>
      <div class=txt style="margin-top:18px">See you next weekend 👋</div>
      <div class=small style="margin-top:20px">For learning only. Not investment advice. Not a recommendation to buy or sell.</div></div>"""
    return P


EMOJI = ["☕", "🌶️", "📈", "🛺", "😂", "😱", "📉", "🇺🇸", "🤧", "🤖", "💸", "🦸", "🛢️", "🚀", "💡", "🔮", "✨", "🧾",
         "🚪", "🍛", "👋"]


def build(out="build/panels"):
    os.makedirs(out, exist_ok=True)
    jobs = []
    for k, html in panels().items():
        p = f"{out}/{k}.html"
        open(p, "w").write(CSS + html)
        jobs.append(dict(svg=p, out=f"{out}/{k}.png", w=W, h=H))
    for i, e in enumerate(EMOJI):
        p = f"{out}/emoji_{i}.html"
        open(p, "w").write(f'<div style="font-family:Noto Color Emoji;font-size:150px;line-height:200px;width:200px;'
                           f'text-align:center">{e}</div>')
        jobs.append(dict(svg=p, out=f"{out}/emoji_{i}.png", w=200, h=200))
    json.dump(jobs, open(f"{out}/jobs.json", "w"))
    subprocess.run(["node", "render.js", f"{out}/jobs.json"], check=True)


if __name__ == "__main__":
    build()
