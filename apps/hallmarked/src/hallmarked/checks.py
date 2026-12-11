"""Mechanical, model-free checks of a review against a repository snapshot."""
from __future__ import annotations

from hallmarked.models import CheckOutcome, Finding, FindingCheck, FindingStatus, ReviewCheck, parse_review
from hallmarked.rubric import CheckConfig, Rubric
from hallmarked.snapshot import IDENT_RE, SnapshotSource, is_safe_path

CHECKS_VERSION = "1"
SUPPORTED_CHECKS_VERSIONS = frozenset({"1"})


def normalize(text: str) -> str:
    return " ".join(text.split())


def locate_quote(lines: list[str], quote: str, max_window: int) -> tuple[int, int] | None:
    """First (1-based, inclusive) line range whose joined text contains the quote."""
    q = normalize(quote)
    if not q:
        return None
    if q not in normalize(" ".join(lines)):
        return None
    for start in range(len(lines)):
        for end in range(start, min(len(lines), start + max_window)):
            if q in normalize(" ".join(lines[start:end + 1])):
                while start < end and q in normalize(" ".join(lines[start + 1:end + 1])):
                    start += 1
                return (start + 1, end + 1)
    return None


def count_quote_occurrences(lines: list[str], quote: str) -> int:
    """Overlapping occurrences of the normalized quote in the normalized whole file."""
    q = normalize(quote)
    if not q:
        return 0
    text = normalize(" ".join(lines))
    count, pos = 0, text.find(q)
    while pos != -1:
        count += 1
        pos = text.find(q, pos + 1)
    return count


def _symbol_failure(symbols: list[str], known: frozenset[str]) -> tuple[FindingStatus, str] | None:
    for sym in symbols:
        name = sym.strip()
        name = name[:-2] if name.endswith("()") else name
        for part in name.split("."):
            if not IDENT_RE.fullmatch(part):
                return FindingStatus.unsupported, f"symbol {sym!r} is not an identifier path"
            if part not in known:
                return FindingStatus.fabricated, f"symbol part {part!r} of {sym!r} not found in repository"
    return None


def _overlaps(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start <= hi and end >= lo for lo, hi in ranges)


def check_finding(f: Finding, index: int, src: SnapshotSource, cfg: CheckConfig, *,
                  diff_scope: bool = True) -> FindingCheck:
    """`diff_scope=False` (issue triage: there is no change) skips the in_diff step."""
    result = FindingCheck(index=index, status=FindingStatus.upheld, outcomes=[])

    def step(name: str, passed: bool, detail: str, fail: FindingStatus | None = None) -> bool:
        result.outcomes.append(CheckOutcome(name=name, passed=passed, detail=detail))
        if not passed and fail is not None:
            result.status = fail
        return passed

    if not step("path_safe", is_safe_path(f.file), "path stays inside the repository"
                if is_safe_path(f.file) else "path is absolute, escapes the repository or is malformed",
                FindingStatus.fabricated):
        return result
    if not step("file_exists", f.file in src.tree(), f"{f.file} in head tree"
                if f.file in src.tree() else f"{f.file} is not in the head tree", FindingStatus.fabricated):
        return result
    lines = src.read_lines(f.file)
    if lines is None:
        step("file_exists", False, f"{f.file} cannot be read as a file", FindingStatus.fabricated)
        return result

    if not step("lines_in_file", f.line_end <= len(lines),
                f"file has {len(lines)} lines, finding ends at {f.line_end}", FindingStatus.fabricated):
        return result

    quote_len = len(normalize(f.quote))
    if not step("quote_length", quote_len >= cfg.min_quote_chars,
                f"normalized quote is {quote_len} chars, minimum {cfg.min_quote_chars}",
                FindingStatus.unsupported):
        return result

    start, end = f.line_start, f.line_end
    q = normalize(f.quote)
    if q in normalize(" ".join(lines[start - 1:end])):
        step("quote_matches", True, f"quote found at lines {start}-{end}")
    else:
        occurrences = count_quote_occurrences(lines, f.quote)
        if occurrences >= 2:
            step("quote_matches", False,
                 f"quote not at stated lines and occurs {occurrences} times in the file; cannot relocate",
                 FindingStatus.unsupported)
            return result
        found = locate_quote(lines, f.quote, cfg.max_quote_window)
        if found is None:
            step("quote_matches", False, "quote not found in the file", FindingStatus.fabricated)
            return result
        start, end = found
        result.status = FindingStatus.misplaced
        result.corrected_line_start, result.corrected_line_end = start, end
        step("quote_matches", True, f"quote not at lines {f.line_start}-{f.line_end}; found at lines {start}-{end}")

    if cfg.check_symbols:
        fail = _symbol_failure(f.symbols, src.identifiers())
        if fail is None:
            step("symbols_exist", True, f"{len(f.symbols)} symbols found in repository")
        else:
            step("symbols_exist", False, fail[1], fail[0])
            return result

    in_diff = _overlaps(start, end, src.changed().get(f.file, []))
    if diff_scope and not step("in_diff", in_diff or f.outside_diff,
                f"lines {start}-{end} overlap the change" if in_diff else
                (f"lines {start}-{end} are outside the change, declared by outside_diff" if f.outside_diff
                 else f"lines {start}-{end} are outside the change and outside_diff is not set"),
                FindingStatus.unsupported):
        return result

    if cfg.require_severity_reason:
        if not step("severity_reason", bool(f.severity_reason.strip()),
                    "severity reason given" if f.severity_reason.strip() else "severity reason is empty",
                    FindingStatus.unsupported):
            return result

    if cfg.check_patch and f.suggested_patch is not None and f.suggested_patch.strip():
        ok = src.patch_applies(f.suggested_patch)
        result.patch_applies = ok
        step("patch_applies", ok, "suggested patch applies to head" if ok
             else "suggested patch does not apply to head")
    return result


def check_review(raw_text: str, src: SnapshotSource, rubric: Rubric) -> ReviewCheck:
    review, err = parse_review(raw_text)
    if review is None:
        return ReviewCheck(checks_version=CHECKS_VERSION, schema_valid=False, schema_error=err)
    checks = [check_finding(f, i, src, rubric.checks) for i, f in enumerate(review.findings)]
    fabricated = sum(c.status is FindingStatus.fabricated for c in checks)
    unsupported = sum(c.status is FindingStatus.unsupported for c in checks)
    passed = sum(c.status in (FindingStatus.upheld, FindingStatus.misplaced) for c in checks)
    acc = rubric.accept
    return ReviewCheck(
        checks_version=CHECKS_VERSION, schema_valid=True, findings=checks,
        fabricated=fabricated, passed=passed, unsupported=unsupported,
        mechanically_acceptable=fabricated <= acc.max_fabricated and (
            passed >= acc.min_passed or (review.no_issues_found and acc.allow_no_issues)),
    )


def check_for_kind(kind: str | None, raw_text: str, src: SnapshotSource, rubric: Rubric,
                   triage_data=None) -> ReviewCheck:
    """Dispatch by rubric kind: None is code review (check_review, unchanged); "triage" is issue
    triage (triage.check_triage against `triage_data`, the snapshot's TriageData)."""
    if kind is None:
        return check_review(raw_text, src, rubric)
    if kind == "triage":
        from hallmarked.triage import check_triage  # triage imports this module

        if triage_data is None:
            raise ValueError("a triage check needs the triage snapshot data")
        return check_triage(raw_text, src, triage_data, rubric)
    raise ValueError(f"unknown rubric kind {kind!r}")
