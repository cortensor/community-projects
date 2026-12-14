"""Build the type-rating card from a ride: pass rates per arm, fault attribution, and wire cost per turn.

    python -m typerating.card runs/qwen3-14b            # writes card.md and card.json in that folder

Attribution per variant (same prompt, same checker):
  pass             stock SDK passed
  sdk-path         raw loop passed, stock SDK failed  -> the model can do it; the failure appears only on the SDK path
  model            raw loop failed too                -> the model could not do it without the SDK either
  no-control       stock failed where the raw loop has no equivalent (permissions)
  shim-recovered   stock failed, the same variant passed behind the question_quote shim
"""
from __future__ import annotations

import collections
import json
import pathlib
import statistics
import sys

from .manoeuvres import BLOCKS, MANOEUVRES, TITLES, _canned


def load(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def wire_stats(records: list[dict]) -> dict[str, dict]:
    """Per trial tag: model requests, prompt tokens, cached prompt tokens, model seconds."""
    out: dict[str, dict] = collections.defaultdict(lambda: {"requests": 0, "prompt_tokens": 0, "cached": 0,
                                                             "completion_tokens": 0, "model_s": 0.0,
                                                             "purposes": collections.Counter()})
    for r in records:
        if r.get("path", "").startswith("/__") or not r.get("tag"):
            continue
        s = out[r["tag"]]
        s["requests"] += 1
        s["model_s"] += r.get("elapsed_s") or 0.0
        resp = r.get("response") if isinstance(r.get("response"), dict) else {}
        usage = resp.get("usage") or {}
        s["prompt_tokens"] += usage.get("prompt_tokens") or 0
        s["completion_tokens"] += usage.get("completion_tokens") or 0
        s["cached"] += (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        req = r.get("request") or {}
        msgs = req.get("messages") or [{}]
        first = str(msgs[0].get("content") or "")
        tools = [t["function"]["name"] for t in req.get("tools") or []]
        if "freshness-routing classifier" in first:
            purpose = "freshness classifier"
        elif first.startswith("When you are confident the task is complete"):
            purpose = "completion check"
        elif tools == ["submit_output"]:
            purpose = "structured sidecar"
        elif tools:
            purpose = "tool step"
        else:
            purpose = "plain chat"
        s["purposes"][purpose] += 1
    return out


def build(run_dir: pathlib.Path) -> dict:
    results = load(run_dir / "results.jsonl")
    wire = {}
    for arm in ("stock", "shim", "raw"):
        wire.update(wire_stats(load(run_dir / f"wire_{arm}.jsonl")))
    by = collections.defaultdict(dict)
    for r in results:
        by[(r["manoeuvre"], r["variant"])][r["arm"]] = r
    rows = []
    for m in MANOEUVRES:
        variants = sorted(v for (mm, v) in by if mm == m)
        if not variants:
            rows.append({"manoeuvre": m, "title": TITLES[m], "blocks": BLOCKS[m], "rated": False})
            continue
        row = {"manoeuvre": m, "title": TITLES[m], "blocks": BLOCKS[m], "rated": True, "n": len(variants)}
        attribution = collections.Counter()
        for arm in ("stock", "shim", "raw"):
            arm_rows = [by[(m, v)][arm] for v in variants if arm in by[(m, v)]]
            graded = [r for r in arm_rows if r["passed"] is not None]
            tags = [r["tag"] for r in arm_rows]
            ws = [wire[t] for t in tags if t in wire]
            row[arm] = {
                "pass": sum(1 for r in graded if r["passed"]),
                "n": len(graded),
                "canned": sum(1 for r in arm_rows if r.get("canned") or _canned(r.get("error"))),
                "errors": sum(1 for r in arm_rows if r.get("error")),
                "median_s": round(statistics.median([r["seconds"] for r in arm_rows]), 1) if arm_rows else None,
                "requests_per_turn": round(statistics.mean([w["requests"] for w in ws]), 1) if ws else None,
                "prompt_tokens_per_turn": round(statistics.mean([w["prompt_tokens"] for w in ws])) if ws else None,
                "cache_share": round(sum(w["cached"] for w in ws) / max(1, sum(w["prompt_tokens"] for w in ws)), 2)
                if ws else None,
                "purposes": dict(sum((w["purposes"] for w in ws), collections.Counter())),
                "fail_reasons": collections.Counter(r["reason"] for r in graded if not r["passed"]).most_common(3),
            }
        for v in variants:
            s, raw = by[(m, v)].get("stock"), by[(m, v)].get("raw")
            if s is None:
                continue
            if raw is None or raw["passed"] is None:
                attribution["pass" if s["passed"] else "no-control"] += 1
            elif s["passed"]:
                attribution["pass"] += 1
            elif raw["passed"]:
                attribution["sdk-path"] += 1
            else:
                attribution["model"] += 1
            sh = by[(m, v)].get("shim")
            if sh is not None and not s["passed"] and sh["passed"]:
                attribution["shim-recovered"] += 1
        row["attribution"] = dict(attribution)
        rows.append(row)
    model = results[0]["model"] if results else "?"
    return {"label": run_dir.name, "model": model, "rows": rows}


def render(card: dict) -> str:
    lines = [f"# TypeRating card — `{card['model']}` ({card['label']})", "",
             "| Manoeuvre | Building blocks | stock SDK | SDK + shim | raw loop | Fault (stock fails) | "
             "Model requests / trial (stock · raw) | Prompt tokens / trial (stock · raw) |",
             "|---|---|---|---|---|---|---|---|"]
    for r in card["rows"]:
        if not r["rated"]:
            lines.append(f"| {r['title']} | {r['blocks']} | not rated | not rated | not rated | — | — | — |")
            continue

        def cell(arm: str) -> str:
            a = r.get(arm) or {}
            if not a or not a["n"]:
                return "n/a"
            extra = f", canned {a['canned']}" if a["canned"] else ""
            return f"{a['pass']}/{a['n']} ({a['median_s']} s{extra})"

        att = r["attribution"]
        fault = ", ".join(f"{k} {v}" for k, v in sorted(att.items()) if k != "pass") or "none"
        if not (r.get("stock") or {}).get("n"):
            fault = "stock not flown"
        st, rw = r.get("stock") or {}, r.get("raw") or {}
        lines.append(f"| {r['title']} | {r['blocks']} | {cell('stock')} | {cell('shim')} | {cell('raw')} | {fault} | "
                     f"{st.get('requests_per_turn') or '—'} · {rw.get('requests_per_turn') or '—'} | "
                     f"{st.get('prompt_tokens_per_turn') or '—'} · {rw.get('prompt_tokens_per_turn') or '—'} |")
    lines += ["", "A trial is one user turn, except the three session rows (two user turns each). "
              "Seconds are medians per trial.", "",
              "Not rated in this ride: memory, skills, tasks (scheduled), handoff with approval. "
              "They are listed so a missing row is never read as a pass."]
    return "\n".join(lines) + "\n"


def main() -> int:
    run_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "runs/qwen3-14b")
    card = build(run_dir)
    (run_dir / "card.json").write_text(json.dumps(card, indent=2, default=str), encoding="utf-8")
    (run_dir / "card.md").write_text(render(card), encoding="utf-8")
    print(render(card))
    return 0


if __name__ == "__main__":
    sys.exit(main())
