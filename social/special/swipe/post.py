"""One-off: delete the combined market-fall video Reel, then post the same content as a 10-slide swipe post
(collab invite as usual)."""
import json, os, sys, time
sys.path.insert(0, os.getcwd())
import requests
import instagram_reels as R
OLD = "18065255414584810"   # the video Reel posted earlier today
ref = os.environ["GITHUB_SHA"]
base = f"https://raw.githubusercontent.com/{R.REPO}/{ref}/social/special/swipe"
caption = open("social/special/swipe/caption.txt", encoding="utf-8").read().strip()
me = R.check()
try:
    r = requests.delete(f"https://graph.facebook.com/v23.0/{OLD}", params={"access_token": R.token()}, timeout=60)
    print(f"[swipe] delete old video Reel: {r.status_code} {r.text[:300]}")
except Exception as e:
    print(f"[swipe] delete old video Reel failed: {e}")
head = caption.splitlines()[0].strip()
for m in R.ig("GET", f"{me['user_id']}/media", limit="40", fields="id,caption,media_type,permalink").get("data", []):
    if m.get("media_type") == "CAROUSEL_ALBUM" and (m.get("caption") or "").strip().splitlines()[:1] == [head]:
        print(f"[swipe] already on Instagram: {m.get('permalink')}"); sys.exit(0)
kids = []
for i in range(1, 11):
    kids.append(R.ig("POST", f"{me['user_id']}/media", image_url=f"{base}/slide_{i}.jpg", is_carousel_item="true")["id"])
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
for m in R.ig("GET", f"{me['user_id']}/media", limit="5", fields="id,media_type,permalink").get("data", []):
    print(f"[swipe] on page: {m}")
