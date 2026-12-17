"""Bring an untrusted project onto disk without running or trusting any of it."""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .shell import run_capped

MAX_FILES = 5_000
MAX_BYTES = 100 * 1024 * 1024
CLONE_TIMEOUT = 240
LOOK_TIMEOUT = 60
# The owner and the project, and nothing else: no other site, no bare name, no page inside a repo.
REPO_URL = re.compile(
    r"https://github\.com/[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/(?!\.{1,2}/?$)[A-Za-z0-9._-]{1,100}?(\.git)?/?"
)


_TOO_LARGE = f"Too large: the limit is {MAX_FILES} files and 100 MB."


class IntakeError(ValueError):
    """The project was refused; the message is safe to show to the user."""


def fetch(source: str, dest: Path, token: str = "") -> Path:
    """Clone a public GitHub repo into ``dest``. Folders are for the terminal only."""

    dest.mkdir(parents=True, exist_ok=False)
    if source.startswith("https://"):
        _clone(source, dest, token=token)
    elif Path(source).is_dir():
        _copy(Path(source), dest)
    else:
        raise IntakeError("That is not a GitHub link, and not a folder on this computer.")
    _drop_links(dest)
    _drop_overrides(dest)
    _enforce_limits(dest)
    return dest


def _git(*args: str, home: Path, timeout: int = CLONE_TIMEOUT, token: str = "") -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_LFS_SKIP_SMUDGE": "1",
    }
    if token:
        # In the environment, so it is not in the list of processes, and git does not write it on disk.
        login = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env |= {
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {login}",
        }
    command = [
        "git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.allow=never",
        "-c", "protocol.https.allow=always", "-c", "core.quotePath=false", *args,
    ]
    try:
        return run_capped(["prlimit", f"--fsize={MAX_BYTES}", *command], env=env, timeout=timeout, limit=20_000_000)
    except subprocess.TimeoutExpired as exc:
        raise IntakeError("The repo took too long to download.") from exc


def _clone(url: str, dest: Path, *extra: str, timeout: int = CLONE_TIMEOUT, token: str = "") -> None:
    if not REPO_URL.fullmatch(url):
        raise IntakeError("Paste a public link like https://github.com/owner/project.")
    done = _git(
        "clone", "--quiet", "--no-checkout", "--depth", "1", "--no-tags", "--single-branch", *extra, "--", url, str(dest),
        home=dest, timeout=timeout, token=token,
    )
    if done.returncode != 0:
        if re.search(r"index-pack|[Ff]ile too large", done.stderr):
            raise IntakeError(_TOO_LARGE)
        raise IntakeError("Could not download that repo. Is it public?")
    if not extra:
        # Count before anything is unpacked: a small download can hold huge files.
        if _git("-C", str(dest), "rev-parse", "--verify", "--quiet", "HEAD", home=dest).returncode != 0:
            raise IntakeError("That repo is empty.")
        listed = _git("-C", str(dest), "ls-tree", "-r", "-l", "-z", "HEAD", home=dest)
        if listed.returncode != 0:
            raise IntakeError(_TOO_LARGE)
        rows = [row for row in listed.stdout.split("\0") if row]
        sizes = [row.split("\t")[0].split()[-1] for row in rows]
        if len(rows) > MAX_FILES or sum(int(size) for size in sizes if size.isdigit()) > MAX_BYTES:
            raise IntakeError(_TOO_LARGE)
        if rows and _git("-C", str(dest), "checkout", "--quiet", "HEAD", "--", ".", home=dest).returncode != 0:
            raise IntakeError("Could not download that repo. Is it public?")
        shutil.rmtree(dest / ".git", ignore_errors=True)


def peek(url: str) -> list[str]:
    """The names of the files of a repo, without downloading what is inside them."""

    with tempfile.TemporaryDirectory(prefix="jungle-look-") as folder:
        dest = Path(folder) / "project"
        dest.mkdir()
        _clone(url, dest, "--filter=blob:none", timeout=LOOK_TIMEOUT)
        names = _git("-C", str(dest), "ls-tree", "-r", "--name-only", "HEAD", home=dest, timeout=LOOK_TIMEOUT).stdout
    return names.splitlines()[:20_000]


def _copy(source: Path, dest: Path) -> None:
    shutil.copytree(
        source, dest, dirs_exist_ok=True, symlinks=True,
        ignore=shutil.ignore_patterns(".git", ".venv", "node_modules", "__pycache__"),
    )


def _drop_links(root: Path) -> None:
    for folder, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(folder, name)
            if path.is_symlink():
                path.unlink()


# Files that tell a tool to look away. A repo must not choose what we find in it.
_OVERRIDES = {
    ".gitleaksignore", ".gitleaks.toml", ".trivyignore", ".trivyignore.yaml", "trivy.yaml",
    "trivy-secret.yaml", ".bandit", ".semgrepignore", ".hadolint.yaml", ".hadolint.yml",
    ".shellcheckrc", "osv-scanner.toml", "zizmor.yml", "zizmor.yaml",
}


def _drop_overrides(root: Path) -> None:
    for folder, _, files in os.walk(root, followlinks=False):
        for name in _OVERRIDES & set(files):
            Path(folder, name).unlink()


def _enforce_limits(root: Path) -> None:
    count = size = 0
    for folder, _, files in os.walk(root, followlinks=False):
        for name in files:
            count += 1
            size += Path(folder, name).lstat().st_size
            if count > MAX_FILES or size > MAX_BYTES:
                raise IntakeError(_TOO_LARGE)
