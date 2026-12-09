"""Build an issue draft from step facts. The structure follows a well-formed upstream report."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .redact import Redactor

if TYPE_CHECKING:
    from .runner import StepResult


def _tail(text: str, n: int = 1800) -> str:
    text = text.strip()
    return text if len(text) <= n else "...\n" + text[-n:]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "step"


def build_issue_draft(
    result: "StepResult",
    *,
    env: dict[str, str],
    title: str,
    root_cause: str,
    suggested_fix: str,
    upstream_refs: list[str],
    redact: Redactor,
    target_name: str = "the project",
    docs_url: str = "",
) -> str:
    step = result.step
    cmd = " ".join(step.command)
    failed = result.failed_assertions
    env_lines = [
        f"- {target_name} {env.get('openminion', '?')}"
        + (f" (repo at {env['target_commit']})" if env.get("target_commit") else ""),
        f"- Python {env.get('python', '?')}, {env.get('os', '?')}",
    ]
    if env.get("provider"):
        env_lines.append(f"- Provider: {env['provider']}")
    env_lines.append(f"- Found by Smokejack {env.get('smokejack', '?')}, which runs documented examples in a fresh home")

    expected = [f"- {r.description}" + (f" ({r.why})" if r.why else "") for _, r in result.assertions]
    actual = [f"- {r.description}: {r.observed}" for r in failed] or ["- all assertions passed"]

    parts = [
        "**Environment**",
        *env_lines,
        "",
        "**Summary**",
        title,
        "",
        "**Steps to reproduce**",
        f"1. Install {target_name} {env.get('openminion', '')} and configure a provider.".replace("  ", " "),
        f"2. From the repository root run `{cmd}`" + (f" (documented in {step.doc})" if step.doc else "") + ".",
        "3. Inspect the telemetry database under your OpenMinion home, or read the output below.",
        "",
        "**Expected**",
        *expected,
        "",
        "**Actual**",
        *actual,
        f"- exit code: {result.exit_code if result.exit_code is not None else 'none (timed out)'}"
        f", duration {result.duration_s}s",
        "",
        "**Impact**",
        f"A new builder who follows the documented example `{cmd}` hits this on the first run. "
        + ("The example exits successfully but does not do what it demonstrates." if result.exit_code == 0
           else "The example does not complete."),
        "",
        "**Suspected cause**",
        root_cause.strip() or "Not determined.",
        "",
    ]
    if suggested_fix.strip():
        parts += ["**Suggestions**", suggested_fix.strip(), ""]
    if upstream_refs:
        parts += ["**Related upstream items**", *[f"- {u}" for u in upstream_refs], ""]
    parts += [
        "**Evidence**",
        "```",
        _tail(result.stdout) or "(no stdout)",
        "```",
    ]
    if result.stderr.strip():
        parts += ["stderr:", "```", _tail(result.stderr), "```"]
    if result.key_events:
        parts += ["Telemetry facts:", "```"]
        for ev in result.key_events[:25]:
            parts.append(" ".join(f"{k}={v}" for k, v in ev.items() if k != "output"))
        parts += ["```"]
    if docs_url:
        parts += ["", f"Docs: {docs_url}"]
    return redact("\n".join(parts)) + "\n"

