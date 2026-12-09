"""MinionHelp — docs-grounded support copilot for OpenMinion/Cortensor builders.

Usage:
  python minionhelp.py ask "how do I configure the Cortensor provider?"
  python minionhelp.py ask "why does Agent() fail in a fresh folder?" --user toni
  python minionhelp.py version
  python minionhelp.py probe
  python minionhelp.py draft-issue --title "..." --context "..."

Model keys are never stored: each run fetches a fresh short-lived vault
surrogate (Groq by default, OpenRouter with --provider openrouter), or
uses a *_API_KEY already present in the environment. The key value is
never printed. Run `python minionhelp.py ask --help` for options.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# Proxy sanitisation must happen before any httpx client is created
# (OpenMinion uses httpx; see minionhelp.auth for why).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from minionhelp import auth  # noqa: E402

auth.sanitize_proxy_env()

from minionhelp.agent import (  # noqa: E402
    Answer,
    build_agent,
    ensure_config,
    verify_citations,
)
from minionhelp.approval import parse_approval_decision  # noqa: E402
from minionhelp.docs_store import DocsStore  # noqa: E402
from minionhelp.draft import draft_issue_via_runtime  # noqa: E402

DEFAULT_TIMEOUT = 300.0

# The brain caps each turn at 100_000 LLM tokens by default
# (openminion.services.brain.metadata reads the
# OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS env override). A docs turn on a
# reasoning model burned 92,319 of those on Q1 alone (16 LLM calls, 23
# tool calls) and died at the request-boundary guard (WHAT_WE_LEARNED
# #15). 200,000 leaves headroom for reasoning traces; it is a ceiling,
# not a target — the snapshot fallback in fetch_doc is what stops the
# retry spin that burned the budget in the first place.
BRAIN_MAX_TOTAL_LLM_TOKENS = "200000"


def apply_brain_budget_default() -> None:
    """Default the brain's per-turn token budget unless already set."""
    os.environ.setdefault(
        "OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS", BRAIN_MAX_TOTAL_LLM_TOKENS
    )


# Tools that are Handoff delegations to a read-only peer agent. The brain
# names the delegate tool after the Handoff itself ("citation_checker"),
# not "transfer_to_..." — both shapes are auto-approved because delegating
# a verification question to a read-only peer has no side effects.
# Everything else goes to the operator prompt; EOF or anything but an
# affirmative answer denies.
HANDOFF_DELEGATE_TOOLS = {"citation_checker"}


# Attempts for one `ask`: the base user session plus up to two retries in
# fresh sessions (see WHAT_WE_LEARNED #7 — the brain's canned clarify is
# nondeterministic and can strike twice in a row).
def ask_attempt_users(user: str) -> tuple[str, ...]:
    return (user, f"{user}-r1", f"{user}-r2")


def _approval_prompt(tool_name: str, args: dict, approval_id: str) -> bool:
    """Operator gate for a tool the action policy flagged.

    Shows the exact request, asks on stdin, returns True only for an
    affirmative answer. EOF or anything else denies. The approval id is
    shown so the decision can be traced in logs.

    Exception: Handoff delegations to the read-only citation-checker peer
    are auto-approved (and logged).
    """
    if (tool_name.startswith("transfer_to_")
            or tool_name in HANDOFF_DELEGATE_TOOLS):
        print(f"\n[approval auto-approved id={approval_id}] "
              f"handoff delegate {tool_name} (read-only peer, no side effects)")
        return True
    print(f"\n[approval requested id={approval_id}] tool={tool_name}")
    print("args:", json.dumps(args, ensure_ascii=False)[:1000])
    try:
        decision = input("Approve this exact action? [yes/no] ").strip().lower()
    except EOFError:
        print("[approval] no input (EOF) -> denied")
        return False
    approved = parse_approval_decision(decision)
    print(f"[approval] {'approved' if approved else 'denied'}")
    return approved


def _print_answer(answer: Answer) -> None:
    print("\n=== Answer ===")
    print(answer.answer)
    if answer.citations:
        print("\n--- Citations ---")
        for i, cit in enumerate(answer.citations, 1):
            mark = "verified" if cit.verified else "unverified"
            print(f"[{i}] ({mark}) {cit.url}")
            print(f"    \"{cit.quote}\"")
    print(f"\nConfidence: {answer.confidence:.2f}")
    if answer.open_questions:
        print("Open questions:")
        for q in answer.open_questions:
            print(f"  - {q}")


