from __future__ import annotations

import math
import re
from typing import Any


TAG_GROUP_RE = re.compile(r"\[([^\]\n]{1,40})\]")
VALID_TAG_RE = re.compile(r"^(?:[FIN]\d{1,2}|RISK)$", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z?)?\b")
EXEMPT_PHRASE_RE = re.compile(
    r"\b(?:top[\s-]*\d+|phase[\s-]*\d+|tier[\s-]*\d+|v\d+(?:\.\d+)?|q[1-4]|"
    r"24h|7d|30d|\d+[\s-]*days?|\d+[\s-]*hours?|h24|m5|h1|h6|\d+/\d+\s+arms?|"
    r"step\s*\d+|arm\s*\d+|section\s*\d+|token-2022|l1|1:1)\b",
    re.IGNORECASE,
)
NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?\$?\d{1,3}(?:,\d{3})*(?:\.\d+)?[KMBkmb]?%?x?|[+-]?\$?\d+(?:\.\d+)?[KMBkmb]?%?x?)(?![A-Za-z0-9_])"
)
REQUIRED_HEADINGS = (
    "## bottom line",
    "## market, liquidity & holder analysis",
    "## context & recent signals",
    "## risks and unknowns",
)


def _norm_tag(raw: str) -> str:
    t = raw.strip().upper()
    if t == "RISK":
        return "RISK"
    if len(t) == 2 and t[0] in ("F", "I", "N") and t[1].isdigit():
        return f"{t[0]}0{t[1]}"
    return t


def parse_human_number(token: str) -> float | None:
    s = token.strip().replace(",", "")
    if not s:
        return None
    s = s.lstrip("+")
    sign = -1.0 if s.startswith("-") else 1.0
    if s.startswith("-"):
        s = s[1:]
    s = s.lstrip("$")
    s = s.rstrip("%xX")
    if not s:
        return None

    mult = 1.0
    suffix = s[-1].upper()
    if suffix in ("K", "M", "B"):
        mult = {"K": 1e3, "M": 1e6, "B": 1e9}[suffix]
        s = s[:-1]

    try:
        return sign * float(s) * mult
    except ValueError:
        return None


def _numbers_in_text(text: str) -> list[float]:
    vals: list[float] = []
    for m in NUM_TOKEN_RE.finditer(text or ""):
        v = parse_human_number(m.group(1))
        if v is not None:
            vals.append(v)
            vals.append(abs(v))
            if abs(v) >= 1e9:
                vals.append(abs(v) / 1e9)
            if abs(v) >= 1e6:
                vals.append(abs(v) / 1e6)
            if abs(v) >= 1e3:
                vals.append(abs(v) / 1e3)
    return vals


def _allowed_values_for_fact(fact: dict[str, Any]) -> list[float]:
    vals: list[float] = []
    raw = fact.get("raw_value")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        f_raw = float(raw)
        vals.append(f_raw)
        vals.append(abs(f_raw))
        if "age" in str(fact.get("label", "")).lower():
            vals.append(f_raw / 24.0)

    vals.extend(_numbers_in_text(str(fact.get("display") or "")))
    vals.extend(_numbers_in_text(str(fact.get("label") or "")))
    return vals


def _build_context_index(ledger: dict[str, Any]) -> dict[str, dict[str, Any]]:
    ctx = ledger.get("context") or {}
    index: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(ctx.get("insights") or [], start=1):
        cid = f"I{idx:02d}"
        blob = f"{item.get('title') or ''} {item.get('description') or ''} {item.get('posted_at') or ''}"
        index[cid] = {"kind": "insight", "label": item.get("title") or cid, "values": _numbers_in_text(blob)}
    for idx, item in enumerate(ctx.get("news") or [], start=1):
        nid = f"N{idx:02d}"
        blob = f"{item.get('title') or ''} {item.get('source') or ''} {item.get('posted_at') or ''}"
        index[nid] = {"kind": "news", "label": item.get("title") or nid, "values": _numbers_in_text(blob)}
    return index


def _matches_any(claimed: float, allowed: list[float], rel_tol: float = 0.035) -> bool:
    for ref in allowed:
        if math.isclose(claimed, ref, rel_tol=rel_tol, abs_tol=1e-4):
            return True
        if math.isclose(abs(claimed), abs(ref), rel_tol=rel_tol, abs_tol=1e-4):
            return True
    return False


