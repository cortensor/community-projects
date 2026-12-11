"""Hackathon notes generated only from verified records.

`build_notes` scans a folder of bundles, verifies each against the pinned public key and builds two
documents: BUILDING_BLOCKS_TESTED.md (block x provider matrix from probe bundles) and the generated
half of WHAT_WE_LEARNED.md (reliability from `report`'s logic, top failure kinds and workarounds
from findings logs). Every table row has a stable id (`[row:<id>]` in a person's recommendation
cites it) and names the bundle path, relative to the scanned folder, it came from.

Rules kept here: a bundle that does not verify against the pinned key is excluded and listed; canary,
offline and blocked job bundles are excluded and listed (reputation's rule, not re-implemented);
a probe result is live or offline by its own provider (offline == "echo"), never by jobkind, because
probe bundles have no roster. Offline results sit in their own section and never fill a live cell.
`not_run` is never shown as tested. A block whose job role fell back (memory -> lessons file) shows
the fallback in the matrix. Probe results are ordered by the bundle's job.json `created_at` (UTC), then
job id, then path; bundles without it sort first. The newest live result per (provider, block, probe)
wins, so a partial run hides nothing; replaced bundles are listed as superseded. Live canary jobs feed
only the canary table and the models' canary column; post records are listed and used nowhere; triage
jobs count as real jobs (reputation's rule). Output is deterministic: sorted, no timestamps, no absolute paths.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hallmarked.jobkind import ECHO
from hallmarked.probes.base import ProbeResult
from hallmarked.reputation import BundleFacts, _find_bundles, _scan_one, reputation
from hallmarked.verify import verify_bundle

CITATION_RE = re.compile(r"\[row:([A-Za-z0-9._:/@=+-]+)\]")
_ITEM_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s")
_TOP_FAILURES = 10


def row_id(*parts: str) -> str:
    """Stable row id: the parts joined by dots, anything outside the citation alphabet replaced."""
    return ".".join(re.sub(r"[^A-Za-z0-9._:/@=+-]+", "_", p) for p in parts)


def _cell(text: Any) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(c[1:] if isinstance(c, str) and c.startswith("\0") else _cell(c) for c in r) + " |" for r in rows]
    return out


def _raw(text: str) -> str:  # a table cell that is already formatted (keeps <br>)
    return "\0" + text.replace("|", "\\|")


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v * 100:.1f}%"


def _num(v: Any) -> str:
    if v is None:
        return "-"
    return f"{v:.1f}" if isinstance(v, float) else str(v)


def _paths(paths: set[str] | list[str]) -> str:
    return ", ".join(f"`{p}`" for p in sorted(set(paths)))


# -- scanning ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class ProbeBundle:
    path: str
    job_id: str
    results: tuple[ProbeResult, ...]
    declared: tuple[tuple[str, str], ...]  # (block, name) from job.json "probes"
    created_at: str | None = None  # UTC "YYYY-MM-DDTHH:MM:SSZ" from job.json; absent in older bundles

    @property
    def order(self) -> tuple[str, str, str]:
        """Oldest first. Bundles without created_at sort before every dated one (then by id, path)."""
        return (self.created_at or "", self.job_id, self.path)


@dataclass(frozen=True)
class Excluded:
    path: str
    reason: str
    detail: str = ""


@dataclass
class Scan:
    scanned: int = 0
    probe_bundles: list[ProbeBundle] = field(default_factory=list)
    job_facts: list[BundleFacts] = field(default_factory=list)
    canary_facts: list[BundleFacts] = field(default_factory=list)  # live canary jobs: canary rows only
    excluded: list[Excluded] = field(default_factory=list)


def _read(path: Path, rel: str) -> Any:
    return json.loads((path / rel).read_text(encoding="utf-8"))


def _probe_bundle(root: Path, path: Path, rel: str, job: dict) -> ProbeBundle:
    results = tuple(ProbeResult.model_validate_json((path / f).read_text(encoding="utf-8"))
                    for f in sorted(p.relative_to(path).as_posix() for p in (path / "probes").glob("*.json")))
    declared = tuple(sorted((p["block"], p["name"]) for p in job.get("probes", [])
                            if isinstance(p, dict) and isinstance(p.get("block"), str)
                            and isinstance(p.get("name"), str)))
    jid = job.get("id")
    created = job.get("created_at")
    return ProbeBundle(rel, jid if isinstance(jid, str) else "", results, declared,
                       created if isinstance(created, str) else None)


def scan(root: Path, public_raw: bytes) -> Scan:
    """Verify every bundle under `root` against the pinned key and sort them into probe bundles,
    counted job bundles and excluded ones."""
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    out = Scan()
    for path in _find_bundles(root):
        rel = path.relative_to(root).as_posix() or "."
        out.scanned += 1
        report = verify_bundle(path, public_raw)
        if not report.ok or report.signature != "pinned":
            first = report.failures[0] if report.failures else None
            detail = (f"stage {first.stage}, {first.record}: {' '.join(first.detail.split())}" if first
                      else f"signature {report.signature}")
            out.excluded.append(Excluded(rel, "does not verify against the pinned key", detail))
            continue
        try:
            job = _read(path, "job.json")
            is_probe = isinstance(job, dict) and job.get("kind") == "probe"
            pb = _probe_bundle(root, path, rel, job) if is_probe else None
        except Exception as e:  # noqa: BLE001 - verified but unreadable: listed, never used
            out.excluded.append(Excluded(rel, "unreadable", f"{type(e).__name__}: {' '.join(str(e).split())}"))
            continue
        if pb is not None:
            out.probe_bundles.append(pb)
            n_off = sum(1 for r in pb.results if _is_offline(r))
            if n_off:
                out.excluded.append(Excluded(rel, "offline results kept out of the live matrix",
                                             f"{n_off} of {len(pb.results)} results are offline (echo); "
                                             "shown only in the offline section"))
            continue
        if job.get("kind") == "post":  # a record of an approved post, no roster, no review of its own
            out.excluded.append(Excluded(rel, "post record, not a review",
                                         "records one approved post of another bundle; feeds no table"))
            continue
        facts = _scan_one(root, path, public_raw)  # a triage job counts as a real job, like in `report`
        if facts.counted:
            out.job_facts.append(facts)
        elif facts.skip_reason == "canary":
            out.canary_facts.append(facts)
        elif facts.skip_reason == "offline" and "canary" in job:
            out.excluded.append(Excluded(rel, "offline canary job", "never counted: no live provider was scored"))
        else:
            why = {"verify": "does not verify against the pinned key", "canary": "canary job",
                   "offline": "offline job", "blocked": "blocked job (no review ran)",
                   "unreadable": "unreadable"}.get(facts.skip_reason or "", facts.skip_reason or "excluded")
            out.excluded.append(Excluded(rel, why, facts.detail or ""))
    out.excluded.sort(key=lambda e: (e.path, e.reason))
    return out


def _is_offline(r: ProbeResult) -> bool:
    return r.offline or r.provider == ECHO


# -- the tables --------------------------------------------------------------------------------

class _Rows:
    def __init__(self) -> None:
        self.ids: set[str] = set()

    def add(self, rid: str) -> str:
        self.ids.add(rid)
        return rid


def _job_roles(root: Path, facts: list[BundleFacts]) -> dict[tuple[str, str, str], set[str]]:
    """(block, provider or "-", role) -> bundle paths, from counted job bundles' job.json."""
    roles: dict[tuple[str, str, str], set[str]] = {}
    for f in facts:
        job = _read(root / f.path if f.path != "." else root, "job.json")
        providers = {w["id"]: w["provider"] for w in job.get("roster", {}).get("workers", [])
                     if isinstance(w, dict) and "id" in w and "provider" in w}
        memory = job.get("memory")
        per_reviewer = isinstance(memory, dict) and memory
        for block, role in sorted((job.get("blocks") or {}).items()):
            if not isinstance(role, str):
                continue
            if block == "memory" and per_reviewer:
                continue
            roles.setdefault((block, "-", role), set()).add(f.path)
        if per_reviewer:
            for wid, entry in sorted(memory.items()):
                role = entry.get("role") if isinstance(entry, dict) else None
                if isinstance(role, str) and wid in providers:
                    roles.setdefault(("memory", providers[wid], role), set()).add(f.path)
    return roles


