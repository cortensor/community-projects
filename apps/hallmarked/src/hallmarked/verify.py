"""Offline verification of an evidence bundle, and deep comparison against the git repository.

Stages run in a fixed order (manifest, ledger, signature, recheck, judging, roles, triage); every stage
runs even after an earlier failure. The judging stage runs only for bundles whose job.json records a
judging_version (plan 1 and plan 2 bundles have none); the roles stage only for bundles whose
job.json records `memory` (plan 4); the triage stage reports only for bundles whose job.json records
a `kind` or whose rubric records a `kind` (issue triage, plan 4). For `kind` "triage" the recheck and
judging stages re-derive with the triage schema, checks and final record (hallmarked.triage). No bundle content can make verify_bundle raise: anything that goes
wrong inside a stage becomes a VerifyFailure carrying the exception type and message.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from hallmarked.bundle import BundleSnapshot
from hallmarked.canon import canonical_json, sha256_file, sha256_hex
from hallmarked.canary_score import CANARY_KINDS, KNOWN_PLANS, score_canary
from hallmarked.checks import SUPPORTED_CHECKS_VERSIONS, check_for_kind
from hallmarked.judging import (HUMAN_DECISIONS, SUPPORTED_JUDGING_VERSIONS, VERDICT_KEY,
                                JudgeCall, JudgedFinding, ReviewRecord, apply_human_decision,
                                call_info, call_votes, plan_first_round, plan_second_round, settle)
from hallmarked.ledger import check_chain, read_ledger
from hallmarked.merge import JUDGED_JOB_STATUSES, assemble_final, job_status
from hallmarked.models import ReviewCheck, parse_review
from hallmarked.reply import extract_json_text, extract_review_text
from hallmarked.roster import Roster, check_roster
from hallmarked.rubric import Rubric
from hallmarked.signing import verify_signature
from hallmarked.snapshot import GitSnapshot, is_safe_path, normalized_bytes
from hallmarked.triage import (SNAPSHOT_FILE, TRIAGE_KEY, TRIAGE_KIND, load_triage_data, parse_triage,
                               triage_final)

_REVIEW_RE = re.compile(r"reviews/([A-Za-z0-9_-]+)\.attempt([0-9]+)\.json")
CHECK_RE = re.compile(r"checks/([A-Za-z0-9_-]+)\.attempt([0-9]+)\.json")
_UNLEDGERED = frozenset({"ledger.jsonl", "manifest.json"})


class VerifyFailure(BaseModel):
    stage: str
    record: str
    detail: str


class VerifyReport(BaseModel):
    ok: bool
    failures: list[VerifyFailure]
    signature: Literal["pinned", "self_attested", "unsigned"]
    rechecked: int  # number of reviews whose checks were re-run


def _exc(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}"


@dataclass
class _Walk:
    """Regular files under the bundle root, found without following any symlink."""
    files: set[str] = field(default_factory=set)
    bad: dict[str, str] = field(default_factory=dict)  # relpath -> why it is not acceptable


def _walk(root: Path) -> _Walk:
    w = _Walk()

    def onerror(e: OSError) -> None:
        name = e.filename
        try:
            rel = Path(name).relative_to(root).as_posix() if name else "."
        except ValueError:
            rel = str(name)
        w.bad[rel] = f"cannot read: {_exc(e)}"

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=onerror):
        base = Path(dirpath)
        for name in sorted(dirnames):
            p = base / name
            if p.is_symlink():
                w.bad[p.relative_to(root).as_posix()] = "symlink in bundle"
        for name in filenames:
            p = base / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                w.bad[rel] = "symlink in bundle"
            elif not p.is_file():
                w.bad[rel] = "not a regular file"
            else:
                w.files.add(rel)
    return w


def _read_bytes(ctx: "_Ctx", rel: str) -> bytes:
    """A bundle file's bytes; only regular, non-symlinked files found by the walk are read."""
    if rel not in ctx.walk.files:
        raise FileNotFoundError(f"{rel} is missing from the bundle")
    return (ctx.root / rel).read_bytes()


def _read_json(root: Path, walk: _Walk, rel: str) -> object:
    """Parse a bundle file as JSON; only regular, non-symlinked files found by the walk are read."""
    if rel not in walk.files:
        raise FileNotFoundError(f"{rel} is missing from the bundle")
    return json.loads((root / rel).read_bytes().decode("utf-8"))


@dataclass
class _Ctx:
    root: Path
    walk: _Walk
    failures: list[VerifyFailure] = field(default_factory=list)
    manifest: dict | None = None

    def fail(self, stage: str, record: str, detail: str) -> None:
        self.failures.append(VerifyFailure(stage=stage, record=record, detail=detail))


# -- stage: manifest ---------------------------------------------------------

def _load_manifest(ctx: _Ctx) -> dict:
    data = _read_json(ctx.root, ctx.walk, "manifest.json")
    if not isinstance(data, dict):
        raise ValueError("manifest.json is not a JSON object")
    files = data.get("files")
    if not isinstance(files, dict) or not all(isinstance(k, str) and isinstance(v, str)
                                              for k, v in files.items()):
        raise ValueError("manifest 'files' is not an object of path -> sha256 strings")
    for key in ("ledger_head", "root_hash"):
        if not isinstance(data.get(key), str):
            raise ValueError(f"manifest {key!r} is not a string")
    return data


def _stage_manifest(ctx: _Ctx) -> None:
    per_path: dict[str, list[str]] = {}
    for rel, why in ctx.walk.bad.items():
        per_path.setdefault(rel, []).append(why)
    try:
        ctx.manifest = _load_manifest(ctx)
    except Exception as e:
        for rel in sorted(per_path):
            for why in per_path[rel]:
                ctx.fail("manifest", rel, why)
        ctx.fail("manifest", "manifest.json", f"manifest unreadable: {_exc(e)}")
        return
    listed: dict[str, str] = ctx.manifest["files"]
    on_disk = ctx.walk.files - {"manifest.json"}
    for rel in sorted(set(listed) | on_disk):
        if rel in listed:
            if rel == "manifest.json" or not is_safe_path(rel):
                per_path.setdefault(rel, []).append("listed path is unsafe or reserved")
            elif rel not in on_disk:
                if rel not in ctx.walk.bad:
                    per_path.setdefault(rel, []).append("listed file is missing")
            else:
                actual = sha256_file(ctx.root / rel)
                if actual != listed[rel]:
                    per_path.setdefault(rel, []).append(
                        f"sha256 {actual} does not match listed {listed[rel]}")
        else:
            per_path.setdefault(rel, []).append("file on disk is not listed in the manifest")
    for rel in sorted(per_path):
        for why in per_path[rel]:
            ctx.fail("manifest", rel, why)
    recomputed = sha256_hex(canonical_json({"files": listed, "ledger_head": ctx.manifest["ledger_head"]}))
    if recomputed != ctx.manifest["root_hash"]:
        ctx.fail("manifest", "manifest.json", f"root_hash does not recompute (got {recomputed})")


