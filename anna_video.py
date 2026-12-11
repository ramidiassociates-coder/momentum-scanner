"""Weekend Market Masala: Aasha Anna's weekly talking video, in English, Telugu-English and Hindi-English.

Videos live in videos/anna/ with a manifest (videos/anna/episodes.json), newest first. The app shows the latest
episode at the top of the Market tab: open on Saturday and Sunday, folded into an expander on weekdays.
The generator that draws Anna and makes the video is in tools/anna_video/.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).parent
DIR = ROOT / "videos" / "anna"
LANG_NAMES = {"en": "English", "te": "Telugu-English", "hi": "Hindi-English"}


def episodes() -> list[dict]:
    try:
        eps = json.loads((DIR / "episodes.json").read_text(encoding="utf-8"))
        return [e for e in eps if any((ROOT / f).exists() for f in e.get("files", {}).values())]
    except Exception:
        return []


def latest() -> dict | None:
    eps = episodes()
    return eps[0] if eps else None


def is_weekend(now: dt.datetime) -> bool:
    return now.weekday() >= 5


def show(st, lang: str, now: dt.datetime) -> None:
    """Draw the video section. `lang` is the app language (en/te/hi), used as the default video language."""
    ep = latest()
    if not ep:
        return
    files = {k: v for k, v in ep["files"].items() if (ROOT / v).exists()}
    weekend = is_weekend(now)
    title = "🎬 Weekend Market Masala with Aasha Anna"
    box = st.container(border=True) if weekend else st.expander(f"{title}: {ep['week']}")
    with box:
        if weekend:
            st.markdown(f"### {title}")
            st.caption(f"{ep['week']} · {ep.get('summary', '')}")
        else:
            st.caption(ep.get("summary", ""))
        opts = [LANG_NAMES[k] for k in ("en", "te", "hi") if k in files]
        default = LANG_NAMES.get(lang if lang in files else "en", opts[0])
        pick = st.segmented_control("Video language", opts, default=default, key="anna_lang") or default
        code = [k for k, v in LANG_NAMES.items() if v == pick][0]
        left, mid, right = st.columns([1, 2, 1])
        with mid:
            st.video(str(ROOT / files[code]))
        st.caption("Anna explains the week's market in simple words, with a few jokes about the market's mood. "
                   "For learning only. Not investment advice or a recommendation to buy or sell.")
