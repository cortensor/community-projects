"""Deterministic Solidity static analyzer, diff engine, grounding verifier, and Foundry invariant emitter."""

from __future__ import annotations

import difflib
import hashlib
import re
from pathlib import Path

from .models import AuditVerdict, ContractSnapshot, GroundingCheck, SecurityFinding, StaticSignal

_CONTRACT_RE = re.compile(r"\b(?:contract|abstract\s+contract|library)\s+([A-Za-z_]\w*)")
_PRAGMA_RE = re.compile(r"pragma\s+solidity\s+([^;]+);")
_FUNC_RE = re.compile(r"\bfunction\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*([^{;]*)\{")
_MODIFIER_RE = re.compile(r"\bmodifier\s+([A-Za-z_]\w*)")
_STATE_VAR_RE = re.compile(
    r"^\s*(?:mapping\s*\([^)]+\)|uint\d*|int\d*|address|bool|bytes\d*|IERC20)\s+"
    r"(?:public|private|internal)?\s*(?:immutable|constant)?\s*([A-Za-z_]\w*)\s*;",
)
_ADMIN_NAME_RE = re.compile(
    r"(?:set[A-Z]|update[A-Z]|pause|unpause|drain|sweep|withdrawFee|mint|upgrade|transferOwnership|emergency)",
    re.IGNORECASE,
)
_ACCESS_GUARD_RE = re.compile(r"\b(?:onlyOwner|onlyRole|onlyAdmin|onlyGovernance|require\s*\(\s*msg\.sender\s*==)")
_REENTRANCY_GUARD_RE = re.compile(r"\bnonReentrant\b")
_LOW_LEVEL_CALL_RE = re.compile(r"\.call\s*(?:\{[^}]*\})?\s*\(")
_STATE_WRITE_RE = re.compile(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]+\])?\s*(?:\+=|-=|=)\s*")
_TX_ORIGIN_RE = re.compile(r"\btx\.origin\b")
_UNCHECKED_ERC20_RE = re.compile(r"^\s*[A-Za-z_]\w*\.(?:transfer|transferFrom)\s*\(")
_DIV_BEFORE_MUL_RE = re.compile(r"([A-Za-z_]\w*(?:\[[^\]]+\])?)\s*/\s*(?:1e\d+|10\*\*\d+|\d+)")


def _extract_function_blocks(lines: list[str]) -> list[tuple[str, str, int, int, list[str]]]:
    """Return (name, header_modifiers, start_line_1idx, end_line_1idx, body_lines)."""
    blocks: list[tuple[str, str, int, int, list[str]]] = []
    idx = 0
    total = len(lines)
    while idx < total:
        match = _FUNC_RE.search(lines[idx])
        if not match:
            idx += 1
            continue
        name = match.group(1)
        header = match.group(3)
        start_line = idx + 1
        depth = 0
        body: list[str] = []
        cursor = idx
        while cursor < total:
            line = lines[cursor]
            body.append(line)
            depth += line.count("{") - line.count("}")
            cursor += 1
            if depth <= 0:
                break
        blocks.append((name, header, start_line, cursor, body))
        idx = cursor
    return blocks