# -- stage: ledger -----------------------------------------------------------

def _stage_ledger(ctx: _Ctx) -> None:
    if "ledger.jsonl" not in ctx.walk.files:
        ctx.fail("ledger", "ledger.jsonl", "ledger.jsonl is missing from the bundle")
        return
    try:
        records = read_ledger(ctx.root / "ledger.jsonl")
    except Exception as e:
        ctx.fail("ledger", "ledger.jsonl", f"ledger unreadable: {_exc(e)}")
        return
    for p in check_chain(records):
        ctx.fail("ledger", f"ledger#{p.seq}", p.detail)
    if ctx.manifest is not None:
        last = records[-1].get("hash") if records else None
        if ctx.manifest["ledger_head"] != last:
            ctx.fail("ledger", "ledger.jsonl",
                     f"manifest ledger_head {ctx.manifest['ledger_head']!r} != last record hash {last!r}")
    counts: dict[str, int] = {}
    for i, rec in enumerate(records):
        path = rec.get("path")
        if path is None:
            continue
        tag = f"ledger#{i}"
        if not isinstance(path, str) or not is_safe_path(path) or path in _UNLEDGERED:
            ctx.fail("ledger", tag, f"record path {path!r} is unsafe or reserved")
            continue
        counts[path] = counts.get(path, 0) + 1
        if path not in ctx.walk.files:
            ctx.fail("ledger", tag, f"record points to missing file {path}")
        elif sha256_file(ctx.root / path) != rec.get("sha256"):
            ctx.fail("ledger", tag, f"{path} hash does not match the record's sha256")
    for rel in sorted((ctx.walk.files - _UNLEDGERED) | set(counts)):
        n = counts.get(rel, 0)
        if n != 1:
            ctx.fail("ledger", rel, f"file has {n} ledger records, expected exactly 1")


# -- stage: signature --------------------------------------------------------

def _b64(value: object, what: str) -> bytes:
    if not isinstance(value, str):
        raise ValueError(f"{what} is not a base64 string")
    try:
        return base64.b64decode(value, validate=True)
    except binascii.Error as e:
        raise ValueError(f"{what} is not valid base64: {e}") from e


def _stage_signature(ctx: _Ctx, public_raw: bytes | None, allow_unpinned: bool) -> str:
    """Return the signature mode. 'pinned' whenever a key is given (even if verification fails);
    'self_attested' when an embedded signature was checked against the embedded key; else 'unsigned'."""
    rec = "manifest.json"
    if public_raw is None and not allow_unpinned:
        ctx.fail("signature", rec, "no pinned public key")
        return "unsigned"
    mode = "pinned" if public_raw is not None else "unsigned"
    m = ctx.manifest
    if m is None:
        ctx.fail("signature", rec, "manifest unavailable, signature not checked")
        return mode
    message = m["root_hash"].encode("utf-8")
    sig_field, key_field = m.get("signature"), m.get("public_key")
    if public_raw is not None:
        if sig_field is None:
            ctx.fail("signature", rec, "manifest is not signed")
            return mode
        if not verify_signature(public_raw, message, _b64(sig_field, "signature")):
            ctx.fail("signature", rec, "signature does not verify against the pinned public key")
        elif key_field is not None and _b64(key_field, "public_key") != public_raw:
            ctx.fail("signature", rec, "embedded public_key differs from the pinned key")
        return mode
    if sig_field is None and key_field is None:
        return "unsigned"
    if sig_field is None or key_field is None:
        ctx.fail("signature", rec, "manifest has only one of signature and public_key")
        return "self_attested"
    if not verify_signature(_b64(key_field, "public_key"), message, _b64(sig_field, "signature")):
        ctx.fail("signature", rec, "signature does not verify against the embedded public key")
    return "self_attested"


# -- stage: recheck ----------------------------------------------------------

def _stage_recheck(ctx: _Ctx) -> int:
    """Re-run check_review for every sealed review.

    Equality is byte-exact: canonical_json(recomputed.model_dump(mode="json")) must equal the
    stored checks/<w>.attempt<n>.json bytes. Unsupported checks_version rules are never run.
    """
    try:
        job = _read_json(ctx.root, ctx.walk, "job.json")
        if not isinstance(job, dict):
            raise ValueError("job.json is not a JSON object")
    except Exception as e:
        ctx.fail("recheck", "job.json", f"job unreadable: {_exc(e)}")
        return 0
    version = job.get("checks_version")
    if not isinstance(version, str) or version not in SUPPORTED_CHECKS_VERSIONS:
        ctx.fail("recheck", "job.json", f"checks_version {version!r} is not supported "
                                        f"(supported: {sorted(SUPPORTED_CHECKS_VERSIONS)})")
        return 0
    try:
        rubric = Rubric.model_validate(job.get("rubric"))
    except Exception as e:
        ctx.fail("recheck", "job.json", f"job rubric invalid: {_exc(e)}")
        return 0

    kind = TRIAGE_KIND if job.get("kind") == TRIAGE_KIND else None
    triage_data = None
    triage_err = None
    if kind == TRIAGE_KIND:
        try:
            triage_data = load_triage_data(_read_bytes(ctx, f"snapshot/{SNAPSHOT_FILE}"))
        except Exception as e:
            triage_err = f"not re-run: triage snapshot unreadable: {_exc(e)}"

    pairs: dict[str, tuple[str | None, str | None]] = {}  # checks path -> (review path, checks path)
    for rel in ctx.walk.files:
        if (m := _REVIEW_RE.fullmatch(rel)) is not None:
            key = f"checks/{m[1]}.attempt{m[2]}.json"
            pairs[key] = (rel, pairs.get(key, (None, None))[1])
        elif CHECK_RE.fullmatch(rel) is not None:
            pairs[rel] = (pairs.get(rel, (None, None))[0], rel)
    if not pairs:
        return 0

    symlinks = sorted(r for r, why in ctx.walk.bad.items() if why == "symlink in bundle")
    snapshot: BundleSnapshot | None = None
    snap_err = None
    if symlinks:
        snap_err = f"not re-run: bundle contains symlinks ({', '.join(symlinks)})"
    else:
        try:
            snapshot = BundleSnapshot(ctx.root)
        except Exception as e:
            snap_err = f"bundle snapshot unreadable: {_exc(e)}"

    rechecked = 0
    for check_path in sorted(pairs):
        review_path, stored_path = pairs[check_path]
        if review_path is None:
            ctx.fail("recheck", check_path, "check file has no sealed review")
            continue
        if stored_path is None:
            ctx.fail("recheck", check_path, f"{review_path} has no check file")
            continue
        if snapshot is None:
            ctx.fail("recheck", check_path, snap_err or "bundle snapshot unavailable")
            continue
        if triage_err is not None:
            ctx.fail("recheck", check_path, triage_err)
            continue
        try:
            raw = (ctx.root / review_path).read_bytes().decode("utf-8")
            recomputed = canonical_json(check_for_kind(kind, raw, snapshot, rubric, triage_data).model_dump(mode="json"))
        except Exception as e:
            ctx.fail("recheck", check_path, f"re-run failed: {_exc(e)}")
            continue
        rechecked += 1
        if recomputed != (ctx.root / stored_path).read_bytes():
            ctx.fail("recheck", check_path, "stored check differs from the re-run result")
    return rechecked