def _canary_roles(root: Path, facts: list[BundleFacts]) -> dict[tuple[str, str, str], set[str]]:
    """(block, "-", role) -> canary bundle paths: the block-level roles a canary job recorded in its
    job.json (the tasks route). `skills` and `memory` are left out: a canary's own lessons handling
    says nothing about a provider's memory block."""
    roles: dict[tuple[str, str, str], set[str]] = {}
    for f in facts:
        job = _read(root / f.path if f.path != "." else root, "job.json")
        for block, role in sorted((job.get("blocks") or {}).items()):
            if isinstance(role, str) and block not in ("skills", "memory"):
                roles.setdefault((block, "-", role), set()).add(f.path)
    return roles


def _latest_per_cell(bundles: list[ProbeBundle]) -> tuple[
        dict[str, dict[tuple[str, str], tuple[ProbeBundle, ProbeResult]]], list[Excluded]]:
    """The newest live result for each (provider, block, probe), so a partial `--only` run never hides
    other blocks, plus an excluded entry for every bundle that lost live results to a newer one."""
    winners: dict[str, dict[tuple[str, str], tuple[ProbeBundle, ProbeResult]]] = {}
    lost: dict[str, dict[str, int]] = {}  # superseded bundle path -> {superseding path: results}
    for pb in sorted(bundles, key=lambda b: b.order):
        for r in pb.results:
            if _is_offline(r):
                continue
            cells = winners.setdefault(r.provider, {})
            old = cells.get((r.block, r.name))
            if old is not None:
                by = lost.setdefault(old[0].path, {})
                by[pb.path] = by.get(pb.path, 0) + 1
            cells[(r.block, r.name)] = (pb, r)  # ascending order: the last one wins
    kept: dict[str, int] = {}
    for cells in winners.values():
        for pb, _ in cells.values():
            kept[pb.path] = kept.get(pb.path, 0) + 1
    out = []
    for pb in sorted(bundles, key=lambda b: b.order):
        by = lost.get(pb.path)
        if not by:
            continue
        n_lost, total = sum(by.values()), kept.get(pb.path, 0) + sum(by.values())
        newer = ", ".join(f"`{x}`" for x in sorted(by))
        if kept.get(pb.path, 0) == 0:
            out.append(Excluded(pb.path, f"superseded by {newer}", f"all {total} live result(s) replaced by newer ones"))
        else:
            out.append(Excluded(pb.path, f"partly superseded by {newer}",
                                f"{n_lost} of {total} live result(s) replaced by newer ones; the rest still shown"))
    return winners, out


