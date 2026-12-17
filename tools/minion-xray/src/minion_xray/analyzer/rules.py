"""Four deterministic health-diagnosis rules over persisted LLM call traces."""

from __future__ import annotations

import hashlib
from collections import defaultdict

from minion_xray.models import (
    ContextSegment,
    FindingCode,
    HealthFinding,
    LLMCallRecord,
    Severity,
)

BLOAT_SHARE_THRESHOLD = 0.35
BLOAT_TOKEN_THRESHOLD = 3000
CACHE_DROP_THRESHOLD = 0.25
LOOP_MIN_ROUNDS = 3
DEAD_WEIGHT_MIN_TOKENS = 1500
DEAD_WEIGHT_MIN_ROUNDS = 3


def _finding_id(run_id: str, code: FindingCode, call_index: int, key: str) -> str:
    digest = hashlib.sha256(f"{run_id}|{code}|{call_index}|{key}".encode()).hexdigest()[:12]
    return f"finding_{digest}"


def _make_finding(
    run_id: str,
    *,
    code: FindingCode,
    severity: Severity,
    call_index: int,
    title: str,
    summary: str,
    wasted_tokens: int,
    evidence: dict[str, object],
    key: str = "",
) -> HealthFinding:
    return HealthFinding(
        finding_id=_finding_id(run_id, code, call_index, key),
        run_id=run_id,
        code=code,
        severity=severity,
        call_index=call_index,
        title=title,
        summary=summary,
        wasted_tokens=max(0, int(wasted_tokens)),
        evidence=evidence,
    )


def _is_bloat(segment: ContextSegment) -> bool:
    return (
        segment.share_ratio >= BLOAT_SHARE_THRESHOLD
        or segment.estimated_tokens >= BLOAT_TOKEN_THRESHOLD
    )


def _bloat_findings(run_id: str, calls: list[LLMCallRecord]) -> list[HealthFinding]:
    findings: list[HealthFinding] = []
    seen: set[str] = set()
    for call in calls:
        for segment in call.segments:
            if segment.kind != "tool_result" or not _is_bloat(segment):
                continue
            key = segment.content_hash or segment.label
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                _make_finding(
                    run_id,
                    code="BLOAT_TOOL_OUTPUT",
                    severity="warn",
                    call_index=call.call_index,
                    title=f"Oversized tool output floods context: {segment.label}",
                    summary=(
                        f'Tool result "{segment.label}" in call {call.call_index} used ~'
                        f"{segment.estimated_tokens} tokens ({segment.share_ratio:.0%} of the round). "
                        "Truncate, paginate, or keep only a summary."
                    ),
                    wasted_tokens=segment.estimated_tokens,
                    evidence={
                        "label": segment.label,
                        "content_hash": segment.content_hash,
                        "estimated_tokens": segment.estimated_tokens,
                        "share_ratio": round(segment.share_ratio, 4),
                        "call_index": call.call_index,
                    },
                    key=key,
                )
            )
    return findings


def _cache_bust_findings(run_id: str, calls: list[LLMCallRecord]) -> list[HealthFinding]:
    findings: list[HealthFinding] = []
    for call in calls:
        diff = call.cache_diff
        if diff is None:
            continue
        drop = diff.prev_cache_hit_ratio - diff.curr_cache_hit_ratio
        zeroed = diff.prev_cache_hit_ratio > 0 and diff.curr_cache_hit_ratio <= 0.0
        if drop + 1e-9 < CACHE_DROP_THRESHOLD and not zeroed:
            continue
        severity: Severity = "critical" if zeroed or drop >= 0.5 else "warn"
        snippet = diff.curr_snippet[:120]
        findings.append(
            _make_finding(
                run_id,
                code="CACHE_BUST",
                severity=severity,
                call_index=call.call_index,
                title=f"Prompt cache prefix busted: {diff.divergence_section}",
                summary=(
                    f"Call {call.call_index} mutated the sent prefix at char {diff.lcp_char_offset} "
                    f'in "{diff.divergence_section}", dropping cache hit rate from '
                    f"{diff.prev_cache_hit_ratio:.0%} to {diff.curr_cache_hit_ratio:.0%} and wasting "
                    f"~{diff.estimated_wasted_tokens} tokens."
                ),
                wasted_tokens=diff.estimated_wasted_tokens,
                evidence={
                    "divergence_section": diff.divergence_section,
                    "lcp_char_offset": diff.lcp_char_offset,
                    "prev_cache_hit_ratio": diff.prev_cache_hit_ratio,
                    "curr_cache_hit_ratio": diff.curr_cache_hit_ratio,
                    "prev_snippet": diff.prev_snippet,
                    "curr_snippet": diff.curr_snippet,
                    "curr_preview": snippet,
                },
                key=diff.divergence_section,
            )
        )
    return findings


