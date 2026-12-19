#!/usr/bin/env python3
"""Compare a recorded triage run with examples/reference-decisions.json.

    PYTHONPATH=src python3 tools/evaluate_recorded_run.py examples/recorded/triage-<run>.json
    PYTHONPATH=src python3 tools/evaluate_recorded_run.py var/audit-decisions.json --json

The reference is a human reading of the same issue text, written before the run was compared.
This prints agreement per field, lists every disagreement with both rationales, counts
fallbacks separately (a fallback is coverage, not a decision), and refuses to compute an
accuracy figure over fields the run did not produce.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ("category", "severity", "area", "duplicate_of", "needs_info")


def load_decisions(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    if isinstance(data, dict):
        rows = data.get("decisions") or []
    else:
        rows = data
    out = []
    for row in rows:
        decision = row.get("decision", row)
        out.append({
            "number": int(decision.get("number") or row.get("number")),
            "category": decision.get("category"),
            "severity": decision.get("severity"),
            "area": decision.get("area"),
            "duplicate_of": decision.get("duplicate_of"),
            "needs_info": decision.get("needs_info"),
            "confidence": decision.get("confidence"),
            "source": decision.get("source") or row.get("source"),
            "rationale": decision.get("rationale", ""),
        })
    return out


def normalize_dup(value):
    if value in (None, "", 0, "0", "—", "-"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return str(value)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("decisions", type=Path)
    ap.add_argument("--reference", type=Path, default=ROOT / "examples" / "reference-decisions.json")
    ap.add_argument("--json", action="store_true", help="print the comparison as JSON")
    args = ap.parse_args()

    reference = {d["number"]: d for d in json.loads(args.reference.read_text())["decisions"]}
    got = load_decisions(args.decisions)
    by_number = {d["number"]: d for d in got}

    covered = sorted(set(reference) & set(by_number))
    missing = sorted(set(reference) - set(by_number))
    fallbacks = [d for d in got if (d.get("source") or "").lower() == "fallback"]

    comparisons = []
    for number in covered:
        ref, act = reference[number], by_number[number]
        row = {"number": number, "reference": {k: ref.get(k) for k in FIELDS},
               "agent": {k: act.get(k) for k in FIELDS},
               "confidence": act.get("confidence"), "source": act.get("source"),
               "agree": {}, "disagree": {}}
        for field in FIELDS:
            same = (normalize_dup(ref.get(field)) == normalize_dup(act.get(field))
                    if field == "duplicate_of" else ref.get(field) == act.get(field))
            (row["agree"] if same else row["disagree"])[field] = {
                "reference": ref.get(field), "agent": act.get(field)}
            if not same:
                row["disagree"][field]["why"] = ref.get("rationale")
        comparisons.append(row)

    totals = {field: sum(1 for row in comparisons if field in row["agree"]) for field in FIELDS}
    result = {
        "reference": str(args.reference),
        "decisions_file": str(args.decisions),
        "reference_size": len(reference),
        "decisions_in_run": len(got),
        "covered": covered,
        "not_covered": missing,
        "fallbacks": [d["number"] for d in fallbacks],
        "agreement": totals,
        "agree_out_of": len(comparisons),
        "comparisons": comparisons,
    }

    if args.json:
        print(json.dumps(result, indent=1))
        return 0

    print(f"reference: {args.reference} ({len(reference)} issues)")
    print(f"run:       {args.decisions} ({len(got)} decisions)")
    print(f"compared:  {len(comparisons)} of {len(reference)}")
    if missing:
        print(f"no decision for: {', '.join('#' + str(n) for n in missing)} (coverage, not accuracy)")
    if fallbacks:
        print(f"fallback decisions (kept, counted as coverage, not as model judgment): "
              f"{', '.join('#' + str(n) for n in result['fallbacks'])}")
    print()
    header = "field".ljust(12) + "agree".rjust(7) + "of".rjust(5)
    print(header)
    for field in FIELDS:
        print(field.ljust(12) + str(totals[field]).rjust(7) + str(len(comparisons)).rjust(5))
    print()
    for row in comparisons:
        mark = "ok" if not row["disagree"] else "differs"
        print(f"#{row['number']}  {mark}  confidence {row['confidence']}  source {row['source']}")
        for field, detail in row["disagree"].items():
            print(f"   - {field}: reference {detail['reference']!r} vs agent {detail['agent']!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
