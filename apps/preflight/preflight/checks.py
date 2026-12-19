"""Deterministic, read-only repository inspection used by the Preflight agent.

Everything in this module is plain Python with no model calls. The agent tools
wrap these functions, and the unit tests exercise them directly.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".openminion",
    ".preflight",
    "dist",
    "build",
}
TEXT_SUFFIXES = {
    ".md",
    ".txt",
    ".rst",
    ".py",
    ".toml",
    ".cfg",
    ".ini",
    ".yml",
    ".yaml",
    ".json",
    ".js",
    ".ts",
    ".sh",
    ".html",
    ".css",
}
MAX_SCANNED_FILES = 400
MAX_SCANNED_BYTES = 200_000
MAX_READ_CHARS = 12_000

VIDEO_HOSTS = ("youtube.com", "youtu.be", "vimeo.com", "loom.com", "streamable.com")
VIDEO_FILE_SUFFIXES = (".mp4", ".webm", ".mov")

# High-signal secret shapes only. Placeholders such as "your-api-key-here" are
# ignored so the scanner stays useful on template files.
SECRET_PATTERNS = [
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    (
        "assigned_secret",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|access[_-]?token|auth[_-]?token|password)\b"
            r"\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}[\"']"
        ),
    ),
]
PLACEHOLDER_HINTS = (
    "your",
    "example",
    "placeholder",
    "changeme",
    "change-me",
    "dummy",
    "sample",
    "xxxx",
    "redacted",
)
OPENMINION_PIN = re.compile(r"(?i)openminion\s*(?:==|>=|<=|~=|>|<)\s*v?([0-9]+\.[0-9]+\.[0-9]+)")
OPENMINION_IMPORT = re.compile(r"(?m)^\s*(?:from\s+openminion\b|import\s+openminion\b)")
OPENMINION_TOOL = re.compile(r"@(?:openminion\.)?tool\s*\(")


@dataclass
class SecretHit:
    file: str
    line: int
    pattern: str
    sample: str


@dataclass
class RepoFacts:
    root: str
    file_count: int
    files: list[str] = field(default_factory=list)
    directories: list[str] = field(default_factory=list)
    readme: dict = field(default_factory=dict)
    license: dict = field(default_factory=dict)
    gitignore: dict = field(default_factory=dict)
    notes: dict = field(default_factory=dict)
    tests: dict = field(default_factory=dict)
    examples: dict = field(default_factory=dict)
    requirements: dict = field(default_factory=dict)
    openminion: dict = field(default_factory=dict)
    demo_links: list[dict] = field(default_factory=list)
    video_files: list[str] = field(default_factory=list)
    secret_hits: list[dict] = field(default_factory=list)
    git: dict = field(default_factory=dict)
    scan_limited: bool = False

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


def resolve_inside(root: Path, rel_path: str) -> Path | None:
    """Resolve ``rel_path`` under ``root`` or return None if it escapes."""
    if not rel_path or "\x00" in rel_path:
        return None
    candidate = (root / rel_path).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    if not candidate.exists() or not candidate.is_file():
        return None
    return candidate


def _looks_textual(path: Path) -> bool:
    if path.suffix.lower() in TEXT_SUFFIXES:
        return True
    return path.name in {"LICENSE", "LICENCE", "Dockerfile", "Makefile"}


def _iter_files(root: Path):
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(current) / name


def _scan_secrets(root: Path, rel: str, path: Path) -> list[SecretHit]:
    hits: list[SecretHit] = []
    try:
        if path.stat().st_size > MAX_SCANNED_BYTES or not _looks_textual(path):
            return hits
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return hits
    for lineno, line in enumerate(text.splitlines(), start=1):
        lowered = line.lower()
        if any(hint in lowered for hint in PLACEHOLDER_HINTS):
            continue
        for name, pattern in SECRET_PATTERNS:
            match = pattern.search(line)
            if match:
                token = match.group(0)
                sample = token[:6] + "..." if len(token) > 9 else token
                hits.append(SecretHit(rel, lineno, name, sample))
                break
    return hits


def _read_head(path: Path, limit: int = 6000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _find_first(root: Path, names: tuple[str, ...]) -> Path | None:
    for name in names:
        candidate = root / name
        if candidate.is_file():
            return candidate
    return None


def _note_file(root: Path, patterns: tuple[str, ...]) -> Path | None:
    for path in root.glob("*"):
        if path.is_file() and any(p in path.name.lower() for p in patterns):
            return path
    docs = root / "docs"
    if docs.is_dir():
        for path in docs.glob("*"):
            if path.is_file() and any(p in path.name.lower() for p in patterns):
                return path
    return None


def collect_repo_facts(path: str) -> RepoFacts:
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")

    facts = RepoFacts(root=str(root), file_count=0)
    for file_path in _iter_files(root):
        rel = file_path.relative_to(root).as_posix()
        facts.file_count += 1
        if len(facts.files) < 300:
            facts.files.append(rel)
        for hit in _scan_secrets(root, rel, file_path):
            if len(facts.secret_hits) < 40:
                facts.secret_hits.append(asdict(hit))
        if file_path.suffix.lower() in VIDEO_FILE_SUFFIXES:
            facts.video_files.append(rel)
        if file_path.suffix.lower() in {".md", ".txt"} and file_path.stat().st_size <= 2_000_000:
            text = _read_head(file_path, 200_000)
            for match in re.finditer(r"https?://[^\s)>\]]+", text):
                url = match.group(0).rstrip(".,;")
                if any(host in url for host in VIDEO_HOSTS):
                    if len(facts.demo_links) < 20:
                        facts.demo_links.append({"file": rel, "url": url[:200]})
        if facts.file_count >= MAX_SCANNED_FILES:
            facts.scan_limited = True
            break

    for current, dirnames, _ in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        rel_dir = Path(current).relative_to(root).as_posix()
        if rel_dir != ".":
            facts.directories.append(rel_dir)
        if len(facts.directories) > 60:
            break

    readme = _find_first(root, ("README.md", "README.rst", "README.txt", "readme.md"))
    if readme is not None:
        text = _read_head(readme, 60_000)
        headings = re.findall(r"(?m)^#{1,4}\s+(.+?)\s*$", text)
        facts.readme = {
            "path": readme.name,
            "chars": len(text),
            "headings": headings[:25],
            "mentions_install": bool(re.search(r"(?i)\b(install|pip install|uv add|setup)\b", text)),
            "mentions_run": bool(re.search(r"(?i)\b(run|usage|python -m|python )\b", text)),
            "mentions_openminion": "openminion" in text.lower(),
            "head": text[:1200],
        }

    license_path = _find_first(root, ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"))
    if license_path is not None:
        text = _read_head(license_path, 4000)
        facts.license = {
            "path": license_path.name,
            "kind": "MIT" if "MIT License" in text else ("Apache-2.0" if "Apache License" in text else "other"),
        }

    gitignore = root / ".gitignore"
    if gitignore.is_file():
        text = _read_head(gitignore, 8000)
        facts.gitignore = {
            "path": ".gitignore",
            "lines": [ln.strip() for ln in text.splitlines() if ln.strip()][:40],
            "ignores_env": any(ln.strip() in {".env", "*.env", ".env*"} or ln.strip().startswith(".env") for ln in text.splitlines()),
        }

    blocks = _note_file(root, ("building_blocks", "building-blocks", "blocks_tested", "blocks-tested"))
    if blocks is not None:
        text = _read_head(blocks, 60_000)
        facts.notes["building_blocks_tested"] = {
            "path": blocks.relative_to(root).as_posix(),
            "chars": len(text),
            "mentions_bug_or_rough": bool(re.search(r"(?i)\b(bug|broke|rough|issue|failed|error)\b", text)),
        }
    learned = _note_file(root, ("what_we_learned", "what-we-learned", "lessons", "feedback"))
    if learned is not None:
        text = _read_head(learned, 60_000)
        facts.notes["what_we_learned"] = {
            "path": learned.relative_to(root).as_posix(),
            "chars": len(text),
            "has_actionable_language": bool(re.search(r"(?i)\b(should|recommend|add|fix|suggest|action)\b", text)),
        }

    test_files = [f for f in facts.files if f.startswith(("tests/", "test/")) or Path(f).name.startswith("test_")]
    facts.tests = {"count": len(test_files), "files": test_files[:20]}

    example_files = [
        f
        for f in facts.files
        if f.startswith(("examples/", "example/", "samples/"))
        or Path(f).name in {"main.py", "app.py", "agent.py", "cli.py"}
        or Path(f).name.startswith("run_")
    ]
    facts.examples = {"count": len(example_files), "files": example_files[:25]}

    req_path = _find_first(root, ("requirements.txt", "pyproject.toml"))
    if req_path is not None:
        text = _read_head(req_path, 40_000)
        pins = OPENMINION_PIN.findall(text)
        facts.requirements = {"path": req_path.name, "openminion_pins": sorted(set(pins))}
    else:
        text = ""
        pins = []

    imports = 0
    tool_decorators = 0
    for rel in facts.files:
        if not rel.endswith(".py"):
            continue
        candidate = root / rel
        try:
            if candidate.stat().st_size > MAX_SCANNED_BYTES:
                continue
            code = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if OPENMINION_IMPORT.search(code):
            imports += 1
            tool_decorators += len(OPENMINION_TOOL.findall(code))
    facts.openminion = {
        "pins": sorted(set(pins)),
        "python_files_importing_openminion": imports,
        "tool_decorators_found": tool_decorators,
        "uses_0_1_line": any(p.startswith("0.1.") for p in pins) or imports > 0,
    }

    git_config = root / ".git" / "config"
    if git_config.is_file():
        text = _read_head(git_config, 8000)
        remote = re.search(r"url\s*=\s*(\S+)", text)
        facts.git = {"has_git": True, "remote": remote.group(1) if remote else ""}
    else:
        facts.git = {"has_git": False, "remote": ""}

    if len(facts.files) >= 300:
        facts.files = facts.files[:300]
    return facts


def read_repo_file(path: str, rel_path: str, max_chars: int = 4000) -> str:
    root = Path(path).expanduser().resolve()
    target = resolve_inside(root, rel_path)
    if target is None:
        raise ValueError(f"file not found inside repository: {rel_path}")
    if target.stat().st_size > 1_000_000:
        raise ValueError("file too large to read (limit 1 MB)")
    data = target.read_bytes()
    if b"\x00" in data[:2048]:
        raise ValueError("binary file is not readable as text")
    limit = max(200, min(int(max_chars), MAX_READ_CHARS))
    text = data.decode("utf-8", errors="replace")
    return text[:limit] + ("" if len(text) <= limit else "\n...[truncated]")
