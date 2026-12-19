"""Agent checks vs hand-written golden checks: AGREEMENT.md."""
from __future__ import annotations

from collections import Counter

from .verdict import vkey


def status(n: int, results: dict[int, dict], skips: dict[int, dict], ran: str) -> str | None:
    """What one source did with issue n: its check ran (`ran`), a typed skip/refusal status, or None."""
    if n in results:
        return ran
    return skips[n]["status"] if n in skips else None


def _span(x: str) -> tuple:
    """first_fixed_in as ((lower key, strict), upper key): "X" is [X, X], "<=X" is (-inf, X], ">A,<=B" is (A, B]."""
    lo, _, hi = x.rpartition(",")
    if lo:
        return (vkey(lo.removeprefix(">")), 1), vkey(hi.removeprefix("<="))
    if x.startswith("<="):
        return ((-1, ()), 1), vkey(x[2:])
    return (vkey(x), 0), vkey(x)


def fixed_in_consistent(a: str, b: str) -> bool:
    """True when the two fixed-in versions or ranges share at least one version."""
    (alo, ahi), (blo, bhi) = _span(a), _span(b)
    (lo, strict), hi = max(alo, blo), min(ahi, bhi)
    return lo < hi or (lo == hi and not strict)


def compare(agent: dict[int, dict], golden: dict[int, dict], refusals: dict[int, dict],
            skips: dict[int, dict], usage: list[dict]) -> dict:
    both = sorted(set(agent) & set(golden))
    v = lambda r: r["verdict"]["verdict"]
    f = lambda r: r["verdict"].get("first_fixed_in")
    fixed = [n for n in both if f(agent[n]) and f(golden[n])]  # only issues where both sides found a fix version
    same_fix = {n: fixed_in_consistent(f(agent[n]), f(golden[n])) for n in fixed}
    tried = sorted((set(agent) | set(refusals)) & (set(golden) | set(skips)))
    confusion = Counter((status(n, agent, refusals, "CHECK_RAN"), status(n, golden, skips, "CHECK_RAN")) for n in tried)
    total: dict = {}
    for u in usage:
        for k, x in u.items():
            total[k] = total.get(k, 0) + x
    return {
        "compared": len(both),
        "agree": sum(v(agent[n]) == v(golden[n]) for n in both),
        "fixed_in_compared": len(fixed),
        "fixed_in_exact": sum(f(agent[n]) == f(golden[n]) for n in fixed),
        "fixed_in_agree": sum(same_fix.values()),
        "disagree": [(n, agent[n], golden[n]) for n in both if v(agent[n]) != v(golden[n]) or not same_fix.get(n, True)],
        "confusion": confusion,
        "usage": total,
        "extractions": len(usage),
    }


def _row(rec: dict, versions: list[str]) -> str:
    return " | ".join(rec["outcome"].get(x, "") for x in versions)


def render(s: dict) -> str:
    pct = lambda k, d="compared": f"{s[k]}/{s[d]}" + (f" ({100 * s[k] / s[d]:.0f}%)" if s[d] else "")
    lines = ["# Agent vs golden agreement", "",
             f"Issues with both an agent and a golden matrix result: **{s['compared']}**.", "",
             f"- Exact verdict agreement: **{pct('agree')}**",
             f"- `first_fixed_in` consistent (same version, or one inside the other's range), where both sides "
             f"found a fix: **{pct('fixed_in_agree', 'fixed_in_compared')}**; exact: {pct('fixed_in_exact', 'fixed_in_compared')}", ""]
    lines += ["## Verdict or fixed-in differs", ""]
    if not s["disagree"]:
        lines += ["None.", ""]
    for n, a, g in s["disagree"]:
        versions = sorted(set(a["outcome"]) | set(g["outcome"]), key=vkey)
        lines += [f"### #{n}: agent {a['verdict']['verdict']} ({a['verdict'].get('first_fixed_in')}) vs "
                  f"golden {g['verdict']['verdict']} ({g['verdict'].get('first_fixed_in')})", "",
                  "| source | " + " | ".join(versions) + " |", "|---" * (len(versions) + 1) + "|",
                  f"| agent | {_row(a, versions)} |", f"| golden | {_row(g, versions)} |", ""]
    agent_states = sorted({a for a, _ in s["confusion"]}, key=str)
    golden_states = sorted({g for _, g in s["confusion"]}, key=str)
    lines += ["## What each side did (agent rows, golden columns)", "",
              "`CHECK_RAN` = a check exists and ran in the matrix; other values are typed refusals or skips.", "",
              "| agent \\ golden | " + " | ".join(map(str, golden_states)) + " |",
              "|---" * (len(golden_states) + 1) + "|"]
    lines += [f"| {a} | " + " | ".join(str(s["confusion"].get((a, g), "")) for g in golden_states) + " |"
              for a in agent_states]
    u = s["usage"]
    lines += ["", "## Extractor usage (all logged extractions, any model)", "",
              f"{s['extractions']} extractions: {u.get('llm_calls', 0)} LLM calls, {u.get('input_tokens', 0)} input + "
              f"{u.get('output_tokens', 0)} output tokens, {u.get('tool_calls', 0)} tool calls "
              f"({u.get('tool_errors', 0)} errors), {u.get('read_fix_calls', 0)} read_fix calls, "
              f"{u.get('duration_ms', 0) / 60000:.1f} model-minutes.", ""]
    return "\n".join(lines)
