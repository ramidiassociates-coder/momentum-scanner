import json, os, subprocess, sys
from charlib import *
st = sys.argv[1] if len(sys.argv) > 1 else "classic"
out = f"build/sprites_{st}"; os.makedirs(out, exist_ok=True)
jobs = []
for ex in EXPRESSIONS:
    for m in MOUTHS:
        for ey in ("open", "closed"):
            p = f"{out}/h_{ex}_{m}_{ey}.svg"; open(p, "w").write(head_svg(st, ex, m, ey))
            jobs.append(dict(svg=p, out=p[:-4] + ".png", w=HEAD_W, h=HEAD_H))
for po in POSES:
    p = f"{out}/b_{po}.svg"; open(p, "w").write(body_svg(st, po))
    jobs.append(dict(svg=p, out=p[:-4] + ".png", w=BODY_W, h=BODY_H))
json.dump(jobs, open(f"{out}/jobs.json", "w"))
subprocess.run(["node", "render.js", f"{out}/jobs.json"], check=True)
