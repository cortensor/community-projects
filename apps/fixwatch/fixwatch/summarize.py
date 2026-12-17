"""Summarizer agent: results -> a maintainer digest draft, checked fact by fact.

The agent reads stored results with READ_ONLY tools and writes the draft with `write_draft`,
a dangerous tool behind approval. When it is done, fixwatch checks every issue number,
version and PR number in the draft against the results. One mismatch rejects the draft:
the model may phrase the facts, never add one.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from openminion import Agent, ProviderError, tool

from .extract import USAGE_KEYS, add_usage, normalise, scrub
from .report import SHIPPED, load_current
from .verdict import unverified, vkey

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DRAFTS = ROOT / "drafts"
LOG = DATA / "summarize_log.json"
DRAFT = "drafts/maintainer_digest.md"
PAGE = 12  # the SDK cuts any tool-result list after 16 items and any string after 1200 chars (brain/constants.py)

INSTRUCTIONS = f"""You write a short digest for the OpenMinion maintainers from fixwatch results.

1. Call list_issues with filter "unverified". It returns the issues whose accepted fix already shows in a
   released wheel but has no published-package verification in its thread and is not held, with the facts for each,
   one page at a time: call it again with offset=next_offset until next_offset is null, and keep every page.
   Call read_result(issue) only if you need more detail on one issue.
2. Call write_draft once, with path "{DRAFT}" and the whole digest as text.

