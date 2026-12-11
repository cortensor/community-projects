"""Writer and offline reader for the signed evidence bundle folder."""
from __future__ import annotations

import base64
import gzip
import io
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from hallmarked.canon import canonical_json, sha256_file, sha256_hex
from hallmarked.ledger import Ledger
from hallmarked.models import Review, ReviewCheck
from hallmarked.signing import public_from_private, sign
from hallmarked.snapshot import (SnapshotSource, apply_check, is_safe_path, normalized_bytes,
                                 patch_touched_paths)

_WORKER_RE = re.compile(r"[A-Za-z0-9_-]+")
_VERDICT_NAME_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")  # roster ids may start with _ or -
_OWNED_PREFIXES = ("snapshot/", "reviews/", "checks/", "verdicts/")
_RESERVED = frozenset({"job.json", "ledger.jsonl", "manifest.json"})


class BundleWriter:
    def __init__(self, root: Path, job: dict):
        if "checks_version" not in job:
            raise ValueError("job must include 'checks_version'")
        self.root = Path(root)
        self.root.mkdir(parents=True)  # FileExistsError if it exists
        self._closed = False
        self._written: set[str] = set()
        self._sealed: set[tuple[str, int]] = set()
        self._checked: set[tuple[str, int]] = set()
        self._snapshot_added = False
        self._ledger = Ledger(self.root / "ledger.jsonl")
        self._write("job.json", canonical_json(job), "job_opened")

    # -- internals ---------------------------------------------------------
    def _live(self) -> None:
        if self._closed:
            raise RuntimeError("bundle is closed")

    def _write(self, rel: str, data: bytes, kind: str, ledger_data: dict | None = None) -> str:
        if not is_safe_path(rel) or rel.endswith("/") or rel == "manifest.json":
            raise ValueError(f"unsafe or reserved bundle path: {rel!r}")
        if rel in self._written:
            raise ValueError(f"bundle path already written: {rel}")
        dest = self.root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "xb") as f:
            f.write(data)
        self._written.add(rel)
        digest = sha256_hex(data)
        self._ledger.append(kind, path=rel, sha256=digest, data=ledger_data)
        return digest

    @staticmethod
    def _worker(worker: str, attempt: int) -> None:
        if not isinstance(worker, str) or not _WORKER_RE.fullmatch(worker):
            raise ValueError(f"invalid worker name: {worker!r}")
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 0:
            raise ValueError(f"invalid attempt: {attempt!r}")

    def _store_file(self, src: SnapshotSource, path: str) -> None:
        rel = f"snapshot/files/{path}"
        if rel in self._written or not is_safe_path(path) or path not in src.tree():
            return
        lines = src.read_lines(path)
        if lines is None:
            return
        self._write(rel, normalized_bytes(lines), "snapshot_file")

    # -- public API --------------------------------------------------------
    def add_snapshot(self, src: SnapshotSource) -> None:
        self._live()
        if self._snapshot_added:
            raise ValueError("snapshot already added")
        self._snapshot_added = True
        changed = {p: [[a, b] for a, b in rs] for p, rs in src.changed().items()}
        meta = {"base_sha": src.base_sha, "head_sha": src.head_sha, "changed": changed}
        self._write("snapshot/meta.json", canonical_json(meta), "snapshot_file")
        self._write("snapshot/pr.diff", src.diff.encode("utf-8"), "snapshot_file")
        tree = sorted(p for p in src.tree() if is_safe_path(p))
        self._write("snapshot/tree.txt", normalized_bytes(tree), "snapshot_file")
        idents = sorted(src.identifiers())
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, filename="") as gz:
            gz.write(normalized_bytes(idents))
        self._write("snapshot/identifiers.txt.gz", buf.getvalue(), "snapshot_file")

    def add_snapshot_json(self, name: str, obj: Any) -> None:
        """An extra snapshot record snapshot/<name> (issue triage: triage.json), after add_snapshot;
        `name` is a plain .json file name other than meta.json."""
        self._live()
        if not self._snapshot_added:
            raise ValueError("add_snapshot must come first")
        if (not isinstance(name, str) or not name.endswith(".json") or name == "meta.json"
                or not is_safe_path(name) or "/" in name):
            raise ValueError(f"invalid snapshot record name: {name!r}")
        self._write(f"snapshot/{name}", canonical_json(obj), "snapshot_file")

    def seal_review(self, worker: str, attempt: int, raw_text: str) -> str:
        self._live()
        self._worker(worker, attempt)
        digest = self._write(f"reviews/{worker}.attempt{attempt}.json", raw_text.encode("utf-8"), "review_sealed")
        self._sealed.add((worker, attempt))
        return digest

    def seal_verdict(self, name: str, text: str) -> str:
        """Seal a judge's extracted verdict text as verdicts/<name>.json, before it is parsed."""
        self._live()
        if (not isinstance(name, str) or not _VERDICT_NAME_RE.fullmatch(name) or ".." in name
                or len(name) > 200):
            raise ValueError(f"invalid verdict name: {name!r}")
        return self._write(f"verdicts/{name}.json", text.encode("utf-8"), "verdict_sealed")

    def add_check(self, worker: str, attempt: int, check: ReviewCheck,
                  review: Review | None, src: SnapshotSource) -> None:
        self._live()
        self._worker(worker, attempt)
        if (worker, attempt) not in self._sealed:
            raise ValueError(f"no sealed review for {worker} attempt {attempt}")
        if (worker, attempt) in self._checked:
            raise ValueError(f"check already recorded for {worker} attempt {attempt}")
        if review is None and check.schema_valid:
            raise ValueError("a schema-valid check needs its parsed review")
        if review is not None:
            for f in review.findings:
                self._store_file(src, f.file)
                if f.suggested_patch:
                    for p in patch_touched_paths(f.suggested_patch):
                        self._store_file(src, p)
        self._write(f"checks/{worker}.attempt{attempt}.json",
                    canonical_json(check.model_dump(mode="json")), "check_recorded")
        self._checked.add((worker, attempt))

    def add_json(self, relpath: str, obj: Any, kind: str) -> None:
        self._live()
        self._check_record_path(relpath)
        self._write(relpath, canonical_json(obj), "record_added", {"kind": kind})

    def add_text(self, relpath: str, text: str, kind: str) -> None:
        """A UTF-8 text record; same path rules as add_json."""
        self._live()
        self._check_record_path(relpath)
        self._write(relpath, text.encode("utf-8"), "record_added", {"kind": kind})

    @staticmethod
    def _check_record_path(relpath: str) -> None:
        if not isinstance(relpath, str):
            raise ValueError(f"bundle path is not a string: {relpath!r}")
        if relpath in _RESERVED:
            raise ValueError(f"reserved bundle path: {relpath}")
        if (not relpath or PurePosixPath(relpath).as_posix() != relpath
                or any(seg in ("", ".", "..") for seg in relpath.split("/"))
                or relpath.startswith("/") or "\\" in relpath or "\x00" in relpath):
            raise ValueError(f"bundle path is not normalised: {relpath!r}")
        if relpath.startswith(_OWNED_PREFIXES):
            raise ValueError(f"bundle path is reserved for built-in records: {relpath}")

    def close(self, private_raw: bytes | None = None) -> str:
        self._live()
        files = {p.relative_to(self.root).as_posix(): sha256_file(p)
                 for p in sorted(self.root.rglob("*")) if p.is_file()}
        files.pop("manifest.json", None)
        ledger_head = self._ledger.head
        root_hash = sha256_hex(canonical_json({"files": files, "ledger_head": ledger_head}))
        signature = public_key = None
        if private_raw is not None:
            signature = base64.b64encode(sign(private_raw, root_hash.encode("utf-8"))).decode("ascii")
            public_key = base64.b64encode(public_from_private(private_raw)).decode("ascii")
        manifest = {"files": files, "ledger_head": ledger_head, "root_hash": root_hash,
                    "signature": signature, "public_key": public_key}
        with open(self.root / "manifest.json", "xb") as f:
            f.write(canonical_json(manifest))
        self._closed = True
        return root_hash


