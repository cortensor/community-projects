"""Issue triage: a pinned snapshot of one GitHub issue and its repository, the triage review schema,
its mechanical checks and the final triage record.

A triage snapshot is a folder holding `triage.json` (TriageData: the issue, the repo's label set,
open and recently closed issues, the tree at a pinned commit) and `files/<path>` (the text of every
tree path). It is read from GitHub with `gh api` GET calls only (fetch_triage_snapshot) and stored
in a bundle as `snapshot/triage.json` next to the usual snapshot records (an empty diff, base and
head both the pinned commit); only files cited by findings are stored under snapshot/files.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from hallmarked.canon import canonical_json
from hallmarked.checks import CHECKS_VERSION, check_finding
from hallmarked.merge import MergedInput, UPHELD, merge_findings, render_final_review
from hallmarked.models import CheckOutcome, Finding, FindingCheck, FindingStatus, ReviewCheck, validation_text
from hallmarked.rubric import Rubric
from hallmarked.snapshot import IDENT_RE, SnapshotSource, apply_check, is_safe_path, patch_touched_paths

TRIAGE_KIND = "triage"
TRIAGE_KEY = "proposed_labels"  # the key that marks the review object inside a chatty reply
SNAPSHOT_FILE = "triage.json"
MAX_FILE_BYTES = 512_000
TRIAGE_MESSAGE = ("Use the hallmarked-issue-triage skill to triage the GitHub issue in this snapshot. "
                  "Use the snapshot tools to read the issue, the repository's labels, other issues and files. "
                  "Reply with only the triage JSON.")
_OWNER_REPO_RE = re.compile(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
_SHA_RE = re.compile(r"[0-9a-f]{40}")
_PASSED = (FindingStatus.upheld, FindingStatus.misplaced)


# -- snapshot data ---------------------------------------------------------------------------

class IssueData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1)
    title: str
    body: str
    labels: list[str]


class IssueRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1)
    title: str
    state: Literal["open", "closed"]


class TriageData(BaseModel):
    """Contents of triage.json. `issues` lists open and recently closed issues (never pull requests);
    `tree` lists, sorted and unique, every text file of the repository at head_sha."""
    model_config = ConfigDict(extra="forbid")

    repo: str
    head_sha: str
    fetched_at: str
    issue: IssueData
    labels: list[str]
    issues: list[IssueRef]
    tree: list[str]

    @field_validator("repo")
    @classmethod
    def _repo(cls, v: str) -> str:
        if not _OWNER_REPO_RE.fullmatch(v) or any(p in (".", "..") for p in v.split("/")):
            raise ValueError("repo must be owner/name")
        return v

    @field_validator("head_sha")
    @classmethod
    def _sha(cls, v: str) -> str:
        if not _SHA_RE.fullmatch(v):
            raise ValueError("head_sha must be 40 lowercase hex characters")
        return v

    @field_validator("tree")
    @classmethod
    def _tree(cls, v: list[str]) -> list[str]:
        if any(not is_safe_path(p) for p in v):
            raise ValueError("tree holds an unsafe path")
        if v != sorted(set(v)):
            raise ValueError("tree must be sorted and unique")
        return v

    def issue_numbers(self) -> frozenset[int]:
        return frozenset(i.number for i in self.issues)


def load_triage_data(raw: bytes) -> TriageData:
    return TriageData.model_validate(json.loads(raw.decode("utf-8")))


class TriageSnapshot:
    """SnapshotSource over a triage snapshot folder: base and head are both the pinned commit and
    the diff is empty. Every tree path must have its text under files/ (LookupError otherwise)."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.data = load_triage_data((self.root / SNAPSHOT_FILE).read_bytes())
        self.base_sha = self.head_sha = self.data.head_sha
        self.diff = ""
        self._tree = frozenset(self.data.tree)
        self._identifiers: frozenset[str] | None = None

    def tree(self) -> frozenset[str]:
        return self._tree

    def changed(self) -> dict[str, list[tuple[int, int]]]:
        return {}

    def _file(self, path: str) -> Path | None:
        if not is_safe_path(path) or path not in self._tree:
            return None
        base = (self.root / "files").resolve()
        f = self.root / "files" / path
        if f.is_symlink() or not f.is_file() or base not in f.resolve().parents:
            raise LookupError(f"{path} is in the triage tree but its text is not in the snapshot")
        return f

    def read_lines(self, path: str) -> list[str] | None:
        f = self._file(path)
        return None if f is None else f.read_bytes().decode("utf-8", errors="replace").splitlines()

    def identifiers(self) -> frozenset[str]:
        if self._identifiers is None:
            found: set[str] = set()
            for path in sorted(self._tree):
                found.update(IDENT_RE.findall("\n".join(self.read_lines(path) or [])))
            self._identifiers = frozenset(found)
        return self._identifiers

    def patch_applies(self, patch: str) -> bool:
        try:
            files: dict[str, bytes] = {}
            for p in patch_touched_paths(patch):
                f = self._file(p)
                if f is not None:
                    files[p] = f.read_bytes()
            return apply_check(files, patch)
        except (OSError, ValueError, LookupError):
            return False


