"""CLI for the OpenMinion docs assistant.

Usage:
    python -m docs_assistant ask "How do I install the SDK?"
    python -m docs_assistant demo
    python -m docs_assistant check

Before the first real-model run, configure a provider once, e.g.:

    openminion setup --provider openrouter --model <free-model> --no-chat
    openminion setup --provider ollama --model llama3.1 --no-chat

Use --home to keep the SDK config in an isolated directory. Credentials
stay in environment variables; never put keys in source files.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from openminion import (
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
)

from .agent import (
    ask_operator,
    auto_approve,
    build_agent,
    format_result,
    markdown_to_answer,
    run_question,
)

DEMO_QUESTIONS = [
    "How do I install the OpenMinion SDK?",
    "Which providers can I use, and is there a free or local option?",
    "How do I make a tool require operator approval?",
    "And how do sessions work for follow-up questions?",
]


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _build(args, plain: bool = False) -> object:
    root = _project_root()
    if args.home:
        os.environ["OPENMINION_HOME"] = args.home
    return build_agent(
        docs_dir=args.docs or (root / "docs"),
        outputs_dir=args.outputs or (root / "outputs"),
        session_id=args.session,
        config_path=args.config,
        model=args.model,
        plain=plain,
    )


def _cmd_ask(args) -> int:
    try:
        with _build(args) as agent:
            result = run_question(
                agent,
                args.question,
                timeout_seconds=args.timeout,
                approval_callback=ask_operator if args.save else None,
            )
            print(format_result(result))
            if args.save:
                # Ask the agent to persist the answer; approval is requested
                # by the runtime through ask_operator.
                saved = run_question(
                    agent,
                    f"Save the answer to the question {args.question!r} "
                    f"as {args.save!r} using save_answer.",
                    timeout_seconds=args.timeout,
                    approval_callback=ask_operator,
                )
                print(saved.text)
        return 0
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print("answer failed validation; raw text:", file=sys.stderr)
        print(exc.raw_text, file=sys.stderr)
        return 4


def _cmd_demo(args) -> int:
    try:
        with _build(args) as agent:
            for i, question in enumerate(DEMO_QUESTIONS, 1):
                print(f"\n=== demo {i}/{len(DEMO_QUESTIONS)}: {question}")
                try:
                    result = run_question(
                        agent, question, timeout_seconds=args.timeout,
                        approval_callback=auto_approve,
                    )
                except AgentOutputValidationError as exc:
                    # Demo fallback: the model answered in free Markdown
                    # instead of the structured Answer. Convert it and
                    # continue with the next question instead of failing
                    # the whole demo. An empty reply has nothing to
                    # convert, so it still fails.
                    if not (exc.raw_text or "").strip():
                        raise
                    print("answer failed validation; converting Markdown to "
                          "structured Answer:", file=sys.stderr)
                    converted = markdown_to_answer(exc.raw_text)
                    print(format_result(SimpleNamespace(
                        output=converted,
                        text=converted.answer,
                        session_id=args.session,
                        run_id="converted",
                    )))
                    continue
                print(format_result(result))
        return 0
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print("answer failed validation; raw text:", file=sys.stderr)
        print(exc.raw_text, file=sys.stderr)
        return 4


def _cmd_check(args) -> int:
    """Wiring check with the credential-free echo provider.

    This proves configuration, storage, and the local runtime. It does NOT
    prove model-selected tool use; use a real provider for that.
    """
    import subprocess
    import tempfile

    home = tempfile.mkdtemp(prefix="docs-assistant-check-")
    env = dict(os.environ, OPENMINION_HOME=home)
    setup = subprocess.run(
        [sys.executable, "-m", "openminion", "config", "init",
         "--provider", "echo", "--force"],
        env=env, capture_output=True, text=True, timeout=120,
    )
    if setup.returncode != 0:
        print(setup.stdout, file=sys.stderr)
        print(setup.stderr, file=sys.stderr)
        return 5
    args.home = home  # point the Agent at the echo config we just wrote
    try:
        with _build(args, plain=True) as agent:
            result = run_question(agent, "hello", timeout_seconds=60)
            print("echo wiring check passed")
            print(f"reply: {result.text!r}")
            print(f"(session={result.session_id} run={result.run_id})")
        return 0
    except (ProviderError, TurnTimeoutError) as exc:
        print(f"echo check failed: {exc}", file=sys.stderr)
        return 2


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="docs_assistant",
        description="OpenMinion docs assistant (Cortensor Hackathon #5).",
    )
    parser.add_argument("--home", default=None,
                        help="isolated OpenMinion home dir (OPENMINION_HOME)")
    parser.add_argument("--config", default=None,
                        help="project agents.json config path")
    parser.add_argument("--model", default=None,
                        help="model override, e.g. provider:model")
    parser.add_argument("--docs", default=None, help="docs corpus directory")
    parser.add_argument("--outputs", default=None,
                        help="directory for saved answers")
    parser.add_argument("--session", default="docs-assistant",
                        help="session id for continuity")
    parser.add_argument("--timeout", type=float, default=180,
                        help="per-run timeout in seconds")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ask = sub.add_parser("ask", help="ask one question")
    p_ask.add_argument("question")
    p_ask.add_argument("--save", default=None,
                       help="also save the answer as this *.md file (needs approval)")
    p_ask.set_defaults(func=_cmd_ask)

    p_demo = sub.add_parser("demo", help="run the canned demo questions")
    p_demo.set_defaults(func=_cmd_demo)

    p_check = sub.add_parser("check", help="echo-provider wiring check")
    p_check.set_defaults(func=_cmd_check)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