def _tag_matches_value(
    tid: str,
    val: float,
    facts_by_id: dict[str, Any],
    ctx_by_id: dict[str, Any],
    ledger: dict[str, Any],
    risk_score: Any,
) -> bool:
    if tid == "RISK":
        rc_vals: list[float] = []
        if risk_score is not None:
            rc_vals.extend([float(risk_score), 100.0])
        for r in (ledger.get("risk_card") or {}).get("rules_evaluated", []):
            rc_vals.extend(_numbers_in_text(str(r.get("actual", ""))))
            rc_vals.extend(_numbers_in_text(str(r.get("threshold", ""))))
            if isinstance(r.get("points_added"), (int, float)):
                rc_vals.append(float(r["points_added"]))
        return _matches_any(val, rc_vals)
    if tid in facts_by_id:
        return _matches_any(val, _allowed_values_for_fact(facts_by_id[tid]))
    if tid in ctx_by_id:
        return _matches_any(val, ctx_by_id[tid]["values"])
    return False


def verify_narrative(text: str, ledger: dict[str, Any]) -> dict[str, Any]:
    facts_by_id = {f["id"]: f for f in ledger.get("facts", [])}
    ctx_by_id = _build_context_index(ledger)
    risk_score = (ledger.get("risk_card") or {}).get("score")

    issues: list[dict[str, Any]] = []
    checked_numbers = 0
    verified_numbers = 0

    stripped = (text or "").strip()
    lower_text = stripped.lower()

    if len(stripped) < 300:
        issues.append({
            "line": 0,
            "type": "INCOMPLETE_OUTPUT",
            "token": f"{len(stripped)} chars",
            "detail": f"Draft is too short ({len(stripped)} chars; minimum 300 required).",
        })
    missing_headings = [h for h in REQUIRED_HEADINGS if h not in lower_text]
    if missing_headings:
        issues.append({
            "line": 0,
            "type": "MISSING_SECTIONS",
            "token": ", ".join(missing_headings),
            "detail": f"Draft is missing required section heading(s): {', '.join(missing_headings)}.",
        })

    for line_no, raw_line in enumerate(stripped.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        line = re.sub(r"^\d+\.\s+", "", line)

        tags_in_line: list[tuple[int, str]] = []
        for m in TAG_GROUP_RE.finditer(line):
            for part in m.group(1).split(","):
                raw_p = part.strip()
                if VALID_TAG_RE.match(raw_p):
                    tags_in_line.append((m.start(), _norm_tag(raw_p)))

        masked = TAG_GROUP_RE.sub(lambda m: " " * len(m.group(0)), line)
        masked = ISO_DATE_RE.sub(lambda m: " " * len(m.group(0)), masked)
        masked = EXEMPT_PHRASE_RE.sub(lambda m: " " * len(m.group(0)), masked)
        masked = re.sub(r"/100\b", "    ", masked)

        for m in NUM_TOKEN_RE.finditer(masked):
            tok = m.group(1)
            val = parse_human_number(tok)
            if val is None:
                continue

            checked_numbers += 1
            pos = m.end()

            direct_tags = [tid for tpos, tid in tags_in_line if 0 <= (tpos - pos) <= 6]
            candidate_tags = direct_tags if direct_tags else [tid for _, tid in tags_in_line]

            if not candidate_tags:
                issues.append({
                    "line": line_no,
                    "type": "UNGROUNDED_NUMBER",
                    "token": tok,
                    "detail": f"Line {line_no}: number '{tok}' has no [Fxx], [Ixx], [Nxx], or [RISK] citation.",
                })
                continue

            invalid_ids = [
                t for t in candidate_tags
                if t != "RISK" and t not in facts_by_id and t not in ctx_by_id
            ]
            matched = any(
                _tag_matches_value(tid, val, facts_by_id, ctx_by_id, ledger, risk_score)
                for tid in candidate_tags
            )

            if matched:
                verified_numbers += 1
            elif invalid_ids:
                issues.append({
                    "line": line_no,
                    "type": "INVALID_FACT_ID",
                    "token": tok,
                    "detail": f"Line {line_no}: cited unknown tag(s) {invalid_ids} for '{tok}'.",
                })
            else:
                preview_parts = []
                for t in candidate_tags[:3]:
                    if t in facts_by_id:
                        preview_parts.append(f"[{t}]={facts_by_id[t]['display']}")
                    elif t in ctx_by_id:
                        preview_parts.append(f"[{t}]=context_item")
                    else:
                        preview_parts.append(f"[RISK]={risk_score}/100")
                issues.append({
                    "line": line_no,
                    "type": "VALUE_MISMATCH",
                    "token": tok,
                    "detail": f"Line {line_no}: claimed '{tok}', does not match cited source(s): {', '.join(preview_parts)}.",
                })

    min_required = min(5, len(facts_by_id))
    if verified_numbers < min_required:
        issues.append({
            "line": 0,
            "type": "INSUFFICIENT_GROUNDING",
            "token": f"{verified_numbers}/{min_required}",
            "detail": f"Draft verified only {verified_numbers} numeric fact(s); at least {min_required} required.",
        })

    return {
        "passed": len(issues) == 0,
        "checked_numbers": checked_numbers,
        "verified_numbers": verified_numbers,
        "issue_count": len(issues),
        "issues": issues,
    }
