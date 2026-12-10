"""Batch receipts and validator quorum.

`batch` checks every task in a JSONL file with the deterministic path and writes
one HMAC signed receipt per task. `verify` re-checks the signatures. `quorum`
combines receipt files from several validators and reports, per task and code
hash, ACCEPT, REJECT or NO_QUORUM. Receipts are signed with a shared key
(CORTENSOR_SECRET_KEY), so anyone who can verify can also forge them.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from cortensor_validator.attestation import AttestationSigner
from cortensor_validator.openminion_agent import CortensorSentinel

FIELDS = ("task_id", "validator_id", "epoch", "outcome", "code_hash", "timestamp_ns")
OUTCOMES = ("CERTIFIED", "REJECTED")


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _sign(receipt: dict[str, Any], key: bytes) -> str:
    message = json.dumps({k: receipt[k] for k in FIELDS}, sort_keys=True, separators=(",", ":"))
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def receipt_valid(receipt: Any, key: bytes) -> bool:
    """True when the receipt has every field, a known outcome and a matching signature."""
    if not isinstance(receipt, dict) or not all(k in receipt for k in FIELDS):
        return False
    if receipt["outcome"] not in OUTCOMES or not isinstance(receipt.get("signature"), str):
        return False
    return hmac.compare_digest(receipt["signature"], _sign(receipt, key))


def read_receipts(path: Path) -> list[Any]:
    """One JSON value per line. A line that is not JSON becomes None, which never validates."""
    out: list[Any] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append(None)
    return out


def run_batch(tasks_path: Path, out_path: Path) -> int:
    key = AttestationSigner().secret_key
    sentinel = CortensorSentinel()
    receipts = []
    for line in tasks_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        task = json.loads(line)
        passed, _ = sentinel.verify_submission(
            task_id=task["task_id"],
            code=task["code"],
            test_input=task["input"],
            expected_output=task["expected"],
        )
        receipt: dict[str, Any] = {
            "task_id": task["task_id"],
            "validator_id": sentinel.validator_id,
            "epoch": sentinel.epoch,
            "outcome": "CERTIFIED" if passed else "REJECTED",
            "code_hash": code_hash(task["code"]),
            "timestamp_ns": time.time_ns(),
        }
        receipt["signature"] = _sign(receipt, key)
        receipts.append(receipt)
        print(f"{receipt['task_id']}  {receipt['outcome']}  code={receipt['code_hash'][:12]}")
    out_path.write_text("".join(json.dumps(r) + "\n" for r in receipts), encoding="utf-8")
    print(f"wrote {len(receipts)} receipts to {out_path} as {sentinel.validator_id}")
    return 0


def run_verify(receipts_path: Path) -> int:
    key = AttestationSigner().secret_key
    bad = 0
    for i, receipt in enumerate(read_receipts(receipts_path), 1):
        ok = receipt_valid(receipt, key)
        bad += not ok
        name = receipt.get("task_id", "?") if isinstance(receipt, dict) else "?"
        print(f"line {i}  {name}  {'OK' if ok else 'BAD SIGNATURE'}")
    print(f"{bad} invalid" if bad else "all signatures verify")
    return 1 if bad else 0


def tally(paths: list[Path], minimum: int) -> list[tuple[str, str, str, int, int]]:
    """Return (task_id, code_hash, decision, certified, rejected) per task and code hash.

    Only receipts with a valid signature count. Each validator gets one vote per
    task and code hash, and a validator that signed both outcomes for it is dropped.
    """
    key = AttestationSigner().secret_key
    votes: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: {o: set() for o in OUTCOMES})
    for path in paths:
        for receipt in read_receipts(path):
            if receipt_valid(receipt, key):
                votes[(receipt["task_id"], receipt["code_hash"])][receipt["outcome"]].add(receipt["validator_id"])
    rows = []
    for (task_id, chash), by_outcome in sorted(votes.items()):
        both = by_outcome["CERTIFIED"] & by_outcome["REJECTED"]
        yes, no = len(by_outcome["CERTIFIED"] - both), len(by_outcome["REJECTED"] - both)
        if yes >= minimum and yes > no:
            decision = "ACCEPT"
        elif no >= minimum and no > yes:
            decision = "REJECT"
        else:
            decision = "NO_QUORUM"
        rows.append((task_id, chash, decision, yes, no))
    return rows


def run_quorum(paths: list[Path], minimum: int) -> int:
    """Print one decision per task and code hash. Exit 1 if any task has no quorum."""
    rows = tally(paths, minimum)
    for task_id, chash, decision, yes, no in rows:
        print(f"{task_id}  code={chash[:12]}  {decision}  ({yes} certified, {no} rejected, min {minimum})")
    key = AttestationSigner().secret_key
    dropped = sum(not receipt_valid(r, key) for path in paths for r in read_receipts(path))
    if dropped:
        print(f"dropped {dropped} receipt(s) with an invalid signature")
    return 1 if any(row[2] == "NO_QUORUM" for row in rows) else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="sentinel", description="Cortensor Sentinel batch, verify and quorum")
    sub = parser.add_subparsers(dest="command", required=True)
    batch = sub.add_parser("batch", help="verify every task in a JSONL file and write signed receipts")
    batch.add_argument("tasks", type=Path)
    batch.add_argument("--out", type=Path, required=True)
    verify = sub.add_parser("verify", help="check every receipt signature, exit 1 if any fails")
    verify.add_argument("receipts", type=Path)
    quorum = sub.add_parser("quorum", help="combine receipts from several validators")
    quorum.add_argument("receipts", type=Path, nargs="+")
    quorum.add_argument("--min", type=int, default=2, dest="minimum", help="validators that must agree (default 2)")
    args = parser.parse_args(argv)
    if args.command == "batch":
        return run_batch(args.tasks, args.out)
    if args.command == "verify":
        return run_verify(args.receipts)
    return run_quorum(args.receipts, args.minimum)
