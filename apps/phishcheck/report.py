"""Render PhishCheck results as Markdown (one report per email + a triage summary)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_BANNER = {"phishing": "PHISHING", "suspicious": "SUSPICIOUS", "likely_safe": "LIKELY SAFE"}


def _md(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def render_email_report(res: dict[str, Any]) -> str:
    ev = res["evidence"]
    e = ev["email"]
    rep = res.get("report") or {}
    final = res["final_verdict"]
    lines = [
        f"# PhishCheck report: {e['file']}",
        "",
        f"**Verdict: {_BANNER.get(final, final.upper())}**  ",
        f"Risk score (rules): {ev['score']}/100 &middot; baseline verdict from rules: `{ev['baseline_verdict']}`"
        + (f" &middot; model verdict: `{rep.get('verdict')}` ({rep.get('confidence')} confidence)" if rep else ""),
        "",
        "| | |",
        "|---|---|",
        f"| Subject | {_md(e['subject'])} |",
        f"| From | {_md(e['from']['display_name'])} &lt;{_md(e['from']['address'])}&gt; |",
        f"| Reply-To | {_md(e['reply_to']['address'] or '(none)')} |",
        f"| Date | {_md(e['date'])} |",
        f"| SPF / DKIM / DMARC | {e['auth']['spf']} / {e['auth']['dkim']} / {e['auth']['dmarc']} |",
        f"| Links / attachments | {len(e['links'])} / {len(e['attachments'])} |",
        "",
    ]
    if rep:
        lines += ["## Summary", "", rep.get("summary", ""), ""]
        if rep.get("user_warning"):
            lines += ["## Message to send the staff member", "", "> " + rep["user_warning"].replace("\n", "\n> "), ""]
    if res.get("analysis"):
        text = res["analysis"].strip()
        lines += ["## Analyst agent notes (model, before formatting)", ""] + ["> " + l for l in text[:3000].splitlines()] + [""]
    lines += ["## Evidence (rules triggered)", ""]
    if ev["triggered"]:
        lines += ["| Rule | Severity | Evidence | Why it matters |", "|---|---|---|---|"]
        for t in ev["triggered"]:
            lines.append(f"| {t['rule_id']} | {t['severity']} | {_md('; '.join(t['evidence']))} | {_md(t['explanation'])} |")
    else:
        lines.append(f"No rule triggered ({ev['rules_checked']} rules checked).")
    lines.append("")
    if rep.get("indicators"):
        lines += ["## Model's analysis of the indicators", ""]
        for ind in rep["indicators"]:
            lines.append(f"- **{ind.get('rule_id') or 'note'}** ({ind.get('severity', '')}): {_md(ind.get('assessment', ''))}")
        lines.append("")
    if e["links"]:
        lines += ["## Links (not opened)", "", "| Shown as | Really goes to |", "|---|---|"]
        for l in e["links"][:15]:
            lines.append(f"| {_md(l['text'] or '(bare link)')} | `{_md(l['href'])}` |")
        lines.append("")
    if e["attachments"]:
        lines += ["## Attachments (not opened)", "", "| File | Declared type | Size | SHA-256 |", "|---|---|---|---|"]
        for a in e["attachments"]:
            lines.append(f"| {_md(a['filename'])} | {a['declared_type']} | {a['size_bytes']} B | `{a['sha256'][:16]}...` |")
        lines.append("")
    actions = rep.get("recommended_actions") or [t["fix"] for t in ev["triggered"]]
    if actions:
        lines += ["## Recommended actions", ""] + [f"{i}. {_md(a)}" for i, a in enumerate(dict.fromkeys(actions), 1)] + [""]
    if res.get("review"):
        rv = res["review"]
        lines += ["## Reviewer second opinion", "",
                  f"Triggered because: {res.get('review_reason', '')}  ",
                  f"Reviewer agrees: {rv.get('agree')} &middot; reviewer verdict: `{rv.get('final_verdict')}`  ",
                  f"Reason: {_md(rv.get('reason', ''))}", ""]
    if res.get("notes"):
        lines += ["## Run notes", ""] + [f"- {_md(n)}" for n in res["notes"]] + [""]
    meta = res.get("meta", {})
    lines += ["---", "",
              f"PhishCheck &middot; OpenMinion {meta.get('openminion_version', '?')} &middot; "
              f"provider `{meta.get('provider', '?')}` &middot; model `{meta.get('model', '?')}` &middot; "
              f"session `{meta.get('session_id', '-')}` &middot; run `{meta.get('run_id', '-')}` &middot; "
              f"{meta.get('seconds', 0):.1f}s &middot; mode `{meta.get('mode', '?')}`"
              + (f" &middot; pipeline `{meta['pipeline']}`" if meta.get("pipeline") else "")
              + (f" &middot; path `{meta['path']}`" if meta.get("path") else "")
              + (f" &middot; LLM calls {meta['llm_calls']} &middot; tool calls {meta['tool_calls']} &middot; tokens {meta.get('tokens', 0)}"
                 if meta.get("llm_calls") is not None else ""), ""]
    return "\n".join(lines)


def render_summary(results: list[dict[str, Any]], meta: dict[str, Any]) -> str:
    order = {"phishing": 0, "suspicious": 1, "likely_safe": 2, "error": 3}
    rows = sorted(results, key=lambda r: (order.get(r["final_verdict"], 9), -r["evidence"]["score"] if r.get("evidence") else 0))
    counts = {k: sum(1 for r in results if r["final_verdict"] == k) for k in ("phishing", "suspicious", "likely_safe", "error")}
    lines = ["# PhishCheck triage summary", "",
             f"{len(results)} email(s): **{counts['phishing']} phishing**, {counts['suspicious']} suspicious, "
             f"{counts['likely_safe']} likely safe" + (f", {counts['error']} error(s)" if counts["error"] else "") + ".", "",
             "| Verdict | Score | Email | Subject | Top evidence | Report |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r["final_verdict"] == "error":
            lines.append(f"| ERROR | - | {r['file']} | - | {_md(r.get('error', ''))} | - |")
            continue
        ev = r["evidence"]
        top = "; ".join(t["rule_id"] for t in sorted(ev["triggered"], key=lambda t: -t["weight"])[:3]) or "-"
        lines.append(f"| {_BANNER.get(r['final_verdict'])} | {ev['score']} | {r['file']} | {_md(ev['email']['subject'][:60])} | {top} | [{r['report_name']}]({r['report_name']}) |")
    lines += ["", f"Model: `{meta.get('provider')}` / `{meta.get('model')}` &middot; OpenMinion {meta.get('openminion_version')} &middot; mode `{meta.get('mode')}`", ""]
    return "\n".join(lines)


def write(out_dir: Path, results: list[dict[str, Any]], meta: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in results:
        if r["final_verdict"] == "error":
            continue
        (out_dir / r["report_name"]).write_text(render_email_report(r), encoding="utf-8")
        slim = {k: v for k, v in r.items() if k != "evidence"}
        slim["score"] = r["evidence"]["score"]
        slim["triggered"] = [t["rule_id"] for t in r["evidence"]["triggered"]]
        (out_dir / (Path(r["report_name"]).stem + ".json")).write_text(json.dumps(slim, indent=2, default=str), encoding="utf-8")
    summary = out_dir / "TRIAGE_SUMMARY.md"
    summary.write_text(render_summary(results, meta), encoding="utf-8")
    return summary
