"""One-off: post the 2026 market year review video as a Reel (approved by the person on 1 Jan 2027),
with the usual collab invite. Never posts twice."""
import json, os, sys, time
sys.path.insert(0, os.getcwd())
import instagram_reels as R
ref = os.environ["GITHUB_SHA"]
url = f"https://raw.githubusercontent.com/{R.REPO}/{ref}/social/special/review2026/review.mp4"
caption = open("social/special/review2026/caption.txt", encoding="utf-8").read().strip()
me = R.check()
head = caption.splitlines()[0].strip()
for m in R.ig("GET", f"{me['user_id']}/media", limit="40", fields="id,caption,permalink").get("data", []):
    if (m.get("caption") or "").strip().splitlines()[:1] == [head]:
        print(f"[review] already on Instagram: {m.get('permalink')}"); sys.exit(0)
collab = [h.strip().lstrip("@") for h in os.environ.get("IG_COLLABORATORS", "").split(",") if h.strip()]
p = dict(media_type="REELS", video_url=url, caption=caption, share_to_feed="true", thumb_offset="1500")
for attempt in range(2):
    try:
        print(f"[review] collaborator invite: {collab}")
        c = R.ig("POST", f"{me['user_id']}/media", collaborators=json.dumps(collab[:3]), **p)
    except RuntimeError as e:
        print(f"[review] refused with collaborators ({e}); posting without"); c = R.ig("POST", f"{me['user_id']}/media", **p)
    for _ in range(90):
        st = R.ig("GET", c["id"], fields="status_code,status")
        if st.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"): break
        time.sleep(10)
    print(f"[review] container: {st}")
    if st.get("status_code") == "FINISHED": break
else:
    raise SystemExit("[review] Instagram could not process the video")
mid = R.ig("POST", f"{me['user_id']}/media_publish", creation_id=c["id"])["id"]
print(f"[review] posted: {R.ig('GET', mid, fields='permalink').get('permalink')}")
time.sleep(5)
print(f"[review] collab: {R.ig('GET', f'{mid}/collaborators').get('data')}")
