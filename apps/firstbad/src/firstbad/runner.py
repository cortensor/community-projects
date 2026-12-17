"""Run a test file against one release and return its verdict, with a cache."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from .envs import EnvManager, InstallError, cache_root
from .pypi import Release
from .verdict import Status, Verdict, classify

# The only variables a test inherits. Everything else, API keys included, stays out.
_PASS_ENV = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "OS",
    "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "COMMONPROGRAMFILES",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "TEMP", "TMP", "TMPDIR",
    "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "TZ", "LD_LIBRARY_PATH",
}  # fmt: skip
_ENV_RULES = "isolated-env-1"  # part of the cache key: change it when the rules change


def isolated_env(work: Path) -> dict[str, str]:
    """The environment for one test run: no secrets, and an empty home folder."""
    home = work / "home"
    local, roaming = home / "AppData" / "Local", home / "AppData" / "Roaming"
    for folder in (local, roaming):
        folder.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k.upper() in _PASS_ENV}
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        LOCALAPPDATA=str(local),
        APPDATA=str(roaming),
    )
    return env


def test_key(
    test_source: str,
    symptom: str | None,
    extra: list[str],
    python: str,
    env: dict[str, str] | None = None,
) -> str:
    material = [test_source, symptom or "", sorted(extra), python, _ENV_RULES]
    if env:  # only when set, so existing cache entries keep their keys
        material.append(sorted(env.items()))
    return hashlib.sha256(json.dumps(material).encode()).hexdigest()[:16]


def env_from_args(items: list[str], source: dict[str, str] | None = None) -> dict[str, str]:
    """`NAME` takes NAME from your shell; `NAME=VALUE` sets it. Raises ValueError if unset."""
    source = os.environ if source is None else source
    env: dict[str, str] = {}
    for item in items:
        name, sep, value = item.partition("=")
        name = name.strip()
        if not name:
            raise ValueError(f"--env {item!r}: no variable name")
        if not sep:
            if name not in source:
                raise ValueError(f"--env {name}: not set in this shell")
            value = source[name]
        env[name] = value
    return env


class VerdictCache:
    """Verdicts per (package, test, release), so a rerun doesn't reinstall."""

    def __init__(self, package: str, key: str, root: Path | None = None) -> None:
        folder = (root or cache_root()) / "verdicts" / package.replace("/", "_")
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"{key}.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, version: str) -> Verdict | None:
        raw = self.data.get(version)
        if not raw:
            return None
        verdict = Verdict.from_dict(raw)
        verdict.cached = True
        return verdict

    def put(self, verdict: Verdict) -> None:
        stored = verdict.to_dict()
        stored["cached"] = False
        self.data[verdict.version] = stored
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        tmp.replace(self.path)


class TestRunner:
    __test__ = False  # not a pytest test class

    """Installs a release, runs the test in it, and classifies the result."""

    def __init__(
        self,
        package: str,
        test_file: Path,
        *,
        symptom: str | None = None,
        extra_requirements: list[str] | None = None,
        timeout: float = 180,
        env: dict[str, str] | None = None,
        use_cache: bool = True,
        envs: EnvManager | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        self.package = package
        self.test_file = Path(test_file).resolve()
        self.source = self.test_file.read_text(encoding="utf-8")
        self.symptom = symptom
        self.timeout = timeout
        self.extra_env = dict(env or {})
        self.envs = envs or EnvManager(
            package, extra_requirements=extra_requirements, root=cache_dir
        )
        key = test_key(self.source, symptom, self.envs.extra, self.envs.python, self.extra_env)
        self.cache = VerdictCache(package, key, cache_dir) if use_cache else None
        self.runs = 0

    def __call__(self, release: Release) -> Verdict:
        return self.check(release)

    def check(self, release: Release) -> Verdict:
        if self.cache:
            hit = self.cache.get(release.version)
            if hit:
                return hit
        verdict = self._check(release)
        if self.cache and not _is_transient(verdict):
            self.cache.put(verdict)
        return verdict

    def _check(self, release: Release) -> Verdict:
        started = time.monotonic()
        if not release.python_ok():
            here = ".".join(map(str, sys.version_info[:3]))
            return Verdict(
                release.version,
                Status.CANT_RUN,
                f"needs Python {release.requires_python}, this is {here}",
            )
        try:
            python = self.envs.ensure(release.version)
        except InstallError as exc:
            return Verdict(
                release.version,
                Status.CANT_RUN,
                f"install failed: {exc}",
                time.monotonic() - started,
            )
        self.runs += 1
        with tempfile.TemporaryDirectory(prefix="firstbad-", ignore_cleanup_errors=True) as work:
            env = isolated_env(Path(work))
            env.update(self.extra_env)
            env.update(
                {
                    "FIRSTBAD_PACKAGE": self.package,
                    "FIRSTBAD_VERSION": release.version,
                    "FIRSTBAD_WORKDIR": work,
                    "PYTHONIOENCODING": "utf-8",
                }
            )
            try:
                proc = subprocess.run(
                    [str(python), "-I", str(self.test_file)],
                    cwd=work,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return Verdict(
                    release.version,
                    Status.CANT_RUN,
                    f"timed out after {self.timeout:.0f}s",
                    time.monotonic() - started,
                )
        return classify(
            release.version,
            proc.returncode,
            proc.stdout,
            proc.stderr,
            symptom=self.symptom,
            seconds=time.monotonic() - started,
        )


def _is_transient(verdict: Verdict) -> bool:
    # Network trouble and timeouts may pass next time; don't cache them.
    reason = verdict.reason.lower()
    return verdict.status is Status.CANT_RUN and (
        "timed out" in reason or "install failed" in reason
    )


Check = Callable[[Release], Verdict]