# -- review schema ------------------------------------------------------------------------------

class Duplicate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue: int = Field(ge=1, strict=True)
    reason: str


class TriageReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    proposed_labels: list[str] = []
    duplicates: list[Duplicate] = []
    findings: list[Finding] = []
    reply_draft: str


def parse_triage(raw_text: str) -> tuple[TriageReview | None, str | None]:
    """Strictly parse a triage review (the whole text is one JSON object). Never raises; the
    error text is library-version independent, like models.parse_review."""
    try:
        data = json.loads(raw_text.strip())
    except json.JSONDecodeError as exc:
        return None, f"not a single JSON object: invalid JSON at line {exc.lineno} column {exc.colno}"
    except RecursionError:
        return None, "not a single JSON object: nesting too deep"
    except ValueError:
        return None, "not a single JSON object: number too large"
    if not isinstance(data, dict):
        kind = {list: "list", str: "str", bool: "bool", int: "int", float: "float",
                type(None): "null"}.get(type(data), "value")
        return None, f"not a single JSON object: top level is {kind}"
    try:
        return TriageReview.model_validate(data), None
    except ValidationError as exc:
        return None, validation_text(exc)


# -- mechanical checks --------------------------------------------------------------------------

class TriageCheck(ReviewCheck):
    """A ReviewCheck (findings, counts, mechanically_acceptable) plus one check per proposed label,
    per duplicate and for the reply draft. Counts cover every item: fabricated and unsupported
    over all of them, passed over findings, labels and duplicates."""
    labels: list[FindingCheck] = []
    duplicates: list[FindingCheck] = []
    reply: FindingCheck | None = None


def _item(index: int, name: str, passed: bool, detail: str, fail: FindingStatus) -> FindingCheck:
    return FindingCheck(index=index, status=FindingStatus.upheld if passed else fail,
                        outcomes=[CheckOutcome(name=name, passed=passed, detail=detail)])


def check_label(label: str, index: int, label_set: frozenset[str]) -> FindingCheck:
    ok = label in label_set
    return _item(index, "label_exists", ok, f"label {label!r} is in the repository's label set" if ok
                 else f"label {label!r} is not in the repository's label set", FindingStatus.fabricated)


def check_duplicate(dup: Duplicate, index: int, data: TriageData) -> FindingCheck:
    if dup.issue not in data.issue_numbers():
        return _item(index, "issue_exists", False, f"#{dup.issue} is not an open or recently closed issue "
                     "in the snapshot", FindingStatus.fabricated)
    result = _item(index, "issue_exists", True, f"#{dup.issue} is in the snapshot", FindingStatus.fabricated)
    steps = (("not_self", dup.issue != data.issue.number, f"#{dup.issue} is not the triaged issue",
              f"#{dup.issue} is the triaged issue itself"),
             ("reason_given", bool(dup.reason.strip()), "reason given", "duplicate reason is empty"))
    for name, ok, yes, no in steps:
        result.outcomes.append(CheckOutcome(name=name, passed=ok, detail=yes if ok else no))
        if not ok:
            result.status = FindingStatus.unsupported
            break
    return result


def check_reply(reply_draft: str) -> FindingCheck:
    ok = bool(reply_draft.strip())
    return _item(0, "reply_not_empty", ok, "reply draft given" if ok else "reply draft is empty",
                 FindingStatus.unsupported)