# -- stage: judging ----------------------------------------------------------

_REVIEW_REPLY_RE = re.compile(r"replies/([A-Za-z0-9_-]+)\.attempt([0-9]+)\.json")
_DECISION_RE = re.compile(r"decisions/([A-Za-z0-9_-]+)\.attempt([0-9]+)\.f([0-9]+)\.json")
_UNJUDGED_STATUSES = ("blocked", "budget_exceeded")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_MISSING = object()
_JUDGING_RECORDS = ("judging.json", "final_review.json", "final_review.md")
_REPLY_KEYS = frozenset({"raw", "extracted", "error"})
_CALL_KEYS = ("name", "judge", "writer", "attempt", "indexes", "second_opinion", "parse_error")
_DECISION_KEYS = frozenset({"decision", "by", "finding"})


class _Abort(Exception):
    """Stops the re-derivation; becomes one judging failure for `record`."""

    def __init__(self, record: str, detail: str):
        super().__init__(detail)
        self.record, self.detail = record, detail


def _short(value: object, limit: int = 200) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "..."


def _stage_judging(ctx: _Ctx) -> None:
    """Re-derive what the judging phase recorded, from recorded data only.

    Inputs: the roster and rubric in job.json, the sealed reviews with their (rechecked) checks,
    the sealed verdict texts and the human decisions. Re-derived and compared: every reply's
    extraction, the judge calls and their votes, judging.json (byte for byte, taking only each
    call's error text from the record, since it is never used for a vote), final_review.json and
    .md (byte for byte), and result.json status, reasons, outcomes and accepted_reviews.
    """
    try:
        job = _read_json(ctx.root, ctx.walk, "job.json")
    except Exception:
        return  # the recheck stage already reported it
    if not isinstance(job, dict) or "judging_version" not in job:
        return
    version = job["judging_version"]
    if not isinstance(version, str) or version not in SUPPORTED_JUDGING_VERSIONS:
        ctx.fail("judging", "job.json", f"judging_version {version!r} is not supported "
                                        f"(supported: {sorted(SUPPORTED_JUDGING_VERSIONS)})")
        return
    j = _Judging(ctx, job, version)
    j.check_replies()
    try:
        j.check_markers()
        j.run()
    except _Abort as a:
        ctx.fail("judging", a.record, a.detail)
    try:
        j.check_canary()
    except _Abort as a:
        ctx.fail("judging", a.record, a.detail)


