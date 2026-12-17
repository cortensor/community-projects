"""`starter`: the command line for Cortensor Starter."""

from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from typing import Any

import httpx

from . import OPENMINION_PIN, __version__, diagnose, ollama
from .paths import StarterPaths, project_paths, use_project_home

WRAP = 92


def _say(text: str = "", indent: int = 0) -> None:
    if not text:
        print()
        return
    prefix = " " * indent
    for paragraph in text.split("\n"):
        wrapped = textwrap.fill(
            paragraph, WRAP, initial_indent=prefix, subsequent_indent=prefix, break_on_hyphens=False
        )
        print(wrapped if paragraph else "")


def _load_dotenv(paths: StarterPaths) -> None:
    """Read KEY=VALUE lines from .env without overriding the real environment."""
    dotenv = paths.root / ".env"
    if not dotenv.is_file():
        return
    for line in dotenv.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


# ---------------------------------------------------------------- init


def _with_starter_window(client: httpx.Client, model: str, tags: list[str]) -> tuple[str, str]:
    """The model to run, with a window big enough for OpenMinion's prompts, and a note."""
    try:
        current = ollama.model_num_ctx(client, model)
    except httpx.HTTPError:
        return model, ""
    if current and current >= ollama.STARTER_NUM_CTX:
        return model, ""
    variant = ollama.context_variant_name(model)
    if variant in tags:
        return variant, f"Using `{variant}` ({ollama.STARTER_NUM_CTX:,}-token window; `starter doctor` says why)."
    try:
        ollama.create_context_variant(client, model)
    except httpx.HTTPError as exc:
        return model, f"Could not create `{variant}` ({type(exc).__name__}); `starter doctor` shows the manual fix."
    return variant, (
        f"Created `{variant}`: the same weights as `{model}` with a {ollama.STARTER_NUM_CTX:,}-token window "
        f"(no download; `ollama rm {variant}` removes it). OpenMinion never sets Ollama's window, and "
        f"Ollama's default {ollama.OLLAMA_DEFAULT_NUM_CTX:,} tokens drops the start of OpenMinion's longer prompts."
    )