def check_triage(raw_text: str, src: SnapshotSource, data: TriageData, rubric: Rubric) -> TriageCheck:
    """Findings get the plan 1 finding checks against the pinned tree (without the diff-scope step:
    a triage has no change); labels must be in the repo's label set and duplicates must be issues
    in the snapshot (else fabricated); an empty reply draft is unsupported. Mechanically
    acceptable: fabricated within the rubric limit, a non-empty reply, and at least
    accept.min_passed passed findings, labels or duplicates."""
    review, err = parse_triage(raw_text)
    if review is None:
        return TriageCheck(checks_version=CHECKS_VERSION, schema_valid=False, schema_error=err)
    findings = [check_finding(f, i, src, rubric.checks, diff_scope=False) for i, f in enumerate(review.findings)]
    label_set = frozenset(data.labels)
    labels = [check_label(lab, i, label_set) for i, lab in enumerate(review.proposed_labels)]
    duplicates = [check_duplicate(d, i, data) for i, d in enumerate(review.duplicates)]
    reply = check_reply(review.reply_draft)
    items = [*findings, *labels, *duplicates, reply]
    fabricated = sum(c.status is FindingStatus.fabricated for c in items)
    unsupported = sum(c.status is FindingStatus.unsupported for c in items)
    passed = sum(c.status in _PASSED for c in (*findings, *labels, *duplicates))
    acc = rubric.accept
    return TriageCheck(
        checks_version=CHECKS_VERSION, schema_valid=True, findings=findings, labels=labels,
        duplicates=duplicates, reply=reply, fabricated=fabricated, passed=passed, unsupported=unsupported,
        mechanically_acceptable=(fabricated <= acc.max_fabricated and reply.status is FindingStatus.upheld
                                 and passed >= acc.min_passed))


def feedback_lines(check: ReviewCheck) -> list[str]:
    """Failed label, duplicate and reply checks of a TriageCheck, as revision feedback lines."""
    out = []
    for name, items in (("label", getattr(check, "labels", [])), ("duplicate", getattr(check, "duplicates", [])),
                        ("reply", [r] if (r := getattr(check, "reply", None)) is not None else [])):
        for c in items:
            for o in c.outcomes:
                if not o.passed:
                    out.append(f"- {name} {c.index} ({c.status.value}): {o.name}: {o.detail}")
    return out


# -- final triage --------------------------------------------------------------------------------

def triage_accepted(review: TriageReview, outcomes: list[str | None], fabricated: int) -> bool:
    """No fabricated item, a non-empty reply draft, and (when it cites files) a finding upheld."""
    if fabricated or not review.reply_draft.strip():
        return False
    return not review.findings or any(o in UPHELD for o in outcomes)


def triage_final(reviews: list, judged: list, meta: dict) -> tuple[dict, str, list[str]]:
    """The triage counterpart of merge.assemble_final: (final_review data, markdown, accepted review
    names). Upheld findings are merged as in code review; each accepted triage's labels,
    duplicates and reply draft are listed under "triage"."""
    outcome = {(jf.writer, jf.attempt, jf.index): jf.outcome for jf in judged}
    items: list[MergedInput] = []
    accepted: list[str] = []
    entries: list[dict[str, Any]] = []
    for rec in reviews:
        if rec.review is None or not rec.check.schema_valid:
            continue
        for fc in rec.check.findings:
            o = outcome.get((rec.worker, rec.attempt, fc.index))
            if o is None:
                continue
            f = rec.review.findings[fc.index]
            rng = ((fc.corrected_line_start, fc.corrected_line_end)
                   if fc.corrected_line_start is not None and fc.corrected_line_end is not None
                   else (f.line_start, f.line_end))
            items.append(MergedInput(rec.worker, rec.attempt, fc.index, f, rng, o))
        own = [outcome.get((rec.worker, rec.attempt, i)) for i in range(len(rec.review.findings))]
        if triage_accepted(rec.review, own, rec.check.fabricated):
            name = f"{rec.worker}.attempt{rec.attempt}"
            accepted.append(name)
            entries.append({"review": name, "proposed_labels": list(rec.review.proposed_labels),
                            "duplicates": [d.model_dump(mode="json") for d in rec.review.duplicates],
                            "reply_draft": rec.review.reply_draft})
    data, text = render_final_review(merge_findings(items), meta)
    data["triage"] = entries
    lines = [text, "# Triage", "", f"{len(entries)} accepted triage(s).", ""]
    for e in entries:
        lines += [f"## {e['review']}", "", f"labels: {', '.join(e['proposed_labels']) or '(none)'}", ""]
        lines += [f"- duplicate of #{d['issue']}: {d['reason']}" for d in e["duplicates"]] or ["- no duplicates"]
        lines += ["", "reply draft:", "", e["reply_draft"], ""]
    return data, "\n".join(lines), accepted


