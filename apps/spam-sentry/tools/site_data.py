"""Builds docs/data/reports.json for the website from the real run files in runs/. No numbers are typed by hand."""
import json, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"


def parse(md: str) -> dict:
    head = re.search(r"(\d+) items checked · (\d+) likely spam · (\d+) need a human look · (\d+) fine", md)
    summary = md.split("## Summary", 1)[1].split("## Items", 1)[0].strip() if "## Summary" in md else ""
    rows = []
    for line in md.splitlines():
        if not line.startswith("| ["):
            continue
        c = [x.strip() for x in line.strip().strip("|").split(" | ")]
        n, url = re.match(r"\[(\d+)\]\((.*?)\)", c[0]).groups()
        rows.append({"n": int(n), "url": url, "type": c[1], "score": int(c[2]), "label": c[3], "title": c[4].replace("\\|", "|"),
                     "reasons": c[6].split("; ")})
    foot = md.strip().splitlines()[-1].strip("_ ").replace("`", "")
    return {"checked": int(head[1]), "spam": int(head[2]), "review": int(head[3]), "fine": int(head[4]),
            "summary": summary, "rows": rows, "footer": foot if foot.startswith("OpenMinion") else ""}


def reliability() -> dict:
    total = {}
    for f in sorted(RUNS.glob("reliability-batch*.txt")):
        last = f.read_text(encoding="utf-8").strip().splitlines()[-1]
        for k, v in json.loads(last[: last.index("}") + 1].replace("'", '"')).items():
            total[k] = total.get(k, 0) + v
    return total


out = {
    "reports": [
        {"id": "real", "repo": "openminion/openminion", "note": "Real public repo, live GitHub data", **parse((RUNS / "openminion-report.md").read_text(encoding="utf-8"))},
        {"id": "demo", "repo": "example/repo", "note": "Made-up demo data (examples/synthetic.json)", **parse((RUNS / "synthetic-report.md").read_text(encoding="utf-8"))},
        {"id": "fallback", "repo": "example/repo", "note": "Made-up demo data: every agent turn failed, so the report came from the tool alone", **parse((RUNS / "synthetic-report-fallback.md").read_text(encoding="utf-8"))},
    ],
    "reliability": reliability(),
}
(ROOT / "docs" / "data" / "reports.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print({r["id"]: (r["checked"], r["spam"], r["review"], r["fine"], len(r["rows"])) for r in out["reports"]}, out["reliability"])
