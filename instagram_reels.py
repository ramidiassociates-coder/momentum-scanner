"""Post approved Anna's Class videos to Instagram as Reels, automatically (Instagram's official API).

How it works
- Videos are the files the app already plays (videos/anna/...); Instagram fetches them from the public repository.
- social/reels.json lists each post: date (IST), kind, language, video path, caption, and "approved".
  Only entries with "approved": true are ever posted. Posted ones are recorded in social/posted.json.
- The "Instagram reels" GitHub Action posts the approved videos due that day: the full episode in the evening
  (slot "main") and, from entries with "slot": "short", a Hindi/Telugu cut under 1 minute at lunchtime.

    python instagram_reels.py --check             # is the token working? which account? when does it expire?
    python instagram_reels.py --publish           # post today's approved video (if any)
    python instagram_reels.py --publish --dry-run # show what would be posted, post nothing
    python instagram_reels.py --publish --slot short  # post today's short Reel now
    python instagram_reels.py --refresh           # renew the 60-day token (and save it, if GH_SECRETS_TOKEN is set)

Settings (GitHub repository secrets)
    IG_ACCESS_TOKEN    the access token from the Meta app. Either a system-user token from "API setup with Unified
                       login" (starts with EAA, never expires) or an Instagram-login token (starts with IG, 60 days)
    IG_USER_ID         the Instagram account ID; needed with an EAA token if it can't be found automatically
    IG_COLLABORATORS   optional repository variable: up to 3 Instagram handles (comma-separated) invited as
                       collaborators on every Reel; they accept once in their Instagram app
    GH_SECRETS_TOKEN   optional: a fine-grained GitHub token with "Secrets: read and write" on this repository,
                       so the renewed Instagram token is saved automatically and never expires
Content rule: education only, never buy/sell calls; every caption ends with the "not investment advice" line.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).parent
QUEUE = ROOT / "social" / "reels.json"
POSTED = ROOT / "social" / "posted.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "ramidiassociates-coder/momentum-scanner")
API_VERSION = os.environ.get("IG_API_VERSION", "v23.0")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
DISCLAIMER = "Learning only, not investment advice."


def today_ist() -> dt.date:
    return dt.datetime.now(IST).date()


def token() -> str:
    t = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not t:
        sys.exit("IG_ACCESS_TOKEN is not set. Follow docs/INSTAGRAM.md, section 'Automatic posting'.")
    return t


def facebook_token() -> bool:
    """Facebook-style tokens (system-user token from 'API setup with Unified login' or Facebook login) start
    with EAA and use graph.facebook.com; Instagram-login tokens start with IG and use graph.instagram.com."""
    return token().startswith("EAA")


def host() -> str:
    return f"https://graph.{'facebook' if facebook_token() else 'instagram'}.com/{API_VERSION}"


def ig(method: str, path: str, **params) -> dict:
    params["access_token"] = token()
    r = requests.request(method, f"{host()}/{path}", params=params, timeout=120)
    try:
        js = r.json()
    except ValueError:
        js = {"error": {"message": r.text[:300]}}
    if not r.ok or "error" in js:
        msg = js.get("error", {}).get("message", r.text[:300])
        raise RuntimeError(f"Instagram API {path}: {msg}")
    return js


def load(path: Path) -> list:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save(path: Path, data: list):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ token
def ig_user_id() -> str:
    """The Instagram professional account's ID (Facebook-style tokens only): the account assigned to the
    system user, else one linked to a Page the token can see. IG_USER_ID picks one if there are several."""
    found: list[tuple[str, str]] = []
    try:   # system-user token from "API setup with Unified login"
        for a in ig("GET", "me/assigned_instagram_accounts", fields="id,username").get("data", []):
            found.append((a["id"], a.get("username", "")))
    except RuntimeError:
        pass
    if not found:
        try:   # user token: Pages with a linked Instagram account
            for p in ig("GET", "me/accounts", fields="instagram_business_account{id,username}").get("data", []):
                acc = p.get("instagram_business_account")
                if acc:
                    found.append((acc["id"], acc.get("username", "")))
        except RuntimeError:
            pass
    want = os.environ.get("IG_USER_ID", "").strip()
    if want and (want in {i for i, _ in found} or not found):
        return want
    if found:
        if want:
            print(f"[reels] IG_USER_ID doesn't match the account this token can post to; using @{found[0][1]} "
                  f"(id {found[0][0]}). You can update or delete the IG_USER_ID secret.")
        return found[0][0]
    sys.exit("No Instagram account found for this token. In the Meta app, make sure the Instagram account is "
             "added to the configuration's assets, then generate the token again.")


def check() -> dict:
    if facebook_token():
        uid = ig_user_id()
        me = ig("GET", uid, fields="id,username")
        me["user_id"] = me["id"]
        print(f"[reels] connected to @{me.get('username')} via the Facebook API (system-user token, no expiry), "
              f"id {uid}")
        return me
    me = ig("GET", "me", fields="user_id,username,account_type")
    print(f"[reels] connected to @{me.get('username')} ({me.get('account_type')}), id {me.get('user_id')}")
    return me


def refresh() -> str | None:
    if facebook_token():
        print("[reels] system-user / Facebook token: nothing to renew")
        return None
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": token()}, timeout=60)
    js = r.json()
    if "access_token" not in js:
        raise RuntimeError(f"token refresh failed: {js.get('error', js)}")
    days = int(js.get("expires_in", 0)) // 86400
    print(f"[reels] token renewed, valid {days} more days")
    gh = os.environ.get("GH_SECRETS_TOKEN", "").strip()
    if gh:
        save_secret("IG_ACCESS_TOKEN", js["access_token"], gh)
        print("[reels] new token saved to the IG_ACCESS_TOKEN secret")
    else:
        print("[reels] GH_SECRETS_TOKEN not set: the renewal can't be saved, so the token in the secret still "
              "expires 60 days after you made it. Make a new one in the Meta app before then.")
    return js["access_token"]


def save_secret(name: str, value: str, gh_token: str):
    from nacl import encoding, public
    h = {"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json"}
    key = requests.get(f"https://api.github.com/repos/{REPO}/actions/secrets/public-key", headers=h, timeout=30)
    key.raise_for_status()
    k = key.json()
    box = public.SealedBox(public.PublicKey(k["key"].encode(), encoding.Base64Encoder()))
    enc = base64.b64encode(box.encrypt(value.encode())).decode()
    r = requests.put(f"https://api.github.com/repos/{REPO}/actions/secrets/{name}", headers=h, timeout=30,
                     json={"encrypted_value": enc, "key_id": k["key_id"]})
    r.raise_for_status()


def diagnose():
    """Print what the token can see (IDs and names only, never the token) to find the right Instagram ID."""
    def tryit(label, path, **kw):
        try:
            print(f"[diag] {label}: {json.dumps(ig('GET', path, **kw))[:600]}")
        except Exception as e:
            print(f"[diag] {label}: FAILED {str(e)[:300]}")
    print(f"[diag] token type: {'Facebook/system-user (EAA)' if facebook_token() else 'Instagram login'}, "
          f"length {len(token())}, IG_USER_ID set: {bool(os.environ.get('IG_USER_ID', '').strip())}, "
          f"IG_USER_ID digits: {len(os.environ.get('IG_USER_ID', '').strip())}")
    tryit("me", "me", fields="id,name")
    tryit("assigned Instagram accounts", "me/assigned_instagram_accounts", fields="id,username")
    tryit("permissions", "me/permissions")
    tryit("pages", "me/accounts", fields="name,instagram_business_account{id,username}")
    try:
        biz = ig("GET", "me/businesses", fields="id,name").get("data", [])
        print(f"[diag] businesses: {biz}")
        for b in biz:
            tryit(f"business {b['name']} instagram_business_accounts", f"{b['id']}/instagram_business_accounts",
                  fields="id,username")
            tryit(f"business {b['name']} owned_instagram_accounts", f"{b['id']}/owned_instagram_accounts",
                  fields="id,username")
    except Exception as e:
        print(f"[diag] businesses: FAILED {str(e)[:300]}")
    uid = os.environ.get("IG_USER_ID", "").strip()
    if uid:
        tryit("IG_USER_ID as Instagram business account", uid, fields="id,username")


# ------------------------------------------------------------------ video hosting
def video_url(path: str) -> str:
    """Public direct link to a video committed to the repository (the same files the app plays)."""
    url = f"https://raw.githubusercontent.com/{REPO}/main/{path}"
    r = requests.head(url, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"video {path} is not on the main branch yet ({r.status_code})")
    return url


def cover_url(item: dict) -> str | None:
    """Public link to the Reel's cover image (big episode title on a frame of the video).
    Uses item["cover"] if given; otherwise makes social/covers/<id>.jpg, pushes it to main and returns its link.
    Returns None (post without a cover) if anything goes wrong."""
    import subprocess
    try:
        rel = item.get("cover") or f"social/covers/{item['id']}.jpg"
        if not (ROOT / rel).exists():
            import tempfile
            import reel_cover
            kicker, title = reel_cover.split_caption(item["caption"].strip().splitlines()[0])
            kicker, title = item.get("cover_kicker", kicker), item.get("cover_title", title)
            with tempfile.TemporaryDirectory() as td:
                vid = Path(td) / "v.mp4"
                src = ROOT / item["file"]
                if src.exists():
                    vid = src
                else:
                    vid.write_bytes(requests.get(video_url(item["file"]), timeout=300).content)
                reel_cover.make(vid, ROOT / rel, kicker, title)
            print(f"[reels] cover made: {kicker} / {title}")
        url = f"https://raw.githubusercontent.com/{REPO}/main/{rel}"
        if requests.head(url, timeout=30).status_code != 200:
            git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True, text=True)
            git("config", "user.name", "daily-scan-bot")
            git("config", "user.email", "actions@users.noreply.github.com")
            git("add", rel)
            git("commit", "-m", f"Reel cover {item['id']}")
            git("pull", "--rebase", "-X", "theirs", "origin", "main")
            git("push", "origin", "HEAD:main")
            for _ in range(24):   # the raw link can take a few seconds to appear
                time.sleep(5)
                if requests.head(url, timeout=30).status_code == 200:
                    break
            else:
                raise RuntimeError("cover not reachable yet")
        return url
    except Exception as e:
        print(f"[reels] posting without a cover: {e}")
        return None


# ------------------------------------------------------------------ publish
def slot_of(item: dict) -> str:
    """'main' = the full episode in the evening; 'short' = the under-1-minute Hindi/Telugu Reel at lunchtime."""
    return item.get("slot", "main")


def due(queue: list, posted: list, day: dt.date, slot: str = "main") -> dict | None:
    done = {p["id"] for p in posted}
    by_id = {q["id"]: q for q in queue}
    done_files = {by_id[i]["file"] for i in done if i in by_id}   # never post the same video twice
    ready = [q for q in queue if q.get("approved") is True and q["id"] not in done and q["file"] not in done_files
             and slot_of(q) == slot
             and day - dt.timedelta(days=2) <= dt.date.fromisoformat(q["date"]) <= day]
    # today's post first; a post missed in the last 2 days (e.g. approved late) goes out after it
    ready.sort(key=lambda q: (q["date"] != day.isoformat(), q["date"]))
    return ready[0] if ready else None


def publish(dry_run: bool = False, slot: str = "main") -> bool:
    queue, posted = load(QUEUE), load(POSTED)
    item = due(queue, posted, today_ist(), slot)
    if not item:
        print(f"[reels] nothing approved is due today ({slot} slot)")
        return False
    caption = item["caption"].rstrip()
    if DISCLAIMER.lower() not in caption.lower():
        caption += "\n\n" + DISCLAIMER
    print(f"[reels] due: {item['id']} ({item['file']})")
    if dry_run:
        print(caption)
        return False
    me = check()
    url = video_url(item["file"])
    cover = cover_url(item)
    extra = {"cover_url": cover} if cover else {}
    collab = item.get("collaborators") or [h.strip().lstrip("@") for h in
                                           os.environ.get("IG_COLLABORATORS", "").split(",") if h.strip()]
    if collab:   # invites these accounts as collaborators: once they accept, the Reel shows on their profile too
        extra["collaborators"] = json.dumps(collab[:3])
        print(f"[reels] collaborator invite: {', '.join('@' + h for h in collab[:3])}")
    try:
        c = ig("POST", f"{me['user_id']}/media", media_type="REELS", video_url=url, caption=caption,
               share_to_feed="true", **extra)
    except RuntimeError as e:
        if not extra:
            raise
        print(f"[reels] refused with extras ({e}); trying without the collaborator invite")
        extra.pop("collaborators", None)
        try:
            c = ig("POST", f"{me['user_id']}/media", media_type="REELS", video_url=url, caption=caption,
                   share_to_feed="true", **extra)
        except RuntimeError:
            c = ig("POST", f"{me['user_id']}/media", media_type="REELS", video_url=url, caption=caption,
                   share_to_feed="true")
    cid = c["id"]
    for _ in range(60):   # Instagram downloads and processes the video: usually 1-3 minutes
        time.sleep(15)
        st = ig("GET", cid, fields="status_code,status")
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {st.get('status')}")
    else:
        raise RuntimeError("Instagram took more than 15 minutes to process the video")
    pub = ig("POST", f"{me['user_id']}/media_publish", creation_id=cid)
    link = ig("GET", pub["id"], fields="permalink").get("permalink", "")
    posted.append({"id": item["id"], "media_id": pub["id"], "permalink": link,
                   "posted_at": dt.datetime.now(IST).isoformat(timespec="minutes")})
    save(POSTED, posted)
    print(f"[reels] posted: {link}")
    if slot != "main":   # the WhatsApp kit is for the evening episode only
        return True
    try:
        whatsapp_kit(item, link)
    except Exception as e:   # never fail the post because of this
        print(f"[reels] WhatsApp status kit not created: {e}")
    return True


PROFILE = "https://instagram.com/ramidiandassociates"

# Best time to post (IST) for each day, for the most reach with the Indian audience. Reels get the most views
# in the evening after work and classes (7-9 PM, best Tue-Thu); Friday evenings start later; on Saturday people
# scroll around lunch (11 AM-1 PM), on Sunday in the early evening (5-7 PM). Change here and in the workflow crons.
POST_TIME = {0: (20, 0),    # Monday 8 PM
             1: (19, 0),    # Tuesday 7 PM
             2: (19, 30),   # Wednesday 7:30 PM
             3: (20, 0),    # Thursday 8 PM
             4: (20, 30),   # Friday 8:30 PM
             5: (12, 0),    # Saturday 12 noon
             6: (18, 0)}    # Sunday 6 PM
# Second, shorter Reel each day (slot "short"): a Hindi or Telugu cut under 1 minute, at lunchtime when people
# scroll on breaks. Short Reels are watched to the end more often, which is what gets them shown to new people.
SHORT_TIME = {0: (13, 0), 1: (13, 0), 2: (13, 0), 3: (13, 0), 4: (13, 0),
              5: (18, 0),   # Saturday 6 PM (the episode posts at 12 noon)
              6: (13, 0)}
EARLY_START_MIN = 75   # a scheduled run that starts up to this many minutes early waits for the posting time


def post_time(day: dt.date, slot: str = "main") -> dt.datetime:
    h, m = (SHORT_TIME if slot == "short" else POST_TIME)[day.weekday()]
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=IST)


def post_time_label(day: dt.date, slot: str = "main") -> str:
    t = post_time(day, slot)
    if (t.hour, t.minute) == (12, 0):
        return "12 noon"
    return t.strftime("%I:%M %p").lstrip("0").replace(":00", "")


def posted_today(slot: str) -> bool:
    today = today_ist().isoformat()
    slots = {q["id"]: slot_of(q) for q in load(QUEUE)}
    return any(str(p.get("posted_at", "")).startswith(today) and slots.get(p["id"], "main") == slot
               for p in load(POSTED))


def scheduled():
    """What a scheduled run does: find the slot (short at lunchtime, main episode in the evening) whose time is
    near, wait for it and post; after it (GitHub often starts runs late), post at once. One Reel per slot a day,
    and a late run never posts a slot once the next slot's window has opened."""
    import time
    now = dt.datetime.now(IST)
    early = dt.timedelta(minutes=EARLY_START_MIN)
    slots = sorted(("short", "main"), key=lambda sl: post_time(now.date(), sl))
    for i, slot in enumerate(slots):
        target = post_time(now.date(), slot)
        if now < target - early:
            continue
        if i + 1 < len(slots) and now >= post_time(now.date(), slots[i + 1]) - early:
            continue   # too late for this slot: the next one's turn
        if posted_today(slot):
            print(f"[reels] the {slot} Reel was already posted today")
            continue
        if not due(load(QUEUE), load(POSTED), now.date(), slot):
            print(f"[reels] nothing approved is due for the {slot} slot")
            continue
        if now < target:
            wait = (target - now).total_seconds()
            print(f"[reels] waiting {int(wait // 60)} min for the {slot} posting time "
                  f"({post_time_label(now.date(), slot)} IST)")
            time.sleep(wait)
            if posted_today(slot):
                print(f"[reels] the {slot} Reel was posted while waiting")
                return
        publish(False, slot)
        return
    print("[reels] no slot is due now")