def _loop_signature(call: LLMCallRecord) -> tuple[tuple[str, str], str] | None:
    tool_segments = [seg for seg in call.segments if seg.kind == "tool_call"]
    if tool_segments:
        seg = tool_segments[-1]
        return (seg.label, seg.content_hash), seg.label
    if call.tool_calls:
        name = call.tool_calls[-1]
        return (name, ""), name
    return None


def _loop_findings(run_id: str, calls: list[LLMCallRecord]) -> list[HealthFinding]:
    streaks: list[tuple[tuple[str, str], list[LLMCallRecord]]] = []
    for call in calls:
        resolved = _loop_signature(call)
        if resolved is None:
            continue
        signature, _ = resolved
        if (
            streaks
            and streaks[-1][0] == signature
            and call.call_index == streaks[-1][1][-1].call_index + 1
        ):
            streaks[-1][1].append(call)
        else:
            streaks.append((signature, [call]))
    findings: list[HealthFinding] = []
    for (label, args_hash), run_calls in streaks:
        if len(run_calls) < LOOP_MIN_ROUNDS:
            continue
        indices = [call.call_index for call in run_calls]
        tool_name = label.split("(", 1)[0]
        findings.append(
            _make_finding(
                run_id,
                code="LOOP_THRASHING",
                severity="warn",
                call_index=indices[LOOP_MIN_ROUNDS - 1],
                title=f"Tool call stuck in a loop: {label}",
                summary=(
                    f"Calls {indices[0]}\u2013{indices[-1]} ({len(run_calls)} consecutive rounds) repeated "
                    f'"{label}" with identical arguments. Review the failure output and change strategy.'
                ),
                wasted_tokens=0,
                evidence={
                    "tool_name": tool_name,
                    "label": label,
                    "args_hash": args_hash,
                    "occurrences": len(run_calls),
                    "call_indices": indices,
                },
                key=f"{label}:{args_hash}",
            )
        )
    return findings


def _dead_weight_runs(
    calls: list[LLMCallRecord],
) -> dict[str, list[tuple[int, ContextSegment]]]:
    occurrences: dict[str, list[tuple[int, ContextSegment]]] = defaultdict(list)
    for call in calls:
        seen_in_call: set[str] = set()
        for segment in call.segments:
            if segment.kind != "tool_result":
                continue
            if segment.estimated_tokens < DEAD_WEIGHT_MIN_TOKENS or not segment.content_hash:
                continue
            if segment.content_hash in seen_in_call:
                continue
            seen_in_call.add(segment.content_hash)
            occurrences[segment.content_hash].append((call.call_index, segment))
    return occurrences


def _dead_weight_findings(run_id: str, calls: list[LLMCallRecord]) -> list[HealthFinding]:
    findings: list[HealthFinding] = []
    for content_hash, entries in _dead_weight_runs(calls).items():
        streaks: list[list[tuple[int, ContextSegment]]] = []
        for entry in entries:
            if streaks and entry[0] == streaks[-1][-1][0] + 1:
                streaks[-1].append(entry)
            else:
                streaks.append([entry])
        for streak in streaks:
            if len(streak) < DEAD_WEIGHT_MIN_ROUNDS:
                continue
            segment_tokens = streak[0][1].estimated_tokens
            occurrences = len(streak)
            wasted = segment_tokens * (occurrences - 1)
            indices = [call_index for call_index, _ in streak]
            label = streak[0][1].label
            findings.append(
                _make_finding(
                    run_id,
                    code="DEAD_WEIGHT_CONTEXT",
                    severity="warn",
                    call_index=indices[DEAD_WEIGHT_MIN_ROUNDS - 1],
                    title=f"Dead-weight context billed every round: {label}",
                    summary=(
                        f'~{segment_tokens} tokens of "{label}" from calls {indices[0]}'
                        f"\u2013{indices[-1]} ({occurrences} consecutive rounds) were resent each turn, "
                        f"wasting ~{wasted} tokens. Summarize or drop it from later context."
                    ),
                    wasted_tokens=wasted,
                    evidence={
                        "label": label,
                        "content_hash": content_hash,
                        "segment_tokens": segment_tokens,
                        "occurrences": occurrences,
                        "call_indices": indices,
                        "first_call_index": indices[0],
                        "last_call_index": indices[-1],
                    },
                    key=content_hash,
                )
            )
    return findings


def analyze_run_findings(run_id: str, calls: list[LLMCallRecord]) -> list[HealthFinding]:
    """Run all deterministic rules and return findings ordered by call index."""

    ordered = sorted(calls, key=lambda call: call.call_index)
    findings: list[HealthFinding] = []
    findings.extend(_bloat_findings(run_id, ordered))
    findings.extend(_cache_bust_findings(run_id, ordered))
    findings.extend(_loop_findings(run_id, ordered))
    findings.extend(_dead_weight_findings(run_id, ordered))
    findings.sort(key=lambda item: (item.call_index, item.code, item.finding_id))
    return findings