class _Judging:
    def __init__(self, ctx: _Ctx, job: dict, version: str):
        self.ctx, self.job, self.version = ctx, job, version
        self.files = ctx.walk.files
        self.triage = job.get("kind") == TRIAGE_KIND  # triage schema, extraction key and final record

    def parse(self, text: str):
        return parse_triage(text)[0] if self.triage else parse_review(text)[0]

    def fail(self, record: str, detail: str) -> None:
        self.ctx.fail("judging", record, detail)

    def read(self, rel: str) -> object:
        try:
            return _read_json(self.ctx.root, self.ctx.walk, rel)
        except Exception as e:
            raise _Abort(rel, f"unreadable: {_exc(e)}") from None

    def text(self, rel: str) -> str:
        if rel not in self.files:
            raise _Abort(rel, f"{rel} is missing from the bundle")
        try:
            return (self.ctx.root / rel).read_bytes().decode("utf-8")
        except Exception as e:
            raise _Abort(rel, f"unreadable: {_exc(e)}") from None

    # -- replies --------------------------------------------------------------
    def check_replies(self) -> None:
        """Every replies/<name>.json re-extracts to exactly its sealed text; every sealed review
        and verdict has a reply record."""
        covered: set[str] = set()
        for rel in sorted(f for f in self.files if f.startswith("replies/")):
            if (m := _REVIEW_REPLY_RE.fullmatch(rel)) is not None:
                sealed, key = f"reviews/{m[1]}.attempt{m[2]}.json", TRIAGE_KEY if self.triage else "no_issues_found"
            elif rel.endswith(".json") and "/" not in rel[len("replies/"):]:
                sealed, key = f"verdicts/{rel[len('replies/'):-len('.json')]}.json", VERDICT_KEY
            else:
                self.fail(rel, "reply record name is not a review or judge call name")
                continue
            covered.add(sealed)
            try:
                record = self.read(rel)
                if (not isinstance(record, dict) or not set(record) <= _REPLY_KEYS
                        or not isinstance(record.get("raw"), str)
                        or not isinstance(record.get("extracted"), bool)
                        or not isinstance(record.get("error", ""), str)):
                    raise _Abort(rel, "reply record is not {raw: str, extracted: bool[, error: str]}")
                if sealed not in self.files:
                    raise _Abort(rel, f"reply has no sealed text at {sealed}")
                stored = self.text(sealed)
            except _Abort as a:
                self.fail(a.record, a.detail)
                continue
            raw = record["raw"]
            text = (extract_review_text(raw) if key == "no_issues_found"
                    else extract_json_text(raw, key)) if raw else ""
            if text != stored:
                self.fail(rel, f"re-extracting the reply does not give the sealed text in {sealed}")
            elif record["extracted"] != (text.strip() != raw.strip()):
                self.fail(rel, "'extracted' flag does not match the re-extraction")
        for rel in sorted(f for f in self.files if f.startswith(("reviews/", "verdicts/"))):
            if rel not in covered:
                self.fail(rel, "sealed text has no reply record in replies/")

    # -- recorded inputs --------------------------------------------------------
    def load_reviews(self, roster: Roster) -> dict[str, list[ReviewRecord]]:
        """Every sealed attempt of every roster worker (roster order, attempts ascending), each
        with its stored check (the recheck stage proves the check re-derives)."""
        ids = {w.id for w in roster.workers}
        found: dict[str, list[tuple[int, str]]] = {}
        for rel in sorted(self.files):
            if (m := _REVIEW_RE.fullmatch(rel)) is None:
                continue
            if m[1] not in ids:
                self.fail(rel, "review by a worker that is not in the roster")
                continue
            if str(int(m[2])) != m[2]:
                self.fail(rel, "attempt number is not in canonical form")
                continue
            found.setdefault(m[1], []).append((int(m[2]), m[2]))
        out: dict[str, list[ReviewRecord]] = {}
        for w in roster.workers:
            for n, tag in sorted(found.get(w.id, [])):
                review_path, check_path = f"reviews/{w.id}.attempt{tag}.json", f"checks/{w.id}.attempt{tag}.json"
                text = self.text(review_path)
                try:
                    check = ReviewCheck.model_validate(self.read(check_path))
                except _Abort:
                    raise
                except Exception as e:
                    raise _Abort(check_path, f"check invalid: {_exc(e)}") from None
                review = self.parse(text) if check.schema_valid else None
                if check.schema_valid and review is None:
                    raise _Abort(review_path, "check says schema-valid but the review does not parse")
                if review is not None and any(not 0 <= fc.index < len(review.findings) for fc in check.findings):
                    raise _Abort(check_path, "check names a finding index the review does not have")
                out.setdefault(w.id, []).append(
                    ReviewRecord(worker=w.id, model=w.model, attempt=n, review=review, check=check))
        return out

    def check_roster_verdict(self, roster: Roster) -> None:
        """A judged job ran only because its roster passed check_roster; offline and reduced in
        job.json are that verdict's, not free claims."""
        offline, reduced = self.job.get("offline"), self.job.get("reduced")
        if not isinstance(offline, bool) or not isinstance(reduced, bool):
            self.fail("job.json", "offline and reduced must be booleans")
            return
        v = check_roster(roster, allow_echo=offline)
        if self.job.get("roster_warnings") != v.warnings:
            self.fail("job.json", f"roster_warnings recorded {_short(self.job.get('roster_warnings'))}, "
                                  f"re-derived {_short(v.warnings)}")
        if not v.ok:
            self.fail("job.json", f"roster fails the roster rules: {'; '.join(v.reasons)}")
        if v.offline != offline:
            self.fail("job.json", f"offline is {offline} but the roster's verdict is {v.offline}")
        if v.reduced != reduced:
            self.fail("job.json", f"reduced is {reduced} but the roster's verdict is {v.reduced}")

    def check_coverage(self, roster: Roster, attempts: dict[str, list[ReviewRecord]],
                       budget_stopped: bool = False) -> None:
        """Every roster worker has attempt 1, attempts are contiguous, none follows a mechanically
        acceptable attempt, and none exceeds budgets.max_attempts. A missing retry is allowed (a
        failed launch ends a worker without one); after a budget stop a worker may have no
        attempt at all (it was never launched)."""
        budgets = self.job.get("budgets")
        limit = budgets.get("max_attempts") if isinstance(budgets, dict) else None
        if not isinstance(limit, int) or isinstance(limit, bool):
            self.fail("job.json", "budgets.max_attempts is not an integer")
            limit = None
        for w in roster.workers:
            recs = attempts.get(w.id, [])
            if not recs:
                if not budget_stopped:
                    self.fail(f"reviews/{w.id}.attempt1.json", "roster worker has no sealed review")
                continue
            for k, rec in enumerate(recs):
                rel = f"reviews/{w.id}.attempt{rec.attempt}.json"
                if rec.attempt != k + 1:
                    self.fail(rel, f"attempts are not contiguous from 1 (expected attempt {k + 1})")
                elif k and recs[k - 1].check.mechanically_acceptable:
                    self.fail(rel, "attempt follows a mechanically acceptable attempt")
                elif limit is not None and rec.attempt > limit:
                    self.fail(rel, f"attempt exceeds budgets.max_attempts {limit}")

    def check_result_records(self, roster: Roster, attempts: dict[str, list[ReviewRecord]],
                             result: dict) -> None:
        """result.json models from the roster and review summaries from checks/; only each
        summary's error text is taken as recorded."""
        models = {w.id: w.model for w in [*roster.workers, *roster.judges]}
        if result.get("models") != models:
            self.fail("result.json", f"models recorded {_short(result.get('models'))}, re-derived {_short(models)}")
        stored_list = result.get("reviews")
        if not isinstance(stored_list, list):
            self.fail("result.json", "reviews is not a list")
            return
        stored: dict[tuple[str, int], dict] = {}
        for e in stored_list:
            key = (e.get("worker"), e.get("attempt")) if isinstance(e, dict) else None
            if (key is None or not isinstance(key[0], str) or not isinstance(key[1], int)
                    or isinstance(key[1], bool) or key in stored):
                self.fail("result.json", f"reviews entry {_short(e)} is malformed or duplicated")
                continue
            stored[key] = e
        derived: dict[tuple[str, int], dict] = {}
        for w in roster.workers:
            for rec in attempts.get(w.id, []):
                c = rec.check
                derived[(rec.worker, rec.attempt)] = {
                    "worker": rec.worker, "attempt": rec.attempt, "schema_valid": c.schema_valid,
                    "mechanically_acceptable": c.mechanically_acceptable, "passed": c.passed,
                    "fabricated": c.fabricated, "unsupported": c.unsupported}
        for key in sorted(set(stored) | set(derived)):
            s, d = stored.get(key), derived.get(key)
            label = f"{key[0]}.attempt{key[1]}"
            if s is None or d is None:
                self.fail("result.json", f"reviews: {label} is {'not recorded' if s is None else 'not a sealed review'}")
                continue
            error = s.get("error")
            if not (error is None or isinstance(error, str)):
                self.fail("result.json", f"reviews: {label} error is not a string or null")
            if {k: v for k, v in s.items() if k != "error"} != d:
                self.fail("result.json", f"reviews: {label} recorded {_short(s)}, re-derived {_short(d)}")

    def check_judge_skill(self, status: object) -> None:
        """judge_skill_sha256 records which judge skill (rubric judge/SKILL.md) ran. verify cannot
        re-hash that file offline, so it checks only the form: 64 lowercase hex characters, or
        null in a job blocked before judging could start (e.g. the skill was missing)."""
        value = self.job.get("judge_skill_sha256", _MISSING)
        if value is None and status == "blocked":
            return
        if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
            self.fail("job.json", f"judge_skill_sha256 {_short(None if value is _MISSING else value)} "
                                  "is not a sha256 hex digest")

    # -- canary markers ---------------------------------------------------------
    def check_markers(self) -> None:
        """job.json's canary and canned_reviews markers must be well-formed and consistent."""
        job = self.job
        kind = job.get("canary")
        canned = job.get("canned_reviews")
        if "canary" in job and kind not in CANARY_KINDS:
            self.fail("job.json", f"canary {_short(kind)} is not one of {list(CANARY_KINDS)}")
        if not isinstance(canned, bool):
            self.fail("job.json", f"canned_reviews {_short(canned)} is not a boolean")
            return
        if canned and kind != "judge":
            self.fail("job.json", "canned_reviews is true but canary is not 'judge'")
        if kind == "judge" and not canned:
            self.fail("job.json", "canary is 'judge' but canned_reviews is not true")
        plan = job.get("canary_plan")
        if kind not in CANARY_KINDS:
            if "canary_plan" in job:
                self.fail("job.json", "canary_plan present without a valid canary marker")
            return
        known = KNOWN_PLANS[kind]
        if canonical_json(plan) != canonical_json(known):
            self.fail("job.json", f"canary_plan {_short(plan)} is not the known plan for a {kind} canary")
            return
        target = job.get("target")
        if not isinstance(target, dict) or (target.get("base_sha"), target.get("head_sha")) != (
                plan["base_sha"], plan["head_sha"]):
            self.fail("job.json", "target base_sha/head_sha differ from canary_plan")

    def check_canary(self) -> None:
        """canary.json exists exactly when job.json has a canary marker, and equals the score
        re-derived from the bundle's own records."""
        kind = self.job.get("canary")
        present = "canary.json" in self.files
        if "canary" not in self.job or kind not in CANARY_KINDS:
            if present:
                self.fail("canary.json", "present although job.json has no valid canary marker")
            return
        try:
            status = _read_json(self.ctx.root, self.ctx.walk, "result.json").get("status")
        except Exception:
            return  # reported by the other checks
        if status not in JUDGED_JOB_STATUSES:
            if present:
                self.fail("canary.json", f"present although the job ended {status}")
            return
        if not present:
            self.fail("canary.json", f"missing; job.json says canary {kind!r}")
            return
        recorded = self.read("canary.json")
        try:
            expected = score_canary(kind, self.ctx.root, self.job["canary_plan"]["planted"])
        except Exception as e:
            self.fail("canary.json", f"score could not be re-derived: {_exc(e)}")
            return
        if canonical_json(recorded) != canonical_json(expected):
            self.fail("canary.json", "differs from the score re-derived from the bundle")

    def run(self) -> None:
        job = self.job
        try:
            roster = Roster.model_validate(job.get("roster"))
            rubric = Rubric.model_validate(job.get("rubric"))
        except Exception as e:
            raise _Abort("job.json", f"roster or rubric invalid: {_exc(e)}") from None
        attempts = self.load_reviews(roster)
        reviews = [attempts[w.id][-1] for w in roster.workers if w.id in attempts]
        result = self.read("result.json")
        if not isinstance(result, dict):
            raise _Abort("result.json", "result.json is not a JSON object")
        status = result.get("status")
        budget = result.get("budget")
        if not isinstance(budget, dict):
            self.fail("result.json", "budget is not an object")
        stopped_by = budget.get("stopped_by") if isinstance(budget, dict) else None
        decisions = sorted(f for f in self.files if f.startswith("decisions/"))
        self.check_result_records(roster, attempts, result)
        self.check_judge_skill(status)
        if status in _UNJUDGED_STATUSES:
            if status == "budget_exceeded" and not (isinstance(stopped_by, str) and stopped_by):
                self.fail("result.json", "status budget_exceeded without budget.stopped_by")
            if status == "budget_exceeded":  # the roster passed its rules and the attempts ran in order
                self.check_roster_verdict(roster)
                self.check_coverage(roster, attempts, budget_stopped=True)
            for rel in [*(r for r in _JUDGING_RECORDS if r in self.files), *decisions]:
                self.fail(rel, f"present although the job ended {status} before judging finished")
            for key in ("outcomes", "accepted_reviews"):
                if key in result:
                    self.fail("result.json", f"{key} present although the job ended {status}")
            return
        if status not in JUDGED_JOB_STATUSES:
            raise _Abort("result.json", f"unknown job status {status!r}")
        if stopped_by is not None:
            self.fail("result.json", f"status {status} but budget.stopped_by is {stopped_by!r}")
        self.check_roster_verdict(roster)
        self.check_coverage(roster, attempts)
        missing = [r for r in _JUDGING_RECORDS if r not in self.files]
        for rel in missing:
            self.fail(rel, f"missing; required for a job that ended {status}")
        if "judging.json" in missing:
            return

        judging = self.read("judging.json")
        if not isinstance(judging, dict):
            raise _Abort("judging.json", "judging.json is not a JSON object")
        if judging.get("judging_version") != self.version:
            self.fail("judging.json", f"judging_version {judging.get('judging_version')!r} "
                                      f"differs from job.json's {self.version!r}")
        allow = judging.get("allow_same_provider")
        if not isinstance(allow, bool):
            raise _Abort("judging.json", "allow_same_provider is not a boolean")
        if allow != (job.get("offline") is True):
            self.fail("judging.json", f"allow_same_provider {allow} does not match job.json "
                                      f"offline {job.get('offline')!r}")

        judged, infos = self.derive_judging(roster, rubric, reviews, allow)
        self.apply_decisions(judged, decisions)
        self.compare_judging(judging, allow, infos, judged)
        if not missing:
            self.compare_final(job, rubric, reviews, judged, result)

    def derive_judging(self, roster: Roster, rubric: Rubric, reviews: list[ReviewRecord],
                       allow: bool) -> tuple[list[JudgedFinding], list[dict]]:
        """Re-run the judging phase's pure steps. Votes come only from each expected call's
        finding indexes and its sealed verdict text, never from the recorded call errors."""
        questions = rubric.judge_questions
        plan = plan_first_round(reviews, roster.judges, questions, allow)
        results: dict[str, dict[int, str | None]] = {}
        infos: list[dict] = []

        def run_calls(calls: list[JudgeCall]) -> None:
            for call in calls:
                rel = f"verdicts/{call.name}.json"
                text = ""
                if rel not in self.files:
                    self.fail(rel, "expected judge call has no sealed verdict")
                else:
                    try:
                        text = self.text(rel)
                    except _Abort as a:
                        self.fail(a.record, a.detail)
                results[call.name], parse_error = call_votes(call, text, len(questions))
                infos.append(call_info(call, None, parse_error))

        run_calls(plan.first_calls)
        run_calls(plan_second_round(plan, list(roster.judges) + list(roster.workers), results, questions))
        settle(plan, results)

        expected = {f"verdicts/{c.name}.json" for c in (*plan.first_calls, *plan.second_calls)}
        for rel in sorted(f for f in self.files if f.startswith("verdicts/")):
            if rel not in expected:
                self.fail(rel, "sealed verdict is not a judge call the recorded data calls for")
        infos.sort(key=lambda c: c["name"])
        return plan.judged, infos

    def apply_decisions(self, judged: list[JudgedFinding], decisions: list[str]) -> None:
        by_key = {(jf.writer, jf.attempt, jf.index): jf for jf in judged}
        for rel in decisions:
            m = _DECISION_RE.fullmatch(rel)
            jf = by_key.get((m[1], int(m[2]), int(m[3]))) if m is not None else None
            if m is None or str(int(m[2])) != m[2] or str(int(m[3])) != m[3]:
                self.fail(rel, "decision record name is not decisions/<writer>.attempt<n>.f<index>.json")
                continue
            if jf is None:
                self.fail(rel, "decision for a finding that was not judged")
                continue
            if jf.outcome != "disputed":
                self.fail(rel, f"decision for a finding that is not disputed (re-derived {jf.outcome})")
                continue
            try:
                d = self.read(rel)
            except _Abort as a:
                self.fail(a.record, a.detail)
                continue
            if (not isinstance(d, dict) or set(d) != _DECISION_KEYS or d.get("by") != "human"
                    or not isinstance(d.get("decision"), str) or d["decision"] not in HUMAN_DECISIONS):
                self.fail(rel, "decision record is not {decision: uphold|reject, by: human, finding}")
                continue
            if d["finding"] != jf.finding.model_dump(mode="json"):
                self.fail(rel, "decision record's finding differs from the sealed finding")
                continue
            apply_human_decision(jf, d["decision"])

    def compare_judging(self, judging: dict, allow: bool, infos: list[dict],
                        judged: list[JudgedFinding]) -> None:
        rec = "judging.json"
        before = len(self.ctx.failures)
        stored_calls = judging.get("calls")
        stored_calls = stored_calls if isinstance(stored_calls, list) else []
        stored: dict[str, dict] = {}
        for c in stored_calls:
            if not isinstance(c, dict) or not isinstance(c.get("name"), str):
                self.fail(rec, f"calls entry {_short(c)} is not an object with a string name")
            else:
                stored[c["name"]] = c
        names = [i["name"] for i in infos]
        extra = sorted(n for n in stored if n not in names)
        absent = [n for n in names if n not in stored]
        if extra or absent:
            self.fail(rec, f"calls differ: recorded but not re-derived {extra[:5]}, "
                           f"re-derived but not recorded {absent[:5]}")
        expected_calls = []
        for info in infos:
            s = stored.get(info["name"])
            error = s.get("error") if isinstance(s, dict) and isinstance(s.get("error"), str) else None
            expected_calls.append({**info, "error": error})
            if s is None:
                continue
            for k in _CALL_KEYS:
                if s.get(k) != info[k]:
                    self.fail(rec, f"call {info['name']}: {k} recorded {_short(s.get(k))}, "
                                   f"re-derived {_short(info[k])}")
        derived = [jf.to_json() for jf in judged]
        stored_findings = judging.get("findings")
        if not isinstance(stored_findings, list) or len(stored_findings) != len(derived):
            n = len(stored_findings) if isinstance(stored_findings, list) else None
            self.fail(rec, f"findings: recorded {n} entries, re-derived {len(derived)}")
        else:
            for s, d in zip(stored_findings, derived):
                label = f"{d['writer']}.attempt{d['attempt']} finding {d['index']}"
                if not isinstance(s, dict):
                    self.fail(rec, f"{label}: recorded entry is not an object")
                    continue
                for k in d:
                    if s.get(k) != d[k]:
                        self.fail(rec, f"{label}: {k} recorded {_short(s.get(k))}, re-derived {_short(d[k])}")
        expected = canonical_json({"judging_version": self.version, "allow_same_provider": allow,
                                   "calls": expected_calls, "findings": derived})
        if len(self.ctx.failures) == before and (self.ctx.root / rec).read_bytes() != expected:
            self.fail(rec, "judging.json differs from the re-derived record")

    def compare_final(self, job: dict, rubric: Rubric, reviews: list[ReviewRecord],
                      judged: list[JudgedFinding], result: dict) -> None:
        meta = self.read("snapshot/meta.json")
        if not isinstance(meta, dict):
            raise _Abort("snapshot/meta.json", "snapshot/meta.json is not a JSON object")
        assemble = triage_final if self.triage else assemble_final
        data, text, accepted = assemble(reviews, judged, {
            "id": job.get("id"), "base_sha": meta.get("base_sha"), "head_sha": meta.get("head_sha"),
            "rubric": rubric.name})
        if (self.ctx.root / "final_review.json").read_bytes() != canonical_json(data):
            self.fail("final_review.json", "final_review.json differs from the re-derived merged review")
        if (self.ctx.root / "final_review.md").read_bytes() != text.encode("utf-8"):
            self.fail("final_review.md", "final_review.md differs from the re-derived rendering")

        disputed = sum(1 for jf in judged if jf.outcome == "disputed")
        expected = {
            "status": job_status(blocked=False, budget_exceeded=False, any_disputed=bool(disputed),
                                 any_review_accepted=bool(accepted), final_review_written=True),
            "reasons": [f"{disputed} finding(s) disputed"] if disputed else [],
            "outcomes": [{"writer": jf.writer, "attempt": jf.attempt, "index": jf.index, "outcome": jf.outcome}
                         for jf in judged],
            "accepted_reviews": accepted,
        }
        for key, value in expected.items():
            if result.get(key) != value:
                self.fail("result.json", f"{key} recorded {_short(result.get(key))}, re-derived {_short(value)}")