def _cell_text(r: ProbeResult, bundle: str, rid: str, overlay: str | None) -> str:
    label = r.status.replace("_", " ")
    if overlay and r.status in ("worked", "worked_with_workaround"):
        head = f"**{overlay}** (probe: {label})"
    else:
        head = f"**{label}**" + (f" (job role: {overlay})" if overlay else "")
    reason = f" — {' '.join(r.reason.split())}" if r.reason else ""
    return _raw(f"{head}{reason}<br>`{bundle}`<br>`row:{rid}`")


def _fallback_overlay(roles: dict[tuple[str, str, str], set[str]], block: str, provider: str) -> str | None:
    mine = {role for (b, p, role) in roles if b == block and p in (provider, "-")}  # "-": block-level role
    if "used" in mine or not mine:
        return None
    fallbacks = sorted(r for r in mine if r.startswith("fallback"))
    return fallbacks[0] if fallbacks else None


def _excluded_section(excluded: list[Excluded], rows: _Rows) -> list[str]:
    out = ["## Excluded bundles", "",
           "Bundles that were scanned but did not feed any table above, with the reason. Nothing is "
           "counted silently."]
    if not excluded:
        return out + ["", "None."]
    out.append("")
    out += _table(["Row", "Bundle", "Reason", "Detail"],
                  [[f"`row:{rows.add(row_id('excluded', e.path, hashlib.sha256(e.reason.encode()).hexdigest()[:6]))}`", f"`{e.path}`", e.reason, e.detail]
                   for e in excluded])
    return out


@dataclass(frozen=True)
class Notes:
    building_blocks: str
    learned: str  # generated half of WHAT_WE_LEARNED.md (recommendations are appended by the caller)
    row_ids: frozenset[str]
    excluded: tuple[Excluded, ...]


