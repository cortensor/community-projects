"""Fly manoeuvres for one arm in its own process (OPENMINION_HOME is fixed per process)."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

from . import manoeuvres as mv


def mark(proxy: str, tag: str) -> None:
    try:
        urllib.request.urlopen(f"{proxy}/__mark?tag={tag}", timeout=5).read()
    except OSError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--arm", required=True, choices=["stock", "shim", "raw"])
    ap.add_argument("--proxy", required=True, help="wiretap base, e.g. http://127.0.0.1:8766")
    ap.add_argument("--model", required=True)
    ap.add_argument("--manoeuvres", default=",".join(mv.MANOEUVRES))
    ap.add_argument("--variants", type=int, default=10)
    ap.add_argument("--first", type=int, default=0, help="first variant index (resume an interrupted ride)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    for m in a.manoeuvres.split(","):
        for idx in range(a.first, a.variants):
            tag = f"{a.label}|{a.arm}|{m}|{idx}"
            mark(a.proxy, tag)
            if a.arm == "raw":
                res = mv.run_raw(m, idx, base_url=a.proxy + "/v1", model=a.model)
            else:
                res = mv.run_sdk(m, idx)
            res.update({"tag": tag, "label": a.label, "arm": a.arm, "manoeuvre": m, "variant": idx,
                        "model": a.model, "ts": time.time()})
            with open(a.out, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(res, ensure_ascii=False) + "\n")
            print(f"{tag} passed={res['passed']} {res['seconds']}s {res['reason']}", flush=True)
    mark(a.proxy, "idle")
    return 0


if __name__ == "__main__":
    sys.exit(main())