# -- stage: probes (job.json kind == "probe") --------------------------------

def _is_probe_bundle(ctx: _Ctx) -> bool:
    try:
        job = _read_json(ctx.root, ctx.walk, "job.json")
    except Exception:
        return False  # the usual stages report the unreadable job
    return isinstance(job, dict) and job.get("kind") == "probe"


def _stage_probes(ctx: _Ctx) -> None:
    """A probe bundle holds probes/<block>.<name>.<provider>.json files, each a valid ProbeResult
    whose identity matches its file name, whose status is allowed, and which never claims a
    non-echo provider while offline (nor an echo provider without the offline flag)."""
    from hallmarked.probes.base import CREATED_AT_FORMAT, PROBE_FILE_RE, ProbeResult  # probes.base imports bundle, not verify

    job = _read_json(ctx.root, ctx.walk, "job.json")
    if not isinstance(job, dict):
        return
    if "created_at" in job:  # optional (older probe bundles lack it); when present it must be a UTC timestamp
        from datetime import datetime
        try:
            if not isinstance(job["created_at"], str):
                raise ValueError("not a string")
            datetime.strptime(job["created_at"], CREATED_AT_FORMAT)
        except ValueError:
            ctx.fail("probes", "job.json", f"created_at {_short(job['created_at'])} is not a UTC timestamp "
                                           "like 2026-12-07T10:00:00Z")
    paths = sorted(r for r in ctx.walk.files if r.startswith("probes/"))
    if not paths:
        ctx.fail("probes", "probes/", "probe bundle has no probe results")
    for rel in paths:
        m = PROBE_FILE_RE.fullmatch(rel)
        if m is None:
            ctx.fail("probes", rel, "not a probes/<block>.<name>.<provider>.json file")
            continue
        try:
            result = ProbeResult.model_validate(_read_json(ctx.root, ctx.walk, rel))
        except Exception as e:
            ctx.fail("probes", rel, f"not a valid probe result: {_short(_exc(e))}")
            continue
        if (result.block, result.name, result.provider) != tuple(m.groups()):
            ctx.fail("probes", rel, "block, name or provider does not match the file name")
        for problem in result.check_consistency():
            ctx.fail("probes", rel, problem)
        if job.get("offline") is True and result.provider != "echo":
            ctx.fail("probes", rel, f"offline job holds a result for non-echo provider {result.provider!r}")


