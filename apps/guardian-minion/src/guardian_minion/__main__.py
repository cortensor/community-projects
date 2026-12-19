"""CLI for Guardian Minion.

Examples:
  python -m guardian_minion --provider echo --auto-approve
      Credential-free demo: the echo provider cannot call a model, so every
      mail runs on the deterministic rule planner. Proves the loop, tools,
      firewall, approval gate and trace end to end.
  python -m guardian_minion --provider pollinations --auto-approve
      Model-backed run on the free Pollinations tier (no key needed).
      The model proposes each plan as a typed object; a reviewer
      subagent checks it and the rule planner validates it.
      Pollinations uses the provider adapter directly (see --adapter):
      the Agent facade's decide-phase request exceeds the free tier's
      16,000-char prompt cap (HTTP 413).
  python -m guardian_minion --provider openrouter --auto-approve
      Model-backed run. Needs OPENROUTER_API_KEY in the environment and an
      agent profile in .openminion/agents.json (see agents.json.example).
      The model proposes each plan; the rule planner validates it.
  python -m guardian_minion --provider cortensor --auto-approve
      Cortensor-backed run. Needs a local Cortensor router on
      127.0.0.1:8080 or Portal access (see README).
  python -m guardian_minion --mail 001-meeting --auto-approve
      One mail only.
  python -m guardian_minion --direct "Check order A-104"
      Let the OpenMinion agent answer directly with its native tool loop.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from guardian_minion import agent as guardian_agent  # noqa: E402
from guardian_minion import stores  # noqa: E402

AGENT_PROFILES = {
    "echo": "guardian-echo",
    "openrouter": "guardian-openrouter",
    "cortensor": "guardian-cortensor",
    "pollinations": "guardian-pollinations",
}

# Profiles whose provider cannot carry the Agent facade's decide-phase
# request (see guardian_minion/direct.py): they run through the provider
# adapter instead, automatically.
ADAPTER_PROFILES = {"pollinations"}


def _build_pair(config_path, agent_id, suffix, use_adapter):
    """Build the (plan agent, reviewer) pair for the loop.

    Either the Agent facade (build_plan_agent/build_reviewer) or the
    provider-adapter stand-ins (build_direct_plan_agent /
    build_direct_reviewer) — both expose the same .run(prompt) API the
    loop expects."""
    if use_adapter:
        from guardian_minion import direct as direct_mod
        return (direct_mod.build_direct_plan_agent(config_path, agent_id),
                direct_mod.build_direct_reviewer(config_path, agent_id))
    return (guardian_agent.build_plan_agent(
                config_path, agent_id, session_id=f"guardian-{suffix}"),
            guardian_agent.build_reviewer(
                config_path, agent_id, session_id=f"reviewer-{suffix}"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="guardian-minion")
    parser.add_argument("--provider", default="echo",
                        choices=list(AGENT_PROFILES),
                        help="model provider (default: echo, no key needed)")
    parser.add_argument("--mail", default=None,
                        help="run one mail only, e.g. 001-meeting")
    parser.add_argument("--auto-approve", action="store_true",
                        help="approve write actions without prompting (demo)")
    parser.add_argument("--no-model", action="store_true",
                        help="skip the model entirely; rule planner only")
    parser.add_argument("--direct", default=None,
                        help="ask the agent a free prompt directly")
    parser.add_argument("--adapter", action="store_true",
                        help="propose/review through the provider adapter "
                             "instead of the Agent facade (required for "
                             "Pollinations free tier; auto-selected there)")
    parser.add_argument("--facade", action="store_true",
                        help="force the Agent facade even for profiles "
                             "that normally use the adapter")
    parser.add_argument("--config", default=None,
                        help="path to agents.json (default: .openminion/agents.json)")
    args = parser.parse_args(argv)

    config_path = args.config or str(REPO_ROOT / ".openminion" / "agents.json")
    agent_id = AGENT_PROFILES[args.provider]
    use_adapter = args.adapter or (
        args.provider in ADAPTER_PROFILES and not args.facade)
    if use_adapter and args.provider in ADAPTER_PROFILES and not args.adapter:
        print(f"[note] {args.provider}: using the provider adapter — "
              "the Agent facade exceeds this tier's prompt cap",
              file=sys.stderr)

    if args.direct is not None:
        print(guardian_agent.direct_run(args.direct, config_path=config_path,
                                        agent_id=agent_id))
        return 0

    if args.mail:
        from guardian_minion.trace import Trace
        agent = None
        reviewer = None
        if not args.no_model:
            try:
                agent, reviewer = _build_pair(
                    config_path, agent_id, args.mail, use_adapter)
            except Exception as exc:  # noqa: BLE001
                print(f"[warn] agent build failed ({exc}); rule planner only",
                      file=sys.stderr)
        result = guardian_agent.run_mail(
            args.mail, agent=agent, reviewer=reviewer,
            auto_approve=args.auto_approve,
            no_model=args.no_model, trace=Trace())
        print(json.dumps(result, indent=2))
        return 0

    results = guardian_agent.run_all(
        config_path=config_path, agent_id=agent_id,
        auto_approve=args.auto_approve, no_model=args.no_model,
        use_adapter=use_adapter)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
