"""Cover image (thumbnail) for an Instagram Reel: a frame from the video with a big, clear episode title.

    python reel_cover.py VIDEO OUT.jpg "EPISODE 3" "What are NSE and BSE?"
Used by instagram_reels.py before each post. 1080 x 1920 JPEG; the title sits in the middle band so it also
reads in the 4:5 / 1:1 profile-grid crop.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).parent
W, H = 1080, 1920
GOLD, NAVY, WHITE = "#facc15", "#0b1222", "#f8fafc"


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    names = ["Inter-ExtraBold", "Inter-Bold"] if bold else ["Inter-SemiBold", "Inter-Medium"]
    for d in ("/usr/share/fonts/opentype/inter", "/usr/share/fonts/truetype/inter"):
        for n in names:
            for ext in ("otf", "ttf"):
                p = Path(d) / f"{n}.{ext}"
                if p.exists():
                    return ImageFont.truetype(str(p), size)
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)


def frame(video: Path, at: float | None = None) -> Image.Image:
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(video)], capture_output=True, text=True, check=True).stdout.strip())
    at = at if at is not None else min(max(dur * 0.3, 4.0), dur - 1)   # after the logo intro, kids on screen
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "f.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
                        str(out)], check=True)
        return Image.open(out).convert("RGB").resize((W, H), Image.LANCZOS)


def split_caption(first_line: str) -> tuple[str, str]:
    """('EPISODE 2', 'What is a share?') from "Anna's Class, Episode 2: What is a share? 🍰"."""
    s = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", first_line).strip()
    m = re.search(r"Episode\s+(\d+)\s*[:\-–]\s*(.+)", s, re.I)
    if m:
        return f"EPISODE {m.group(1)}", m.group(2).strip()
    if "masala" in s.lower():
        return "WEEKEND MARKET MASALA", "This week's market story"
    return "ANNA'S CLASS", s


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur] if cur else lines


def make(video: Path, out: Path, kicker: str, title: str) -> Path:
    src = frame(video)
    # background: the frame, heavily blurred and darkened; the characters (sharp) in the lower half
    img = Image.blend(src.filter(ImageFilter.GaussianBlur(40)), Image.new("RGB", (W, H), NAVY), 0.55)
    chars = src.crop((0, 900, W, 1640))          # the three characters; leaves out the top panel and subtitles
    mask = Image.new("L", chars.size, 255)
    md = ImageDraw.Draw(mask)
    for y in range(120):                          # soft top edge
        md.line([(0, y), (W, y)], fill=int(255 * y / 120))
    img.paste(chars, (0, 1060), mask)
    d = ImageDraw.Draw(img)
    logo = Image.open(ROOT / "assets" / "icon_512.png").convert("RGBA").resize((150, 150), Image.LANCZOS)
    img.paste(logo, ((W - 150) // 2, 230), logo)
    d.text((W / 2, 410), "Aasha Signals", font=font(46), fill=WHITE, anchor="mt")
    kf = font(56)
    tw = d.textlength(kicker, font=kf)
    y0 = 520
    d.rounded_rectangle([(W - tw) / 2 - 44, y0, (W + tw) / 2 + 44, y0 + 100], 50, fill=GOLD)
    d.text((W / 2, y0 + 50), kicker, font=kf, fill=NAVY, anchor="mm")
    size = 120
    while True:
        tf = font(size)
        lines = wrap(d, title, tf, W - 120)
        if len(lines) <= 3 or size <= 72:
            break
        size -= 8
    y = y0 + 150
    for ln in lines:
        d.text((W / 2 + 5, y + 5), ln, font=tf, fill="#000000", anchor="mt")
        d.text((W / 2, y), ln, font=tf, fill=WHITE, anchor="mt")
        y += int(size * 1.15)
    band = Image.new("L", (W, H), 0)
    ImageDraw.Draw(band).rectangle([0, 1730, W, H], fill=200)
    img = Image.composite(Image.new("RGB", (W, H), NAVY), img, band.filter(ImageFilter.GaussianBlur(20)))
    d = ImageDraw.Draw(img)
    d.text((W / 2, 1790), "Learn the market in 1 minute · learning only", font=font(38, False), fill="#e2e8f0",
           anchor="mt")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=90)
    return out


if __name__ == "__main__":
    make(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