# -- stage: post (job.json kind == "post") ----------------------------------

def _is_post_bundle(ctx: _Ctx) -> bool:
    try:
        job = _read_json(ctx.root, ctx.walk, "job.json")
    except Exception:
        return False
    return isinstance(job, dict) and job.get("kind") == "post"


_POST_FILES = frozenset({"job.json", "ledger.jsonl", "manifest.json", "post.json", "body.md"})
_POST_CORE = ("repo", "pr", "body_sha256", "source")
_POST_REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _stage_post(ctx: _Ctx) -> None:
    """A post record holds exactly job.json, post.json and body.md. post.json repeats job.json's
    repo, PR, body hash and source, body.md hashes to body_sha256, the typed approval is exactly
    `yes` and the sender result is an object. Whether the comment was sent is the sender's word."""
    job = _read_json(ctx.root, ctx.walk, "job.json")
    if not isinstance(job, dict):
        return
    extra = sorted(ctx.walk.files - _POST_FILES)
    missing = sorted(_POST_FILES - ctx.walk.files)
    if extra or missing:
        ctx.fail("post", "post.json", f"unexpected files {_short(extra)}, missing files {_short(missing)}")
        return
    post = _read_json(ctx.root, ctx.walk, "post.json")
    if not isinstance(post, dict):
        ctx.fail("post", "post.json", "not a JSON object")
        return
    for key in _POST_CORE:
        if post.get(key) != job.get(key):
            ctx.fail("post", "post.json", f"{key} differs from job.json")
    repo, pr = post.get("repo"), post.get("pr")
    if not isinstance(repo, str) or not _POST_REPO_RE.fullmatch(repo):
        ctx.fail("post", "post.json", "repo is not OWNER/REPO")
    if isinstance(pr, bool) or not isinstance(pr, int) or pr < 1:
        ctx.fail("post", "post.json", "pr is not a positive number")
    if post.get("body_sha256") != sha256_file(ctx.root / "body.md"):
        ctx.fail("post", "body.md", "sha256 does not match post.json body_sha256")
    source = post.get("source")
    if (not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source.get(k)
                                                for k in ("job_id", "manifest_sha256", "root_hash", "signature"))):
        ctx.fail("post", "post.json", "source must name the job id, manifest sha256, root hash and signature")
    approval = post.get("approval")
    if not isinstance(approval, dict) or approval.get("typed") != "yes":
        ctx.fail("post", "post.json", "approval is not a typed yes")
    if not isinstance(post.get("result"), dict):
        ctx.fail("post", "post.json", "result is not an object")


