"""Build the Learn corner videos: one short narrated slide video per lesson (assets/learn/lesson_NN.mp4).

Run once after changing learn.py:  python tools/make_learn_videos.py /path/to/voice.onnx
Needs: Pillow, ffmpeg, and the Piper TTS engine (pip install piper-tts) with an offline voice. The voice used for
the published videos is Piper "en-us-kathleen-low" (CC0 licence). Nothing is sent to any outside service.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import learn  # noqa: E402

W, H = 1280, 720
OUT = ROOT / "assets" / "learn"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
ACCENTS = ["#facc15", "#22d3ee", "#a78bfa", "#34d399", "#fb923c", "#f472b6"]

_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")


def plain(md: str) -> str:
    s = _EMOJI.sub("", md)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"[`_]", "", s)
    return s.strip()


def spoken(text: str) -> str:
    s = plain(text)
    rep = [("₹", " rupees "), ("%", " percent"), ("P/E", "P E"), ("F&O", "F and O"), ("&", " and "),
           ("SIP", "S I P"), ("RSI", "R S I"), ("ROE", "R O E"), ("NSE", "N S E"), ("LTCG", "long term gains"),
           ("STCG", "short term gains"), ("e.g.", "for example"), ("vs", "versus"), (" / ", " or "),
           ("->", " to "), ("→", " to "), ("×", " times ")]
    for a, b in rep:
        s = s.replace(a, b)
    s = re.sub(r"(\d),(\d)", r"\1\2", s)
    return re.sub(r"\s+", " ", s).strip()


def slides_for(lesson: dict, n: int) -> list[dict]:
    """Split the lesson into slides: a title slide, one per paragraph / bullet group, a 'try it' slide, the quiz."""
    out = [{"kind": "title", "head": lesson["title"], "lines": [],
            "say": f"Lesson {n}. {spoken(lesson['title'])}."}]
    blocks = [b.strip() for b in re.split(r"\n\s*\n", lesson["body"].strip()) if b.strip()]
    for b in blocks:
        lines, cur = [], ""
        for ln in b.splitlines():
            ln = ln.rstrip()
            if re.match(r"^\s*[-*]\s+", ln) or re.match(r"^\s*\d+\.\s+", ln):
                if cur:
                    lines.append(cur)
                cur = "• " + re.sub(r"^\s*([-*]|\d+\.)\s+", "", ln)
            else:
                cur = (cur + " " + ln.strip()).strip()
        if cur:
            lines.append(cur)
        lines = [plain(x) for x in lines]
        # keep slides readable: at most ~5 bullets
        for i in range(0, len(lines), 5):
            chunk = lines[i:i + 5]
            out.append({"kind": "body", "head": lesson["title"], "lines": chunk,
                        "say": " ".join(spoken(x.lstrip("• ")) + ("." if not x.rstrip().endswith((".", ":", "?", "!")) else "")
                                        for x in chunk)})
    if lesson.get("try"):
        out.append({"kind": "try", "head": "Try it in Aasha Signals", "lines": [plain(lesson["try"])],
                    "say": "Try it in Aasha Signals. " + spoken(lesson["try"])})
    q, opts, _, _ = lesson["quiz"]
    out.append({"kind": "quiz", "head": "Quick check", "lines": [plain(q)] + [f"{chr(65 + i)}.  {plain(o)}"
                                                                          for i, o in enumerate(opts)],
                "say": "Quick check. " + spoken(q) + " Pause the video, then answer below the video."})
    return out


def _bg(seed: int) -> Image.Image:
    img = Image.new("RGB", (W, H), "#0b1222")
    d = ImageDraw.Draw(img)
    for y in range(H):  # vertical gradient
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(11 + 20 * t), int(18 + 6 * t), int(34 + 40 * (1 - t))))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    acc = ACCENTS[seed % len(ACCENTS)]
    g.ellipse([W - 520, -260, W + 200, 420], fill=acc)
    g.ellipse([-300, H - 260, 380, H + 300], fill="#4c1d95")
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    img = Image.blend(img, glow, 0.28)
    d = ImageDraw.Draw(img)
    # faint chart line
    pts, y = [], H * 0.72
    for i in range(41):
        y += ((i * 37 + seed * 13) % 23 - 10) * 1.3 - 2.2
        pts.append((i * W / 40, y))
    d.line(pts, fill="#334155", width=4)
    return img


def render(slide: dict, n: int, idx: int, total: int) -> Image.Image:
    img = _bg(n)
    d = ImageDraw.Draw(img)
    acc = ACCENTS[n % len(ACCENTS)]
    # header bar: brand + lesson number
    d.text((48, 34), "Aasha Signals", font=ImageFont.truetype(BOLD, 30), fill="#facc15")
    d.text((48, 72), "Learn corner", font=ImageFont.truetype(FONT, 20), fill="#94a3b8")
    d.rounded_rectangle([W - 210, 36, W - 48, 80], 22, fill="#1e293b", outline=acc, width=2)
    d.text((W - 129, 58), f"Lesson {n}", font=ImageFont.truetype(BOLD, 22), fill=acc, anchor="mm")
    # progress
    d.rounded_rectangle([48, H - 34, W - 48, H - 26], 4, fill="#1e293b")
    d.rounded_rectangle([48, H - 34, 48 + (W - 96) * (idx + 1) / total, H - 26], 4, fill=acc)
    d.text((W - 48, H - 56), "For learning only. Not investment advice.", font=ImageFont.truetype(FONT, 16),
           fill="#64748b", anchor="rs")
    if slide["kind"] == "title":
        d.ellipse([W / 2 - 70, 170, W / 2 + 70, 310], fill=acc)
        d.text((W / 2, 240), str(n), font=ImageFont.truetype(BOLD, 72), fill="#0b1222", anchor="mm")
        f = ImageFont.truetype(BOLD, 52)
        y = 370
        for ln in textwrap.wrap(plain(slide["head"]), 34):
            d.text((W / 2, y), ln, font=f, fill="#f8fafc", anchor="mt")
            y += 66
        d.text((W / 2, y + 24), "Short video lesson", font=ImageFont.truetype(FONT, 26), fill="#94a3b8", anchor="mt")
        return img
    head_f = ImageFont.truetype(BOLD, 34)
    d.text((48, 130), plain(slide["head"]), font=head_f, fill=acc)
    d.line([(48, 182), (300, 182)], fill=acc, width=4)
    body_f = ImageFont.truetype(FONT, 31 if slide["kind"] != "quiz" else 30)
    y = 214
    for i, ln in enumerate(slide["lines"]):
        is_q = slide["kind"] == "quiz" and i == 0
        f = ImageFont.truetype(BOLD, 32) if is_q else body_f
        wrapped = textwrap.wrap(ln, 62 if not ln.startswith("• ") else 60)
        for j, w in enumerate(wrapped):
            x = 48 if (j == 0 or not ln.startswith("• ")) else 76
            d.text((x, y), w, font=f, fill="#f8fafc" if not is_q else "#fde68a")
            y += 44
        y += 16
    if slide["kind"] == "quiz":
        d.text((48, y + 10), "Answer it below the video ↓", font=ImageFont.truetype(BOLD, 26), fill=acc)
    return img


def tts(text: str, wav: Path, voice: str) -> float:
    subprocess.run([sys.executable, "-m", "piper", "-m", voice, "-f", str(wav), "--length-scale", "1.08"],
                   input=text.encode(), check=True, capture_output=True)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def build(n: int, lesson: dict, voice: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    sl = slides_for(lesson, n)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        parts = []
        for i, s in enumerate(sl):
            png, wav, mp4 = td / f"s{i}.png", td / f"s{i}.wav", td / f"s{i}.mp4"
            render(s, n, i, len(sl)).save(png)
            dur = tts(s["say"], wav, voice) + 0.9
            fade_out = max(dur - 0.35, 0)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(png), "-i", str(wav),
                            "-filter_complex",
                            f"[0:v]scale={W}:{H},fade=t=in:st=0:d=0.35,fade=t=out:st={fade_out:.2f}:d=0.35,"
                            f"format=yuv420p[v];[1:a]apad,aresample=44100[a]",
                            "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}", "-r", "24",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "30", "-tune", "stillimage",
                            "-c:a", "aac", "-b:a", "64k", "-ac", "1", str(mp4)], check=True)
            parts.append(mp4)
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        dst = OUT / f"lesson_{n:02d}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        "-movflags", "+faststart", str(dst)], check=True)
    return dst


if __name__ == "__main__":
    voice = sys.argv[1]
    only = [int(x) for x in sys.argv[2:]]
    for n, ls in enumerate(learn.LESSONS, 1):
        if only and n not in only:
            continue
        p = build(n, ls, voice)
        print(p.name, f"{p.stat().st_size / 1e6:.1f} MB")
