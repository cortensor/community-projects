"""Read-only view of a git repository at a fixed head commit."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_SIMPLE_ESCAPES = {"t": "\t", "n": "\n", "r": "\r", '"': '"', "\\": "\\", "a": "\a",
                   "b": "\b", "f": "\f", "v": "\v"}


def _git_env(**extra: str) -> dict[str, str]:
    """Environment that keeps git's behaviour independent of the user's git configuration."""
    env = dict(os.environ)
    # GIT_NO_LAZY_FETCH: in a partial clone a missing object fails at once instead of being fetched.
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C", GIT_NO_LAZY_FETCH="1", **extra)
    return env


class SnapshotSource(Protocol):
    base_sha: str
    head_sha: str
    diff: str

    def tree(self) -> frozenset[str]: ...
    def read_lines(self, path: str) -> list[str] | None: ...
    def changed(self) -> dict[str, list[tuple[int, int]]]: ...
    def identifiers(self) -> frozenset[str]: ...
    def patch_applies(self, patch: str) -> bool: ...


class GitError(RuntimeError):
    pass


def is_safe_path(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path or "\x00" in path:
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in path):  # tree.txt is newline-delimited
        return False
    return ".." not in path.split("/")


def _unquote(text: str) -> str | None:
    """Undo git's C-style quoting of a path; None if the text is malformed."""
    if not (len(text) >= 2 and text.startswith('"') and text.endswith('"')):
        return text
    body, out, i = text[1:-1], bytearray(), 0
    while i < len(body):
        ch = body[i]
        if ch != "\\":
            out += ch.encode("utf-8")
            i += 1
        elif i + 1 < len(body) and body[i + 1] in _SIMPLE_ESCAPES:
            out += _SIMPLE_ESCAPES[body[i + 1]].encode()
            i += 2
        elif re.fullmatch(r"[0-3][0-7]{2}", body[i + 1:i + 4]):
            out.append(int(body[i + 1:i + 4], 8))
            i += 4
        else:
            return None
    return out.decode("utf-8", errors="replace")


def _new_side_path(line: str) -> str | None:
    """Path from a '+++ ' header line; None for /dev/null or anything without a b/ prefix."""
    raw = line[4:].rstrip("\r\n").rstrip("\t")
    if raw == "/dev/null":
        return None
    path = _unquote(raw)
    if path is None or not path.startswith("b/"):
        return None
    return path[2:] or None


def patch_paths(patch: str) -> list[str]:
    out: list[str] = []
    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = _new_side_path(line)
            if path is not None:
                out.append(path)
    return out


def patch_old_paths(patch: str) -> list[str]:
    """Paths from '--- a/<path>' lines, so deletions also name their file."""
    out = []
    for line in patch.splitlines():
        if line.startswith("--- a/"):
            p = line[6:].rstrip("\t")
            if p:
                out.append(p)
    return out


def patch_touched_paths(patch: str) -> list[str]:
    """New-side and old-side patch paths that are safe, without duplicates."""
    seen: dict[str, None] = {}
    for p in [*patch_paths(patch), *patch_old_paths(patch)]:
        if is_safe_path(p):
            seen[p] = None
    return list(seen)


def normalized_bytes(lines: list[str]) -> bytes:
    """The stored form of a file: lines joined by LF with a final LF; 0 bytes when empty."""
    return ("\n".join(lines) + "\n").encode("utf-8") if lines else b""


def apply_check(files: dict[str, bytes], patch: str) -> bool:
    """Run `git apply --check` for the patch in a temp folder holding exactly `files`.
    Shared by GitSnapshot and BundleSnapshot so both give the same answer. Never raises."""
    try:
        if not all(is_safe_path(p) for p in patch_paths(patch)):
            return False
        with tempfile.TemporaryDirectory() as tmp:
            for rel, data in files.items():
                if not is_safe_path(rel):
                    continue
                dest = Path(tmp) / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            done = subprocess.run(
                ["git", "apply", "--check", "--whitespace=nowarn", "-"],
                input=patch.encode("utf-8", errors="replace"), capture_output=True, cwd=tmp,
                check=False, env=_git_env(GIT_CEILING_DIRECTORIES=str(Path(tmp).parent)),
            )
        return done.returncode == 0
    except (OSError, ValueError):
        return False


