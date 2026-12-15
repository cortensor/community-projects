"""Scorecards: a terminal view (rich) and a markdown file you can attach as evidence."""

from __future__ import annotations

from rich.console import Console
from rich.markup import escape as esc
from rich.panel import Panel
from rich.table import Table

from .runner import CaseResult, CheckReport, LoadCheck, Report, SkillCheck
from .skillfile import shown_path


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def _yes(v: bool | None) -> str:
    return {True: "yes", False: "no", None: "?"}[v]


def _picked_cell(c: CaseResult) -> str:
    ok = c.trigger_ok
    mark = "[green]✓[/]" if ok else "[red]✗[/]" if ok is False else "[yellow]?[/]"
    return f"{mark} {_yes(c.picked)}"


def _recipe_cell(ratio: float | None, truncated: bool, other: float = 0.0) -> str:
    """Word for word, plus (≈) what arrived only in other words."""
    if ratio is None:
        return "—"
    color = "green" if ratio >= 0.99 else "yellow" if ratio >= 0.5 else "red"
    return (f"[{color}]{ratio:.0%}[/]" + (f" +≈{other:.0%}" if other else "")
            + (" (cut off)" if truncated else ""))


def _other_share(delivered: list[str], partial: list[str], missing: list[str], other_words: list[str]) -> float:
    total = len(delivered) + len(partial) + len(missing)
    return len(other_words) / total if total else 0.0


def _checks_cell(c: CaseResult) -> str:
    if c.judge_error:
        return "[yellow]judge failed[/]"
    if not c.checks:
        return "—"
    color = "green" if c.checks_passed == len(c.checks) else "red" if c.checks_passed == 0 else "yellow"
    return f"[{color}]{c.checks_passed}/{len(c.checks)}[/]" + ("*" if c.judge_note else "")


def _shown_cell(c: CaseResult) -> str:
    if c.actor_error:
        return "[red]error[/]"
    if c.answer_raw:
        return "[yellow]raw JSON[/]"
    return "[yellow]canned reply[/]" if c.answer_replaced else "model's"


def _replay_note(report: Report) -> str:
    if report.mode != "replay" or report.replay_matches is None:
        return ""
    if report.replay_matches:
        return " · [green]same result as the recorded run ✓[/]"
    return " · [red]differs from the recorded run[/]"


def _checks_line(s) -> str:
    line = f"{_pct(s.checks_pass_rate)} ({s.checks_passed}/{s.checks_total})"
    failed = s.checks_total - s.checks_passed
    if s.checks_failed_unseen:
        line += f"; {s.checks_failed_unseen} of the {failed} failed checks never reached the model"
    return line


def _not_received(delivered_missing: tuple[list[str], list[str], list[str]]) -> list[tuple[str, str]]:
    """Recipe parts that did not arrive whole, each with a mark: ✗ not at all, ≈ only in other words,
    ½ cut off part-way."""
    partial, missing, other_words = delivered_missing
    marks = [("≈" if m in other_words else "½", m) for m in partial]
    marks += [("≈" if m in other_words else "✗", m) for m in missing]
    return marks


_MARK_STYLE = {"✗": "red", "≈": "yellow", "½": "yellow"}
_MARK_NOTE = {"≈": " (not verbatim, but its words arrived, e.g. in the Skill Card)", "½": " (cut off part-way)", "✗": ""}
LEGEND = "✗ not at all, ≈ only in other words, ½ cut off part-way"


def _load_lines(load: LoadCheck) -> list[str]:
    lines = []
    if load.units_total:
        lines.append(f"OpenMinion stored {load.units_stored}/{load.units_total} recipe parts (steps + checks) from the file")
    if load.structural_outcome:
        portable = "" if load.portable_ok is None else (" · portable format ok" if load.portable_ok else
                                                        f" · portable format FAILS ({', '.join(load.portable_errors)})")
        lines.append(f"`openminion skill test`: {esc(load.structural_outcome)}{esc(portable)}")
    lines += [f"• {esc(w)}" for w in load.plain]
    return lines


