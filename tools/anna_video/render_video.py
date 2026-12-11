"""Render the Weekend Market Masala video frames and encode with ffmpeg (parallel chunks)."""
import json, math, os, random, subprocess, sys
from multiprocessing import Pool
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from episode import SCENES, EPISODE
from panels import EMOJI

STYLE = sys.argv[1] if len(sys.argv) > 1 else "classic"
OUT = sys.argv[2] if len(sys.argv) > 2 else "build/anna_weekly.mp4"
LIMIT = float(sys.argv[3]) if len(sys.argv) > 3 else None  # seconds, for quick previews
W, H, FPS = 1080, 1920, 25
SC = 0.90  # character scale
SPR = f"build/sprites_{STYLE}"
BY_ID = {s["id"]: s for s in SCENES}
BUILD = os.environ.get("BUILD", "build")
timing = json.load(open(f"{BUILD}/timing.json"))
vis = json.load(open(f"{BUILD}/visemes.json"))
DUR = timing["duration"] if LIMIT is None else min(LIMIT, timing["duration"])
NFR = int(DUR * FPS)
F = lambda s, w="ExtraBold": ImageFont.truetype(f"/usr/share/fonts/opentype/inter/Inter-{w}.otf", s)

# ------------------------------------------------------------------ assets (loaded per worker)
A = {}