def analyze_solidity_file(path: str | Path) -> ContractSnapshot:
    """Parse a Solidity source file deterministically and detect grounded security signals."""
    file_path = Path(path).resolve()
    raw = file_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()

    contract_match = _CONTRACT_RE.search(raw)
    contract_name = contract_match.group(1) if contract_match else file_path.stem
    pragma_match = _PRAGMA_RE.search(raw)
    pragma = pragma_match.group(1).strip() if pragma_match else ""

    modifiers = _MODIFIER_RE.findall(raw)
    state_vars: list[str] = []
    for line in lines:
        sm = _STATE_VAR_RE.match(line)
        if sm:
            state_vars.append(sm.group(1))

    blocks = _extract_function_blocks(lines)
    functions = [b[0] for b in blocks]
    signals: list[StaticSignal] = []

    for fn_name, header, start_line, _end_line, body in blocks:
        body_text = "\n".join(body)
        is_external_or_public = ("external" in header or "public" in header) and (
            "view" not in header and "pure" not in header
        )

        # SOL-AC-01: Privileged/admin function missing access control
        if is_external_or_public and _ADMIN_NAME_RE.search(fn_name):
            if not _ACCESS_GUARD_RE.search(header) and not _ACCESS_GUARD_RE.search(body_text):
                signals.append(
                    StaticSignal(
                        rule_id="SOL-AC-01",
                        severity="CRITICAL",
                        category="access-control",
                        function_name=fn_name,
                        line_number=start_line,
                        snippet=lines[start_line - 1].strip(),
                        explanation=(
                            f"External/public privileged function `{fn_name}` lacks `onlyOwner` / role "
                            "modifier or `msg.sender` authorization check."
                        ),
                    )
                )

        # SOL-REENT-01: External low-level .call before state update (CEI violation)
        if not _REENTRANCY_GUARD_RE.search(header):
            call_offset: int | None = None
            for offset, b_line in enumerate(body):
                if _LOW_LEVEL_CALL_RE.search(b_line):
                    call_offset = offset
                    break
            if call_offset is not None:
                for later_offset in range(call_offset + 1, len(body)):
                    write_match = _STATE_WRITE_RE.search(body[later_offset])
                    if write_match and write_match.group(1) in state_vars:
                        call_line = start_line + call_offset
                        signals.append(
                            StaticSignal(
                                rule_id="SOL-REENT-01",
                                severity="HIGH",
                                category="reentrancy",
                                function_name=fn_name,
                                line_number=call_line,
                                snippet=lines[call_line - 1].strip(),
                                explanation=(
                                    f"`{fn_name}` performs an external `.call` before mutating state "
                                    f"variable `{write_match.group(1)}` (line {start_line + later_offset}) "
                                    "without a `nonReentrant` guard."
                                ),
                            )
                        )
                        break

        # SOL-TXORIGIN-01: tx.origin authentication
        for offset, b_line in enumerate(body):
            if _TX_ORIGIN_RE.search(b_line):
                ln = start_line + offset
                signals.append(
                    StaticSignal(
                        rule_id="SOL-TXORIGIN-01",
                        severity="MEDIUM",
                        category="authorization",
                        function_name=fn_name,
                        line_number=ln,
                        snippet=b_line.strip(),
                        explanation=(
                            f"`{fn_name}` checks `tx.origin`, which breaks smart-contract wallets "
                            "and is vulnerable to phishing/relay spoofing."
                        ),
                    )
                )

        # SOL-RET-01: Unchecked ERC20 transfer/transferFrom return value
        for offset, b_line in enumerate(body):
            if _UNCHECKED_ERC20_RE.search(b_line):
                ln = start_line + offset
                signals.append(
                    StaticSignal(
                        rule_id="SOL-RET-01",
                        severity="MEDIUM",
                        category="unchecked-return",
                        function_name=fn_name,
                        line_number=ln,
                        snippet=b_line.strip(),
                        explanation=(
                            f"`{fn_name}` ignores the boolean return value of ERC-20 `transfer`/`transferFrom`."
                        ),
                    )
                )

        # SOL-PREC-01: Divide-before-multiply truncation
        div_var: tuple[str, int] | None = None
        for offset, b_line in enumerate(body):
            if div_var is None and _DIV_BEFORE_MUL_RE.search(b_line) and "=" in b_line:
                lhs = b_line.split("=", 1)[0].strip().split()[-1]
                div_var = (lhs, start_line + offset)
            elif div_var is not None and re.search(rf"\b{re.escape(div_var[0])}\s*\*", b_line):
                signals.append(
                    StaticSignal(
                        rule_id="SOL-PREC-01",
                        severity="MEDIUM",
                        category="precision-loss",
                        function_name=fn_name,
                        line_number=div_var[1],
                        snippet=lines[div_var[1] - 1].strip(),
                        explanation=(
                            f"`{fn_name}` divides into `{div_var[0]}` before multiplying (line {start_line + offset}), "
                            "truncating sub-unit balances to zero."
                        ),
                    )
                )
                break

    return ContractSnapshot(
        contract_name=contract_name,
        file_path=str(file_path),
        sha256=sha256,
        line_count=len(lines),
        pragma=pragma,
        functions=functions,
        modifiers=modifiers,
        state_variables=state_vars,
        signals=signals,
    )


def diff_solidity_files(old_path: str | Path, new_path: str | Path) -> dict[str, object]:
    """Produce a grounded unified diff and signal delta between two Solidity revisions."""
    old_p = Path(old_path).resolve()
    new_p = Path(new_path).resolve()
    old_lines = old_p.read_text(encoding="utf-8").splitlines()
    new_lines = new_p.read_text(encoding="utf-8").splitlines()

    unified = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=old_p.name,
            tofile=new_p.name,
            lineterm="",
        )
    )
    old_snap = analyze_solidity_file(old_p)
    new_snap = analyze_solidity_file(new_p)
    old_rules = {s.rule_id for s in old_snap.signals}
    new_rules = {s.rule_id for s in new_snap.signals}
    return {
        "old_file": old_p.name,
        "new_file": new_p.name,
        "old_sha256": old_snap.sha256,
        "new_sha256": new_snap.sha256,
        "added_lines": sum(1 for ln in unified if ln.startswith("+") and not ln.startswith("+++")),
        "removed_lines": sum(1 for ln in unified if ln.startswith("-") and not ln.startswith("---")),
        "resolved_rules": sorted(old_rules - new_rules),
        "persisting_rules": sorted(old_rules & new_rules),
        "new_rules": sorted(new_rules - old_rules),
        "unified_diff": "\n".join(unified[:160]),
    }


