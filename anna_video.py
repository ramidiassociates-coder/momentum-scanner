"""Aasha Anna's talking videos with Aasha and Jai Veer, in English, Telugu-English and Hindi-English.

- Weekend Market Masala (videos/anna/episodes.json): the week's market story, newest first.
- Anna's Class (videos/anna/class.json): daily lessons where Anna teaches the kids the market from scratch.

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
INSTAGRAM_URL = "https://instagram.com/ramidiandassociates"
INSTAGRAM_HANDLE = "@ramidiandassociates"
LANG_NAMES = {"en": "English", "te": "Telugu-English", "hi": "Hindi-English"}


def episodes() -> list[dict]:
    try:
        eps = json.loads((DIR / "episodes.json").read_text(encoding="utf-8"))
        return [e for e in eps if any((ROOT / f).exists() for f in e.get("files", {}).values())]
    except Exception:
        return []


def class_episodes() -> list[dict]:
    """Anna's Class lessons, newest first."""
    try:
        eps = json.loads((DIR / "class.json").read_text(encoding="utf-8"))
        eps = [e for e in eps if any((ROOT / f).exists() for f in e.get("files", {}).values())]
        return sorted(eps, key=lambda e: e.get("ep", 0), reverse=True)
    except Exception:
        return []


def _player(st, files: dict, lang: str, key: str) -> None:
    opts = [LANG_NAMES[k] for k in ("en", "te", "hi") if k in files]
    default = LANG_NAMES.get(lang if lang in files else "en", opts[0])
    pick = st.segmented_control("Video language", opts, default=default, key=key) or default
    code = [k for k, v in LANG_NAMES.items() if v == pick][0]
    left, mid, right = st.columns([1, 2, 1])
    with mid:
        st.video(str(ROOT / files[code]))


def show_class(st, lang: str, now: dt.datetime) -> None:
    """Anna's Class: open on weekdays, folded on weekends (when the weekend video takes the top spot)."""
    eps = class_episodes()
    if not eps:
        return
    title = "📚 Anna's Class with Aasha & Jai Veer"
    box = st.expander(f"{title}: Episode {eps[0]['ep']}") if is_weekend(now) else st.container(border=True)
    with box:
        if not is_weekend(now):
            st.markdown(f"### {title}")
        names = [f"Episode {e['ep']}: {e['title']}" for e in eps]
        pick = st.selectbox("Episode", names, index=0, key="anna_class_ep") if len(eps) > 1 else names[0]
        ep = eps[names.index(pick)]
        if len(eps) == 1:
            st.markdown(f"**{pick}**")
        st.caption(ep.get("summary", ""))
        files = {k: v for k, v in ep["files"].items() if (ROOT / v).exists()}
        _player(st, files, lang, "anna_class_lang")
        st.caption("Anna teaches Aasha and Jai Veer the stock market from scratch, one topic at a time. "
                   "For learning only. Not investment advice.")
        follow_button(st, "insta_class")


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
        _player(st, files, lang, "anna_lang")
        st.caption("Aasha and Jai Veer ask, Anna explains the week's market in simple words, with a few jokes. "
                   "For learning only. Not investment advice or a recommendation to buy or sell.")
        follow_button(st, "insta_weekend")


def follow_button(st, key: str) -> None:
    """'Follow us on Instagram' link, so viewers get new episodes in their feed."""
    st.link_button(f"📸 Follow {INSTAGRAM_HANDLE} on Instagram for a new video every day", INSTAGRAM_URL,
                   width="stretch", key=key)


def banner(st, now: dt.datetime, on_watch, phone: bool = False) -> None:
    """Eye-catching strip above the tabs: the newest video, a Watch button (opens the Market tab, where the
    videos are at the top) and a Follow-on-Instagram button. Never raises."""
    try:
        cls, wk = class_episodes(), latest()
        if not cls and not wk:
            return
        if is_weekend(now) and wk:
            tag, line = "🎬 WEEKEND SPECIAL", f"Weekend Market Masala: {wk.get('week', 'this week')}"
        else:
            e = cls[0]
            tag, line = "📚 NEW LESSON", f"Anna's Class, Episode {e['ep']}: {e['title']}"
        sub = "" if phone else ("<div style='font-size:15px;opacity:.9;margin-top:4px'>Aasha and Jai Veer ask, "
                                "Aasha Anna explains the stock market in simple words. English, Telugu and Hindi.</div>")
        st.markdown(
            "<div style='background:linear-gradient(90deg,#4c1d95,#be185d,#f59e0b);border-radius:16px;"
            "padding:14px 18px;color:#fff;margin:4px 0 8px 0'>"
            "<span style='background:#facc15;color:#111827;font-weight:800;font-size:12px;padding:3px 10px;"
            f"border-radius:999px'>{tag}</span>"
            f"<div style='font-weight:800;font-size:{18 if phone else 22}px;margin-top:6px'>▶️ {line}</div>{sub}</div>",
            unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        with c1:
            st.button("▶️ Watch the video", type="primary", width="stretch", key="banner_watch", on_click=on_watch)
        with c2:
            st.link_button(f"📸 Follow {INSTAGRAM_HANDLE}", INSTAGRAM_URL, width="stretch", key="banner_insta")
    except Exception as e:
        print("[anna banner]", repr(e))
