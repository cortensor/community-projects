import argparse, json, sys
from pathlib import Path
from .core import evaluate_json

def main(argv=None):
    ap = argparse.ArgumentParser(prog="termin-guard")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="deterministic verdict, no model")
    c.add_argument("file")
    a = sub.add_parser("agent", help="real model-backed OpenMinion run")
    a.add_argument("file")
    a.add_argument("--provider", default="pollinations", choices=["pollinations", "cortensor"])
    a.add_argument("--session-id", default=None)
    a.add_argument("--approve-writes", action="store_true")
    sub.add_parser("doctor", help="SDK + config sanity, no model call")
    args = ap.parse_args(argv)

    if args.cmd == "check":
        print(evaluate_json(Path(args.file).read_text()))
        return 0
    if args.cmd == "doctor":
        import openminion
        from .agent import build_config, check_termin_claim, write_claim_report
        cfg = build_config()
        print(f"openminion {openminion.OPENMINION_VERSION}")
        print(f"default_agent={cfg.default_agent} agents={list(cfg.agents)}")
        print(f"tools: check_termin_claim decl={check_termin_claim.tool_decl.name} "
              f"write_claim_report decl={write_claim_report.tool_decl.name}")
        return 0
    payload = Path(args.file).read_text()
    from .agent import run_agent
    prompt = ("Check this termin claim and write the report. Claim JSON:\n" + payload)
    r = run_agent(prompt, provider=args.provider, session_id=args.session_id,
                  approve_writes=args.approve_writes)
    print(f"run_id={getattr(r,'run_id',None)} state={getattr(r,'run_state',None)} "
          f"session={getattr(r,'session_id',None)}")
    print(f"stats={getattr(r,'stats',None)}")
    print(getattr(r, "text", r))
    return 0

if __name__ == "__main__":
    sys.exit(main())