The digest: a title line "# Fixes shipped but not yet verified in the thread", one sentence saying what the
list is, then exactly one line per issue, in this shape:
- #<issue>: first wheel <first_wheel>; accepted fix #<pr> (+ #<pr>); BUG on <bug_control>
Copy issue numbers, PR numbers and versions exactly from the tool results. Do not add titles, dates,
counts or any other number. Never invent a fact."""

MESSAGE = f"Write the maintainer digest to {DRAFT}: call list_issues('unverified') for every page, then write_draft."

NUM = re.compile(r"(?<![\w.\-])#?(\d{3,})(?![\w\-]|\.\d)")  # issue/PR numbers, not versions, dates or hashes
VER = re.compile(r"(?<![\d.])\d+\.\d+\.\d+(?!\.?\d)")


def _load(name: str, default):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def load_facts() -> dict[int, dict]:
    """Per issue: the same facts ACCEPTANCE.md shows (open, shipped, complete golden rows)."""
    issues = {i["number"] for i in _load("issues.json", [])}
    accepted, thread = _load("accepted_fixes.json", {}), _load("thread_evidence.json", {})
    newest = max(json.loads((ROOT / "releases.json").read_text()), key=vkey)
    out = {}
    for r in load_current("golden")[0]:
        n = r["issue"]
        if n not in issues or r["verdict"]["verdict"] not in SHIPPED or not {newest, "dev"} <= r["outcome"].keys():
            continue
        bug = sorted((v for v, o in r["outcome"].items() if o == "BUG" and v != "dev"), key=vkey)
        ev = thread.get(str(n)) or {}
        out[n] = {"issue": n, "verdict": r["verdict"]["verdict"], "first_wheel": r["verdict"]["first_fixed_in"],
                  "accepted_fix": accepted.get(str(n), []),
                  "bug_control": (bug[0] if len(bug) == 1 else f"{bug[0]} to {bug[-1]}") if bug else "none",
                  "bug_versions": bug, "published_verification": ev.get("published_verification"),
                  "held": (ev.get("held") or {}).get("reason")}
    return out


def targets(facts: dict[int, dict]) -> list[int]:
    return sorted(n for n, f in facts.items() if unverified(f))


def validate(text: str, facts: dict[int, dict], want: list[int]) -> list[str]:
    """Reasons the draft is wrong; empty when every number in it matches the results."""
    reasons, seen = [], []
    known = {v for n in want for v in VER.findall(facts[n]["first_wheel"]) + facts[n]["bug_versions"]}
    for i, line in enumerate(text.splitlines(), 1):
        nums, vers = [int(x) for x in NUM.findall(line)], VER.findall(line)
        if not nums:
            reasons += [f"line {i}: version {v} is in no result" for v in vers if v not in known]
            continue
        n = nums[0]  # a digest line starts with its issue
        if not re.match(rf"- #{n}:", line):
            reasons.append(f"line {i}: #{n} is not in the '- #{n}: ...' line format")
            continue
        if n not in want:
            reasons.append(f"line {i}: #{n} is not one of the {len(want)} unverified shipped issues")
            continue
        f, seen = facts[n], seen + [n]
        first = VER.findall(f["first_wheel"])
        fixed_part, _, bug_part = line.partition("BUG")  # versions before BUG are the fix, after it the BUG control
        fixed_vers, bug_vers = VER.findall(fixed_part), VER.findall(bug_part)
        reasons += [f"line {i}: #{p} is not the accepted fix of #{n} ({f['accepted_fix']})"
                    for p in nums[1:] if p != n and p not in f["accepted_fix"]]
        reasons += [f"line {i}: #{n} accepted fix #{p} missing" for p in f["accepted_fix"] if p not in nums[1:]]
        reasons += [f"line {i}: version {v} is not #{n}'s first wheel" for v in fixed_vers if v not in first]
        reasons += [f"line {i}: version {v} is not a BUG version of #{n}" for v in bug_vers if v not in f["bug_versions"]]
        if not set(first) <= set(fixed_vers):
            reasons.append(f"line {i}: #{n} first wheel {f['first_wheel']} missing")
        if f["bug_versions"] and not bug_vers:
            reasons.append(f"line {i}: #{n} BUG control {f['bug_control']} missing")
    reasons += [f"#{n} appears {seen.count(n)} times" for n in sorted(set(seen)) if seen.count(n) > 1]
    reasons += [f"#{n} missing" for n in want if n not in seen]
    return reasons


def draft_path(path: str) -> Path | None:
    """The digest goes to drafts/maintainer_digest.md only, whatever path the model passes."""
    name = Path(str(path).replace("\\", "/")).name
    return DRAFTS / name if name == Path(DRAFT).name else None


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_approval(auto: bool, approvals: list[dict]):
    def approve(tool_name: str, args: dict, approval_id: str) -> bool:
        text, target = normalise(str(args.get("text", ""))), draft_path(str(args.get("path", "")))
        if target is None:
            print(f"denied {tool_name}: path {args.get('path')!r} is not {DRAFT}")
            return False
        d = sha(text)
        if auto:
            print(f"auto-approved {tool_name} -> {target.relative_to(ROOT).as_posix()} sha256={d[:16]}")
        else:
            print(f"\n--- {tool_name} wants to write {target.relative_to(ROOT).as_posix()} (sha256 {d}) ---\n{text}\n---")
            if input("allow once? [y/N] ").strip().lower() != "y":
                approvals.append({"sha256": d, "by": "human", "allowed": False})
                return False
        approvals.append({"sha256": d, "by": "auto" if auto else "human", "allowed": True})
        return True
    return approve


def make_tools(facts: dict[int, dict], drafts: list[dict], calls: list[str]):
    @tool(min_scope="READ_ONLY", idempotent=True,
          description="Facts for one issue: verdict, first wheel with the fix, BUG control versions, "
                      "accepted fix PR(s), thread evidence (published verification, held reason).")
    def read_result(issue: int) -> dict:
        calls.append(f"read_result({issue})")
        return facts.get(int(issue)) or {"error": f"no shipped result for #{issue}"}

    @tool(min_scope="READ_ONLY", idempotent=True,
          description=f"Shipped issues with their facts, {PAGE} per page. filter: 'unverified' (no published-package "
                      "verification in the thread and not held), 'held', or 'all'. Call again with offset=next_offset until "
                      "next_offset is null.")
    def list_issues(filter: str = "unverified", offset: int = 0) -> dict:
        calls.append(f"list_issues({filter}, {offset})")
        keep = {"all": lambda f: True, "held": lambda f: bool(f["held"])}.get(
            filter, unverified)
        rows = [{k: f[k] for k in ("issue", "first_wheel", "accepted_fix", "bug_control")}
                for f in facts.values() if keep(f)]
        offset = max(int(offset), 0)
        nxt = offset + PAGE if offset + PAGE < len(rows) else None
        return {"total": len(rows), "issues": rows[offset:offset + PAGE], "next_offset": nxt}

    @tool(dangerous=True, description=f"Write the digest draft (markdown) to {DRAFT}. Needs approval.")
    def write_draft(path: str, text: str) -> dict:
        target, text = draft_path(path), normalise(text)
        if target is None:
            return {"error": f"path must be {DRAFT}"}
        # check before writing: an unchecked draft never sits at the maintainer path, a rejected one
        # never replaces the last good digest
        reasons = validate(text, facts, targets(facts))
        out = target.with_suffix(".rejected.md") if reasons else target
        DRAFTS.mkdir(exist_ok=True)
        tmp = out.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(out)  # atomic: an interrupted write leaves the old file whole
        drafts.append({"path": out, "text": text, "reasons": reasons})
        res = {"written": out.relative_to(ROOT).as_posix(), "sha256": sha(text)}
        return res | {"error": "fact check failed", "reasons": reasons[:10]} if reasons else res
    return read_result, list_issues, write_draft


DIGEST_LINE = re.compile(r"(?m)^[-*] .*#\d+.*$")


def summarize(auto_approve: bool = False, agent_id: str | None = None) -> dict:
    facts = load_facts()
    want = targets(facts)
    drafts, approvals, calls = [], [], []
    usage = {k: 0 for k in USAGE_KEYS} | {"turns": 0}
    approve = make_approval(auto_approve, approvals)
    read_result, list_issues, write_draft = make_tools(facts, drafts, calls)
    reply, by, t0 = "", "agent", time.time()
    try:
        with Agent(instructions=INSTRUCTIONS, tools=[read_result, list_issues, write_draft], agent_id=agent_id,
                   session_id="fixwatch-summarize") as agent:
            result = agent.run(MESSAGE, approval_callback=approve, timeout_seconds=1800)
            add_usage(usage, result.stats)
            reply = result.text
    except ProviderError as e:
        reply = f"provider error: {e.code}"
    except Exception as e:  # keep the log honest about a crash inside the turn
        reply = f"error: {type(e).__name__}: {e}"
    if not drafts and DIGEST_LINE.search(reply):
        # The model sometimes writes the digest into its reply instead of calling write_draft:
        # send that text through the same approval gate and tool, marked by=fixwatch.
        by = "fixwatch"
        if approve("write_draft", {"path": DRAFT, "text": reply}, "fixwatch-reply"):
            write_draft(path=DRAFT, text=reply)
    if not drafts:
        status, reasons = "NO_DRAFT", [f"agent wrote no draft; reply: {scrub(reply)[-200:]!r}"]
    else:
        reasons = drafts[-1]["reasons"]  # checked in write_draft before anything was written
        status = "REJECTED" if reasons else "ACCEPTED"
    rec = {"status": status, "reasons": reasons[:40], "issues": want, "draft_by": by,
           "draft_sha256": sha(drafts[-1]["text"]) if drafts else None, "approvals": approvals,
           "tool_calls": calls, "usage": usage, "wall_minutes": round((time.time() - t0) / 60, 1),
           "reply_tail": scrub(reply)[-300:]}
    LOG.write_text(json.dumps(rec, indent=2), encoding="utf-8", newline="\n")
    return rec
