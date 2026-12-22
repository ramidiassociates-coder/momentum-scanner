"""One-off: post social/special/2026-12-22-market-fall.mp4 as a Reel (collab invite as usual), then record it
in social/posted.json on main so the one-Reel-a-day limit counts it."""
import json, os, sys, time, subprocess, datetime as dt
sys.path.insert(0, os.getcwd())
import instagram_reels as R
ref = os.environ["GITHUB_SHA"]
base = f"https://raw.githubusercontent.com/{R.REPO}/{ref}/social/special/2026-12-22-market-fall"
caption = open("social/special/2026-12-22-market-fall.txt", encoding="utf-8").read().strip()
me = R.check()
head = caption.splitlines()[0].strip()
for m in R.ig("GET", f"{me['user_id']}/media", limit="40", fields="id,caption,permalink").get("data", []):
    if (m.get("caption") or "").strip().splitlines()[:1] == [head]:
        print(f"[special] already on Instagram: {m.get('permalink')}"); sys.exit(0)
collab = [h.strip().lstrip("@") for h in os.environ.get("IG_COLLABORATORS", "").split(",") if h.strip()]
p = dict(media_type="REELS", video_url=f"{base}.mp4", caption=caption, share_to_feed="true", cover_url=f"{base}-cover.jpg")
try:
    print(f"[special] collaborator invite: {collab}")
    c = R.ig("POST", f"{me['user_id']}/media", collaborators=json.dumps(collab[:3]), **p)
except RuntimeError as e:
    print(f"[special] refused with collaborators ({e}); posting without"); c = R.ig("POST", f"{me['user_id']}/media", **p)
for _ in range(60):
    time.sleep(15)
    st = R.ig("GET", c["id"], fields="status_code,status")
    if st.get("status_code") == "FINISHED": break
    if st.get("status_code") in ("ERROR", "EXPIRED"): raise SystemExit(f"Instagram could not process it: {st}")
mid = R.ig("POST", f"{me['user_id']}/media_publish", creation_id=c["id"])["id"]
link = R.ig("GET", mid, fields="permalink").get("permalink")
print(f"[special] posted: {link}")
g = lambda *a: subprocess.run(["git", *a], check=True)
g("config", "user.name", "daily-scan-bot"); g("config", "user.email", "actions@users.noreply.github.com")
for attempt in range(4):
    g("fetch", "origin", "main"); g("checkout", "-B", "rec", "origin/main")
    posted = json.load(open("social/posted.json"))
    posted.append({"id": "2026-12-22-special-market-fall", "media_id": mid, "permalink": link,
                   "posted_at": dt.datetime.now(R.IST).isoformat(timespec="minutes")})
    json.dump(posted, open("social/posted.json", "w"), indent=2, ensure_ascii=False); open("social/posted.json", "a").write("\n")
    g("add", "social/posted.json"); g("commit", "-m", "Instagram: special market-fall Reel posted")
    if subprocess.run(["git", "push", "origin", "HEAD:main"]).returncode == 0: break
    time.sleep(5)