def parse_changed(diff: str) -> dict[str, list[tuple[int, int]]]:
    result: dict[str, list[tuple[int, int]]] = {}
    current: str | None = None
    old_left = new_left = 0
    for line in diff.split("\n"):
        if old_left > 0 or new_left > 0:  # inside a hunk body: never a header
            if line.startswith("+"):
                new_left -= 1
            elif line.startswith("-"):
                old_left -= 1
            elif line.startswith("\\"):
                pass
            else:
                old_left -= 1
                new_left -= 1
            continue
        if line.startswith("diff --git "):
            current = None
        elif line.startswith("+++ "):
            current = _new_side_path(line)
        elif line.startswith("@@") and current is not None:
            m = _HUNK_RE.match(line)
            if not m:
                continue
            old_left = int(m.group(2)) if m.group(2) is not None else 1
            start = int(m.group(3))
            count = int(m.group(4)) if m.group(4) is not None else 1
            new_left = count
            if count > 0:
                result.setdefault(current, []).append((start, start + count - 1))
    return result


def _repo_top(repo_dir: Path) -> Path:
    """Folder git checks `safe.directory` against: the nearest ancestor holding `.git`,
    or the folder itself (bare repository). Found without git, because asking git
    would itself fail the ownership check."""
    start = repo_dir.resolve()
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return start


class GitSnapshot:
    def __init__(self, repo_dir: Path, base: str, head: str):
        self.repo_dir = Path(repo_dir)
        # Global config is disabled (see _git_env), so a user's safe.directory entry would be
        # lost; trust exactly the repository the caller named, through protected command-line config.
        self._safe_dir = _repo_top(self.repo_dir).as_posix()
        self.head_sha = self._git("rev-parse", "--verify", f"{head}^{{commit}}").decode().strip()
        base_sha = self._git("rev-parse", "--verify", f"{base}^{{commit}}").decode().strip()
        self.base_sha = self._git("merge-base", base_sha, self.head_sha).decode().strip()
        self.diff = self._git(
            "-c", "diff.noprefix=false", "-c", "core.quotepath=false",
            "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames",
            "--diff-algorithm=myers", "--inter-hunk-context=0",
            "--src-prefix=a/", "--dst-prefix=b/", "-U3", self.base_sha, self.head_sha,
        ).decode("utf-8", errors="replace")
        self._tree: frozenset[str] | None = None
        self._identifiers: frozenset[str] | None = None
        self._changed: dict[str, tuple[tuple[int, int], ...]] | None = None

    def _git(self, *args: str, stdin: bytes | None = None, ok: tuple[int, ...] = (0,),
             cwd: Path | None = None, quiet: bool = False) -> bytes:
        """`quiet`: any stderr output is a failure even with an accepted exit code."""
        argv = ["git", *(["-C", str(self.repo_dir)] if cwd is None else []),
                "-c", f"safe.directory={self._safe_dir}", *args]
        done = subprocess.run(argv, input=stdin, capture_output=True, cwd=cwd, check=False,
                              env=_git_env())
        if done.returncode not in ok or (quiet and done.stderr.strip()):
            err = done.stderr.decode("utf-8", errors="replace").strip()
            raise GitError(f"git {' '.join(args[:3])} failed ({done.returncode}): {err}")
        return done.stdout

    def tree(self) -> frozenset[str]:
        if self._tree is None:
            raw = self._git("ls-tree", "-r", "-z", self.head_sha)
            paths = set()
            for entry in raw.split(b"\x00"):
                meta, tab, name = entry.partition(b"\t")
                parts = meta.split(b" ")
                if not tab or len(parts) != 3 or parts[1] != b"blob":
                    continue  # gitlinks (commit) and anything that is not a blob
                try:
                    paths.add(name.decode("utf-8", errors="strict"))
                except UnicodeDecodeError:
                    continue
            self._tree = frozenset(paths)
        return self._tree

    def read_lines(self, path: str) -> list[str] | None:
        if not is_safe_path(path) or path not in self.tree():
            return None
        try:
            raw = self._git("cat-file", "blob", f"{self.head_sha}:{path}")
        except GitError:  # gitlink (submodule) entry or undecodable name
            return None
        return raw.decode("utf-8", errors="replace").splitlines()

    def changed(self) -> dict[str, list[tuple[int, int]]]:
        if self._changed is None:
            self._changed = {k: tuple(v) for k, v in parse_changed(self.diff).items()}
        return {k: list(v) for k, v in self._changed.items()}  # fresh copy: callers cannot mutate the cache

    def identifiers(self) -> frozenset[str]:
        if self._identifiers is None:
            # exit 1 means "no match" but also "unable to read" a blob, which only stderr tells apart
            raw = self._git("grep", "-ohIE", IDENT_RE.pattern, self.head_sha, ok=(0, 1), quiet=True)
            self._identifiers = frozenset(raw.decode("utf-8", errors="replace").split())
        return self._identifiers

    def patch_applies(self, patch: str) -> bool:
        try:
            files: dict[str, bytes] = {}
            for p in patch_touched_paths(patch):
                lines = self.read_lines(p) if p in self.tree() else None
                if lines is not None:
                    files[p] = normalized_bytes(lines)
            return apply_check(files, patch)
        except (GitError, OSError, ValueError):
            return False
