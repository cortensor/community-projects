"""Render a validated review to disk (Markdown + JSON)."""

from __future__ import annotations

import json
import os

from .models import PRReview


def render_markdown(
    review: PRReview,
    *,
    repo: str,
    number: int,
    title: str,
    author: str,
    model: str,
) -> str:
    """Human-readable review report."""
    c = review.checks
    lines = [
        f"# PR review: {repo} #{number}",
        "",
        f"**Title:** {title}",
        f"**Author:** {author}",
        f"**Model:** {model}",
        "",
        f"## Verdict: {review.verdict}",
        "",
        review.summary,
        "",
        "## Checks",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Tests included | {'yes' if c.has_tests else 'no'} |",
        f"| Docs updated | {'yes' if c.docs_updated else 'no'} |",
        f"| Secrets risk | {'YES' if c.secrets_risk else 'no'} |",
        f"| Breaking change | {'yes' if c.breaking_change else 'no'} |",
        "",
    ]
    if c.notes:
        lines += [f"_Notes: {c.notes}_", ""]
    if review.findings:
        lines += ["## Findings", ""]
        for i, f in enumerate(review.findings, 1):
            loc = f.file + (f":{f.line}" if f.line else "")
            lines += [
                f"### {i}. [{f.severity} / {f.category}] `{loc}`",
                "",
                f.summary,
                "",
                f"**Evidence:** `{f.evidence}`",
                "",
                f"**Suggestion:** {f.suggestion}",
                "",
            ]
    else:
        lines += ["## Findings", "", "None — the diff looks clean.", ""]
    lines += [
        "---",
        "",
        "_Reviewed by PR Saring, built on the OpenMinion 0.1 Python SDK "
        "(Cortensor Hackathon #5). Automated review — please verify before acting._",
        "",
    ]
    return "\n".join(lines)


def write_report(
    review: PRReview,
    *,
    repo: str,
    number: int,
    title: str,
    author: str,
    model: str,
    run_dir: str,
) -> dict[str, str]:
    """Write review.md + review.json into ``run_dir``; return the paths."""
    os.makedirs(run_dir, exist_ok=True)
    md_path = os.path.join(run_dir, "review.md")
    json_path = os.path.join(run_dir, "review.json")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(review, repo=repo, number=number,
                                 title=title, author=author, model=model))
    payload = review.model_dump()
    payload.update({"repo": repo, "number": number, "title": title,
                    "author": author, "model": model})
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    return {"review_md": md_path, "review_json": json_path}
