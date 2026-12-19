"""Issue x version matrix. Results are stored per issue, so a killed run resumes
and a new release only adds its own column."""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import runner
from .verdict import verdict, vkey

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
RELEASES = json.loads((ROOT / "releases.json").read_text())
INSTALL_ERRORS = (subprocess.CalledProcessError, OSError, runner.HashMismatch)  # OSError: uv missing, venv path problems, download failed
_dev_error: list[Exception] = []  # a failed dev install is not retried for every issue in this process


def released_from(start: str) -> list[str]:
    """Every release from `start` up to the newest, oldest first."""
    vs = sorted(RELEASES, key=vkey)
    return [v for v in vs if vkey(v) >= vkey(start)]


def check_sha(script: Path) -> str:
    # LF-normalised so a Windows checkout (CRLF) matches the committed results
    return hashlib.sha256(script.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]


def load(issue: int, source: str) -> dict:
    p = RESULTS / source / f"{issue}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save(issue: int, rec: dict, source: str) -> None:
    (RESULTS / source).mkdir(parents=True, exist_ok=True)
    (RESULTS / source / f"{issue}.json").write_text(json.dumps(rec, indent=2), encoding="utf-8", newline="\n")


def verify(issue: int, repeats: int = 1, log=print) -> bool:
    """Re-run one golden check on the versions its verdict rests on and compare with the stored cells. Writes nothing."""
    rec = load(issue, "golden")
    if not rec:
        raise SystemExit(f"no stored golden result for #{issue}")
    script = ROOT / rec["check"]
    if rec["check_sha"] != check_sha(script):
        raise SystemExit(f"{rec['check']} changed since its result was stored; run `fixwatch matrix` first")
    saved = {v: o for v, o in rec["outcome"].items() if v != "dev"}
    last_bug = max((v for v, o in saved.items() if o == "BUG"), key=vkey, default=None)
    fixed = [v for v, o in saved.items() if o == "FIXED" and (last_bug is None or vkey(v) > vkey(last_bug))]
    ok = True
    for v in dict.fromkeys(x for x in (last_bug, min(fixed, key=vkey, default=None), max(saved, key=vkey)) if x):
        runs = runner.run_check(script, v, repeats=repeats)
        now = runner.outcome(runs)
        same_wheel = {r.installed_sha256 for r in runs} == {r.get("installed_sha256") for r in rec["runs"][v]}
        ok &= now == saved[v] and same_wheel
        log(f"#{issue} {v}: stored {saved[v]}, now {now}, wheel hash {'matches' if same_wheel else 'DIFFERS'}")
    return ok


def run_issue(issue: int | str, script: Path, versions: list[str], source: str, repeats: int = 3, log=print) -> dict:
    sha = check_sha(script)
    rec = load(issue, source)
    raw = hashlib.sha256(script.read_bytes()).hexdigest()[:16]  # results stored before LF-normalising
    if rec.get("check_sha") not in (sha, raw):  # check changed: old results no longer apply
        rec = {"issue": issue, "runs": {}, "outcome": {}}
    rec["check_sha"] = sha
    rec["check"] = script.relative_to(ROOT).as_posix()
    rec["host"] = runner.host()
    errors = rec.get("install_error", {})
    if "dev" in versions and not _dev_error:
        try:
            commit = runner.dev_commit(runner.ensure_env("dev"))
        except INSTALL_ERRORS as e:
            _dev_error.append(e)
            commit = None  # the dev cell below records the install error
        if commit and rec.get("dev_commit") != commit:  # dev moved (or was never recorded): its cell is stale
            rec["runs"].pop("dev", None)
            rec["outcome"].pop("dev", None)
    for v, saved in rec["runs"].items():  # re-judge stored runs if the outcome rules changed
        rec["outcome"][v] = runner.outcome([runner.Run(**r) for r in saved])
    for v in versions:
        if v in rec["outcome"] and len(rec["runs"].get(v, [])) >= repeats:
            continue  # install-error cells have no runs, so they retry
        try:
            if v == "dev" and _dev_error:
                raise _dev_error[0]
            runs = runner.run_check(script, v, repeats=repeats)
        except INSTALL_ERRORS as e:  # one bad install must not abort the whole matrix
            if v == "dev" and not _dev_error:
                _dev_error.append(e)
            rec["install_error"] = errors
            errors[v] = ((getattr(e, "stderr", "") or "") + (getattr(e, "stdout", "") or ""))[-runner.TAIL:] or str(e)
            rec["runs"].pop(v, None)
            rec["outcome"][v] = "ERROR"
            log(f"#{issue} {v:>7} ERROR  install failed: {errors[v].strip()[-200:]}")
            save(issue, rec, source)
            continue
        errors.pop(v, None)
        rec["runs"][v] = [runner.as_dict(r) for r in runs]
        rec["outcome"][v] = runner.outcome(runs)
        if v == "dev":
            py = runner.ensure_env("dev")
            rec["dev_version"] = runner.installed_version(py)
            rec["dev_commit"] = runner.dev_commit(py)
        log(f"#{issue} {v:>7} {rec['outcome'][v]:<6} rc={[r.rc for r in runs]}")
        rec["verdict"] = verdict(rec["outcome"])
        rec["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        save(issue, rec, source)  # after every version, so a kill loses at most one cell
    rec["verdict"] = verdict(rec["outcome"])
    save(issue, rec, source)
    return rec