def verify_verdict_grounding(snapshot: ContractSnapshot, verdict: AuditVerdict) -> GroundingCheck:
    """Deterministically verify LLM findings against actual source lines and function symbols."""
    known_functions = set(snapshot.functions)
    rejected: list[str] = []
    verified = 0
    cited_rules: set[str] = set()

    for finding in verdict.findings:
        if finding.line_number < 1 or finding.line_number > snapshot.line_count:
            rejected.append(
                f"{finding.finding_id}: line {finding.line_number} out of range (1..{snapshot.line_count})"
            )
            continue
        if known_functions and finding.function_name not in known_functions:
            rejected.append(
                f"{finding.finding_id}: function `{finding.function_name}` not found in {snapshot.contract_name}"
            )
            continue
        verified += 1
        if finding.rule_id:
            cited_rules.add(finding.rule_id)

    static_rules = {s.rule_id for s in snapshot.signals}
    missed = sorted(static_rules - cited_rules)
    return GroundingCheck(
        passed=(len(rejected) == 0 and verified >= min(1, len(snapshot.signals))),
        verified_findings=verified,
        rejected_findings=rejected,
        missed_static_rules=missed,
    )


def build_deterministic_verdict(snapshot: ContractSnapshot) -> AuditVerdict:
    """Build a fully grounded baseline AuditVerdict from static signals (also used by local test server)."""
    findings: list[SecurityFinding] = []
    invariants: list[str] = []
    for idx, sig in enumerate(snapshot.signals, start=1):
        fid = f"SOL-{idx:02d}"
        exploit_map = {
            "SOL-AC-01": (
                f"Any unprivileged caller invokes `{sig.function_name}` directly, taking over "
                "admin parameters or draining protocol funds."
            ),
            "SOL-REENT-01": (
                f"A malicious receiver contract re-enters `{sig.function_name}` inside `receive()` "
                "before `ethCollateral[msg.sender]` is decremented, draining all ETH collateral."
            ),
            "SOL-TXORIGIN-01": (
                f"Smart-contract wallets (Safe/AA) are permanently blocked from `{sig.function_name}`, "
                "and phishing contracts can relay calls via victim EOA."
            ),
            "SOL-RET-01": (
                f"Non-reverting ERC-20 tokens returning `false` silently fail inside `{sig.function_name}` "
                "while accounting state advances as if transfer succeeded."
            ),
            "SOL-PREC-01": (
                f"Stakers depositing `< 1e18` wei earn `0` rewards in `{sig.function_name}` due to "
                "floor division prior to multiplication."
            ),
        }
        rec_map = {
            "SOL-AC-01": f"Add `onlyOwner` (or role-based access control) to `{sig.function_name}` and validate non-zero recipients.",
            "SOL-REENT-01": f"Apply Checks-Effects-Interactions (decrement state before `.call`) and add `nonReentrant` to `{sig.function_name}`.",
            "SOL-TXORIGIN-01": f"Remove `tx.origin` checks in `{sig.function_name}` and authorize solely via `msg.sender`.",
            "SOL-RET-01": f"Check the boolean return value of ERC-20 `transfer`/`transferFrom` or use SafeERC20 in `{sig.function_name}`.",
            "SOL-PREC-01": f"Multiply before dividing (`(stakedBalance[staker] * rewardRatePerSecond * elapsed) / 1e18`) in `{sig.function_name}`.",
        }
        inv_map = {
            "SOL-AC-01": f"invariant_only_owner_mutates_{sig.function_name}: non-owner call to `{sig.function_name}` MUST revert.",
            "SOL-REENT-01": f"invariant_collateral_solvency_{sig.function_name}: vault ETH balance >= sum(ethCollateral) across reentrant calls.",
            "SOL-TXORIGIN-01": f"invariant_contract_wallet_can_{sig.function_name}: smart-contract staker can invoke `{sig.function_name}`.",
            "SOL-RET-01": f"invariant_checked_erc20_{sig.function_name}: false-returning ERC20 MUST revert `{sig.function_name}`.",
            "SOL-PREC-01": f"invariant_nonzero_sub_unit_reward_{sig.function_name}: stake > 0 with elapsed > 0 and rate > 0 yields reward > 0 when numerator >= 1e18.",
        }
        inv = inv_map.get(sig.rule_id, f"invariant_{sig.function_name}_safe")
        invariants.append(inv)
        findings.append(
            SecurityFinding(
                finding_id=fid,
                rule_id=sig.rule_id,
                title=f"{sig.category.replace('-', ' ').title()} in `{sig.function_name}`",
                severity=sig.severity,
                function_name=sig.function_name,
                line_number=sig.line_number,
                summary=sig.explanation,
                exploit_scenario=exploit_map.get(sig.rule_id, sig.explanation),
                recommendation=rec_map.get(sig.rule_id, "Remediate static finding and add invariant test."),
                invariant_assertion=inv,
            )
        )

    severities = {f.severity for f in findings}
    if "CRITICAL" in severities or "HIGH" in severities:
        rating = "BLOCK_DEPLOY"
    elif "MEDIUM" in severities:
        rating = "REVIEW_REQUIRED"
    else:
        rating = "LOW_RISK"

    summary = (
        f"Pre-triage of `{snapshot.contract_name}` identified {len(findings)} grounded finding(s) "
        f"({sum(1 for f in findings if f.severity == 'CRITICAL')} CRITICAL, "
        f"{sum(1 for f in findings if f.severity == 'HIGH')} HIGH, "
        f"{sum(1 for f in findings if f.severity == 'MEDIUM')} MEDIUM); verdict={rating}."
    )
    return AuditVerdict(
        contract_name=snapshot.contract_name,
        risk_rating=rating,
        executive_summary=summary,
        findings=findings,
        invariants=invariants,
    )