def render_rehearsal(report: Report, console: Console | None = None) -> None:
    console = console or Console()
    s = report.score
    head = (f"[bold]{esc(report.skill_title)}[/] (`{esc(report.skill_id)}`)\n"
            f"model: {esc(report.model)} via {esc(report.provider)} · mode: {report.mode} · OpenMinion {report.openminion_version}"
            + _replay_note(report))
    console.print(Panel(head, title="Rehearsal", expand=False))
    for d in report.replay_differences:
        console.print(f"  [red]replay differs[/] {esc(d)}")
    for n in report.replay_notes:
        console.print(f"  [dim]replay note: {esc(n)}[/]")
    load = _load_lines(report.load)
    if load:
        console.print("[bold]Loading the skill[/]")
        for line in load:
            console.print("  " + line)

    t = Table(title="Practice requests", show_lines=False)
    for col in ("case", "should use?", "picked", "recipe reached model", "answer shown", "checks passed", "calls", "prompt tokens"):
        t.add_column(col)
    for c in report.cases:
        err = f" [red]({esc(c.actor_error[:40])})[/]" if c.actor_error else ""
        t.add_row(esc(c.id) + err, c.expect, _picked_cell(c),
                  _recipe_cell(c.delivery_ratio, c.snippet_truncated, _other_share(c.delivered, c.partial, c.missing,
                                                                                   c.in_other_words)),
                  _shown_cell(c), _checks_cell(c), str(c.calls), f"{c.prompt_tokens:,}" + ("~" if c.tokens_estimated else ""))
    console.print(t)
    if any(c.judge_note for c in report.cases):
        console.print("[dim]* OpenMinion did not return the judge's verdicts; Rehearsal read them from the judge model's own reply.[/]")

    lost = next((c for c in report.cases if c.missing or c.partial), None)
    if lost:
        console.print(f"[bold]What the model did not get[/] (e.g. case `{esc(lost.id)}`; {LEGEND}):")
        for mark, m in _not_received((lost.partial, lost.missing, lost.in_other_words))[:8]:
            console.print(f"  [{_MARK_STYLE[mark]}]{mark}[/] {esc(m)}[dim]{_MARK_NOTE[mark]}[/]")

    verdict_color = {"PASS": "green", "INCONCLUSIVE": "yellow"}.get(report.verdict, "red")
    lines = [
        f"Picked at the right times: [bold]{_pct(s.trigger_accuracy)}[/]  "
        f"(hits {s.hits}, misses {s.misses}, false alarms {s.false_alarms}, correct skips {s.correct_skips})",
        f"Recipe reached the model: [bold]{_pct(s.delivery_avg)}[/] verbatim on average"
        + (f" (+{_pct(s.other_words_avg)} only in other words)" if s.other_words_avg else "")
        + (f", cut off in {s.truncated_cases} case(s)" if s.truncated_cases else ""),
        f"Skill's checks passed: [bold]{_checks_line(s)}[/]",
        *([f"Answers OpenMinion replaced with a canned reply: [bold yellow]{s.answers_replaced} of {s.cases}[/]"]
          if s.answers_replaced else []),
        *([f"Answers shown as the model's raw JSON: [bold yellow]{s.answers_raw} of {s.cases}[/]"]
          if s.answers_raw else []),
        f"Cost: {s.avg_calls} model calls and ~{s.avg_prompt_tokens:,} prompt tokens per request"
        + (f"; grading used {s.judge_tokens:,} tokens" if s.judge_tokens else ""),
        f"Verdict: [bold {verdict_color}]{report.verdict}[/]",
    ] + [f"  - {esc(r)}" for r in report.reasons] + [f"  [yellow]! {esc(w)}[/]" for w in report.warnings]
    console.print(Panel("\n".join(lines), title="Scorecard", expand=False))
    console.print(f"[dim]full report: {esc(shown_path(report.run_dir))}/report.json"
                  + (f" · recording: {esc(shown_path(report.recording))}" if report.recording else "") + "[/]")


