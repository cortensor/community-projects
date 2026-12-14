"""Batch receipts and validator quorum.

`keygen` makes an ed25519 key pair. `batch` checks every task in a JSONL file with
the deterministic path and writes one receipt per task, signed with the validator's
private key. The receipt carries the validator's public key, and that key alone is
never trusted: `verify` and `quorum` accept a receipt only when its public key is in
a trusted keys file the verifier chose. The verifier holds no secret, so it cannot
forge a receipt. Votes are counted per public key, not per self-claimed validator id.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from cortensor_validator.openminion_agent import CortensorSentinel

FIELDS = ("task_id", "validator_id", "epoch", "outcome", "code_hash", "timestamp_ns", "public_key")
OUTCOMES = ("CERTIFIED", "REJECTED")
# A receipt line nested deeper than this is dropped. docs/verify.js uses the same limit.
MAX_DEPTH = 64


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _message(receipt: dict[str, Any]) -> bytes:
    return json.dumps({k: receipt[k] for k in FIELDS}, sort_keys=True, separators=(",", ":")).encode("utf-8")


def public_hex(private: Ed25519PrivateKey) -> str:
    return private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def generate_key(path: Path) -> str:
    """Write a new private key (64 hex chars, mode 0600) to `path` and its public key to `path.pub`.

    Refuses to overwrite. Returns the public key in hex.
    """
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes_raw().hex()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(seed + "\n")
    pub = public_hex(private)
    Path(str(path) + ".pub").write_text(pub + "\n", encoding="utf-8")
    return pub


def load_private_key(path: Path) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(path.read_text(encoding="utf-8").strip()))


def load_trusted(path: Path) -> set[str]:
    """Read trusted validator public keys, one hex key per line. `#` starts a comment."""
    keys = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        token = line.split("#", 1)[0].split()
        if token:
            keys.add(token[0].lower())
    return keys


def sign_receipt(receipt: dict[str, Any], private: Ed25519PrivateKey) -> str:
    return private.sign(_message(receipt)).hex()


def receipt_valid(receipt: Any, trusted: set[str]) -> bool:
    """True when the receipt has every field, string ids, a known outcome, a trusted public key and a signature that verifies."""
    if not isinstance(receipt, dict) or not all(k in receipt for k in FIELDS):
        return False
    if not isinstance(receipt["task_id"], str) or not isinstance(receipt["code_hash"], str):
        return False
    if receipt["outcome"] not in OUTCOMES or not isinstance(receipt.get("signature"), str):
        return False
    pub = receipt["public_key"]
    if not isinstance(pub, str) or pub.lower() not in trusted:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub)).verify(
            bytes.fromhex(receipt["signature"]), _message(receipt)
        )
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def _within_depth(value: Any) -> bool:
    """True when no list or object is nested more than MAX_DEPTH deep. Counted without recursion."""
    stack = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, (dict, list)):
            if depth > MAX_DEPTH:
                return False
            stack.extend((child, depth + 1) for child in (item.values() if isinstance(item, dict) else item))
    return True


def read_receipts(path: Path) -> list[Any]:
    """One JSON value per line. A line that is not JSON, or is nested too deeply, becomes None, which never validates."""
    out: list[Any] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            value = None
        out.append(value if _within_depth(value) else None)
    return out


TASK_FIELDS = ("task_id", "code", "input", "expected")


def read_tasks(tasks_path: Path) -> list[dict[str, Any]] | str:
    """Parse every task line first. Return the tasks, or a one-line reason naming the bad line."""
    try:
        text = tasks_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"{tasks_path} is not UTF-8 text"
    tasks = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            task = json.loads(line)
        except (ValueError, RecursionError):
            return f"{tasks_path} line {n} is not JSON or is nested too deeply"
        if not isinstance(task, dict):
            return f"{tasks_path} line {n} is not a JSON object"
        missing = [field for field in TASK_FIELDS if field not in task]
        if missing:
            return f"{tasks_path} line {n} is missing {', '.join(missing)}"
        wrong = [field for field in ("task_id", "code") if not isinstance(task[field], str)]
        if wrong:
            return f"{tasks_path} line {n} has a non-string {', '.join(wrong)}"
        try:
            json.dumps(task, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            return f"{tasks_path} line {n} has text that cannot be encoded as UTF-8"
        tasks.append(task)
    return tasks


def run_batch(tasks_path: Path, out_path: Path, key_path: Path) -> int:
    try:
        private = load_private_key(key_path)
    except ValueError:
        print(f"{key_path} is not an ed25519 private key, no receipts written", file=sys.stderr)
        return 1
    tasks = read_tasks(tasks_path)
    if isinstance(tasks, str):
        print(f"{tasks}, no receipts written", file=sys.stderr)
        return 1
    pub = public_hex(private)
    sentinel = CortensorSentinel()
    receipts = []
    for task in tasks:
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
            "public_key": pub,
        }
        receipt["signature"] = sign_receipt(receipt, private)
        receipts.append(receipt)
        print(f"{receipt['task_id']}  {receipt['outcome']}  code={receipt['code_hash'][:12]}")
    out_path.write_text("".join(json.dumps(r) + "\n" for r in receipts), encoding="utf-8")
    print(f"wrote {len(receipts)} receipts to {out_path} as {sentinel.validator_id} (key {pub[:12]})")
    return 0


def run_verify(receipts_path: Path, trusted: set[str]) -> int:
    receipts = read_receipts(receipts_path)
    if not receipts:
        print("no receipts found, nothing verified")
        return 1
    bad = 0
    for i, receipt in enumerate(receipts, 1):
        ok = receipt_valid(receipt, trusted)
        bad += not ok
        name = receipt.get("task_id", "?") if isinstance(receipt, dict) else "?"
        print(f"line {i}  {name}  {'OK' if ok else 'REFUSED'}")
    print(f"{bad} refused (bad signature or key not trusted)" if bad else "all receipts verify against trusted keys")
    return 1 if bad else 0


def tally(paths: list[Path], minimum: int, trusted: set[str]) -> list[tuple[str, str, str, int, int]]:
    """Return (task_id, code_hash, decision, certified, rejected) per task and code hash."""
    return tally_with_dropped(paths, minimum, trusted)[0]


def tally_with_dropped(
    paths: list[Path], minimum: int, trusted: set[str]
) -> tuple[list[tuple[str, str, str, int, int]], int]:
    """Return the tally rows and the number of receipts that failed verification, in one pass.

    Only receipts that verify against a trusted key count. Each public key gets one vote per
    task and code hash, and a key that signed both outcomes for it is dropped. Every receipt is
    parsed and its signature checked once.
    """
    votes: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: {o: set() for o in OUTCOMES})
    dropped = 0
    for path in paths:
        for receipt in read_receipts(path):
            if receipt_valid(receipt, trusted):
                votes[(receipt["task_id"], receipt["code_hash"])][receipt["outcome"]].add(receipt["public_key"].lower())
            else:
                dropped += 1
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
    return rows, dropped


def run_quorum(paths: list[Path], minimum: int, trusted: set[str]) -> int:
    """Print one decision per task and code hash.

    Exit 1 if any task has no quorum or no receipt is valid, so a file of forgeries never passes.
    """
    rows, dropped = tally_with_dropped(paths, minimum, trusted)
    for task_id, chash, decision, yes, no in rows:
        print(f"{task_id}  code={chash[:12]}  {decision}  ({yes} certified, {no} rejected, min {minimum})")
    if dropped:
        print(f"dropped {dropped} receipt(s) that are unsigned, forged or from an untrusted key")
    if not rows:
        print("no valid receipts, no decision")
        return 1
    return 1 if any(row[2] == "NO_QUORUM" for row in rows) else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="sentinel", description="Cortensor Sentinel keygen, batch, verify and quorum")
    sub = parser.add_subparsers(dest="command", required=True)
    keygen = sub.add_parser("keygen", help="make an ed25519 key pair: PATH (private, mode 0600) and PATH.pub (public)")
    keygen.add_argument("path", type=Path)
    batch = sub.add_parser("batch", help="verify every task in a JSONL file and write signed receipts")
    batch.add_argument("tasks", type=Path)
    batch.add_argument("--out", type=Path, required=True)
    batch.add_argument("--key", type=Path, required=True, help="the validator's private key file from keygen")
    trusted_help = "file of trusted validator public keys, one hex key per line"
    verify = sub.add_parser("verify", help="check every receipt against trusted keys, exit 1 if any fails")
    verify.add_argument("receipts", type=Path)
    verify.add_argument("--trusted", type=Path, required=True, help=trusted_help)
    quorum = sub.add_parser("quorum", help="combine receipts from several validators")
    quorum.add_argument("receipts", type=Path, nargs="+")
    quorum.add_argument("--trusted", type=Path, required=True, help=trusted_help)
    quorum.add_argument("--min", type=int, default=2, dest="minimum", help="validators that must agree (default 2)")
    args = parser.parse_args(argv)
    if args.command == "quorum" and args.minimum < 1:
        parser.error("--min must be at least 1")
    if args.command == "keygen":
        try:
            print(generate_key(args.path))
        except FileExistsError:
            print(f"{args.path} already exists, not overwriting it", file=sys.stderr)
            return 1
        return 0
    if args.command == "batch":
        try:
            return run_batch(args.tasks, args.out, args.key)
        except OSError as err:
            print(f"cannot use {err.filename}: {err.strerror}, no receipts written", file=sys.stderr)
            return 1
    try:
        if args.command == "verify":
            return run_verify(args.receipts, load_trusted(args.trusted))
        return run_quorum(args.receipts, args.minimum, load_trusted(args.trusted))
    except OSError as err:
        print(f"cannot read {err.filename}: {err.strerror}, nothing verified", file=sys.stderr)
        return 1
