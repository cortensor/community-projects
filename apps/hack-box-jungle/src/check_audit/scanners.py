"""Run each tool and turn its output into findings. No AI here."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import secrets as rnd
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .models import Finding
from .shell import run_capped

log = logging.getLogger(__name__)
RULES = Path(__file__).parent / "rules"
TIMEOUT = 180
NOT_BUILT = "The tools are not ready on this computer. Run docker/build.sh and start Docker."
Runner = Callable[[list[str], Path, bool], "subprocess.CompletedProcess[str]"]


class ScanError(RuntimeError):
    """The tool did not finish, so the check has no answer."""


def run_local(
    command: list[str], project: Path, network: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run a tool that only reads files, without passing on our own secrets."""

    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/nonexistent"}
    try:
        return run_capped(command, cwd=project, env=env, timeout=TIMEOUT)
    except FileNotFoundError as exc:
        raise ScanError(f"{command[0]} is not installed.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ScanError(f"{command[0]} ran out of time.") from exc


_STORE = "jungle-store"
_STORE_LOCK = threading.Lock()


def store_network() -> list[str]:
    """Docker options for a container that has to download: it reaches a short list of places only.

    It sits in a network with no way out, next to a small proxy that knows the list (rules/store.py).
    """

    def docker(*args: str) -> subprocess.CompletedProcess[str]:
        try:
            return run_capped(["docker", *args], timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise ScanError("The container for running projects is not ready.") from exc

    with _STORE_LOCK:
        if docker("container", "inspect", "-f", "{{.State.Running}}", _STORE).stdout.strip() != "true":
            docker("rm", "-f", _STORE)
            docker("network", "create", "--internal", _STORE)
            docker(
                "create", "--name", _STORE, "--read-only", "--cap-drop", "ALL", "--user", "65534:65534",
                "--security-opt", "no-new-privileges", "--memory", "128m", "--pids-limit", "256",
                "-v", f"{RULES / 'store.py'}:/store.py:ro", "check-runner:0.1.0", "python", "/store.py",
            )
            docker("network", "connect", _STORE, _STORE)
            if docker("start", _STORE).returncode != 0:
                raise ScanError("The container for running projects is not ready.")
    door = f"http://{_STORE}:3128"
    return ["--network", _STORE, "-e", f"HTTPS_PROXY={door}", "-e", f"HTTP_PROXY={door}", "-e", f"https_proxy={door}"]


_ONLY_ONE: list[int] = []  # the open lock file, kept for as long as this process lives


def clean_leftovers() -> None:
    """Remove what a stopped server left behind. Call it only before the line starts."""

    # Two programs can share this computer (check-web and check-kitchen). The second one must not
    # delete the project that the first one is working on, so only the first one cleans.
    # The lock is in a folder that only this user can write, when the system has one. It is opened
    # without following links and without emptying it, so nobody can aim it at another file.
    place = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "jungle.lock"
    try:
        lock = os.open(place, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError:
        log.warning("The lock %s cannot be used, so nothing old is removed.", place)
        return
    try:
        if os.fstat(lock).st_uid != os.getuid():
            raise OSError("the lock belongs to somebody else")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(lock)
        log.warning("Another Hack Box Jungle is running here, so nothing old is removed.")
        return
    _ONLY_ONE.append(lock)
    run_capped(["docker", "rm", "-f", _STORE], timeout=60)  # so a new list of places is used
    # A computer that loses power does not delete the copies of the code it was working on.
    for folder in Path(tempfile.gettempdir()).glob("jungle-*"):
        if re.fullmatch(r"jungle-(look-|npm-)?[a-z0-9_]{8}", folder.name) and not folder.is_symlink() and folder.owner() == Path.home().owner():
            shutil.rmtree(folder, ignore_errors=True)

    for kind, flag in (("container", "-aq"), ("volume", "-q")):
        words = ["ps", flag] if kind == "container" else ["volume", "ls", flag]
        for start in ("scan-", "jungle-"):
            names = run_capped(["docker", *words, "--filter", f"name=^{start}[0-9a-f]{{12}}"], timeout=60).stdout.split()
            if names:
                run_capped(["docker", kind, "rm", "-f", *names], timeout=120)


def run_docker(
    command: list[str], project: Path, network: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run a tool in a throwaway container: read-only, small limits, and no network by default."""

    mapped = [part.replace(str(RULES), "/rules") for part in command]
    name = f"scan-{rnd.token_hex(6)}"
    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/nonexistent"}
    try:
        done = run_capped([
            "docker", "run", "--rm", "--name", name, "--log-driver", "none",
            *(store_network() if network else ["--network", "none"]), "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", "256", "--memory", "1200m", "--memory-swap", "1200m", "--cpus", "2",
            "--tmpfs", "/tmp:size=256m", "--user", "65534:65534",
            "-v", f"{project.resolve()}:/project:ro", "-v", f"{RULES}:/rules:ro",
            "-w", "/project", "check-tools:0.2.0", *mapped,
        ], cwd=project, env=env, timeout=TIMEOUT)
    except FileNotFoundError as exc:
        raise ScanError("Docker is not installed.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ScanError(f"{command[0]} ran out of time.") from exc  # the name of the tool, not "docker"
    finally:
        # Killing the command does not stop the container.
        try:
            run_capped(["docker", "rm", "-f", name], timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass  # the error above already says why
    if done.returncode == 125:  # Docker itself could not start it: no image, or the daemon is off
        raise ScanError(NOT_BUILT)
    return done


def read_json(text: str, tool: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ScanError(f"{tool} returned something unreadable.") from exc


def clean_path(path: str) -> str:
    return path.removeprefix("/project/").removeprefix("./")


def scan_secrets(project: Path, run: Runner = run_local) -> tuple[list[Finding], set[str]]:
    """Return the leaks, plus the raw values so they can be masked everywhere."""

    done = run(
        [
            "gitleaks", "dir", ".", "--no-banner", "--exit-code", "0", "-f", "json",
            "-r", "-", "--config", str(RULES / "gitleaks.toml"),
            "--ignore-gitleaks-allow", "--gitleaks-ignore-path", "/nonexistent",
        ],
        project, False,
    )
    if done.returncode != 0:
        raise ScanError(f"Gitleaks stopped with code {done.returncode}.")
    rows = read_json(done.stdout, "Gitleaks") or []
    findings = [
        Finding(
            id=f"gitleaks-{index}", tool="Gitleaks", goal="gitleaks", rule=row["RuleID"],
            title=row["Description"], file=clean_path(row["File"]), line=row["StartLine"],
            tool_severity="high",
        )
        for index, row in enumerate(rows, 1)
    ]
    return findings, {row["Secret"] for row in rows if row.get("Secret")}


def mask(text: str, secrets: set[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[SECRET HIDDEN]")
    return text
