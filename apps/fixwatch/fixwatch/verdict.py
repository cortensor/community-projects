"""Turn a row of per-version outcomes into one verdict per issue. Pure, no I/O."""
from __future__ import annotations

import re


def vkey(v: str) -> tuple:
    # shortcut: only the leading numeric part counts, so 0.1.28rc1 sorts with 0.1.28; use packaging if pre-releases matter
    return (1, ()) if v == "dev" else (0, tuple(int(x) for x in re.match(r"\d+(?:\.\d+)*", v).group().split(".")))


def unverified(evidence: dict) -> bool:
    """A shipped fix counts as unverified when its thread has no published-package verification and is not held
    (one rule for the digest and the dashboard)."""
    return not evidence.get("published_verification") and not evidence.get("held")


def verdict(row: dict[str, str]) -> dict:
    """row: {version: FIXED|BUG|FLAKY|ERROR}. Released versions are ordered; 'dev' is separate."""
    released = sorted((v for v in row if v != "dev"), key=vkey)
    dev = row.get("dev")
    if not released:
        return {"verdict": "INCONCLUSIVE", "reason": "no released version ran"}
    latest = released[-1]
    last = row[latest]
    seq = [(v, row[v]) for v in released if row[v] in ("FIXED", "BUG")]

    regressed = None
    seen_fixed = None
    for v, o in seq:
        if o == "FIXED":
            seen_fixed = seen_fixed or v
        elif seen_fixed:
            regressed = {"fixed_in": seen_fixed, "broken_again_in": v}
            seen_fixed = None

    if last == "FLAKY":
        return {"verdict": "FLAKY", "reason": f"repeats disagreed on {latest}"}
    if last == "ERROR":
        return {"verdict": "INCONCLUSIVE", "reason": f"check could not run on {latest}"}
    if last == "BUG":
        if dev == "FIXED":
            return {"verdict": "FIXED_ON_DEV_NOT_IN_WHEEL", "latest": latest, "regressed": regressed}
        return {"verdict": "STILL_REPRODUCES", "latest": latest, "regressed": regressed}

    # last == FIXED: the final streak runs back from latest to the last BUG; ERROR/FLAKY cells in it are gaps.
    streak = []
    for v in reversed(released):
        if row[v] == "BUG":
            break
        streak.insert(0, v)
    last_bug = released[-len(streak) - 1] if len(streak) < len(released) else None
    first = next(v for v in streak if row[v] == "FIXED")
    gaps = [v for v in streak if row[v] not in ("FIXED", "BUG")]
    out = {"verdict": "REGRESSED_THEN_FIXED" if regressed else "FIXED",
           "first_fixed_in": first, "regressed": regressed}
    if last_bug is None:
        # Never reproduced inside the tested range: either fixed before it, or the check does not detect the bug.
        out["first_fixed_in"] = f"<={first}"
        out["note"] = "bug not reproduced on any tested release"
        if dev != "BUG":
            out["verdict"] = "NOT_REPRODUCED"
    elif streak[0] != first:
        # Cells between the last BUG and the first FIXED could not run: the fix landed somewhere in that range.
        out["first_fixed_in"] = f">{last_bug},<={first}"
    if gaps:
        out["gaps"] = {v: row[v] for v in gaps}
    if dev == "BUG":
        out["verdict"] = "FIXED_IN_WHEEL_REGRESSED_ON_DEV"
    return out