def load():
    if A:
        return
    sc = lambda im: im.resize((int(im.width * SC), int(im.height * SC)), Image.LANCZOS)
    A["head"] = {}
    for f in os.listdir(SPR):
        if f.startswith("h_") and f.endswith(".png"):
            A["head"][f[2:-4]] = sc(Image.open(f"{SPR}/{f}").convert("RGBA"))
        if f.startswith("b_") and f.endswith(".png"):
            A[f[:-4]] = sc(Image.open(f"{SPR}/{f}").convert("RGBA"))
    A["panel"] = {s["panel"]: Image.open(f"build/panels/{s['panel']}.png").convert("RGBA") for s in SCENES}
    A["emoji"] = {e: Image.open(f"build/panels/emoji_{i}.png").convert("RGBA").resize((150, 150), Image.LANCZOS)
                  for i, e in enumerate(EMOJI)}
    # background gradient + soft bokeh
    bg = Image.new("RGB", (W, H))
    g = np.linspace(0, 1, H)[:, None]
    top, bot = np.array([11, 18, 34]), np.array([49, 22, 84])
    arr = (top * (1 - g) + bot * g)[:, None, :].repeat(W, 1).reshape(H, W, 3)
    bg = Image.fromarray(arr.astype(np.uint8))
    bk = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(bk)
    rnd = random.Random(3)
    for _ in range(40):
        x, y, r = rnd.randint(0, W), rnd.randint(0, H), rnd.randint(10, 60)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(250, 204, 21, rnd.randint(10, 35)))
    bg.paste(bk.filter(ImageFilter.GaussianBlur(6)), (0, 0), bk.filter(ImageFilter.GaussianBlur(6)))
    A["bg"] = bg.convert("RGBA")
    # sunburst behind Anna
    S = 1600
    sb = Image.new("RGBA", (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(sb)
    for k in range(24):
        a0, a1 = k * 15, k * 15 + 7.5
        pts = [(S / 2, S / 2)] + [(S / 2 + S * math.cos(math.radians(a)), S / 2 + S * math.sin(math.radians(a)))
                                  for a in (a0, a1)]
        d.polygon(pts, fill=(250, 204, 21, 26))
    mask = Image.new("L", (S, S), 0); dm = ImageDraw.Draw(mask)
    for r in range(S // 2, 0, -8):
        dm.ellipse([S / 2 - r, S / 2 - r, S / 2 + r, S / 2 + r], fill=int(255 * (1 - r / (S / 2)) ** 0.6))
    sb.putalpha(Image.fromarray((np.array(sb.split()[3]) * (np.array(mask) / 255)).astype(np.uint8)))
    A["sun"] = sb
    A["f_sub"] = F(66); A["f_head"] = F(34); A["f_small"] = F(28, "Bold"); A["f_tag"] = F(44); A["f_tag2"] = F(30, "SemiBold")


# ------------------------------------------------------------------ timeline helpers
def scene_at(t):
    for i, s in enumerate(timing["scenes"]):
        nxt = timing["scenes"][i + 1]["start"] if i + 1 < len(timing["scenes"]) else 1e9
        if t < nxt:
            return i, s
    return len(timing["scenes"]) - 1, timing["scenes"][-1]


def words_of(line):
    ws = line["text"].split()
    wts = [len(w) + 1.5 for w in ws]
    tot = sum(wts); t = line["start"]; out = []
    span = line["end"] - line["start"]
    for w, k in zip(ws, wts):
        d = span * k / tot; out.append((w, t, t + d)); t += d
    return out


def chunks(line):
    ws = words_of(line); out, cur = [], []
    for w in ws:
        cur.append(w)
        if len(cur) >= 4 or w[0][-1] in ",.!?:":
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


ALL_CHUNKS = []
for s in timing["scenes"]:
    for ln in s["lines"]:
        ALL_CHUNKS += chunks(ln)

ease = lambda x: 1 - (1 - x) ** 3


def back(x):  # overshoot ease
    c1 = 1.9; c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


# ------------------------------------------------------------------ frame
def frame(fi):
    load()
    t = fi / FPS
    si, st = scene_at(t)
    scene = BY_ID[st["id"]]
    ts = max(0.0, t - st["start"])  # time in scene
    img = A["bg"].copy()
    rng = random.Random(fi)

    # sunburst
    sun = A["sun"].rotate(t * 8 % 360, resample=Image.BILINEAR)
    img.alpha_composite(sun, (W // 2 - 800, 1420 - 800))

    # ---- character
    v = min(fi, len(vis["shapes"]) - 1)
    mouth = vis["shapes"][v]
    en = np.mean(vis["energy"][max(0, v - 2): v + 1])
    expr = scene["expr"]
    blink = (fi % 97) in (0, 1, 2) or (fi % 151) in (0, 1)
    head = A["head"][f"{expr}_{mouth}_{'closed' if blink else 'open'}"]
    body = A[f"b_{scene['pose']}"]
    pop = back(min(1, ts / 0.3)) if ts < 0.3 else 1.0
    squash = 0.94 + 0.06 * pop
    bob = 6 * math.sin(t * math.pi) + 10 * en
    rot = 3 * math.sin(t * 1.3) + 4 * (en - 0.3) * math.sin(t * 7.0)
    if expr == "laugh":
        rot += 3 * math.sin(t * 18) * en
        bob += 6 * abs(math.sin(t * 12)) * en
    ch = Image.new("RGBA", (int(1000 * SC), int(1400 * SC)), (0, 0, 0, 0))
    breath = 1 + 0.01 * math.sin(t * 2.1)
    by = int(300 * SC + (1 - breath) * 400)
    ch.alpha_composite(body, (0, by))
    hr = head.rotate(rot, center=(int(300 * SC), int(560 * SC)), resample=Image.BICUBIC)
    ch.alpha_composite(hr, (int(200 * SC), int(130 * SC + bob)))
    if squash != 1.0:
        nw, nh = int(ch.width * (2 - squash)), int(ch.height * squash)
        ch = ch.resize((nw, nh), Image.BILINEAR)
    cx = W // 2 - ch.width // 2
    cy = H - ch.height + 150
    # shake
    sx = sy = 0
    if "shake" in scene["fx"] and ts < 0.9:
        k = (0.9 - ts) / 0.9
        sx, sy = int(rng.uniform(-18, 18) * k), int(rng.uniform(-18, 18) * k)
    img.alpha_composite(ch, (cx + sx, cy + sy))

    # ---- info panel
    pnl = A["panel"][scene["panel"]]
    dur = st["end"] - st["start"]
    a_in = min(1, (t if si == 0 else ts) / 0.35)
    a_out = min(1, max(0, (st["end"] - t) / 0.2)) if si + 1 < len(timing["scenes"]) else 1
    s = back(a_in) * (0.6 + 0.4 * a_out) if a_in < 1 else (0.6 + 0.4 * a_out)
    s = max(0.05, s)
    if s != 1:
        p2 = pnl.resize((max(1, int(pnl.width * s)), max(1, int(pnl.height * s))), Image.BILINEAR)
        if a_out < 1:
            al = p2.split()[3].point(lambda x: int(x * a_out)); p2.putalpha(al)
    else:
        p2 = pnl
    img.alpha_composite(p2, (W // 2 - p2.width // 2 + sx, 150 + 380 - p2.height // 2 + sy))

    # ---- emoji pops (around Anna's head)
    for k, e in enumerate(scene.get("emoji", [])):
        t0 = 0.5 + k * 0.6
        if t0 <= ts < t0 + 2.6:
            u = ts - t0
            sc = back(min(1, u / 0.25)) if u < 0.25 else 1
            em = A["emoji"][e]
            em = em.resize((max(1, int(150 * sc)), max(1, int(150 * sc))), Image.BILINEAR)
            if u > 2.1:
                em.putalpha(em.split()[3].point(lambda x: int(x * (2.6 - u) / 0.5)))
            side = -1 if k % 2 == 0 else 1
            ex = W // 2 + side * 380 - em.width // 2
            ey = int(1150 - k * 60 - u * 40 - em.height // 2)
            img.alpha_composite(em, (ex, ey))

    d = ImageDraw.Draw(img)
    # ---- confetti
    if "confetti" in scene["fx"] and ts < 3.0:
        cr = random.Random(si * 1000)
        cols = [(250, 204, 21), (74, 222, 128), (248, 113, 113), (56, 189, 248), (192, 132, 252), (251, 146, 60)]
        for p in range(90):
            x0 = cr.uniform(0, W); vy = cr.uniform(500, 900); delay = cr.uniform(0, 0.8)
            u = ts - delay
            if u < 0:
                continue
            y = -40 + vy * u; x = x0 + 40 * math.sin(u * 4 + p)
            if y > H:
                continue
            sz = cr.randint(10, 20); ang = u * 6 + p
            dx, dy = sz * math.cos(ang), sz * 0.5 * math.sin(ang)
            d.polygon([(x - dx, y - dy), (x + dy, y - dx * 0.4), (x + dx, y + dy), (x - dy, y + dx * 0.4)],
                      fill=cols[p % len(cols)])
    if "sparkle" in scene["fx"]:
        cr = random.Random(77)
        for p in range(26):
            x, y = cr.uniform(60, W - 60), cr.uniform(920, 1250)
            ph = cr.uniform(0, 6.28)
            a = max(0, math.sin(t * 5 + ph))
            r = 6 + 14 * a
            if a > 0.1:
                d.line([(x - r, y), (x + r, y)], fill=(233, 213, 255), width=4)
                d.line([(x, y - r), (x, y + r)], fill=(233, 213, 255), width=4)
    for fx, col in (("flash_red", (239, 68, 68)), ("flash_green", (74, 222, 128))):
        if fx in scene["fx"] and ts < 0.45:
            ov = Image.new("RGBA", (W, H), col + (int(110 * (1 - ts / 0.45)),))
            img.alpha_composite(ov)

    # ---- header bar + progress
    d.rectangle([0, 0, W, 120], fill=(8, 12, 26, 235))
    d.rectangle([0, 116, int(W * t / timing["duration"]), 124], fill=(250, 204, 21))
    d.text((40, 38), "WEEKEND MARKET MASALA", font=A["f_head"], fill=(250, 204, 21))
    d.text((W - 40, 44), EPISODE["week"], font=A["f_small"], fill=(203, 213, 225), anchor="ra")

    # ---- name tag in intro
    if st["id"] == "intro" and 1.2 < ts < 7:
        u = ts - 1.2
        x = int(-600 + 640 * ease(min(1, u / 0.4))) if u < 5 else int(40 - 700 * ease(min(1, (u - 5) / 0.4)))
        d.rounded_rectangle([x, 1290, x + 520, 1420], 24, fill=(250, 204, 21))
        d.text((x + 30, 1302), "AASHA ANNA", font=A["f_tag"], fill=(11, 18, 34))
        d.text((x + 30, 1362), "Your friendly market uncle", font=A["f_tag2"], fill=(11, 18, 34))

    # ---- subtitles (karaoke)
    cur = None
    for c in ALL_CHUNKS:
        if c[0][1] - 0.05 <= t <= c[-1][2] + 0.15:
            cur = c; break
    if cur:
        f = A["f_sub"]
        text_w = sum((d.textlength(w[0], font=f) + 30) for w in cur)
        lines, line, lw = [], [], 0
        for w in cur:
            ww = (d.textlength(w[0], font=f) + 30)
            if lw + ww > W - 120 and line:
                lines.append(line); line, lw = [], 0
            line.append(w); lw += ww
        lines.append(line)
        y = 1660 - 45 * (len(lines) - 1)
        for ln in lines:
            lw = sum((d.textlength(w[0], font=f) + 30) for w in ln)
            x = W / 2 - lw / 2
            for w in ln:
                active = w[1] <= t < w[2] + 0.02
                col = (250, 204, 21) if active else (255, 255, 255)
                d.text((x, y), w[0], font=f, fill=col, stroke_width=9, stroke_fill=(0, 0, 0))
                x += (d.textlength(w[0], font=f) + 30)
            y += 90
    d.text((W - 30, H - 40), "@aasha.signals · learning only, not advice", font=F(24, "SemiBold"),
           fill=(255, 255, 255), anchor="rs", stroke_width=3, stroke_fill=(0, 0, 0))

    # ---- zoom punch on rimshot
    if scene.get("tail"):
        tr = st["lines"][-1]["end"] + 0.05
        if tr <= t < tr + 0.5:
            z = 1 + 0.06 * math.sin(math.pi * (t - tr) / 0.5)
            zw, zh = int(W / z), int(H / z)
            img = img.crop(((W - zw) // 2, (H - zh) // 2, (W - zw) // 2 + zw, (H - zh) // 2 + zh)).resize((W, H))
    return img.convert("RGB").tobytes()


def render_chunk(args):
    k, a, b = args
    path = f"{BUILD}/chunk_{k:02d}.mp4"
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                          "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for fi in range(a, b):
        p.stdin.write(frame(fi))
    p.stdin.close(); p.wait()
    return path


if __name__ == "__main__":
    n = 8
    step = math.ceil(NFR / n)
    jobs = [(k, k * step, min(NFR, (k + 1) * step)) for k in range(n) if k * step < NFR]
    with Pool(4) as pool:
        paths = pool.map(render_chunk, jobs)
    with open(f"{BUILD}/chunks.txt", "w") as f:
        f.writelines(f"file '{os.path.basename(p)}'\n" for p in paths)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"{BUILD}/chunks.txt",
                    "-i", f"{BUILD}/mix.wav", "-t", f"{DUR:.2f}", "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.0:LRA=11", "-ar", "44100", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", OUT], check=True)
    print("wrote", OUT, DUR)
