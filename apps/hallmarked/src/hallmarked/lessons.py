"""Lessons: the memory block's fallback (spec: "lessons file passed in the prompt").

`build` turns one model's past failed mechanical checks into a short text for the worker's
instructions. It reads only bundles that verify against the pinned key and that count as real
jobs: the bundle scan and the canary/offline/echo/blocked rule are reputation.scan_bundles and
jobkind.counts_for_reputation, reused here, never re-derived. Output is deterministic: bundles in
sorted path order, failures sorted by count, then name.

`memory_providers` reads a verified, live probe bundle and returns the providers whose memory
probe `worked`; only for those does a job use OpenMinion memory instead of the fallback.
Plan 0 (S5) and the task 2 probe showed memory not reaching turns on echo, so without such a
bundle the fallback is what runs, and job.json says so.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from hallmarked.reputation import scan_bundles
from hallmarked.roster import normalise_model
from hallmarked.verify import verify_bundle

MEMORY_USED = "used"
MEMORY_FALLBACK = "fallback:lessons_file"
MEMORY_NOT_USED = "not_used"  # no reviewer turn ran (judge canary)
HEADER = ("Lessons from your own past reviews ({n} verified Hallmarked bundle(s)); these mechanical checks "
          "failed most often, so check them before you answer:")
_CHECK_FILE = re.compile(r"([A-Za-z0-9_-]+)\.attempt([0-9]+)\.json")
_MEMORY_PROBE = re.compile(r"memory\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.json")


def _failures(check: dict) -> list[tuple[str, str]]:
    """(check name, finding status) for every failed outcome of one checks/*.json record."""
    out: list[tuple[str, str]] = []
    if check.get("schema_valid") is False:
        out.append(("schema", "schema_invalid"))
    for finding in check.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        status = str(finding.get("status") or "unknown")
        for outcome in finding.get("outcomes") or []:
            if isinstance(outcome, dict) and outcome.get("passed") is False:
                out.append((str(outcome.get("name") or "unknown"), status))
    return out


def build(bundles_dir: Path, public_raw: bytes | None, worker_model: str, limit: int = 5) -> str:
    """Lessons text for `worker_model` (provider prefix ignored), or "" when it has no failures."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    if public_raw is None:
        raise ValueError("lessons need a pinned public key")
    model = normalise_model(worker_model)
    counts: dict[tuple[str, str], int] = {}
    bundles = 0
    root = Path(bundles_dir)
    for facts in scan_bundles(root, public_raw):
        if not facts.counted or facts.signature != "pinned":
            continue
        path = root / facts.path if facts.path != "." else root
        job = json.loads((path / "job.json").read_text(encoding="utf-8"))
        ids = {m["id"] for m in job["roster"]["workers"] if normalise_model(m["model"]) == model}
        if not ids:
            continue
        bundles += 1
        for check_path in sorted((path / "checks").glob("*.json")):
            m = _CHECK_FILE.fullmatch(check_path.name)
            if m is None or m[1] not in ids:
                continue
            for key in _failures(json.loads(check_path.read_text(encoding="utf-8"))):
                counts[key] = counts.get(key, 0) + 1
    if not counts:
        return ""
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    lines = [HEADER.format(n=bundles)]
    lines += [f"- check `{name}` failed {n} time(s) (finding status: {status})" for (name, status), n in top]
    return "\n".join(lines)


def memory_providers(probe_bundle: Path, public_raw: bytes | None) -> frozenset[str]:
    """Providers whose memory probe `worked` in a probe bundle that verifies against the pinned
    key. Offline (echo) results never count. Raises ValueError when the bundle does not verify."""
    if public_raw is None:
        raise ValueError("a memory probe bundle needs a pinned public key")
    root = Path(probe_bundle)
    report = verify_bundle(root, public_raw)
    if not report.ok or report.signature != "pinned":
        first = report.failures[0] if report.failures else None
        raise ValueError(f"memory probe bundle does not verify: {first.stage + ' ' + first.record if first else 'unpinned'}")
    job = json.loads((root / "job.json").read_text(encoding="utf-8"))
    if job.get("kind") != "probe":
        raise ValueError("not a probe bundle")
    found = set()
    for path in sorted((root / "probes").glob("memory.*.json")):
        m = _MEMORY_PROBE.fullmatch(path.name)
        if m is None:
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        if (result.get("status") == "worked" and result.get("offline") is False
                and result.get("provider") == m[2] and m[2] != "echo"):
            found.add(m[2])
    return frozenset(found)