def _on_delta(_event: object) -> None:
    sys.stderr.write(".")
    sys.stderr.flush()


def _run_turn(agent, message: str, args: argparse.Namespace):
    """Run one turn and classify the outcome.

    Returns (kind, result, raw): kind "ok" carries the AgentRunResult;
    "clarify" / "closure" / "validation" carry the raw reply text that
    failed output validation; "provider" / "timeout" carry the failure
    message. Provider and timeout failures are classified here (not
    raised) so the caller handles every outcome in one place.
    """
    from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError
    from minionhelp.agent import is_canned_clarify, is_closure_unverified

    try:
        result = agent.run_stream(
            message,
            timeout_seconds=args.timeout,
            approval_callback=_approval_prompt,
            on_delta=_on_delta,
        )
    except ProviderError as exc:
        sys.stderr.write("\n")
        return ("provider", None, f"{exc.code}: {exc.message}")
    except TurnTimeoutError as exc:
        sys.stderr.write("\n")
        return ("timeout", None, str(exc))
    except AgentOutputValidationError as exc:
        sys.stderr.write("\n")
        raw = exc.raw_text or ""
        if is_canned_clarify(raw):
            return ("clarify", None, raw)
        if is_closure_unverified(raw):
            return ("closure", None, raw)
        return ("validation", None, raw)
    sys.stderr.write("\n")
    return ("ok", result, "")


