"""Run Outreach Minion with a real model (Groq via OpenMinion SDK).

This is the demo path for Cortensor Hackathon #5: the same three tools as
demo.py, but driven by a real model through Agent.run instead of direct
calls. The model does the orchestration: research -> draft -> ask for
approval -> save.

Model key: read ONLY from the GROQ_API_KEY environment variable. No key is
stored in this file or in the repo. Example:
    export GROQ_API_KEY="gsk_..."
    /tmp/cortensor-venv/bin/python run_model.py
    /tmp/cortensor-venv/bin/python run_model.py --auto-yes   # test only

Why forced_tools: OpenMinion's default entry context (control-tool schemas
+ the inactive-tool directory) is ~9,100 tokens, which exceeds Groq's
free-tier 8,000 TPM cap for every model on this key. Passing forced_tools
restricts the entry call to clarify + these three tools, which drops the
request to ~3,000 tokens. See BUILDING_BLOCKS_TESTED.md.

Known sandbox quirk (also in README): this VM's NO_PROXY holds bracketed
IPv6 entries ([::1], [fd8b:...]) that httpx 0.29 cannot parse, so the
script clears no_proxy/NO_PROXY first. The egress proxy vars stay untouched.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# httpx 0.29 chokes on the sandbox's bracketed-IPv6 NO_PROXY entries.
os.environ["no_proxy"] = ""
os.environ["NO_PROXY"] = ""

sys.path.insert(0, str(Path(__file__).parent))

from outreach_minion import (  # noqa: E402
    INSTRUCTIONS,
    build_agent,
    draft_cold_email,
    research_business,
    save_approved_draft,
)

TOOL_NAMES = ["research_business", "draft_cold_email", "save_approved_draft"]

PROMPT = (
    "Research this local business and draft one personalised cold email for it, "
    "then save the draft after I approve it. "
    "Complete the four steps IN ORDER with the tools, no shortcuts: "
    "1) research_business, 2) draft_cold_email, 3) wait for my approval, "
    "4) save_approved_draft. Do NOT stop after step 1. Do NOT stop after "
    "step 2. The task is done ONLY when save_approved_draft returns success — "
    "a text summary is not a finished run. "
    "On your FIRST tool call, attach a task_update field with operation "
    "start, expected_revision 0, and user_quote exactly: "
    "\"Research this local business and draft one personalised cold email "
    "for it, then save the draft after I approve it.\" "
    "Save the draft to demo-output/dreamboat-salon-model-draft-2.md "
    "(a new file — do not overwrite the offline demo's file or the "
    "earlier model draft dreamboat-salon-model-draft.md).\n"
    "CRITICAL — copy tool outputs verbatim: when you call "
    "draft_cold_email, pass research_json EXACTLY as research_business "
    "returned it. When you call save_approved_draft, pass draft_json "
    "EXACTLY as draft_cold_email returned it. Copy it character for "
    "character — do NOT re-type, reformat, shorten, paraphrase, or 'fix' "
    "anything. The JSON contains quotes and newlines; re-typing it breaks "
    "the escaping and the save will fail with JSONDecodeError. If you are "
    "unsure you copied it exactly, copy it again from the tool result, "
    "not from memory.\n"
    "Business: Dreamboat Salon — a hair salon in Portland, USA.\n"
    "Website: https://dreamboatsalon.com\n"
    "Use style B (Praise) if the site has a real customer review worth quoting, "
    "otherwise style A (Observation). Follow the 8 hard rules in your instructions."
)


def _log_approval(tool_name: str, args: dict, reason: str, approved: bool) -> None:
    """Append the FULL tool-call args to logs/approvals-<date>.jsonl.

    The interactive log truncates args to 400 chars — that is why run 2's
    draft looked unrecoverable (draft_cold_email's research_json was cut
    off). The draft is deterministic from (research_json, style), so full
    args are enough to rebuild it offline with zero model tokens.
    Logging must never break a run, so failures are printed, not raised.
    """
    try:
        log_dir = Path(__file__).parent / "logs"
        log_dir.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d")
        record = {"tool": tool_name, "args": args,
                  "reason": reason, "approved": approved}
        with open(log_dir / f"approvals-{stamp}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as exc:  # noqa: BLE001 — logging must never break a run
        print(f"[approval log failed: {exc}]")


def _approval_callback(tool_name: str, args: dict, reason: str) -> bool:
    """Human-approval gate for the dangerous save step.

    Pacing: Groq's free tier caps this model at 8,000 tokens/min, and the
    agent's LLM calls bunch inside one minute (entry ~4k input tokens, each
    act call ~4.4-5k as history grows), which rate-limits the run mid-way.
    Sleeping 45 s after each approval spreads consecutive model calls
    >60 s apart. Total run stays under the ~300 s brain turn budget.
    """
    print("\n[APPROVAL REQUESTED]")
    print(f"  tool: {tool_name}")
    print(f"  reason: {reason}")
    print(f"  args: {json.dumps(args, ensure_ascii=False)[:400]}")
    answer = input("Approve this tool call? (yes/no): ").strip().lower()
    approved = answer == "yes"
    print(f"[APPROVAL {'GRANTED' if approved else 'DENIED'}]")
    _log_approval(tool_name, args, reason, approved)
    if approved and tool_name != "save_approved_draft":
        import time
        print("[pacing: sleeping 45s to stay under Groq TPM]")
        time.sleep(45)
    return approved


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto-yes", action="store_true",
                    help="auto-approve the save step (test only, not the demo)")
    ap.add_argument("--model", default=None,
                    help="override the model in openminion-agents.json "
                         "(default: use the config file's model)")
    args = ap.parse_args()

    if not os.environ.get("GROQ_API_KEY"):
        print("ERROR: GROQ_API_KEY is not set in the environment.")
        print("Get a free key at https://console.groq.com/keys and export it:")
        print('  export GROQ_API_KEY="gsk_..."')
        return 2

    from openminion import Agent
    from openminion.api.runtime import APIRuntime
    from openminion.base.config.runtime.profile_overrides import RunProfileOverrides

    project = Path(__file__).parent
    config = project / "openminion-agents.json"
    home = Path(os.environ.get("OPENMINION_HOME", "/tmp/cortensor-home"))

    overrides = RunProfileOverrides(provider="groq")
    if args.model:
        overrides = RunProfileOverrides(provider="groq", model=args.model)
    runtime = APIRuntime.from_config_path(
        str(config),
        home_root=str(home),
        data_root=str(home / "data"),
        run_profile_overrides=overrides,
        logging_mode="interactive",
    )
    agent = Agent(
        instructions=INSTRUCTIONS,
        tools=[research_business, draft_cold_email, save_approved_draft],
        forced_tools=TOOL_NAMES,
        runtime=runtime,
        agent_id="outreach-minion",
        name="outreach-minion",
    )
    print(f"Agent wired: {agent.name} | model: "
          f"{args.model or 'from openminion-agents.json'} (Groq) | "
          f"forced tools: {', '.join(TOOL_NAMES)}")

    approval = None
    if args.auto_yes:
        approval = lambda tool_name, tool_args, reason: True  # noqa: E731

    result = agent.run(
        PROMPT,
        timeout_seconds=300,
        approval_callback=approval or _approval_callback,
    )
    print("\n--- agent final reply ---")
    print(result.text)
    print(f"\nrun_id: {result.run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