def render_check(report: CheckReport, console: Console | None = None) -> None:
    console = console or Console()
    t = Table(title=f"Skill check (no model, OpenMinion {report.openminion_version})")
    t.add_column("skill", max_width=30)
    for col in ("stored", "reached model", "block (tokens)", "warnings", "portable"):
        t.add_column(col)
    for k in report.skills:
        if k.error and not k.load:
            t.add_row(esc(k.title), f"[red]not loaded[/] {esc(k.error[:50])}", "", "", "", "")
            continue
        load = k.load
        assert load is not None
        stored = f"{load.units_stored}/{load.units_total}" if load.units_total else "—"
        reached = _recipe_cell(k.delivery_ratio, k.snippet_truncated,
                               _other_share(k.delivered, k.partial, k.missing, k.in_other_words))
        block = f"{k.snippet_tokens} of ~{k.skill_tokens}" if k.snippet_tokens else "—"
        portable = "—" if load.portable_ok is None else ("ok" if load.portable_ok else "[red]fails[/]")
        title = esc(k.title) + (f" [yellow]({esc(k.error[:30])})[/]" if k.error else "")
        t.add_row(title, stored, reached, block, str(len(load.plain)), portable)
    console.print(t)
    console.print("[dim]reached model: the steps and checks that arrived word for word, +≈ those that arrived only "
                  "in other words[/]")
    for k in report.skills:
        lost = _not_received((k.partial, k.missing, k.in_other_words))
        if lost:
            console.print(f"[bold]{esc(k.title)}[/]: what the model did not get ({LEGEND}) →")
            for mark, m in lost[:6]:
                console.print(f"  [{_MARK_STYLE[mark]}]{mark}[/] {esc(m)}")
            if len(lost) > 6:
                console.print(f"  … and {len(lost) - 6} more")
    for w in report.warnings:
        console.print(f"[yellow]! {esc(w)}[/]")
    console.print(f"[dim]full report: {esc(shown_path(report.run_dir))}/check.json[/]")


# ---------------------------------------------------------------------------------------------
# markdown
# ---------------------------------------------------------------------------------------------
def _md_load(load: LoadCheck) -> list[str]:
    out = []
    if load.units_total:
        out.append(f"- OpenMinion stored {load.units_stored}/{load.units_total} recipe parts (steps + checks).")
    if load.structural_outcome:
        out.append(f"- `openminion skill test`: **{load.structural_outcome}**; portable format: "
                   + ("ok" if load.portable_ok else f"fails ({', '.join(load.portable_errors) or 'unknown'})"))
    out += [f"- {w}" for w in load.plain]
    return out