def cmd_ask(args: argparse.Namespace) -> int:
    from minionhelp.agent import (
        Answer, answer_from_markdown, build_clarify_restatement,
        clear_call_log, CALL_LOG, is_brain_stop_notice, is_closure_unverified,
        strip_agent_prefix,
    )

    store = DocsStore()
    try:
        key_source = auth.ensure_provider_key(args.provider)
    except RuntimeError as exc:
        print(f"error: cannot obtain a {args.provider} key: {exc}", file=sys.stderr)
        return 2
    os.environ["MINIONHELP_PROVIDER"] = args.provider
    os.environ["MINIONHELP_MODEL"] = args.model
    config_path = ensure_config(args.provider, args.model, args.timeout)
    print(f"[minionhelp] provider={args.provider} model={args.model} "
          f"key={key_source} session=minionhelp-{args.user}", file=sys.stderr)

    # Up to two automatic retries, each in a fresh session, when the brain
    # fail-closes at the closure gate because the judge did not return
    # structured output (WHAT_WE_LEARNED #15). That failure is
    # nondeterministic — a fresh session sometimes lands.
    #
    # The canned task-context clarify is handled DIFFERENTLY
    # (WHAT_WE_LEARNED #17): the SDK stores the clarify context and
    # designs the NEXT turn of the SAME session to answer it, so the CLI
    # first restates the task + required conditions in-session (once per
    # session). Only if the restatement clarifies again does it fall back
    # to a fresh session. A fresh session on the first clarify just
    # re-rolls the same entry dice — it failed 3/3 on both DeepSeek and
    # Groq 120b on 5–6 Dec.
    answer: Answer | None = None
    result = None
    fallback_used = False
    for attempt, user in enumerate(ask_attempt_users(args.user)):
        clear_call_log()
        agent = build_agent(
            provider=args.provider, model=args.model, user=user,
            config_path=config_path, store=store,
        )
        try:
            with agent:
                kind, result, raw = _run_turn(agent, args.question, args)
                if kind == "provider":
                    print(f"\nprovider failed: {raw}", file=sys.stderr)
                    return 1
                if kind == "timeout":
                    print(f"\nturn timed out: {raw}", file=sys.stderr)
                    return 1
                if kind == "clarify":
                    print("[clarify-answer] brain asked for the task and "
                          "its required conditions — restating them in this "
                          "session instead of starting a fresh one.",
                          file=sys.stderr)
                    kind, result, raw = _run_turn(
                        agent, build_clarify_restatement(args.question), args)
                    if kind == "provider":
                        print(f"\nprovider failed: {raw}", file=sys.stderr)
                        return 1
                    if kind == "timeout":
                        print(f"\nturn timed out: {raw}", file=sys.stderr)
                        return 1
                    if kind == "clarify" and attempt < 2:
                        print("[retry] the restatement clarified again — "
                              "retrying in a fresh session "
                              f"(attempt {attempt + 2} of 3).", file=sys.stderr)
                        continue
                if kind == "closure" and attempt < 2:
                    print("[retry] closure judge did not return "
                          "structured output — retrying in a fresh "
                          f"session (attempt {attempt + 2} of 3).",
                          file=sys.stderr)
                    continue
                if kind == "ok":
                    print(f"[run] state={result.run_state} "
                          f"session={result.session_id}", file=sys.stderr)
                    # Canonical thread-resume path: a run paused for approval
                    # carries a non-completed run_state and a thread id.
                    if (result.thread_id and result.run_state
                            and result.run_state.lower() not in
                            ("completed", "done", "settled", "success")):
                        print("\n[pending approval] The run paused for a decision:")
                        print(result.text)
                        try:
                            decision = input("Allow this exact action? [yes/no] ").strip()
                        except EOFError:
                            decision = "no"
                        resolved = agent.run(decision, thread_id=result.thread_id,
                                             timeout_seconds=args.timeout,
                                             approval_callback=_approval_prompt)
                        print(f"[run] resolved state={resolved.run_state}",
                              file=sys.stderr)
                        result = resolved
                    if isinstance(result.output, Answer):
                        answer = result.output
                    else:
                        raw_text = result.text or ""
                        if is_closure_unverified(raw_text) and attempt < 2:
                            print("[retry] closure judge did not return "
                                  "structured output — retrying in a fresh "
                                  f"session (attempt {attempt + 2} of 3).",
                                  file=sys.stderr)
                            continue
                        fallback = answer_from_markdown(raw_text, CALL_LOG)
                        if fallback is None:
                            if is_brain_stop_notice(raw_text):
                                print("error: turn failed: "
                                      f"{strip_agent_prefix(raw_text)[:200]}",
                                      file=sys.stderr)
                                return 1
                            print("warning: model did not return a typed Answer; "
                                  "showing raw text", file=sys.stderr)
                            print("\n=== Answer (raw) ===")
                            print(result.text)
                            return 0
                        print("\n[fallback] result was not a typed Answer — "
                              "rebuilding from the reply + fetched docs.",
                              file=sys.stderr)
                        answer = fallback
                        fallback_used = True
                    break
                # Validation failure with no usable fallback: the turn
                # produced no answer (canned clarify on the last attempt,
                # closure on the last attempt, or another validation
                # failure). The markdown fallback is the last resort.
                fallback = answer_from_markdown(raw, CALL_LOG)
                if fallback is None:
                    print("\nmodel reply did not validate as a typed "
                          "Answer, and no usable answer text came back.",
                          file=sys.stderr)
                    print(f"raw text: {raw}", file=sys.stderr)
                    return 1
                print("\n[fallback] model returned markdown, not the "
                      "Answer JSON — rebuilding the answer from the "
                      "reply + the docs the agent actually fetched.",
                      file=sys.stderr)
                answer = fallback
                fallback_used = True
                break
        finally:
            try:
                agent.close()
            except Exception:
                pass
    if answer is None:
        print("error: no answer produced", file=sys.stderr)
        return 1
    checks = verify_citations(
        answer, model=args.model, config_path=config_path, store=store,
        max_checks=args.verify,
    )
    for cit, check in zip(answer.citations, checks):
        cit.verified = bool(check.quote_found)
    if checks:
        print("\n--- Citation verification ---")
        for check in checks:
            status = "OK" if check.quote_found else "NOT FOUND"
            print(f"[{status}] {check.url} — {check.note}")
    _print_answer(answer)
    if fallback_used:
        print("\n[note] this answer used the markdown fallback "
              "(typed output failed on this turn).")
    print(f"\n[session] minionhelp-{args.user}")
    return 0


