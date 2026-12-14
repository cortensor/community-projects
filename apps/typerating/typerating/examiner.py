"""Examiner: an OpenMinion agent that reads a ride and writes the builder-facing verdict.

    python -m typerating.examiner runs/qwen3-14b [--upstream http://127.0.0.1:8765/v1] [--previous runs/<older label>]

The examiner gets three read-only tools over the ride's own files plus one write tool,
record_verdict, which needs approval: the approval callback allows that tool and nothing
else. Ratings arrive as tool calls, so they survive even if the final reply text is
shortened. Its session id is derived from the model label. Every number the examiner
wrote is then checked against the card; numbers the card does not contain are flagged.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import pathlib
import re
import sys

from .card import build, render

HERE = pathlib.Path(__file__).resolve().parent


def make_tools(run_dir: pathlib.Path, previous: pathlib.Path | None):
    from openminion import tool

    card = build(run_dir)
    known = json.loads((HERE / "known_issues.json").read_text(encoding="utf-8"))["issues"]
    results = [json.loads(x) for x in (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines() if x]
    titles = {r["title"].lower(): r["manoeuvre"] for r in card["rows"]}
    verdicts: list[dict] = []

    def resolve(name: str) -> str:
        key = name.strip()
        return titles.get(key.lower(), key)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_card() -> str:
        """Return the rating card for this ride as a markdown table."""
        return render(card)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_previous_card() -> str:
        """Return the card of the previous ride of this model, or 'none' when there is no earlier ride."""
        return render(build(previous)) if previous else "none"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def row_facts(manoeuvre: str) -> str:
        """Return the stock SDK failure reasons for one card row (id such as M2_chain, or its title) and the
        upstream OpenMinion issues recorded for that row or matching its failure reasons."""
        manoeuvre = resolve(manoeuvre)
        rows = [r for r in results if r["arm"] == "stock" and r["manoeuvre"] == manoeuvre and r["passed"] is False]
        reasons = collections.Counter(f"{r['reason'][:120]} | reply: {r['text'][:80]}" for r in rows)
        text = " ".join(r["reason"] + " " + r["text"] for r in rows).lower()
        hits = [i for i in known if manoeuvre in i.get("manoeuvres", [])
                or (rows and any(k.lower() in text for k in i["symptoms"]))]
        out = [f"{manoeuvre}: {len(rows)} stock failures"] + [f"{n}x {k}" for k, n in reasons.most_common(3)]
        out += [f"#{i['number']}: {i['title']}" for i in hits] or ["no known upstream issue"]
        return "\n".join(out)

    @tool(name="record_verdict")
    def record_verdict(manoeuvre: str, rating: str, reason: str, issues: str = "") -> str:
        """Record the rating (GO, CAUTION or NO-GO) for one card row, with a reason quoting card numbers
        and any matching upstream issue numbers such as "#941"."""
        verdicts.append({"manoeuvre": resolve(manoeuvre), "rating": rating.strip().upper(), "reason": reason.strip(),
                         "issues": issues.strip()})
        return f"recorded {rating} for {manoeuvre}"

    return card, verdicts, [read_card, read_previous_card, row_facts, record_verdict]


INSTRUCTIONS = (
    "You are a check-ride examiner for agent runtimes. A builder wants to know whether this model can drive "
    "OpenMinion. Call read_card first. For every rated row call record_verdict once with GO, CAUTION or NO-GO "
    "and one reason that quotes the card's numbers. A row whose stock SDK passed every variant is GO and needs "
    "no other call. For any other row call row_facts first and pass its issue numbers to record_verdict. "
    "If read_previous_card returns a card, say what changed. Never invent numbers; copy them from the tools. "
    "Finish with a two-sentence summary."
)


def grounding(verdict: str, card_text: str) -> tuple[int, list[str]]:
    nums = re.findall(r"\d+(?:\.\d+)?(?:/\d+)?", verdict)
    allowed = set(re.findall(r"\d+(?:\.\d+)?(?:/\d+)?", card_text)) | {str(i) for i in range(7)}
    known = json.loads((HERE / "known_issues.json").read_text(encoding="utf-8"))["issues"]
    allowed |= {str(i["number"]) for i in known}
    unsupported = [n for n in nums if n not in allowed]
    return len(nums), unsupported


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir")
    ap.add_argument("--previous", default=None)
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--upstream", default="http://127.0.0.1:8765", help="OpenAI-compatible base URL, with or without /v1")
    a = ap.parse_args()
    run_dir = pathlib.Path(a.run_dir)
    a.upstream = a.upstream.rstrip("/").removesuffix("/v1") + "/v1"  # with or without /v1
    if "OPENMINION_HOME" not in os.environ:  # own isolated home unless the caller picked one
        from .ride import ROOT, configure_home
        home = ROOT / ".omhome_examiner"
        configure_home(home, a.upstream, build(run_dir)["model"])
        os.environ["OPENMINION_HOME"] = str(home)
    os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-not-secret")
    from openminion import Agent

    card, verdicts, tools = make_tools(run_dir, pathlib.Path(a.previous) if a.previous else None)
    card_text = render(card)
    session = "typerating-examiner-" + re.sub(r"[^a-z0-9]+", "-", card["model"].lower()).strip("-")
    with Agent(instructions=INSTRUCTIONS, tools=tools, session_id=session) as agent:
        result = agent.run(f"Write the verdict for the ride '{card['label']}' of model {card['model']}.",
                           timeout_seconds=a.timeout,
                           approval_callback=lambda name, args, approval_id: name == "record_verdict")
    summary = (result.text or "").removeprefix("openminion: ").strip()
    titles = {r["manoeuvre"]: r["title"] for r in card["rows"]}
    table = ["| Row | Rating | Reason | Upstream |", "|---|---|---|---|"]
    table += [f"| {titles.get(v['manoeuvre'], v['manoeuvre'])} | {v['rating']} | {v['reason']} | {v['issues'] or '—'} |"
              for v in verdicts]
    rated = {v["manoeuvre"] for v in verdicts}
    missing = [r["title"] for r in card["rows"] if r.get("rated") and r["manoeuvre"] not in rated]
    verdict = "\n".join(table + ["", summary])
    total, unsupported = grounding(verdict, card_text)
    report = [f"# Verdict — {card['model']} ({card['label']})", "", verdict.strip(), "",
              f"Rows the examiner did not rate: {', '.join(missing) if missing else 'none'}.", "",
              "## Grounding check", "",
              f"Numbers in the verdict: {total}. Not found in the card or the known-issue list: "
              f"{len(unsupported)}" + (f" ({', '.join(unsupported)})" if unsupported else "") + ".",
              "", f"Examiner session: `{session}` · run id `{result.run_id}`"]
    (run_dir / "VERDICT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
