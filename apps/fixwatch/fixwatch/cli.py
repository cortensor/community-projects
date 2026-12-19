"""fixwatch fetch | wheels | extract | matrix | report | agree"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ISSUES = ROOT / "data" / "issues.json"
ISSUES_FULL = ROOT / "data" / "issues_full.json"  # with third-party issue bodies: gitignored
FIXES = ROOT / "data" / "fixes.json"
EXTRACT_LOG = ROOT / "data" / "extract_log.json"
REPO = "OpenMinion/openminion"
MAINTAINERS = ("OWNER", "MEMBER", "COLLABORATOR")
REFUSALS = ROOT / "data" / "refusals.json"
GOLDEN_SKIPS = ROOT / "data" / "golden_skips.json"
SOURCES = {"agent": ROOT / "checks" / "agent", "golden": ROOT / "checks", "blocks": ROOT / "probes"}
BLOCKS_FROM = "0.1.10"  # oldest release the probes run on by default (earlier wheels predate the public Agent API)


def load_issues() -> dict[int, dict]:
    return {i["number"]: i for i in json.loads(ISSUES.read_text(encoding="utf-8"))}


def load_refusals(path: Path = REFUSALS) -> dict[int, dict]:
    return {int(k): v for k, v in json.loads(path.read_text()).items()} if path.exists() else {}


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def fetch_fix(n: int) -> dict:
    """Merged PRs that cross-reference issue n (with changed files) and the last maintainer comment."""
    events = [json.loads(line) for line in gh(
        "api", f"repos/{REPO}/issues/{n}/timeline", "--paginate", "-q",
        '.[] | select(.event=="cross-referenced" or .event=="commented") | '
        '{event, pr: ((.source.issue // {} | select(.pull_request.merged_at != null) | '
        '{number, title, merged_at: .pull_request.merged_at, repo: .repository.full_name}) // null), '
        'author: .user.login, assoc: .author_association, at: .created_at, body}').splitlines() if line]
    prs = {e["pr"]["number"]: e["pr"] for e in events
           if e["event"] == "cross-referenced" and e["pr"] and (e["pr"]["repo"] or "").lower() == REPO.lower()}
    for pr in prs.values():
        pr.pop("repo")
        pr["files"] = gh("api", f"repos/{REPO}/pulls/{pr['number']}/files", "--paginate",  # pr view caps at 100
                         "-q", ".[].filename").splitlines()
    said = [e for e in events if e["event"] == "commented" and e["assoc"] in MAINTAINERS]
    last = said[-1] if said else None
    return {"prs": sorted(prs.values(), key=lambda p: p["merged_at"]),
            "maintainer_comment": last and {"author": last["author"], "at": last["at"],
                                            "text": (last["body"] or "")[:600]}}


def cmd_fetch(a) -> None:
    issues = json.loads(gh("issue", "list", "-R", REPO, "-l", "status:awaiting-release", "-L", "500",
                           "--json", "number,title,body,labels,createdAt,updatedAt,author"))
    ISSUES.parent.mkdir(exist_ok=True)
    ISSUES_FULL.write_text(json.dumps(issues, ensure_ascii=False), encoding="utf-8", newline="\n")
    ISSUES.write_text(json.dumps([{k: v for k, v in i.items() if k != "body"} for i in issues], indent=1,
                                 ensure_ascii=False), encoding="utf-8", newline="\n")
    print(f"{len(issues)} awaiting-release issues -> {ISSUES.relative_to(ROOT)} (bodies in {ISSUES_FULL.name})")
    fixes = load_json(FIXES, {})
    for i in sorted(issues, key=lambda i: i["number"]):
        key = str(i["number"])
        try:  # always refetch: merging an already-linked PR need not bump the issue's updatedAt
            fixes[key] = {**fetch_fix(i["number"]), "updatedAt": i["updatedAt"]}
        except subprocess.CalledProcessError as e:  # rate limit or network: keep what we have, retry next fetch
            print(f"#{key}: fix lookup failed, kept cached entry: {(e.stderr or '').strip()[:120]}")
            continue
        FIXES.write_text(json.dumps(fixes, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8", newline="\n")
    print(f"{sum(bool(f.get('prs')) for f in fixes.values())} issues with a merged fix PR -> {FIXES.relative_to(ROOT)}")


WHEELS = ROOT / "data" / "wheels.json"


def wheel_entry(release: dict) -> dict | None:
    """The py3-none-any wheel from one PyPI release JSON: filename, sha256, upload time."""
    for f in release.get("urls", []):
        if f.get("packagetype") == "bdist_wheel" and f["filename"].endswith("-py3-none-any.whl"):
            return {"filename": f["filename"], "sha256": f["digests"]["sha256"], "upload_time": f.get("upload_time_iso_8601")}
    return None


def cmd_wheels(a) -> None:
    versions = json.loads((ROOT / "releases.json").read_text())
    wheels = load_json(WHEELS, {})
    for v in versions:
        with urllib.request.urlopen(f"https://pypi.org/pypi/openminion/{v}/json", timeout=30) as r:
            wheels[v] = wheel_entry(json.load(r))
    WHEELS.write_text(json.dumps(wheels, indent=1), encoding="utf-8", newline="\n")
    print(f"{sum(bool(w) for w in wheels.values())} wheels -> {WHEELS.relative_to(ROOT)}")


def issue_body(n: int, full: dict[int, dict]) -> str:
    if n in full:
        return full[n].get("body") or ""
    return json.loads(gh("issue", "view", str(n), "-R", REPO, "--json", "body"))["body"] or ""


MIN_CTX = 8192


def ollama_ctx(model: str, base: str) -> int | None:
    """num_ctx the Ollama model runs with (None if the Modelfile sets none); OpenMinion cannot set it (upstream #725)."""
    req = urllib.request.Request(f"{base.rstrip('/')}/api/show", data=json.dumps({"model": model}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        params = json.load(r).get("parameters") or ""
    for line in params.splitlines():
        if line.split()[:1] == ["num_ctx"]:
            return int(line.split()[1])
    return None  # the server picks it (OLLAMA_CONTEXT_LENGTH or a VRAM-based default): we cannot see it


def preflight(agent_id: str | None = None) -> None:
    """Refuse to run when the agent that will run is on Ollama and Ollama would silently truncate the prompt."""
    home = Path(os.environ.get("OPENMINION_HOME") or Path.home())
    cfg = load_json(home / ".openminion" / "agents.json", {})
    agent = cfg.get("agents", {}).get(agent_id or cfg.get("default_agent", ""), {})
    conn = next(iter((agent.get("model_connections") or {}).values()), {})
    if agent.get("provider") != "ollama":  # hosted provider (groq, cortensor-portal, ...): fail before any run if its key is unset
        p = cfg.get("providers", {}).get(agent.get("provider", ""), {}) | (conn.get("provider_config_overrides") or {})
        env = p.get("api_key_env")
        if env and not p.get("api_key") and not os.environ.get(env):
            raise SystemExit(f"{env} is not set: the agent uses {conn.get('display_name') or agent.get('provider')} "
                             f"at {p.get('base_url', '?')}. Export {env} (the key is never stored in agents.json).")
        return  # every agents.json lists an ollama provider block; only the agent's own provider matters
    p = cfg.get("providers", {}).get("ollama", {})
    model = (conn.get("models") or [p.get("model", "")])[0]
    base = (conn.get("provider_config_overrides") or {}).get("base_url") or p.get("base_url") or "http://127.0.0.1:11434"
    try:
        ctx = ollama_ctx(model, base)
    except OSError as e:
        raise SystemExit(f"cannot read Ollama model {model!r} at {base}: {e}")
    if ctx is None:
        print(f"preflight: warning, {model} sets no num_ctx; make sure the server runs it with >= {MIN_CTX}")
        return
    if ctx < MIN_CTX:
        raise SystemExit(f"Ollama model {model!r} has num_ctx {ctx} < {MIN_CTX}: prompts would be truncated. "
                         "Build a bigger-context model with ollama/Modelfile (`ollama create ... -f ollama/Modelfile`) "
                         "and set it in agents.json.")
    print(f"preflight: {model} num_ctx {ctx}")


def cmd_extract(a) -> None:
    from .extract import extract  # imports openminion; keep other commands light
    preflight(a.agent)
    issues = load_issues()
    refusals = load_refusals()
    full = {i["number"]: i for i in load_json(ISSUES_FULL, [])}
    fixes = load_json(FIXES, {})
    log = {int(k): v for k, v in load_json(EXTRACT_LOG, {}).items()}
    todo = [a.issue] if a.issue else sorted(issues)
    SOURCES["agent"].mkdir(parents=True, exist_ok=True)
    for n in todo:
        target = SOURCES["agent"] / f"{n}.py"
        if not a.issue and (target.exists() or n in refusals):
            continue  # resume: already decided
        if n not in issues:
            print(f"#{n}: not in {ISSUES.name} (closed or relabelled?), run `fixwatch fetch`")
            continue
        issue = {**issues[n], "body": issue_body(n, full)}
        res = extract(issue, auto_approve=a.auto_approve, agent_id=a.agent, fix=fixes.get(str(n)))
        if res.status == "ERROR" or (not res.attempts and re.match(r"agent never ran a check; reply: .(provider error|error:)", res.reason)):
            print(f"#{n}: transient failure, kept the existing check and results: {res.reason[:100]}")
            continue  # a provider outage is not a refusal: do not delete anything or record one
        if res.status == "READY" and res.code:
            target.write_text(res.code, encoding="utf-8", newline="\n")
            refusals.pop(n, None)
        else:
            target.unlink(missing_ok=True)  # an older check for this issue must not keep standing in for it
            (ROOT / "results" / "agent" / f"{n}.json").unlink(missing_ok=True)  # nor its stored verdict
            refusals[n] = {"status": res.status, "reason": res.reason, "usage": res.usage}
        log[n] = {"status": res.status, "usage": res.usage,
                  "attempts": res.attempts}  # by (agent/fixwatch/control), version, rc, scrubbed output tails
        REFUSALS.write_text(json.dumps({str(k): v for k, v in sorted(refusals.items())}, indent=2), newline="\n")
        EXTRACT_LOG.write_text(json.dumps({str(k): v for k, v in sorted(log.items())}, indent=2), newline="\n")
        print(f"#{n}: {res.status} - {res.reason[:100]}")


def cmd_scan(a) -> None:
    from .project import from_pypi, pick, save, scan, summary
    p = from_pypi(a.package, a.module)
    rec = scan(p, a.check, pick(p, a.since), a.repeats)
    save(rec, a.out / p.package, a.check.stem)
    print(f"{summary(rec)}\nsaved {a.out / p.package / a.check.stem}.json")
    if a.fail_on_bug and list(rec["outcome"].values())[-1] != "FIXED":
        raise SystemExit(1)


def cmd_issue(a) -> None:
    """An agent writes the check from the issue, the gate accepts or refuses it, and every release since then is scanned."""
    from .extract import extract  # imports openminion
    from .project import fetch_issue, from_pypi, pick, save, scan, summary
    preflight(a.agent)
    p, issue = from_pypi(a.package, a.module), fetch_issue(a.url)
    res = extract(issue, auto_approve=a.auto_approve, agent_id=a.agent, project=p)
    rec = {"issue": a.url, "title": issue["title"], "gate": res.status, "reason": res.reason, "attempts": res.attempts, "usage": res.usage, "agents": res.agents}
    print(f"gate: {'ACCEPTED' if res.code else 'REFUSED'}: {res.reason}")
    name = str(issue["number"])
    save(rec, a.out / p.package, name, res.code)
    if not res.code:
        raise SystemExit(1)
    save(rec | scan(p, a.out / p.package / f"{name}.py", pick(p, a.since), a.repeats), a.out / p.package, name)
    print(f"{summary(load_json(a.out / p.package / f'{name}.json', {}))}\nsaved {a.out / p.package / name}.json")


def cmd_gate(a) -> None:
    """Put a check script through the extractor's accept rule, without a model."""
    from .extract import decide, make_approval, outcome, record_run, run_controls
    code, log, approve = a.script.read_text(encoding="utf-8"), [], make_approval(a.auto_approve)
    if not approve("try_check", {"code": code, "version": a.version}, "gate"):
        raise SystemExit("not run")
    record_run(log, code, a.version, "agent")
    run_controls(a.version, log, approve)
    for c in log:
        print(f"{c['version']}{' relabelled ' + c['shown'] if c['shown'] else ''}: {outcome(c)}")
    res = decide(0, a.version, log, "")
    print(f"{'ACCEPTED' if res.status == 'READY' else 'REFUSED'}: {res.reason}")
    raise SystemExit(res.status != "READY")


def cmd_matrix(a) -> None:
    from .extract import reported_version
    from . import runner
    from .matrix import released_from, run_issue
    blocks = a.source == "blocks"  # building-block probes: ids are file names, not issue numbers
    if a.repeats < 1:
        raise SystemExit("--repeats must be >= 1")
    if a.refresh_dev:
        runner.ensure_env("dev", refresh=True)  # run_issue sees the new commit and reruns each dev cell
    issues = load_issues()
    folder = SOURCES[a.source]
    scripts = sorted(folder.glob("*.py"), key=lambda p: p.stem if blocks else int(p.stem)) if not a.issue else [folder / f"{a.issue}.py"]
    for s in scripts:
        n = s.stem if blocks else int(s.stem)
        if blocks:
            versions = a.versions.split(",") if a.versions else released_from(BLOCKS_FROM) + ["dev"]
            print(f"{n}: {run_issue(n, s, versions, a.source, repeats=a.repeats)['outcome']}")
            continue
        if n not in issues and not a.versions:
            print(f"#{n}: skipped, not in {ISSUES.name} (closed or relabelled?); pass --versions to run anyway")
            continue
        versions = a.versions.split(",") if a.versions else released_from(reported_version(issues[n]["createdAt"])) + ["dev"]
        rec = run_issue(n, s, versions, a.source, repeats=a.repeats)
        print(f"#{n}: {rec['verdict']}")


def cmd_verify(a) -> None:
    from .matrix import verify
    ok = verify(a.issue, a.repeats)
    print("VERIFIED: the fresh runs match the stored result" if ok else "MISMATCH: the fresh runs differ from the stored result")
    raise SystemExit(not ok)


def cmd_report(a) -> None:
    from .report import acceptance, blocks_report, build, load_current
    if a.source == "blocks":
        (ROOT / "BLOCKS_MATRIX.md").write_text(blocks_report(), encoding="utf-8", newline="\n")
        print("wrote BLOCKS_MATRIX.md")
        return
    skips = load_refusals(REFUSALS if a.source == "agent" else GOLDEN_SKIPS)
    text = build(load_issues(), skips, a.source)
    out = ROOT / ("REPORT.md" if a.source == "agent" else "REPORT_GOLDEN.md")
    if not any((ROOT / "results" / a.source).glob("*.json")):
        print(f"warning: no results in results/{a.source}/, run `fixwatch matrix --source {a.source}` first")
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out.name}")
    _, dropped = load_current(a.source)
    if dropped:
        print(f"warning: {dropped} stored results were left out because their check changed; re-run them with `fixwatch matrix`")
    if a.source == "golden":
        (ROOT / "ACCEPTANCE.md").write_text(acceptance(load_issues(), load_json(FIXES, {})), encoding="utf-8", newline="\n")
        print("wrote ACCEPTANCE.md")


def cmd_agree(a) -> None:
    from .agree import compare, render
    from .report import load_current
    from .verdict import vkey
    newest = max(json.loads((ROOT / "releases.json").read_text()), key=vkey)
    res = {s: {r["issue"]: r for r in load_current(s)[0] if {newest, "dev"} <= r["outcome"].keys()}  # current, complete rows
           for s in ("agent", "golden")}
    usage = [v.get("usage") or {} for v in load_json(EXTRACT_LOG, {}).values()]
    stats = compare(res["agent"], res["golden"], load_refusals(), load_refusals(GOLDEN_SKIPS), usage)
    (ROOT / "AGREEMENT.md").write_text(render(stats), encoding="utf-8", newline="\n")
    print(f"wrote AGREEMENT.md: {stats['agree']}/{stats['compared']} verdicts agree")


def cmd_site(a) -> None:
    from .site import write
    print(f"wrote {write().relative_to(ROOT)}")


def cmd_summarize(a) -> None:
    from .summarize import summarize  # imports openminion
    preflight(a.agent)
    rec = summarize(auto_approve=a.auto_approve, agent_id=a.agent)
    u = rec["usage"]
    print(f"{rec['status']}: {len(rec['issues'])} issues, {u['input_tokens']}+{u['output_tokens']} tokens, "
          f"{u['llm_calls']} llm calls, {rec['wall_minutes']} min -> data/summarize_log.json")
    for r in rec["reasons"][:10]:
        print(f"  {r}")


def cmd_doctor(a) -> None:
    from .doctor import run_all
    run_all()
    print("wrote data/diagnostics.json")


def cmd_ask(a) -> None:
    from .ask import ask, ask_scan
    if bool(a.package) != bool(a.version):
        raise SystemExit("--package and --version go together")
    if a.package:
        preflight(a.agent)
        got = ask_scan(a.package, a.issue, a.version, a.out, a.agent, then=a.then)
        raise SystemExit(0 if len(got) == 1 + len(a.then) and all(g["status"] == "ACCEPTED" for g in got) else 1)
    raise SystemExit(0 if ask(int(a.issue), a.agent)["status"] == "ACCEPTED" else 1)


def cmd_triage(a) -> None:
    from .triage import recall, replay, triage  # imports openminion
    if a.replay:
        ok = replay(a.issue)
        print("REPLAYED: every saved run gets its recorded status" if ok else "MISMATCH: a saved run no longer gets its recorded status")
        raise SystemExit(not ok)
    if not a.issue:
        raise SystemExit("--issue is required without --replay")
    preflight(a.agent)
    rec = recall(a.issue, a.agent) if a.recall else triage(a.issue, a.agent, a.auto_approve)
    raise SystemExit(0 if rec["status"] in ("ACCEPTED", "CURRENT") else 1)


def cmd_checklist(a) -> None:
    from .checklist import write
    print(f"wrote {write().name}")


def main() -> None:
    p = argparse.ArgumentParser(prog="fixwatch", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download open awaiting-release issues").set_defaults(fn=cmd_fetch)
    sub.add_parser("wheels", help="record each release's wheel filename and SHA256 from PyPI").set_defaults(fn=cmd_wheels)
    e = sub.add_parser("extract", help="agent writes a check script per issue")
    e.add_argument("--issue", type=int)
    e.add_argument("--auto-approve", action="store_true", help="approve every try_check run (use in a sandbox)")
    e.add_argument("--agent", help="OpenMinion agent id (default profile if omitted)")
    e.set_defaults(fn=cmd_extract)
    m = sub.add_parser("matrix", help="run checks on every version")
    m.add_argument("--issue", help="issue number, or probe id with --source blocks")
    m.add_argument("--versions", help="comma list, e.g. 0.1.26,0.1.27,dev")
    m.add_argument("--repeats", type=int, default=3)
    m.add_argument("--source", choices=SOURCES, default="agent")
    m.add_argument("--refresh-dev", action="store_true", help="use the dev branch HEAD instead of the commit in data/pins.json, and rerun dev cells")
    m.set_defaults(fn=cmd_matrix)
    v = sub.add_parser("verify", help="re-run one issue's check on its key versions and compare with the stored result")
    v.add_argument("--issue", type=int, default=612)
    v.add_argument("--repeats", type=int, default=1)
    v.set_defaults(fn=cmd_verify)
    r = sub.add_parser("report", help="write REPORT.md")
    r.add_argument("--source", choices=SOURCES, default="agent")
    r.set_defaults(fn=cmd_report)
    sub.add_parser("agree", help="agent checks vs golden checks -> AGREEMENT.md").set_defaults(fn=cmd_agree)
    sm = sub.add_parser("summarize", help="agent drafts drafts/maintainer_digest.md; every number is checked")
    sm.add_argument("--auto-approve", action="store_true", help="approve write_draft without asking (logged as auto)")
    sm.add_argument("--agent", help="OpenMinion agent id (default profile if omitted)")
    sm.set_defaults(fn=cmd_summarize)
    sub.add_parser("doctor", help="openminion doctor in each cached venv -> data/diagnostics.json").set_defaults(fn=cmd_doctor)
    q = sub.add_parser("ask", help="one question to an agent over the results; its answer is checked")
    q.add_argument("--issue", required=True)
    q.add_argument("--package", help="ask about a saved scan of any package instead, with --version")
    q.add_argument("--version", help="the release you use: does the bug hit it, what broke it, where to move")
    q.add_argument("--then", action="append", default=[], metavar="VERSION", help="with --package: ask about this release next, on the same thread (repeatable)")
    q.add_argument("--out", type=Path, default=Path("fixwatch-out"), help="folder the scan was saved in (examples/results is searched too)")
    q.add_argument("--agent", help="OpenMinion agent id (default profile if omitted)")
    q.set_defaults(fn=cmd_ask)
    for name, fn, text in (("scan", cmd_scan, "any PyPI package: run one check script on every release, no model"),
                           ("issue", cmd_issue, "any PyPI package: an agent writes the check from a GitHub issue, then every release is scanned")):
        x = sub.add_parser(name, help=text)
        x.add_argument("package", help="name on PyPI, e.g. click")
        if name == "scan":
            x.add_argument("check", type=Path, help="script that prints BUG: and exits 1, or prints FIXED: and exits 0")
            x.add_argument("--fail-on-bug", action="store_true", help="exit 1 unless the newest release gives FIXED (for CI)")
        else:
            x.add_argument("url", help="https://github.com/<owner>/<repo>/issues/<n>")
            x.add_argument("--auto-approve", action="store_true", help="run the agent's scripts without asking (they are not sandboxed)")
            x.add_argument("--agent", help="OpenMinion agent id (default profile if omitted)")
        x.add_argument("--module", help="import name, when it differs from the package name")
        x.add_argument("--since", help="oldest release to test (default: the newest 30)")
        x.add_argument("--repeats", type=int, default=1)
        x.add_argument("--out", type=Path, default=Path("fixwatch-out"))
        x.set_defaults(fn=fn)
    g = sub.add_parser("gate", help="run one check script through the extractor's accept rule, no model")
    g.add_argument("script", type=Path)
    g.add_argument("--version", required=True, help="the version the bug was reported on")
    g.add_argument("--auto-approve", action="store_true", help="run the script without asking (it is not sandboxed)")
    g.set_defaults(fn=cmd_gate)
    t = sub.add_parser("triage", help="can this issue close? two agents propose, plain code checks every field")
    t.add_argument("--issue", type=int, help="required unless --replay")
    t.add_argument("--replay", action="store_true", help="judge every saved run again with today's code and results; no model, no key")
    t.add_argument("--recall", action="store_true", help="new session: find the stored note in memory, compare it with today's results")
    t.add_argument("--auto-approve", action="store_true", help="approve the memory write and the weekly task (logged as auto)")
    t.add_argument("--agent", help="OpenMinion agent id (default profile if omitted)")
    t.set_defaults(fn=cmd_triage)
    sub.add_parser("checklist", help="checks mapped to each issue's remaining checklist -> CHECKLIST_MAP.md").set_defaults(fn=cmd_checklist)
    sub.add_parser("site", help="static dashboard of the golden results -> site/index.html").set_defaults(fn=cmd_site)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
