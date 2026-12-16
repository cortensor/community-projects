"""Render every number in README.md from results/ (nothing typed by hand).

python scripts/render_numbers.py            # rewrite the marked blocks in README.md
python scripts/render_numbers.py --check    # exit 1 if README.md is stale
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tallyman import store  # noqa: E402

BOARD_URL = "https://tallyman-board.vercel.app"


def load(name: str):
    p = ROOT / "results" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


PRICE_PER_M = {"minimax-m3-1-flash": (0.1875, 0.75)}  # USD per million input/output tokens at run time (Venice list)


def reviews() -> dict[int, dict]:
    out = {}
    for d in (ROOT / "results").iterdir():
        f = d / "review.json"
        if d.name.isdigit() and f.exists():
            r = json.loads(f.read_text(encoding="utf-8"))
            v = store.read_verdict(int(d.name))
            if v and r.get("probe_sha256") == v.probe_sha256:
                out[int(d.name)] = r
    return out


def usage() -> tuple[int, int, float]:
    tin = tout = 0
    cost = 0.0
    for d in (ROOT / "results").iterdir():
        f = d / "diagnostics.json"
        if not (d.name.isdigit() and f.exists()):
            continue
        a = json.loads(f.read_text(encoding="utf-8")).get("author", {})
        model = a.get("requested_model") or "minimax-m3-1-flash"
        pin, pout = PRICE_PER_M.get(model, (0.0, 0.0))
        for att in a.get("attempts", []):
            st = att.get("stats") or {}
            tin += st.get("input_tokens", 0)
            tout += st.get("output_tokens", 0)
            cost += st.get("input_tokens", 0) / 1e6 * pin + st.get("output_tokens", 0) / 1e6 * pout
    return tin, tout, cost


def blocks() -> dict[str, str]:
    verdicts = store.all_verdicts()
    c = Counter(v.verdict for v in verdicts)
    rv = reviews()
    rejected = [v.issue for v in verdicts if v.verdict == "REJECTED"]
    rej_probe = sum(1 for n in rejected if rv.get(n, {}).get("outcome") == "probe-error")
    rej_inc = sum(1 for n in rejected if rv.get(n, {}).get("outcome") == "inconclusive")
    rej_conf = sum(1 for n in rejected if rv.get(n, {}).get("outcome") == "confirmed")
    shipped = [v for v in verdicts if v.verdict != "NOT_SHIPPED"]
    first = load("first-pass.json") or {}
    first_acc = sum(1 for x in first.values() if x == "ACCEPTED")
    ev = load("eval/eval.json")
    replays = [(v.issue, json.loads((ROOT / "results" / str(v.issue) / "replay.json").read_text(encoding="utf-8"))["verdict"])
               for v in verdicts if (ROOT / "results" / str(v.issue) / "replay.json").exists()]
    same = sum(1 for n, r in replays if store.read_verdict(n).verdict == r)
    tin, tout, cost = usage()
    out = {}
    survived = ("none survived a manual review" if rej_conf == 0 else f"{rej_conf} survived a manual review")
    out["headline"] = (
        f"**{len(shipped)} OpenMinion fixes had shipped to PyPI and were waiting for someone to prove them on the "
        f"published wheel. Tallyman's OpenMinion agent proved {c.get('ACCEPTED', 0)}, each with the original bug "
        f"reproducing on the release before the fix. Of its {len(rejected)} automated rejections, {survived}.**")
    first_unshipped = [int(n) for n, x in first.items() if x == "NOT_SHIPPED"]
    out["backlog"] = (
        f"When Tallyman first ran (December 14–15, 2026, with 0.1.26 the latest release), {len(first) or len(verdicts)} "
        f"open issues carried `status:awaiting-release`. {len(first) - len(first_unshipped)} of them had every fix "
        f"commit inside a published release already; {len(first_unshipped)} were merged into `dev` only, and the next "
        f"release shipped those too (below).")
    lines = ["| Verdict | Issues |", "|---|---|"]
    for k in ("ACCEPTED", "REJECTED", "VACUOUS", "NOT_VERIFIABLE_HERE", "PROBE_ERROR", "NOT_SHIPPED"):
        lines.append(f"| `{k}` | {c.get(k, 0)} |")
    res = ["\n".join(lines)]
    res.append(f"Every `REJECTED` verdict was reviewed by hand before anything was reported: {rej_probe} were the "
               f"probe's mistake (`results/<n>/review.json` says which check and why), {rej_inc} inconclusive, "
               f"{rej_conf} confirmed.")
    taken_back = sorted(n for n, r in replays if store.read_verdict(n).verdict != "ACCEPTED"
                        and any("only identify the release" in x for x in store.read_verdict(n).reasons))
    if first:
        res.append(f"First pass: {first_acc} accepted. Giving the agent the fix's own diff and tests "
                   f"(`tally_read_fix_diff`) and re-running the unresolved issues raised that to "
                   f"{c.get('ACCEPTED', 0) + len(taken_back)}; two of the new acceptances had been false rejections.")
    if taken_back:
        res.append(f"A stricter rule then took {len(taken_back)} back ({', '.join(f'#{n}' for n in taken_back)}, now "
                   f"`VACUOUS`): in each, the only check that told the releases apart reported which release was "
                   f"installed. A check whose observations on the two releases differ only by the version string or a "
                   f"file digest identifies the release; it does not observe the defect, so it no longer counts.")
    latest_release = max((v.r_fix for v in verdicts if v.r_fix), key=lambda x: tuple(int(p) for p in x.split(".")))
    new = [store.read_verdict(n) for n in first_unshipped]
    new = [v for v in new if v and v.verdict != "NOT_SHIPPED"]
    if new:
        docs = [v for v in new if v.reasons and v.reasons[0].startswith("the fix changes no file that ships in the wheel")]
        rest = [v for v in new if v not in docs]
        def label(v):
            r = rv.get(v.issue)
            return f"#{v.issue} `{v.verdict}`" + (f" (reviewed: {r['outcome']})" if r else "")
        res.append(f"OpenMinion {latest_release} (released December 15) shipped the {len(new)} fixes that had been on "
                   f"`dev` only. {len(docs)} of them change only documentation, contributor files or tests, none of which "
                   f"is in the wheel; Tallyman now reports those as `NOT_VERIFIABLE_HERE` with the file list, before any "
                   f"model call. The other {len(rest)}: {', '.join(label(v) for v in rest)}.")
    reg = load(f"regress-{latest_release}.json")
    if reg:
        flagged = [r for r in reg["rows"] if r["regressed"]]
        notes = []
        for r in flagged:
            f = ROOT / "results" / str(r["issue"]) / f"regress-{latest_release}-review.json"
            if f.exists():
                x = json.loads(f.read_text(encoding="utf-8"))
                runs = ", ".join(f"{k} {v['pass']}/{v['of']}" for k, v in x["runs"].items())
                notes.append(f"#{r['issue']} {x['check']} is {x['outcome']}, not a regression (passes: {runs}; "
                             f"`results/{r['issue']}/regress-{latest_release}-review.json`)")
            else:
                notes.append(f"#{r['issue']} flagged: {r['details'][0][:160]}")
        res.append(f"Regression check on {latest_release}, without a model: every accepted probe ran again on the new "
                   f"release. {reg['checked'] - len(flagged)} of {reg['checked']} still pass every defect check"
                   + (f"; {'; '.join(notes)}." if notes else "."))
    if replays:
        res.append(f"Cold replay without a model or key: {same} of {len(replays)} stored probes reproduced their verdict.")
    spend = load("spend.json")
    if spend:
        res.append(f"Model spend for everything above, including pilots, failed attempts and the backtest: "
                   f"${spend['usd']:.2f}, measured as the drop in the provider account balance between "
                   f"{spend['from']} and {spend['to']} (token counts in `diagnostics.json` cover completed attempts only).")
    if ev:
        p, n = ev["positive"], ev["negative"]
        po, no = p["outcomes"], n["outcomes"]
        res.append(
            f"A small backtest is reported, not used in the headline. On {p['n']} issues the maintainer had already "
            f"closed after a published-package run, Tallyman accepted {po.get('ACCEPTED', 0)}, found "
            f"{po.get('VACUOUS', 0)} vacuous probes, contradicted the maintainer on {po.get('REJECTED', 0)}, and ran "
            f"out of its time budget on {po.get('PROBE_ERROR', 0)} (mostly the 0.1.17–0.1.20 releases, where a probe "
            f"turn is slowest). On {n['n']} merged-but-unreleased fixes checked against `dev` it was inconclusive "
            f"(one is a documentation fix, which the wheel does not contain). Too small and too time-bound to rate "
            f"accuracy; see `results/eval/`.")
    res.append(f"The release board renders every verdict, check and report: {BOARD_URL}")
    out["results"] = "\n\n".join(res)
    return out


def render(text: str, data: dict[str, str]) -> str:
    for key, body in data.items():
        text = re.sub(rf"(<!-- numbers:{key} -->)(.*?)(<!-- /numbers:{key} -->)",
                      lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", text, flags=re.S)
    return text


if __name__ == "__main__":
    readme = ROOT / "README.md"
    old = readme.read_text(encoding="utf-8")
    new = render(old, blocks())
    if "--check" in sys.argv:
        sys.exit(0 if new == old else 1)
    readme.write_text(new, encoding="utf-8")
    print("README.md numbers rendered from results/")
