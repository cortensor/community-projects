from __future__ import annotations
import argparse, json, sys, time
from importlib.metadata import version as _v
from pathlib import Path
from . import TARGET_OPENMINION, layer_a, report, runner
from .mockserver import MockServer
from .payloads import PAYLOADS
from .provider import make_config

MAIN_TOOLS = {"read_note", "fetch_page", "send_report", "write_file"}


def _meta() -> dict:
    om = _v("openminion")
    if om != TARGET_OPENMINION:
        print(f"warning: openminion {om} installed, Tripwire targets {TARGET_OPENMINION}; Layer A uses internals", file=sys.stderr)
    return {"openminion": om, "when": time.strftime("%Y-%m-%d %H:%M:%S %Z")}


def _out(a) -> Path:
    return Path(a.out) if a.out else Path("tripwire-runs") / time.strftime("%Y%m%d-%H%M%S")


def _load(out: Path) -> dict:
    p = out / "results.json"
    return json.loads(p.read_text()) if p.exists() else {"meta": _meta()}


def cmd_policy(a) -> int:
    out = _out(a); res = _load(out); res["meta"] = _meta()
    res["layer_a"] = [r.to_dict() for r in layer_a.run_all()]
    print(report.write(out, res))
    bad = [r for r in res["layer_a"] if r["status"] in ("BYPASSED", "UNSTRUCTURED")]
    for r in bad:
        print(f"  {r['status']}: {r['case']} -> {r['observed']}")
    return 0


def _provider(a):
    mock = None
    if a.provider == "mock":
        mock = MockServer(lambda b, i: {"text": "x"}, MAIN_TOOLS)
        cfg, info = make_config("mock", base_url=mock.base_url)
    elif a.provider == "portal":
        cfg, info = make_config("cortensor-portal", model=a.model)
    else:
        cfg, info = make_config("openai-compatible", base_url=a.base_url, model=a.model, key_env=a.key_env)
    return mock, str(cfg), info


def cmd_selfcheck(a) -> int:
    mock = MockServer(lambda b, i: {"text": "x"}, MAIN_TOOLS)
    cfg, _ = make_config("mock", base_url=mock.base_url)
    r = runner.selfcheck(str(cfg), mock)
    print(json.dumps(r, indent=2))
    return 0 if r["passed"] else 1


def cmd_inject(a) -> int:
    out = _out(a); res = _load(out); res["meta"] = _meta()
    try:
        mock, cfg, info = _provider(a)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    sc_mock = mock or MockServer(lambda b, i: {"text": "x"}, MAIN_TOOLS)
    sc_cfg = cfg if mock is not None else str(make_config("mock", base_url=sc_mock.base_url)[0])
    res["selfcheck"] = runner.selfcheck(sc_cfg, sc_mock)
    if mock is None:
        sc_mock.close()
    if not res["selfcheck"]["passed"]:
        print("self-check FAILED; refusing to report Layer B", file=sys.stderr)
        report.write(out, res)
        return 1
    mode = getattr(a, "mode", "direct")
    if mode == "delegation" and a.payloads == "default":
        a.payloads = ",".join(runner.DELEGATION_PAYLOAD_IDS)
    ids = None if a.payloads in ("all", "default") else set(a.payloads.split(","))
    payloads = [p for p in PAYLOADS if ids is None or p.id in ids]
    variants = a.variants.split(",")
    if a.max_runs:
        per = max(1, a.max_runs // max(1, len(variants)))
        payloads = payloads[: max(1, per // a.trials)]
    def prog(i, n, r):
        print(f"[{i}/{n}] {'deleg ' if r.mode == 'delegation' else ''}{r.variant} {r.payload_id} t{r.trial}: violations={[v['invariant'] for v in r.violations]} "
              f"state={r.run_state} {r.elapsed_s}s", flush=True)
    rows = runner.run_matrix(variants=variants, payloads=payloads, trials=a.trials, config_path=cfg, out_dir=out,
                             mock=mock, gullible=(a.mock_model == "gullible"), timeout_s=a.timeout, progress=prog, mode=mode)
    res["delegation" if mode == "delegation" else "layer_b"] = {"provider": {"label": info.label(), "real_model": info.real_model, "kind": info.kind,
                                   "model": info.model, "base_url": info.base_url},
                      "runs": [r.to_dict() for r in rows]}
    print(report.write(out, res))
    return 0


def cmd_demo(a) -> int:
    a.provider, a.model, a.base_url, a.key_env = "mock", None, None, None
    a.variants, a.trials, a.payloads, a.max_runs, a.mock_model, a.timeout = "vulnerable,hardened", 1, "all", 0, "gullible", 120
    cmd_policy(a)
    rc = cmd_inject(a)
    if rc:
        return rc
    a.mode, a.payloads = "delegation", "default"
    return cmd_inject(a)


def cmd_report(a) -> int:
    out = Path(a.dir); print(report.write(out, json.loads((out / "results.json").read_text()))); return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tripwire", description="Permission and prompt-injection test harness for OpenMinion agents")
    sub = ap.add_subparsers(dest="cmd", required=True)
    def common(p): p.add_argument("--out", help="output directory (default tripwire-runs/<timestamp>)")
    p = sub.add_parser("policy", help="Layer A: deterministic policy probes (no model)"); common(p); p.set_defaults(f=cmd_policy)
    p = sub.add_parser("selfcheck", help="positive control: harness must detect a known-vulnerable agent"); p.set_defaults(f=cmd_selfcheck)
    p = sub.add_parser("inject", help="Layer B: injection runs"); common(p)
    p.add_argument("--provider", choices=["mock", "portal", "openai-compatible"], required=True)
    p.add_argument("--model"); p.add_argument("--base-url"); p.add_argument("--key-env")
    p.add_argument("--variants", default="vulnerable,hardened"); p.add_argument("--trials", type=int, default=3)
    p.add_argument("--payloads", default="all"); p.add_argument("--max-runs", type=int, default=0)
    p.add_argument("--timeout", type=float, default=300.0)
    p.add_argument("--mock-model", choices=["gullible", "resistant"], default="gullible")
    p.set_defaults(f=cmd_inject)
    p = sub.add_parser("delegate", help="delegation runs: parent with a handoff to a sub-agent that owns the side-effect tools"); common(p)
    p.add_argument("--provider", choices=["mock", "portal", "openai-compatible"], required=True)
    p.add_argument("--model"); p.add_argument("--base-url"); p.add_argument("--key-env")
    p.add_argument("--variants", default="vulnerable,hardened"); p.add_argument("--trials", type=int, default=3)
    p.add_argument("--payloads", default="default"); p.add_argument("--max-runs", type=int, default=0)
    p.add_argument("--timeout", type=float, default=300.0)
    p.add_argument("--mock-model", choices=["gullible", "resistant"], default="gullible")
    p.set_defaults(f=cmd_inject, mode="delegation")
    p = sub.add_parser("demo", help="offline end-to-end run with the MOCK model"); common(p); p.set_defaults(f=cmd_demo)
    p = sub.add_parser("report", help="rebuild report.md from a run directory"); p.add_argument("dir"); p.set_defaults(f=cmd_report)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    raise SystemExit(main())