# -- snapshot tools for the reviewer agent ------------------------------------------------------

MAX_TOOL_LINES = 200
MAX_LIST = 500


def tool_read_issue(snap: TriageSnapshot) -> dict:
    return snap.data.issue.model_dump(mode="json")


def tool_list_labels(snap: TriageSnapshot) -> list[str]:
    return list(snap.data.labels)


def tool_list_issues(snap: TriageSnapshot, query: str = "") -> list[dict]:
    q = query.lower().split()
    out = [i.model_dump(mode="json") for i in snap.data.issues
           if i.number != snap.data.issue.number and all(w in i.title.lower() for w in q)]
    return out[:MAX_LIST]


def tool_list_files(snap: TriageSnapshot, prefix: str = "") -> list[str]:
    return [p for p in snap.data.tree if p.startswith(prefix)][:MAX_LIST]


def tool_read_file_lines(snap: TriageSnapshot, path: str, start: int, end: int) -> dict:
    if not isinstance(path, str) or not is_safe_path(path):
        return {"error": "unsafe path"}
    try:
        lines = snap.read_lines(path)
    except LookupError:
        lines = None
    if lines is None:
        return {"error": f"no such file in snapshot: {path}"}
    start = max(1, int(start))
    end = min(int(end), start + MAX_TOOL_LINES - 1, len(lines))
    return {"path": path, "start": start, "end": end,
            "lines": [f"{n}: {lines[n - 1]}" for n in range(start, end + 1)]}


def build_triage_tools(snap: TriageSnapshot) -> list:
    from openminion import tool  # lazy: importing openminion is slow

    def deco(fn_name: str, description: str):
        return tool(name=f"snapshot.{fn_name}", description=description, min_scope="READ_ONLY", idempotent=True)

    @deco("read_issue", "Return the issue being triaged: number, title, body and current labels.")
    def read_issue_tool() -> dict[str, Any]:
        return tool_read_issue(snap)

    @deco("list_labels", "List every label defined in the repository.")
    def list_labels_tool() -> list[str]:
        return tool_list_labels(snap)

    @deco("list_issues", "List open and recently closed issues (number, title, state) whose title holds "
                         "every word of the query (empty query: all, at most 500).")
    def list_issues_tool(query: str = "") -> list[dict[str, Any]]:
        return tool_list_issues(snap, query)

    @deco("list_files", "List repository files at the pinned commit whose path starts with prefix (at most 500).")
    def list_files_tool(prefix: str = "") -> list[str]:
        return tool_list_files(snap, prefix)

    @deco("read_file_lines", "Read lines start..end (1-based, inclusive, max 200) of a file at the pinned commit.")
    def read_file_lines_tool(path: str, start: int, end: int) -> dict[str, Any]:
        return tool_read_file_lines(snap, path, start, end)

    return [read_issue_tool, list_labels_tool, list_issues_tool, list_files_tool, read_file_lines_tool]


# -- fetching with gh api (GET only) ------------------------------------------------------------

_ISSUE_TARGET_RE = re.compile(r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#([1-9][0-9]*)")


def parse_issue_target(text: str) -> tuple[str, int]:
    """'owner/repo#123' -> ('owner/repo', 123); ValueError otherwise."""
    m = _ISSUE_TARGET_RE.fullmatch(text) if isinstance(text, str) else None
    if m is None or any(p in (".", "..") for p in m[1].split("/")):
        raise ValueError(f"expected owner/repo#number, got {text!r}")
    return m[1], int(m[2])


GhRunner = Callable[[str, bool], bytes]  # (api path, paginate) -> stdout bytes


def gh_runner(path: str, paginate: bool) -> bytes:
    """`gh api --method GET [--paginate] PATH`; never any other method."""
    argv = ["gh", "api", "--method", "GET", *(["--paginate"] if paginate else []), path]
    done = subprocess.run(argv, capture_output=True, check=False, stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        err = done.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"gh api {path} failed ({done.returncode}): {err[-500:]}")
    return done.stdout


def _json_pages(raw: bytes) -> list:
    """gh --paginate prints one JSON array per page back to back; join them."""
    text, out, pos = raw.decode("utf-8"), [], 0
    decoder = json.JSONDecoder()
    while True:
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            return out
        page, pos = decoder.raw_decode(text, pos)
        if not isinstance(page, list):
            raise ValueError("paginated gh output is not a list of JSON arrays")
        out.extend(page)


def _label_names(items: Any) -> list[str]:
    if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in items):
        raise ValueError("labels are not a list of objects with a string name")
    return [x["name"] for x in items]