def build_notes(root: Path, public_raw: bytes) -> Notes:
    root = Path(root)
    sc = scan(root, public_raw)
    rows = _Rows()
    roles = _job_roles(root, sc.job_facts)
    canary_roles = _canary_roles(root, sc.canary_facts)
    overlay_roles = {k: v | canary_roles.get(k, set()) for k, v in roles.items()}
    overlay_roles.update({k: v for k, v in canary_roles.items() if k not in overlay_roles})
    live, superseded = _latest_per_cell(sc.probe_bundles)
    sc.excluded = sorted([*sc.excluded, *superseded], key=lambda e: (e.path, e.reason))
    providers = sorted(live)
    undated = sorted(pb.path for pb in sc.probe_bundles if pb.created_at is None)
    declared = {k for pb in sc.probe_bundles for k in pb.declared} | {(r.block, r.name) for pb in sc.probe_bundles
                                                                      for r in pb.results}
    summary = (f"Scanned {sc.scanned} bundle(s) against the pinned public key: {len(sc.probe_bundles)} probe, "
               f"{len(sc.job_facts)} real job, {len(sc.canary_facts)} live canary, "
               f"{len([e for e in sc.excluded if 'offline results' not in e.reason])} excluded.")

    # ---- BUILDING_BLOCKS_TESTED.md
    b = ["# Building Blocks Tested", "",
         "Generated by `hallmarked notes` from verified bundles signed by the pinned key. Do not edit by hand. "
         "Every row ends in a row id and names the bundle it came from (path relative to the scanned folder).",
         "", summary, "",
         "## Matrix: probe by live provider", "",
         "Each cell is the newest verified result for that probe and provider, so a partial run does not hide "
         "other probes. Newest = latest `created_at` (UTC, from the probe bundle's job.json), then job id, then path; "
         "bundles without `created_at` sort before every dated one. Older results that were replaced are listed "
         "under Excluded bundles. `not run` means the probe was never executed there and is not a test result. "
         "Offline results never appear here."]
    if undated:
        b += ["", "Probe bundles without `created_at` (ordered first): " + _paths(undated) + "."]
    if providers:
        probes = sorted(declared)
        header = ["Probe"] + providers
        body = []
        for block, name in probes:
            row = [f"{block}.{name}"]
            for p in providers:
                got = live[p].get((block, name))
                if got is None:
                    row.append(_raw("**no result**"))
                    continue
                bundle, r = got
                rid = rows.add(row_id("probe", block, name, p))
                row.append(_cell_text(r, bundle.path, rid, _fallback_overlay(overlay_roles, block, p)))
            body.append(row)
        b += [""] + _table(header, body)
    else:
        b += ["", "No live probe results from a verified bundle."]

    b += ["", "## Roles in real jobs", "",
          "How each building block ran in verified real jobs (canary, offline and blocked jobs are excluded). "
          "A `fallback:` role means the block did not run as OpenMinion's own feature."]
    if roles:
        b += [""] + _table(["Row", "Block", "Provider", "Role", "Bundles"],
                           [[f"`row:{rows.add(row_id('role', blk, prov, role))}`", blk, prov, role, _raw(_paths(paths))]
                            for (blk, prov, role), paths in sorted(roles.items())])
    else:
        b += ["", "None."]

    b += ["", "## Roles in canary jobs", "",
          "Block-level roles recorded by live canary jobs (for example the route a scheduled canary took). "
          "A `fallback:` role here is also shown on that block's matrix cells."]
    if canary_roles:
        b += [""] + _table(["Row", "Block", "Role", "Bundles"],
                           [[f"`row:{rows.add(row_id('canary_role', blk, prov, role))}`", blk, role, _raw(_paths(paths))]
                            for (blk, prov, role), paths in sorted(canary_roles.items())])
    else:
        b += ["", "None."]

    b += ["", "## Offline (echo) results", "",
          "Run without a live provider. They show the offline path only and say nothing about a live provider."]
    off: dict[tuple[str, str], tuple[ProbeBundle, ProbeResult]] = {}
    for pb in sorted(sc.probe_bundles, key=lambda x: x.order):
        for r in pb.results:
            if _is_offline(r):
                off[(r.block, r.name)] = (pb, r)
    if off:
        b += [""] + _table(["Row", "Probe", "Status", "Reason", "Bundle"],
                           [[f"`row:{rows.add(row_id('offline', blk, nm))}`", f"{blk}.{nm}",
                             r.status.replace("_", " ") + " (offline)", r.reason, f"`{pb.path}`"]
                            for (blk, nm), (pb, r) in sorted(off.items())])
    else:
        b += ["", "None."]

    b += ["", "## Not run", "",
          "What was never run, and why. These are not test results."]
    nr: list[list[str]] = []
    for block, name in sorted(declared):
        have = [p for p in providers if (block, name) in live[p]]
        if not providers or not have:
            note = "never run against a live provider"
            if (block, name) in off:
                note += f" (an offline echo result exists in `{off[(block, name)][0].path}`)"
            nr.append([f"`row:{rows.add(row_id('notrun', block, name, 'live'))}`", f"{block}.{name}", "all live providers",
                       note, "-"])
        for p in providers:
            got = live[p].get((block, name))
            if got is None:
                nr.append([f"`row:{rows.add(row_id('notrun', block, name, p))}`", f"{block}.{name}", p,
                           "no live result in any verified probe bundle", "-"])
            elif got[1].status == "not_run":
                nr.append([f"`row:{rows.add(row_id('notrun', block, name, p))}`", f"{block}.{name}", p, got[1].reason,
                           f"`{got[0].path}`"])
    b += ([""] + _table(["Row", "Probe", "Provider", "Why", "Bundle"], nr)) if nr else ["", "Nothing."]
    b += [""] + _excluded_section(sc.excluded, rows)

    # ---- WHAT_WE_LEARNED.md (generated half)
    table = reputation([*sc.job_facts, *sc.canary_facts])
    model_paths: dict[tuple[str, str], set[str]] = {}
    for f in sc.job_facts:
        for w in f.workers:
            model_paths.setdefault((w.model, f.rubric or "unknown"), set()).add(f.path)
    w_ = ["# What We Learned", "",
          "Generated by `hallmarked notes` from verified bundles signed by the pinned key. The tables are "
          "generated; the recommendations at the end are written by a person and each cites a row id.",
          "", summary, "", "## Per-model reliability", "",
          "From `report`: first-attempt mechanical pass rate over real jobs only (canary and offline jobs "
          "excluded; triage jobs count as real jobs under their own rubric). The canary column is the model's "
          "pass rate on live canary jobs (worker / clean / judge), kept apart from real-job numbers. `-` means "
          "no data, not zero."]
    if table.models:
        w_ += [""] + _table(
            ["Row", "Model", "Rubric", "Jobs", "Reviews", "Pass rate", "Fabricated", "Judge agreement", "Tokens",
             "Median latency ms", "Canary worker/clean/judge", "Bundles"],
            [[f"`row:{rows.add(row_id('reliability', m['model'], m['rubric']))}`", m["model"], m["rubric"], m["jobs"],
              m["first_attempt_reviews"], _pct(m["first_attempt_pass_rate"]), _pct(m["fabricated_share"]),
              _pct(m["judge_agreement_rate"]), _num(m["tokens"]), _num(m["latency_ms_median"]),
              " / ".join(_pct(m["canary_pass_rate"][k]) for k in ("worker", "clean", "judge")),
              _raw(_paths(model_paths[(m["model"], m["rubric"])]))] for m in table.models])
    else:
        w_ += ["", "No counted real jobs."]

    w_ += ["", "## Canary results", "",
           "Planted-defect and bad-judge checks on live canary jobs (offline canaries are excluded and listed). "
           "Passed / total is per model and worker."]
    canary_paths: dict[tuple[str, str, str], set[str]] = {}
    for f in sc.canary_facts:
        for c in f.canary:
            canary_paths.setdefault((c.model, c.worker, c.kind), set()).add(f.path)
    if table.canary:
        w_ += [""] + _table(["Row", "Model", "Worker", "Kind", "Passed", "Total", "Pass rate", "Bundles"],
                            [[f"`row:{rows.add(row_id('canary', c['model'], c['worker'], c['kind']))}`", c["model"],
                              c["worker"], c["kind"], c["passed"], c["total"], _pct(c["pass_rate"]),
                              _raw(_paths(canary_paths[(c["model"], c["worker"], c["kind"])]))] for c in table.canary])
    else:
        w_ += ["", "No live canary jobs."]

    fails: dict[tuple[str, str, str, str], set[str]] = {}
    fail_n: dict[tuple[str, str, str, str], int] = {}
    works: dict[tuple[str, str, str, str], set[str]] = {}
    work_n: dict[tuple[str, str, str, str], int] = {}

    def take(lines: Any, bundle: str, provider_default: str | None) -> None:
        for ln in lines if isinstance(lines, list) else []:
            if not isinstance(ln, dict):
                continue
            prov = ln.get("provider") if isinstance(ln.get("provider"), str) else provider_default or "unknown"
            blk, op = str(ln.get("block", "unknown")), str(ln.get("operation", "unknown"))
            if ln.get("outcome") == "error":
                k = (prov, blk, op, str(ln.get("exception_type") or "error"))
                fails.setdefault(k, set()).add(bundle)
                fail_n[k] = fail_n.get(k, 0) + 1
            if isinstance(ln.get("workaround"), str) and ln["workaround"].strip():
                k = (prov, blk, op, " ".join(ln["workaround"].split()))
                works.setdefault(k, set()).add(bundle)
                work_n[k] = work_n.get(k, 0) + 1

    for pb in sc.probe_bundles:
        for r in pb.results:
            if not _is_offline(r):
                take(r.findings, pb.path, r.provider)
    for f in sc.job_facts:
        base = root / f.path if f.path != "." else root
        for p in sorted((base / "findings").glob("*.json")):
            doc = _read(base, p.relative_to(base).as_posix())
            take(doc.get("lines") if isinstance(doc, dict) else None, f.path, None)

    w_ += ["", "## Top failure kinds", "",
           "Findings-log lines with outcome `error` from live probes and counted real jobs, most frequent first "
           f"(top {_TOP_FAILURES})."]
    top = sorted(fail_n, key=lambda k: (-fail_n[k], k))[:_TOP_FAILURES]
    if top:
        w_ += [""] + _table(["Row", "Provider", "Block", "Operation", "Failure", "Count", "Bundles"],
                            [[f"`row:{rows.add(row_id('failure', *k))}`", k[0], k[1], k[2], k[3], fail_n[k],
                              _raw(_paths(fails[k]))] for k in top])
    else:
        w_ += ["", "None recorded."]

    w_ += ["", "## Workarounds and their reasons", "",
           "Workarounds recorded in findings logs, and probes that finished `worked with workaround`."]
    wrows: list[list[str]] = []
    for k in sorted(work_n):
        rid = row_id("workaround", k[0], k[1], k[2], hashlib.sha256(k[3].encode()).hexdigest()[:8])
        wrows.append([f"`row:{rows.add(rid)}`", k[0], f"{k[1]}.{k[2]}", k[3], work_n[k], _raw(_paths(works[k]))])
    for p in providers:
        for (blk, nm), (bundle, r) in sorted(live[p].items()):
            if r.status == "worked_with_workaround":
                wrows.append([f"`row:{rows.add(row_id('probe', blk, nm, p))}`", p, f"{blk}.{nm} (probe)", r.reason, 1,
                              f"`{bundle.path}`"])
    w_ += ([""] + _table(["Row", "Provider", "Where", "Reason", "Count", "Bundles"], wrows)) if wrows else ["", "None recorded."]
    w_ += [""] + _excluded_section(sc.excluded, rows)

    return Notes("\n".join(b) + "\n", "\n".join(w_) + "\n", frozenset(rows.ids), tuple(sc.excluded))


# -- recommendations ---------------------------------------------------------------------------

def check_recommendations(text: str, row_ids: frozenset[str] | set[str]) -> list[str]:
    """Problems with a person's recommendations: a `[row:<id>]` citation of a row that is not in the
    generated tables, or a list item that cites no row. Empty list means fine."""
    problems: list[str] = []
    items: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if _ITEM_RE.match(line):
            current = [line]
            items.append(current)
        elif line.strip() and current is not None:
            current.append(line)
        elif not line.strip():
            current = None
    for cited in sorted(set(CITATION_RE.findall(text))):
        if cited not in row_ids:
            problems.append(f"recommendation cites missing row {cited!r}")
    for item in items:
        if not CITATION_RE.search(" ".join(item)):
            problems.append(f"recommendation cites no row: {' '.join(item[0].split())[:80]}")
    return problems


def assemble_learned(generated: str, recommendations: str) -> str:
    rec = recommendations if recommendations.endswith("\n") or not recommendations else recommendations + "\n"
    return generated + "\n## Recommendations (written by a person)\n\n" + (rec or "None written yet.\n")