def morning_teaser() -> bool:
    """Morning WhatsApp status kit for tonight's Reel: teaser + caption with the profile link (the Reel's own
    link only exists after it posts in the evening)."""
    item = due(load(QUEUE), load(POSTED), today_ist())
    if not item or item["date"] != today_ist().isoformat():
        print("[reels] no Reel due tonight: no morning teaser")
        return False
    gh = os.environ.get("GITHUB_TOKEN", "").strip()
    h = {"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"}
    first = item["caption"].strip().splitlines()[0]
    title = f"🌅 WhatsApp status for this morning: {first[:70]}"
    existing = requests.get(f"https://api.github.com/repos/{REPO}/issues", headers=h, timeout=30,
                            params={"state": "all", "per_page": 30}).json()
    if any(i.get("title") == title for i in existing if isinstance(i, dict)):
        print("[reels] morning teaser already sent")
        return False
    at = post_time_label(today_ist())
    when = "tonight" if post_time(today_ist()).hour >= 17 else "today"
    whatsapp_kit(item, PROFILE, title=title,
                 intro=f"{when.capitalize()} at {at} on Instagram: **{first}**. Post this teaser as your status this morning.",
                 suffix=f"\n🕖 New episode {when} on Instagram")   # no exact time: GitHub can start runs late
    return True