# -- stage: roles (only when job.json records "memory", plan 4) -------------

def _stage_roles(ctx: _Ctx) -> None:
    """For each reviewer in job.json's `memory`, lessons/<id>.txt must exist and hash to the
    recorded lessons_sha256. Bundles without the key (plans 1-3) are not touched."""
    job = _read_json(ctx.root, ctx.walk, "job.json")
    if not isinstance(job, dict) or "memory" not in job:
        return
    memory = job["memory"]
    if not isinstance(memory, dict):
        ctx.fail("roles", "job.json", "memory is not an object")
        return
    for wid in sorted(memory):
        entry = memory[wid]
        rel = f"lessons/{wid}.txt"
        if not isinstance(entry, dict) or not isinstance(entry.get("lessons_sha256"), str):
            ctx.fail("roles", "job.json", f"memory entry for {_short(wid)} has no lessons_sha256")
            continue
        if not is_safe_path(rel) or rel not in ctx.walk.files:
            ctx.fail("roles", rel, "lessons file recorded in job.json is missing")
            continue
        actual = sha256_file(ctx.root / rel)
        if actual != entry["lessons_sha256"]:
            ctx.fail("roles", rel, f"sha256 {actual} does not match job.json lessons_sha256 {entry['lessons_sha256']}")


# -- stage: triage (job.json kind "triage", or any job or rubric kind) -------------

_TARGET_KEYS = ("repo", "issue", "head_sha")