def cmd_version(_args: argparse.Namespace) -> int:
    import importlib.metadata

    try:
        installed = importlib.metadata.version("openminion")
    except importlib.metadata.PackageNotFoundError:
        installed = "not installed"
    store = DocsStore()
    mentioned = store.versions_mentioned()
    print(f"openminion installed: {installed}")
    print(f"versions named in docs snapshot: {', '.join(mentioned) or '(none)'}")
    if mentioned and installed not in mentioned:
        print(f"NOTE: docs name other versions {mentioned} — possible docs drift")
    print(f"snapshot pages: {len(store._load())}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    from openminion import ProviderError, TurnTimeoutError
    from minionhelp import probes

    store = DocsStore()
    try:
        key_source = auth.ensure_provider_key(args.provider)
    except RuntimeError as exc:
        print(f"error: cannot obtain a {args.provider} key: {exc}", file=sys.stderr)
        return 2
    config_path = ensure_config(args.provider, args.model, args.timeout)
    print(f"[probe] provider={args.provider} model={args.model} key={key_source}",
          file=sys.stderr)
    agent = build_agent(
        provider=args.provider, model=args.model, user="probe",
        config_path=config_path, store=store, with_checker=False,
    )
    results = []
    try:
        with agent:
            for fn in (probes.probe_773_telemetry, probes.probe_804_long_message,
                       probes.probe_852_approval_exception):
                try:
                    results.append(fn(agent))
                except Exception as exc:  # noqa: BLE001 - probe must not die
                    results.append({"id": "?", "title": fn.__name__,
                                    "reproduced": None,
                                    "evidence": f"probe error: {exc}"})
            try:
                results.append(probes.probe_853_typed_output(
                    model=args.model, config_path=config_path))
            except Exception as exc:  # noqa: BLE001
                results.append({"id": "#853", "title": "output_type schema not shown",
                                "reproduced": None,
                                "evidence": f"probe error: {exc}"})
            try:
                results.append(probes.probe_774_handoff_timeout(
                    model=args.model, config_path=config_path))
            except Exception as exc:  # noqa: BLE001
                results.append({"id": "#774", "title": "Handoff leg cannot be bounded",
                                "reproduced": None,
                                "evidence": f"probe error: {exc}"})
    finally:
        try:
            agent.close()
        except Exception:
            pass
    print(json.dumps({"probes": results}, indent=2, ensure_ascii=False))
    return 0


def cmd_draft_issue(args: argparse.Namespace) -> int:
    try:
        key_source = auth.ensure_provider_key(args.provider)
    except RuntimeError as exc:
        print(f"error: cannot obtain a {args.provider} key: {exc}", file=sys.stderr)
        return 2
    config_path = ensure_config(args.provider, args.model, args.timeout)
    print(f"[draft-issue] provider={args.provider} model={args.model} "
          f"key={key_source} (APIRuntime path)", file=sys.stderr)
    raw = draft_issue_via_runtime(
        title=args.title, context=args.context, model=args.model,
        config_path=config_path, approval_callback=_approval_prompt,
    )
    print("\n=== Draft issue (APIRuntime, NOT filed) ===")
    print(raw.get("body") or "")
    print(f"\n[run] state={raw.get('run_state')} run_id={raw.get('run_id')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    apply_brain_budget_default()
    parser = argparse.ArgumentParser(prog="minionhelp", description=__doc__)
    parser.add_argument("--provider", default="groq",
                        choices=["groq", "openrouter", "sandbase"],
                        help="model provider (default: groq)")
    parser.add_argument("--model", default=None,
                        help="model id (default: provider default)")
    parser.add_argument("--user", default="default",
                        help="user id; one durable session per user")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help="per-turn timeout in seconds (default: 300)")
    sub = parser.add_subparsers(dest="command", required=True)
    p_ask = sub.add_parser("ask", help="ask one question")
    p_ask.add_argument("question")
    p_ask.add_argument("--verify", type=int, default=3,
                       help="how many citations to verify after the turn (default: 3)")
    p_ask.set_defaults(func=cmd_ask)
    p_ver = sub.add_parser("version", help="show versions + snapshot info")
    p_ver.set_defaults(func=cmd_version)
    p_probe = sub.add_parser("probe", help="re-run the known-issue probes")
    p_probe.set_defaults(func=cmd_probe)
    p_draft = sub.add_parser("draft-issue", help="draft an issue via APIRuntime")
    p_draft.add_argument("--title", required=True)
    p_draft.add_argument("--context", required=True)
    p_draft.set_defaults(func=cmd_draft_issue)
    args = parser.parse_args(argv)
    if args.model is None:
        args.model = auth.default_model(args.provider)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