def whatsapp_kit(item: dict, link: str, title: str | None = None, intro: str | None = None, suffix: str = ""):
    """Open a GitHub issue (GitHub e-mails and notifies the owner) with the teaser and a ready WhatsApp caption,
    so the status can be posted from the phone in a minute. WhatsApp has no way to post a status automatically."""
    gh = os.environ.get("GITHUB_TOKEN", "").strip()
    if not gh:
        return
    owner = REPO.split("/")[0]
    first = item["caption"].strip().splitlines()[0]
    wa = (item.get("wa_caption") or first).strip()
    wa = wa.split("👉")[0].rstrip() + f" 👉 {link}{suffix}\n\n{DISCLAIMER}"
    teaser = item.get("teaser")
    video = (f"https://raw.githubusercontent.com/{REPO}/main/{teaser}" if teaser
             else f"https://raw.githubusercontent.com/{REPO}/main/{item['file']}")
    body = "\n".join([
        f"@{owner} " + (intro or f"today's Reel is live: {link}"), "",
        "### Post it as your WhatsApp status (1 minute, on your phone)",
        f"1. Download the {'teaser' if teaser else 'video'}: [tap here]({video}) (it saves to your phone).",
        "2. Copy the caption below.",
        "3. WhatsApp > **Updates** > **+ (Status)** > pick the video > paste the caption > send.", "",
        "**Caption to copy:**", "", "```", wa, "```", "",
        "_Close this issue once it's posted (optional)._"])
    h = {"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"}
    r = requests.post(f"https://api.github.com/repos/{REPO}/issues", headers=h, timeout=30,
                      json={"title": title or f"📱 WhatsApp status ready: {first[:80]}", "body": body})
    r.raise_for_status()
    print(f"[reels] WhatsApp status kit: {r.json().get('html_url')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--diagnose", action="store_true")
    ap.add_argument("--morning", action="store_true")
    ap.add_argument("--scheduled", action="store_true")
    ap.add_argument("--slot", choices=["main", "short"], default="main")
    a = ap.parse_args()
    if a.scheduled:
        scheduled()
    if a.morning:
        morning_teaser()
    if a.diagnose:
        diagnose()
    if a.check:
        try:
            check()
        except (RuntimeError, SystemExit) as e:
            print(f"[reels] check failed: {e}")
            diagnose()
            raise SystemExit(1)
    if a.refresh:
        refresh()
    if a.publish:
        publish(a.dry_run, a.slot)