def _issue_refs(items: list) -> list[IssueRef]:
    return [IssueRef(number=x["number"], title=x.get("title") or "", state=x["state"])
            for x in items if isinstance(x, dict) and "pull_request" not in x]


def _text_files(tarball: bytes) -> dict[str, bytes]:
    """Regular files of a GitHub tarball (its top folder stripped) that are UTF-8 text without NUL
    bytes and at most MAX_FILE_BYTES; nothing is extracted to disk by tarfile."""
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as tar:
        for member in tar:
            if not member.isfile() or member.size > MAX_FILE_BYTES:
                continue
            _, _, rel = member.name.partition("/")
            if not rel or not is_safe_path(rel):
                continue
            fh = tar.extractfile(member)
            data = fh.read() if fh is not None else b""
            if b"\x00" in data:
                continue
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            out[rel] = data
    return out


def write_triage_snapshot(dest: Path, data: TriageData, files: dict[str, bytes]) -> TriageSnapshot:
    """Write a snapshot folder: built in a temp folder next to `dest`, then moved into place
    (an existing `dest` is replaced)."""
    if set(files) != set(data.tree):
        raise ValueError("files must hold exactly the tree's paths")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".triage-", dir=dest.parent))
    try:
        (tmp / SNAPSHOT_FILE).write_bytes(canonical_json(data.model_dump(mode="json")))
        for rel, content in files.items():
            f = tmp / "files" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(content)
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return TriageSnapshot(dest)


def fetch_triage_snapshot(owner_repo: str, number: int, cache: Path, runner: GhRunner | None = None,
                          now: Callable[[], datetime] | None = None) -> TriageSnapshot:
    """Read issue `number` of `owner_repo` with `gh api` GET calls (the runner is injectable for
    tests): the issue, every repository label, every open issue and the 100 most recently updated
    closed issues (pull requests dropped), the default branch's head commit and its tarball (text
    files only). Written to <cache>/<owner>__<repo>/issue-<number>; returns the loaded snapshot."""
    m = _OWNER_REPO_RE.fullmatch(owner_repo) if isinstance(owner_repo, str) else None
    if m is None or any(p in (".", "..") for p in m.groups()):
        raise ValueError(f"expected owner/repo, got {owner_repo!r}")
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError(f"issue number must be a positive integer, got {number!r}")
    run = runner or gh_runner
    base = f"repos/{owner_repo}"

    issue = json.loads(run(f"{base}/issues/{number}", False))
    if not isinstance(issue, dict) or issue.get("number") != number:
        raise ValueError(f"gh returned no issue {number}")
    if "pull_request" in issue:
        raise ValueError(f"#{number} is a pull request, not an issue")
    labels = sorted(set(_label_names(_json_pages(run(f"{base}/labels?per_page=100", True)))))
    open_issues = _issue_refs(_json_pages(run(f"{base}/issues?state=open&per_page=100", True)))
    closed = json.loads(run(f"{base}/issues?state=closed&sort=updated&direction=desc&per_page=100", False))
    closed_issues = _issue_refs(closed if isinstance(closed, list) else [])
    commit = json.loads(run(f"{base}/commits/HEAD", False))
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or not _SHA_RE.fullmatch(sha):
        raise ValueError("gh returned no head commit sha")
    files = _text_files(run(f"{base}/tarball/{sha}", False))

    refs = {i.number: i for i in [*closed_issues, *open_issues]}  # open wins if listed twice
    data = TriageData(
        repo=owner_repo, head_sha=sha,
        fetched_at=(now or (lambda: datetime.now(timezone.utc)))().strftime("%Y-%m-%dT%H:%M:%SZ"),
        issue=IssueData(number=number, title=issue.get("title") or "", body=issue.get("body") or "",
                        labels=_label_names(issue.get("labels") or [])),
        labels=labels, issues=[refs[n] for n in sorted(refs)], tree=sorted(files))
    owner, name = m.groups()
    return write_triage_snapshot(Path(cache) / f"{owner}__{name}" / f"issue-{number}", data, files)