def markdown_rehearsal(report: Report) -> str:
    s = report.score
    lines = [
        f"# Rehearsal: {report.skill_title} (`{report.skill_id}`)",
        "",
        f"**Verdict: {report.verdict}**" + ("" if not report.reasons else " — " + "; ".join(report.reasons)),
        "",
        f"- Model: `{report.model}` via {report.provider} ({report.mode}); OpenMinion {report.openminion_version}; "
        f"Rehearsal {report.rehearsal_version}; {report.started_at}",
        f"- Picked at the right times: **{_pct(s.trigger_accuracy)}** (hits {s.hits}, misses {s.misses}, "
        f"false alarms {s.false_alarms}, correct skips {s.correct_skips})",
        f"- Recipe reached the model: **{_pct(s.delivery_avg)}** verbatim on average"
        + (f" (+{_pct(s.other_words_avg)} only in other words)" if s.other_words_avg else "")
        + f"; cut off in {s.truncated_cases} case(s)",
        f"- Skill's checks passed: **{_checks_line(s)}**",
        *([f"- Answers OpenMinion replaced with a canned reply: **{s.answers_replaced} of {s.cases}**"] if s.answers_replaced else []),
        *([f"- Answers shown as the model's raw JSON: **{s.answers_raw} of {s.cases}**"] if s.answers_raw else []),
        f"- Cost: {s.avg_calls} model calls, ~{s.avg_prompt_tokens:,} prompt tokens per request; grading {s.judge_tokens:,} tokens",
        *([f"- Replay: {'same result as the recorded run' if report.replay_matches else 'differs from the recorded run: ' + '; '.join(report.replay_differences)}"]
          if report.replay_matches is not None else []),
        *[f"- Replay note: {n}" for n in report.replay_notes],
        *([""] + [f"> ⚠ {w}" for w in report.warnings] if report.warnings else []),
        "",
        "## Loading the skill",
        *_md_load(report.load),
        *([f"- The skill picker is shown: `{report.picker_view[:400]}`"] if report.picker_view else []),
        "",
        "## Practice requests",
        "",
        "| case | should use? | picked | recipe reached model | answer shown | checks passed | calls | prompt tokens |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in report.cases:
        checks = "judge failed" if c.judge_error else (f"{c.checks_passed}/{len(c.checks)}" + ("*" if c.judge_note else "") if c.checks else "—")
        mark = "✓" if c.trigger_ok else "✗" if c.trigger_ok is False else "?"
        reach = "—" if c.delivery_ratio is None else f"{c.delivery_ratio:.0%}" + (" (cut off)" if c.snippet_truncated else "")
        shown = "error" if c.actor_error else ("raw JSON" if c.answer_raw else "canned reply" if c.answer_replaced
                                               else "model's")
        lines.append(f"| {c.id} | {c.expect} | {mark} {_yes(c.picked)} | {reach} | {shown} | {checks} | {c.calls} | {c.prompt_tokens:,} |")
    lost = next((c for c in report.cases if c.missing or c.partial), None)
    if lost:
        lines += ["", f"## What the model did not get (case `{lost.id}`; {LEGEND})", ""]
        lines += [f"- {mark} {m}{_MARK_NOTE[mark]}" for mark, m in _not_received((lost.partial, lost.missing, lost.in_other_words))]
        if lost.snippet_text:
            lines += ["", "What the model received for this skill, exactly:", "", "```text", lost.snippet_text, "```"]
    replaced = [c for c in report.cases if c.answer_replaced]
    if replaced:
        lines += ["", "## Answers OpenMinion replaced", "",
                  "The model answered, but OpenMinion showed a canned reply instead (issues #719, #895).", ""]
        for c in replaced:
            wrote = " ".join((c.model_answer or "").split())
            lines.append(f"- **{c.id}**: shown \"{' '.join(c.answer.split())[:120]}\""
                         + (f" — {c.replaced_because}" if c.replaced_because else "")
                         + f". The model wrote {len(c.model_answer or ''):,} characters: \"{wrote[:160]}{'…' if len(wrote) > 160 else ''}\"")
    graded = [c for c in report.cases if c.checks]
    if graded:
        lines += ["", "## Check-by-check grading", ""]
        for c in graded:
            lines.append(f"**{c.id}**" + (" (graded what the model wrote; OpenMinion showed a canned reply)" if c.answer_replaced else "")
                         + (f" (\\* {c.judge_note})" if c.judge_note else ""))
            lines += [f"- {'✓' if v.passed else '✗'} {v.check} — {v.evidence}"
                      + (" *(this check never reached the model)*" if v.check in c.checks_unseen else "") for v in c.checks or []]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def markdown_check(report: CheckReport) -> str:
    lines = [
        f"# Skill check (OpenMinion {report.openminion_version}, Rehearsal {report.rehearsal_version})",
        "",
        "No model and no key: a local stub model always picks the skill, so this shows only what OpenMinion keeps "
        "from each file and how much of it reaches the model in a normal turn. \"Reached the model\" counts the steps "
        "and checks that arrive word for word; those that arrive only in other words (usually because the Skill Card "
        "restates them) are listed under each skill.",
        "",
        *([f"> ⚠ {w}" for w in report.warnings] + [""] if report.warnings else []),
        "| skill | stored by OpenMinion | reached the model | skill block (tokens) | load warnings | portable format |",
        "|---|---|---|---|---|---|",
    ]
    for k in report.skills:
        if not k.load:
            lines.append(f"| {k.title} | not loaded: {k.error} | | | | |")
            continue
        load = k.load
        reach = "—" if k.delivery_ratio is None else f"{k.delivery_ratio:.0%}" + (" (cut off)" if k.snippet_truncated else "")
        portable = "—" if load.portable_ok is None else ("ok" if load.portable_ok else ", ".join(load.portable_errors))
        lines.append(f"| {k.title} | {load.units_stored}/{load.units_total} | {reach} | {k.snippet_tokens} of ~{k.skill_tokens} "
                     f"| {len(load.plain)} | {portable} |")
    for k in report.skills:
        if k.load and (k.missing or k.partial or k.load.plain or k.picker_view):
            lines += ["", f"## {k.title}", ""]
            if k.picker_view:
                seen = ", ".join(f"{name} {'✓' if v else '✗'}" for name, v in k.picker_sees.items() if v is not None)
                lines.append(f"- the skill picker is shown: `{k.picker_view[:400]}`" + (f" ({seen})" if seen else ""))
            lines += [f"- reached the model only in other words: {m}" if m in k.in_other_words
                      else f"- reached the model cut off part-way: {m}" for m in k.partial]
            lines += [f"- reached the model only in other words: {m}" if m in k.in_other_words
                      else f"- never reached the model: {m}" for m in k.missing]
            lines += [f"- load warning: {w}" for w in k.load.plain]
            if k.snippet_text:
                lines += ["", "<details><summary>What the model receives for this skill</summary>", "", "```text",
                          k.snippet_text, "```", "", "</details>"]
    return "\n".join(lines).rstrip() + "\n"