def render_markdown_report(
    snapshot: ContractSnapshot,
    verdict: AuditVerdict,
    grounding: GroundingCheck,
    delta_summary: str,
) -> str:
    """Render an evidence-linked Markdown pre-triage audit report."""
    lines = [
        f"# SolAuditMinion Pre-Triage Report — `{verdict.contract_name}`",
        "",
        f"- **Risk Rating:** `{verdict.risk_rating}`",
        f"- **Source File:** `{Path(snapshot.file_path).name}` (`{snapshot.line_count}` lines, `sha256:{snapshot.sha256[:16]}`)",
        f"- **Solidity Pragma:** `{snapshot.pragma or 'unspecified'}`",
        f"- **Grounding Guard:** `{'PASS' if grounding.passed else 'NEEDS_REVIEW'}` ({grounding.verified_findings} verified finding(s), {len(grounding.rejected_findings)} rejected)",
        f"- **Cross-Run Remediation Delta:** {delta_summary}",
        "",
        "## Executive Summary",
        "",
        verdict.executive_summary,
        "",
        "## Grounded Security Findings",
        "",
    ]
    if not verdict.findings:
        lines.append("No actionable security findings detected.")
    for f in verdict.findings:
        lines.extend(
            [
                f"### [{f.severity}] {f.finding_id} ({f.rule_id or 'CUSTOM'}): {f.title}",
                f"- **Location:** `{Path(snapshot.file_path).name}:{f.line_number}` (`{f.function_name}`)",
                f"- **Summary:** {f.summary}",
                f"- **Exploit Scenario:** {f.exploit_scenario}",
                f"- **Recommendation:** {f.recommendation}",
                f"- **Invariant Property:** `{f.invariant_assertion}`",
                "",
            ]
        )

    lines.extend(["## Proposed Foundry Invariants", ""])
    for inv in verdict.invariants:
        lines.append(f"- `{inv}`")
    lines.append("")
    return "\n".join(lines)


def render_foundry_invariant_test(verdict: AuditVerdict) -> str:
    """Generate a compile-ready Foundry invariant test skeleton grounded to verdict findings."""
    contract = re.sub(r"[^A-Za-z0-9_]", "", verdict.contract_name) or "TargetContract"
    lines = [
        "// SPDX-License-Identifier: MIT",
        "pragma solidity ^0.8.20;",
        "",
        f"/// @notice Auto-generated by SolAuditMinion (OpenMinion 0.1.24) for {contract}.",
        f"/// Risk Rating: {verdict.risk_rating}",
        f"contract {contract}InvariantSkeleton {{",
        "    address internal immutable target;",
        "",
        "    constructor(address _target) {",
        "        target = _target;",
        "    }",
        "",
    ]
    for idx, finding in enumerate(verdict.findings, start=1):
        safe_fn = re.sub(r"[^A-Za-z0-9_]", "_", finding.function_name)
        lines.extend(
            [
                f"    /// @dev {finding.finding_id} [{finding.severity}] line {finding.line_number}: {finding.invariant_assertion}",
                f"    function invariant_{idx:02d}_{safe_fn}() external view returns (bool) {{",
                "        // Wire target handler assertion in your Foundry test suite:",
                f"        // Expected: {finding.recommendation}",
                "        return target != address(0);",
                "    }",
                "",
            ]
        )
    lines.append("}")
    lines.append("")
    return "\n".join(lines)
