import json, sys, time
from pathlib import Path
from lexwatch.sources import fetch, slug
rows = json.load(open("data/citations.json"))
urls = sorted({r["url"].split("#")[0] for r in rows})
out = Path("data/snapshots"); meta = {}
for i, u in enumerate(urls):
    try:
        s = fetch(u, out)
        meta[u] = {"status": s.status, "charset": s.charset, "sha256": s.sha256, "fetched_at": s.fetched_at, "file": slug(u) + ".html"}
        print(i, s.status, s.charset, u, flush=True)
    except Exception as e:
        meta[u] = {"error": repr(e)}; print(i, "ERR", u, e, flush=True)
    time.sleep(1.0)
json.dump(meta, open("data/snapshots/index.json", "w"), indent=1)
print("done", sum(1 for v in meta.values() if "error" not in v), "/", len(urls))