def cmd_init(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .net import make_client
    from .profiles import describe_profiles, write_config

    local_model = args.model
    window_note = ""
    if not args.offline:
        try:
            with make_client(timeout=5.0) as client:
                tags = ollama.list_models(client)
                local_model = local_model or ollama.pick_model(tags)
                if local_model and local_model in tags and not args.keep_window:
                    local_model, window_note = _with_starter_window(client, local_model, tags)
        except httpx.HTTPError:
            _say("Ollama is not reachable, so the `local` profile is off for now (see `starter doctor`).")
    profiles = describe_profiles(dict(os.environ), local_model)
    config = write_config(paths, profiles, dict(os.environ), force=args.force)
    _say(f"Wrote {config.relative_to(paths.root)} (OpenMinion {OPENMINION_PIN}, in-process, no daemon).")
    if window_note:
        _say(window_note)
    _say()
    for profile in profiles.values():
        state = "ready" if profile.ready else "off"
        model = f" model {profile.model}" if profile.model else ""
        _say(f"  {profile.id:<8}{state:<7}{profile.label}{model}")
        if profile.needs:
            _say(f"needs {profile.needs}", indent=17)
    _say()
    _say("Next: `starter doctor`, then `starter explain \"<an error you hit>\"`.")
    return 0


# ---------------------------------------------------------------- doctor


def cmd_doctor(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .net import make_client
    from .preflight import FAIL, INFO, OK, WARN, DoctorContext, ready_profiles, run_checks

    client = None if args.offline else make_client(timeout=10.0)
    try:
        ctx = DoctorContext(paths=paths, env=dict(os.environ), client=client)
        results = run_checks(ctx)
    finally:
        if client is not None:
            client.close()
    if args.json:
        print(json.dumps([vars(check) for check in results], indent=2, default=str))
        return 1 if any(check.status == FAIL for check in results) else 0
    _say(f"Cortensor Starter {__version__} doctor")
    _say()
    marks = {OK: "ok  ", WARN: "warn", FAIL: "FAIL", INFO: "info"}
    for check in results:
        print(
            textwrap.fill(
                f"{check.name}: {check.detail}",
                WRAP,
                initial_indent=f"{marks.get(check.status, check.status):<5} ",
                subsequent_indent=" " * 6,
                break_on_hyphens=False,
            )
        )
        if check.fix:
            _say(f"fix: {check.fix}", indent=6)
        if check.ref:
            _say(f"see: {check.ref}", indent=6)
    fails = sum(check.status == FAIL for check in results)
    warns = sum(check.status == WARN for check in results)
    _say()
    _say(f"{fails} to fix, {warns} warning(s). Ready profiles: {', '.join(ready_profiles(ctx, results))}.")
    return 1 if fails else 0


# ---------------------------------------------------------------- explain


def _conflict_note(outcome: Any) -> None:
    """A flag in the answer that an issue the agent read reports failing, in the issue's words."""
    if not outcome.workaround_conflict:
        return
    issue = outcome.conflict_issue
    _say(f"Careful: #{issue} reports `{outcome.conflict_flag}` failing:")
    _say(outcome.workaround_conflict, indent=2)
    if outcome.working_instead:
        _say("and shows this working instead:")
        _say(outcome.working_instead, indent=2)


def _cli_approver(assume_yes: bool):
    from .tools import report_body_text

    def approve(tool_name: str, tool_args: dict[str, Any]) -> bool:
        _say()
        body_text = report_body_text(tool_args.get("body", "")) if tool_name == "save_report_draft" else ""
        if tool_name == "save_report_draft" and not (str(tool_args.get("title", "")).strip() and body_text):
            # The tool writes nothing without a title and a body, so this call cannot
            # change anything; letting it through makes the agent send the content.
            _say("The agent called save_report_draft with no title or body. It writes nothing like that,")
            _say("so the call goes through and the agent is asked for the content.")
            return True
        _say(f"The agent wants to run `{tool_name}`:")
        if tool_name == "save_report_draft":
            _say(f"title: {tool_args.get('title', '')}", indent=2)
            body = body_text.splitlines()
            for line in body[:12]:
                _say(line, indent=4)
            if len(body) > 12:
                _say(f"... {len(body) - 12} more line(s)", indent=4)
        else:
            _say(json.dumps(tool_args, indent=2)[:800], indent=2)
        if assume_yes:
            _say("Approved by --yes.")
            return True
        if not sys.stdin.isatty():
            _say("Declined: no terminal to ask (pass --yes to approve writes).")
            return False
        answer = input("Allow it? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return approve


def cmd_explain(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .receipts import render
    from .workflows import covers_error, explain_error

    error_text = " ".join(args.error).strip()
    if error_text in {"", "-"}:
        error_text = sys.stdin.read().strip()
    if not error_text:
        _say("Paste the error text: `starter explain \"ValueError: ...\"` or pipe it in with `-`.")
        return 2
    if not paths.config.is_file():
        _say("No project config yet. Run `starter init` first.")
        return 2
    _say(f"Error: {error_text[:200]}")
    _say()

    def show_candidates(hits, source: str) -> None:
        where = "live GitHub search" if source == "live" else "bundled snapshot"
        if hits:
            _say(f"Closest known issues ({where}, no model yet):")
            for hit in hits:
                _say(hit.line(), indent=2)
        else:
            _say(f"No tracker issue shares this error's words ({where}).")
        _say()
        if args.profile == "offline":
            _say("The `offline` profile now runs the same agent on OpenMinion's echo provider (no model; it checks the wiring):")
        elif args.profile == "local":
            _say("The `local` agent now reads the best match and explains it (a laptop model takes 1 to 3 minutes):")
        else:
            _say(f"The `{args.profile}` agent now reads the best match and explains it (about 8 model calls per turn):")

    def show_progress(seconds: float, line: str) -> None:
        print(f"  [{seconds:5.1f} s] {line}", flush=True)

    outcome = explain_error(
        error_text,
        paths=paths,
        profile=args.profile,
        approve=_cli_approver(args.yes),
        issue_mode="offline" if args.offline_issues else "live",
        session_id=args.session,
        on_candidates=show_candidates,
        on_progress=show_progress,
        retries=0 if args.profile == "offline" else max(0, args.retries),
        model_override=args.model or "",
    )
    _say()
    verdict = outcome.verdict
    if args.profile == "offline" and verdict is None and outcome.receipt.outcome == "ok":
        _say("The echo provider repeated the message, so there is no verdict. The wiring works: search,")
        _say("agent turn and receipt. For a real answer: `starter explain --profile local \"<error>\"`.")
    elif verdict is not None:
        link = f"https://github.com/openminion/openminion/issues/{verdict.issue}"
        if verdict.known and verdict.issue and outcome.match == "strong":
            if outcome.recovered:
                _say(f"Known issue: #{verdict.issue} (the agent answered in free text; the evidence check confirms it)")
            else:
                _say(f"Known issue: #{verdict.issue} (the agent's confidence: {verdict.confidence})")
            _say(link, indent=2)
            if covers_error(error_text, outcome.evidence):
                _say("Evidence: the issue quotes your error word for word.")
            else:
                _say(f'Evidence: the issue repeats "{outcome.evidence}" from your error.')
            if outcome.recovered:
                _say(f"The agent said: {outcome.reply.strip()[:600]}")
                _conflict_note(outcome)
            else:
                if verdict.summary:
                    _say(f"What is going wrong: {verdict.summary}")
                if outcome.workaround_conflict and outcome.conflict_in == "workaround":
                    _say(f"Workaround the agent suggested: {verdict.workaround}")
                    _conflict_note(outcome)
                else:
                    _say(f"Workaround: {verdict.workaround or 'the issue gives none yet; follow it for updates.'}")
                if verdict.next_step and outcome.workaround_conflict and outcome.conflict_in == "next step":
                    _say(f"Next step the agent suggested: {verdict.next_step}")
                    _conflict_note(outcome)
                elif verdict.next_step:
                    _say(f"Next step: {verdict.next_step}")
        elif verdict.known and verdict.issue:
            # The agent said known, but the code could not confirm it: a lead, not an answer.
            _say(f"No confirmed match. The agent named #{verdict.issue} (its confidence: {verdict.confidence}),")
            if outcome.evidence:
                _say(f'and #{verdict.issue} repeats "{outcome.evidence}" from your error, but the agent was unsure.')
            else:
                _say(f"but #{verdict.issue} repeats no phrase from your error, so treat it as a lead, not an answer.")
            _say(link, indent=2)
            if verdict.summary:
                _say(f"The agent's summary: {verdict.summary}")
        else:
            _say(f"No known issue matched (the agent's confidence: {verdict.confidence}).")
            if verdict.summary:
                _say(f"What is going wrong: {verdict.summary}")
            if verdict.next_step:
                _say(f"Next step: {verdict.next_step}")
    elif outcome.receipt.outcome == "turn_failed":
        _say("OpenMinion stopped the turn without an answer:")
        _say(outcome.receipt.error, indent=2)
        cause = outcome.receipt.cause
        if cause:
            _say("Why (OpenMinion's own record of its closure judge, which it does not return):")
            _say(cause, indent=2)
        if diagnose.is_portal_schema_502(cause):
            _say("Portal rejected the judge's structured answer, so OpenMinion discarded the agent's answer.")
            _say("On Dec 15 this hit 4 of 5 judge calls on oss-20b; gemma4 passed the 2 that finished")
            _say("(upstream/FINDINGS.md, finding 11). Try `--model gemma4`, or `--profile local`.")
        elif cause:
            _say("The closest issues above still stand; rerun, or try another profile.")
        else:
            _say("The closest issues above still stand. Small local models do this sometimes; rerun, or try a stronger model.")
    elif outcome.reply:
        _say("Agent's answer (free text, not the agreed format):")
        _say(outcome.reply[:1500], indent=2)
        _conflict_note(outcome)
    else:
        _say(f"The model run did not finish ({outcome.receipt.outcome}); the closest issues above still stand.")
        if "Router pool timed out" in outcome.receipt.error:
            _say("Portal's router pool timed out (its limit is about 437 s per call). `starter doctor` shows")
            _say("Portal's live completion rate; rerun when it recovers, or use `--profile local`.")
    if args.raw and outcome.reply:
        _say()
        _say("The agent's raw answer:")
        _say(outcome.reply[:3000], indent=2)
    if args.raw and outcome.draft_reply:
        _say("The agent's raw reply in the draft turn:")
        _say(outcome.draft_reply[:3000], indent=2)
    for warning in outcome.warnings:
        _say(f"check: {warning}")
    if outcome.drafted:
        _say()
        for draft in outcome.drafts:
            how = (
                "the agent wrote it in its reply, and you approved saving it"
                if outcome.saved_from_text
                else "the agent's save_report_draft call, approved by you"
            )
            _say(f"Draft saved: {os.path.relpath(draft, paths.root)} ({how}).")
            _say("Review it, then file it yourself: nothing is posted anywhere.")
        if outcome.declined:
            _say("You declined the report draft, so nothing was saved.")
        elif not outcome.drafts:
            _say("The agent did not write a draft this time; rerun to try again.")
    for note in outcome.notes:
        _say(f"note: {note}")
    _say()
    _say("Receipts, one per agent turn (`starter receipts` shows them all):")
    for receipt in outcome.receipts or [outcome.receipt]:
        _say(render(json.loads(receipt.to_json())), indent=2)
    return 0 if outcome.receipt.outcome == "ok" else 1


# ---------------------------------------------------------------- receipts


def cmd_receipts(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .receipts import load, render

    records = load(paths.receipts)
    if not records:
        _say("No receipts yet. Run `starter explain \"...\"` first.")
        return 0
    shown = records[-args.last :]
    if args.json:
        print(json.dumps(shown, indent=2))
        return 0
    for record in shown:
        _say(render(record))
        _say()
    ok = [r for r in records if r.get("outcome") == "ok"]
    if ok:
        avg_calls = sum(r.get("llm_calls", 0) for r in ok) / len(ok)
        avg_tokens = sum(r.get("input_tokens", 0) for r in ok) / len(ok)
        _say(
            f"{len(records)} turn(s), {len(ok)} ok. Average per ok turn: {avg_calls:.1f} model calls, "
            f"{avg_tokens:,.0f} tokens in."
        )
    return 0


# ---------------------------------------------------------------- trial


def cmd_trial(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .net import make_client
    from .receipts import Receipt, append, render
    from .trial import TRIAL_URL, run_trial

    _say(f"Sending one keyless request to {TRIAL_URL}")
    _say("The public router allows 1 trial request per 15 minutes, and it can take up to 5 minutes.")
    _say("Ours on Dec 14 and Dec 17 2026 both timed out (HTTP 504 after about 300 s).")
    with make_client(timeout=15.0) as client:
        result = run_trial(client)
    outcome = "ok" if result.status == 200 and result.text else ("timeout" if result.status == 504 else "error")
    receipt = Receipt(
        command="trial",
        profile="router-trial",
        model="trial-session",
        outcome=outcome,
        provider="cortensor-router",
        request_id=result.task_id,
        wall_seconds=result.seconds,
        llm_calls=1,
        error=result.error or ("" if result.status == 200 else f"HTTP {result.status}"),
    )
    append(paths.receipts, receipt)
    _say()
    if outcome == "ok":
        _say(f"Answer: {result.text[:200]}")
    _say(render(json.loads(receipt.to_json())), indent=2)
    return 0 if outcome == "ok" else 1


# ---------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="starter",
        description="Cortensor Starter: first-run checks and an example OpenMinion agent for a local model, Cortensor Portal or your router.",
    )
    parser.add_argument("--version", action="version", version=f"cortensor-starter {__version__} (openminion {OPENMINION_PIN})")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="write the project-local OpenMinion config and profiles")
    init.add_argument("--force", action="store_true", help="rebuild the config from `openminion config init`")
    init.add_argument("--model", help="local Ollama model to use (default: best pulled tool-calling model)")
    init.add_argument("--offline", action="store_true", help="do not contact Ollama")
    init.add_argument(
        "--keep-window",
        action="store_true",
        help=f"run the local model as is, with Ollama's default window, not a {ollama.STARTER_NUM_CTX:,}-token variant",
    )
    init.set_defaults(func=cmd_init)

    doctor = sub.add_parser("doctor", help="check the first-run traps, with fixes")
    doctor.add_argument("--offline", action="store_true", help="skip network checks")
    doctor.add_argument("--json", action="store_true", help="print machine-readable results")
    doctor.set_defaults(func=cmd_doctor)

    explain = sub.add_parser("explain", help="ask the agent whether an error is a known OpenMinion or Cortensor issue")
    explain.add_argument("error", nargs="*", help="the error text, or - to read it from stdin")
    explain.add_argument("--profile", default="local", choices=["local", "portal", "router", "offline"])
    explain.add_argument(
        "--model", help="another model on the same route for this run (e.g. `gemma4` on portal; doctor lists them)"
    )
    explain.add_argument("--yes", action="store_true", help="approve the draft write without asking")
    explain.add_argument("--offline-issues", action="store_true", help="search the bundled issue snapshot, not GitHub")
    explain.add_argument("--session", help="OpenMinion session id to continue")
    explain.add_argument("--raw", action="store_true", help="also print the agent's answer exactly as it came back")
    explain.add_argument(
        "--retries",
        type=int,
        default=1,
        help="retry a check turn that read no issue or that OpenMinion stopped without an answer (default 1)",
    )
    explain.set_defaults(func=cmd_explain)

    receipts = sub.add_parser("receipts", help="show what each turn cost: calls, tokens, time, ids")
    receipts.add_argument("--last", type=int, default=5)
    receipts.add_argument("--json", action="store_true")
    receipts.set_defaults(func=cmd_receipts)

    trial = sub.add_parser("trial", help="send one keyless request to the public Cortensor router trial route")
    trial.set_defaults(func=cmd_trial)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = project_paths()
    _load_dotenv(paths)
    # OpenMinion logs every tool registration and migration at INFO. Keep the
    # terminal readable; OPENMINION_LOG_LEVEL=INFO brings them back.
    os.environ.setdefault("OPENMINION_LOG_LEVEL", "WARNING")
    use_project_home(paths)
    return int(args.func(args, paths) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