class BundleSnapshot:
    """SnapshotSource backed by a bundle folder (offline, no git repository)."""

    def __init__(self, root: Path):
        self.root = Path(root)
        snap = self.root / "snapshot"
        meta = json.loads((snap / "meta.json").read_bytes().decode("utf-8"))
        self.base_sha: str = meta["base_sha"]
        self.head_sha: str = meta["head_sha"]
        self._changed = {p: [(int(a), int(b)) for a, b in rs] for p, rs in meta["changed"].items()}
        self.diff: str = (snap / "pr.diff").read_bytes().decode("utf-8")
        self._tree = frozenset(self._lines(snap / "tree.txt"))
        self._idents = frozenset(self._lines_gz(snap / "identifiers.txt.gz"))

    @staticmethod
    def _lines(path: Path) -> list[str]:
        return [x for x in path.read_bytes().decode("utf-8").split("\n") if x]

    @staticmethod
    def _lines_gz(path: Path) -> list[str]:
        return [x for x in gzip.decompress(path.read_bytes()).decode("utf-8").split("\n") if x]

    def tree(self) -> frozenset[str]:
        return self._tree

    def identifiers(self) -> frozenset[str]:
        return self._idents

    def changed(self) -> dict[str, list[tuple[int, int]]]:
        return {p: list(rs) for p, rs in self._changed.items()}

    def _stored(self, path: str) -> Path | None:
        """The stored file for a path, only if it really lives under <root>/snapshot/files."""
        if not is_safe_path(path):
            return None
        base = self.root / "snapshot" / "files"
        try:
            if base.resolve() != self.root.resolve() / "snapshot" / "files":
                return None
            f = base / path
            if f.is_symlink() or not f.is_file() or base.resolve() not in f.resolve().parents:
                return None
        except (OSError, RuntimeError):
            return None
        return f

    def read_lines(self, path: str) -> list[str] | None:
        if not is_safe_path(path) or path not in self._tree:
            return None
        f = self._stored(path)
        if f is None:
            raise LookupError(f"{path} is in the tree but its text was not stored in the bundle")
        return f.read_bytes().decode("utf-8").splitlines()

    def patch_applies(self, patch: str) -> bool:
        try:
            files: dict[str, bytes] = {}
            for p in patch_touched_paths(patch):
                f = self._stored(p) if p in self._tree else None
                if f is not None:
                    files[p] = f.read_bytes()
            return apply_check(files, patch)
        except (OSError, ValueError):
            return False