def _stage_triage(ctx: _Ctx) -> None:
    """job.json's kind and its rubric's kind must agree (both absent for code review). For a triage
    job, snapshot/triage.json must be valid TriageData that matches the rest of the snapshot (head
    and base both its head_sha, no changed ranges, empty diff, tree.txt its tree) and job.json's
    target (repo, issue, head_sha). Code-review bundles (no kind anywhere) are not touched."""
    try:
        job = _read_json(ctx.root, ctx.walk, "job.json")
    except Exception:
        return  # the recheck stage already reported it
    if not isinstance(job, dict):
        return
    rubric = job.get("rubric")
    rubric_kind = rubric.get("kind") if isinstance(rubric, dict) else None
    kind = job.get("kind")
    if "kind" in job and kind != TRIAGE_KIND:
        ctx.fail("triage", "job.json", f"unknown job kind {_short(kind)}")
        return
    if rubric_kind != kind:
        ctx.fail("triage", "job.json", f"rubric kind {_short(rubric_kind)} does not match job kind {_short(kind)}")
    if kind != TRIAGE_KIND:
        return
    rel = f"snapshot/{SNAPSHOT_FILE}"
    try:
        data = load_triage_data(_read_bytes(ctx, rel))
    except Exception as e:
        ctx.fail("triage", rel, f"triage snapshot unreadable: {_short(_exc(e))}")
        return
    try:
        meta = _read_json(ctx.root, ctx.walk, "snapshot/meta.json")
        if not isinstance(meta, dict) or (meta.get("base_sha"), meta.get("head_sha"), meta.get("changed")) != (
                data.head_sha, data.head_sha, {}):
            ctx.fail("triage", "snapshot/meta.json", "base_sha and head_sha must both be triage.json's head_sha "
                                                     "and changed must be empty")
    except Exception as e:
        ctx.fail("triage", "snapshot/meta.json", f"unreadable: {_exc(e)}")
    for path, expected in (("snapshot/pr.diff", b""), ("snapshot/tree.txt", normalized_bytes(data.tree))):
        try:
            if _read_bytes(ctx, path) != expected:
                ctx.fail("triage", path, f"{path} does not match triage.json (a triage has an empty diff "
                                         "and tree.txt lists triage.json's tree)")
        except Exception as e:
            ctx.fail("triage", path, f"unreadable: {_exc(e)}")
    target = job.get("target")
    expected_target = (data.repo, data.issue.number, data.head_sha)
    if not isinstance(target, dict) or tuple(target.get(k) for k in _TARGET_KEYS) != expected_target:
        ctx.fail("triage", "job.json", f"target {_short(target)} does not name triage.json's repo, issue "
                                       f"and head_sha {_short(list(expected_target))}")


# -- public API --------------------------------------------------------------

def verify_bundle(root: Path, public_raw: bytes | None = None,
                  allow_unpinned: bool = False) -> VerifyReport:
    root = Path(root)
    ctx = _Ctx(root=root, walk=_walk(root))
    if not root.is_dir():
        ctx.fail("manifest", ".", "bundle root is not a directory")
    signature: str = "pinned" if public_raw is not None else "unsigned"
    rechecked = 0
    stage_records = {"manifest": "manifest.json", "ledger": "ledger.jsonl",
                     "signature": "manifest.json", "recheck": "job.json", "judging": "judging.json",
                     "probes": "job.json", "post": "job.json", "roles": "job.json", "triage": "job.json"}
    if _is_probe_bundle(ctx):
        stages = ("manifest", "ledger", "signature", "probes")
    elif _is_post_bundle(ctx):
        stages = ("manifest", "ledger", "signature", "post")
    else:
        stages = ("manifest", "ledger", "signature", "recheck", "judging", "roles", "triage")
    for stage in stages:
        try:
            if stage == "manifest":
                _stage_manifest(ctx)
            elif stage == "ledger":
                _stage_ledger(ctx)
            elif stage == "signature":
                signature = _stage_signature(ctx, public_raw, allow_unpinned)
            elif stage == "probes":
                _stage_probes(ctx)
            elif stage == "post":
                _stage_post(ctx)
            elif stage == "recheck":
                rechecked = _stage_recheck(ctx)
            elif stage == "roles":
                _stage_roles(ctx)
            elif stage == "triage":
                _stage_triage(ctx)
            else:
                _stage_judging(ctx)
        except Exception as e:
            ctx.fail(stage, stage_records[stage], f"stage error: {_exc(e)}")
    return VerifyReport(ok=not ctx.failures, failures=ctx.failures,
                        signature=signature, rechecked=rechecked)


def _set_diff(name: str, bundle: frozenset[str], git: frozenset[str]) -> str | None:
    if bundle == git:
        return None
    extra, missing = sorted(bundle - git), sorted(git - bundle)
    return (f"{name} differs: {len(extra)} only in bundle {extra[:5]}, "
            f"{len(missing)} only in git {missing[:5]}")


def verify_deep(root: Path, repo_dir: Path) -> list[VerifyFailure]:
    """Compare the bundle's snapshot with GitSnapshot(repo_dir, base_sha, head_sha).

    The git tree is filtered by is_safe_path before comparison, because tree.txt stores only
    safe paths. Every problem, including git errors, is returned as a stage 'deep' failure.
    """
    root = Path(root)
    out: list[VerifyFailure] = []

    def fail(record: str, detail: str) -> None:
        out.append(VerifyFailure(stage="deep", record=record, detail=detail))

    walk = _walk(root)
    snap_bad = sorted(r for r in walk.bad if r == "snapshot" or r.startswith("snapshot/"))
    if snap_bad:
        for r in snap_bad:
            fail(r, walk.bad[r])
        return out
    try:
        bs = BundleSnapshot(root)
    except Exception as e:
        fail("snapshot/meta.json", f"bundle snapshot unreadable: {_exc(e)}")
        return out
    try:
        git = GitSnapshot(Path(repo_dir), bs.base_sha, bs.head_sha)
    except Exception as e:
        fail("snapshot/meta.json", f"git snapshot failed: {_exc(e)}")
        return out

    try:
        if (git.base_sha, git.head_sha) != (bs.base_sha, bs.head_sha):
            fail("snapshot/meta.json", f"git resolves to base {git.base_sha} head {git.head_sha}, "
                                       f"bundle has base {bs.base_sha} head {bs.head_sha}")
        git_tree = frozenset(p for p in git.tree() if is_safe_path(p))
        if (d := _set_diff("tree", bs.tree(), git_tree)) is not None:
            fail("snapshot/tree.txt", d)
        if (d := _set_diff("identifiers", bs.identifiers(), git.identifiers())) is not None:
            fail("snapshot/identifiers.txt.gz", d)
        if bs.changed() != git.changed():
            fail("snapshot/meta.json", "changed ranges differ from git")
        if bs.diff != git.diff:
            fail("snapshot/pr.diff", "diff text differs from git")
        prefix = "snapshot/files/"
        for rel in sorted(f for f in walk.files if f.startswith(prefix)):
            path = rel[len(prefix):]
            try:
                lines = git.read_lines(path) if path in git_tree else None
            except Exception as e:
                fail(rel, f"git read failed: {_exc(e)}")
                continue
            if lines is None:
                fail(rel, f"{path} is not a readable file in the git tree")
            elif (root / rel).read_bytes() != normalized_bytes(lines):
                fail(rel, f"stored text of {path} differs from git")
    except Exception as e:
        fail("snapshot", f"deep comparison failed: {_exc(e)}")
    return out
