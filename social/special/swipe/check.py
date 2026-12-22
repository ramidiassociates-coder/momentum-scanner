import os, sys
sys.path.insert(0, os.getcwd())
import instagram_reels as R
R.check()
for mid in ["18237617995328573", "18065255414584810"]:
    try:
        print(f"[check] {mid} collaborators: {R.ig('GET', f'{mid}/collaborators')}")
    except Exception as e:
        print(f"[check] {mid} collaborators error: {e}")
