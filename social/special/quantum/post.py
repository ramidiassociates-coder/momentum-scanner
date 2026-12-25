"""One-off: post the 9-slide quantum computer swipe post (approved by the person for 26 Dec 2026, 12 noon IST),
with the usual collab invite. Never posts before noon IST and never twice."""
import datetime as dt, json, os, sys, time
sys.path.insert(0, os.getcwd())
import instagram_reels as R
now = dt.datetime.now(R.IST)
if now < dt.datetime(2026, 12, 26, 12, 0, tzinfo=R.IST):
    wait = (dt.datetime(2026, 12, 26, 12, 0, tzinfo=R.IST) - now).total_seconds()
    if wait > 20 * 60:
        raise SystemExit(f"[swipe] too early ({now:%d %b %H:%M} IST): not posting")
    print(f"[swipe] waiting {int(wait)}s for 12 noon IST"); time.sleep(wait)
ref = os.environ["GITHUB_SHA"]
base = f"https://raw.githubusercontent.com/{R.REPO}/{ref}/social/special/quantum"
caption = open("social/special/quantum/caption.txt", encoding="utf-8").read().strip()
me = R.check()
head = caption.splitlines()[0].strip()
for m in R.ig("GET", f"{me['user_id']}/media", limit="40", fields="id,caption,media_type,permalink").get("data", []):
    if m.get("media_type") == "CAROUSEL_ALBUM" and (m.get("caption") or "").strip().splitlines()[:1] == [head]:
        print(f"[swipe] already on Instagram: {m.get('permalink')}"); sys.exit(0)
kids = [R.ig("POST", f"{me['user_id']}/media", image_url=f"{base}/slide_{i}.jpg", is_carousel_item="true")["id"]
        for i in range(1, 10)]
time.sleep(10)
collab = [h.strip().lstrip("@") for h in os.environ.get("IG_COLLABORATORS", "").split(",") if h.strip()]
p = dict(media_type="CAROUSEL", children=",".join(kids), caption=caption)
try:
    print(f"[swipe] collaborator invite: {collab}")
    c = R.ig("POST", f"{me['user_id']}/media", collaborators=json.dumps(collab[:3]), **p)
except RuntimeError as e:
    print(f"[swipe] refused with collaborators ({e}); posting without"); c = R.ig("POST", f"{me['user_id']}/media", **p)
for _ in range(30):
    st = R.ig("GET", c["id"], fields="status_code,status")
    if st.get("status_code") in (None, "FINISHED"): break
    if st.get("status_code") in ("ERROR", "EXPIRED"): raise SystemExit(f"carousel failed: {st}")
    time.sleep(5)
mid = R.ig("POST", f"{me['user_id']}/media_publish", creation_id=c["id"])["id"]
print(f"[swipe] posted: {R.ig('GET', mid, fields='permalink').get('permalink')}")
time.sleep(5)
print(f"[swipe] collab: {R.ig('GET', f'{mid}/collaborators').get('data')}")
