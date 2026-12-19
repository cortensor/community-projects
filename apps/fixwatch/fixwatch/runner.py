"""Run one check script against one OpenMinion version, N times, in clean isolation.

Check contract (every script in checks/ follows it):
  exit 0 and a "FIXED:" line -> the fixed behaviour is observed
  exit 1 and a "BUG:" line   -> the reported bug reproduces
  anything else              -> setup error / crash / timeout (a crash also exits 1, hence the marker)
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

CACHE = Path(os.environ.get("FIXWATCH_CACHE", Path.home() / ".cache" / "fixwatch"))
DEV_REPO = "openminion @ git+https://github.com/OpenMinion/openminion@"
_PINS = Path(__file__).resolve().parent.parent / "data" / "pins.json"  # absent when installed without the repo: only `scan` and `issue` work then
PINS = json.loads(_PINS.read_text(encoding="utf-8")) if _PINS.exists() else {}
TAIL = 1500
WHEELS = Path(__file__).resolve().parent.parent / "data" / "wheels.json"  # PyPI sha256 per release, from `fixwatch wheels`
SHA_MARKER = ".fixwatch-wheel-sha256"  # sha256 of the wheel file this venv was installed from


class HashMismatch(Exception):
    """The downloaded wheel is not the file PyPI's metadata names, or there is no PyPI hash to check it against."""


@dataclass
class Run:
    version: str
    rc: int
    seconds: float
    stdout_tail: str
    stderr_tail: str
    output_sha256: str
    installed_sha256: str | None = None  # None: dev (see dev_commit) or a result stored before installs were verified


def _python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def tail(s: str, n: int = TAIL) -> str:
    """Last n chars. A line the cut lands in keeps its first 20 chars, so "BUG: <2000 chars>" keeps its marker
    and a cut inside "DEBUG: ..." cannot start a line with "BUG:"."""
    if len(s) <= n:
        return s
    start = len(s) - n
    head = s[s.rfind("\n", 0, start) + 1:start]
    return (head if len(head) <= 20 else head[:20] + "...") + s[start:]


def _run_holding(cmd: list[str], lock: Path) -> None:
    """subprocess.run(check=True), touching the lock every minute so a long install never looks stale."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    while True:
        try:
            out, err = p.communicate(timeout=60)
            break
        except subprocess.TimeoutExpired:
            try:
                os.utime(lock)
            except FileNotFoundError:  # a waiter judged it stale: take it back so no second install starts
                lock.touch()
    if p.returncode:
        raise subprocess.CalledProcessError(p.returncode, cmd, out, err)


def ensure_env(version: str, refresh: bool = False, project=None) -> Path:
    """One cached venv per version. Dependencies resolve as of PINS["dependencies_before"], so a later install gets the
    same packages. `dev` is the pinned commit; refresh=True installs the branch HEAD with today's dependencies instead.
    `project` (project.Project) is any other PyPI package; None is openminion."""
    venv = CACHE / "projects" / project.package / version if project else CACHE / "venvs" / version
    py = _python(venv)
    done = venv / ".fixwatch-ready"
    pin = project.as_of if project else PINS["dependencies_before"] + (" " + PINS["dev_commit"] if version == "dev" else "")

    def is_ready() -> bool:  # a venv built before a pin changed is rebuilt; a refreshed dev stays until the next refresh
        stamp = done.read_text(encoding="utf-8") if done.exists() else None
        return stamp == pin and (project is not None or version == "dev" or (venv / SHA_MARKER).exists()) or stamp == "HEAD"
    if is_ready() and not refresh:
        return py
    venv.parent.mkdir(parents=True, exist_ok=True)
    lock = venv.parent / f"{version}.lock"
    while True:  # several fixwatch processes may share the cache
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL)
            break
        except FileExistsError:
            try:
                stale = time.time() - lock.stat().st_mtime > 1800  # the holder touches it every minute while installing
            except FileNotFoundError:
                continue  # holder released it between our open and stat
            if stale:
                lock.unlink(missing_ok=True)  # stale lock from a killed process
            time.sleep(2)
    try:
        if refresh or not is_ready():
            done.unlink(missing_ok=True)
            _run_holding(["uv", "venv", "-q", "--clear", "-p", "3.12", str(venv)], lock)
            install = ["uv", "pip", "install", "-q", "--python", str(py)]
            cutoff = ["--exclude-newer", project.as_of if project else PINS["dependencies_before"]]
            if project:
                with tempfile.TemporaryDirectory(prefix="fixwatch-req-") as d:
                    req = Path(d) / "requirements.txt"
                    req.write_text(project.requirement(version) + "\n", encoding="utf-8")
                    _run_holding([*install, *cutoff, "-r", str(req)], lock)
            elif version == "dev":
                _run_holding([*install, "--refresh-package", "openminion", DEV_REPO + "dev"] if refresh else
                             [*install, *cutoff, DEV_REPO + PINS["dev_commit"]], lock)
            else:
                with tempfile.TemporaryDirectory(prefix="fixwatch-wheel-") as d:
                    wheel, sha = fetch_wheel(version, Path(d))
                    _run_holding([*install, *cutoff, str(wheel)], lock)  # the verified local file, not a name uv resolves again
                (venv / SHA_MARKER).write_text(sha + "\n", encoding="utf-8")
            done.write_text("HEAD" if refresh else pin, encoding="utf-8")
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)
    return py


def disguised_env(version: str, shown: str, project=None) -> Path:
    """The venv of `version` with every version label changed to `shown`: folder name, package metadata and __version__.
    The code under test stays the old one, so a check whose verdict changes here read the label, not the behaviour."""
    name, module = (project.package, project.module) if project else ("openminion", "openminion")
    real = ensure_env(version, project=project).parent.parent
    # The path ends like a normal install of `shown` (venvs/<version>) and says nothing about the copy: a script can read it.
    venv = CACHE / hashlib.sha256(f"{name} {version}".encode()).hexdigest()[:8] / real.parent.relative_to(CACHE) / shown
    done = venv / ".fixwatch-ready"
    if done.exists():
        return _python(venv)
    # shortcut: no lock, so two gate runs must not build the same copy at once; use ensure_env's lock if extract goes parallel
    shutil.rmtree(venv, ignore_errors=True)

    def skip(folder: str, names: list[str]) -> list[str]:  # fixwatch's markers, and bytecode that embeds the real path
        return [n for n in names if n.startswith(".fixwatch") or n == "__pycache__" and f"site-packages{os.sep}{module}" in folder]
    shutil.copytree(real, venv, symlinks=True, ignore=skip)
    plain = lambda n: re.sub(r"[-_.]+", "-", n).lower()  # PEP 503 name
    info = next(d for d in venv.glob("**/site-packages/*.dist-info") if plain(d.name.split("-")[0]) == plain(name))
    dist, old = info.name.removesuffix(".dist-info").split("-", 1)
    code = info.parent / module
    for f in [*info.glob("*"), code.with_suffix(".py"), code / "base" / "version.py",
              *(code / f"{n}.py" for n in ("__init__", "version", "_version", "__version__", "__about__", "__meta__"))]:
        if f.is_file():
            text = f.read_text(encoding="utf-8")
            as_tuple = [", ".join(v.split(".")) for v in (old, shown)]  # __version_info__ = (3, 11, 3, ...)
            f.write_text(text.replace(old, shown).replace("(" + as_tuple[0], "(" + as_tuple[1]), encoding="utf-8")
    info.rename(info.with_name(f"{dist}-{shown}.dist-info"))
    py = _python(venv)
    subprocess.run([str(py), "-m", "compileall", "-q", str(code)], capture_output=True)
    seen = subprocess.run([str(py), "-I", "-W", "ignore", "-c", f"import importlib.metadata as m, {module}; v = m.version('{name}'); "
                           f"print(v, getattr({module}, '__version__', v))"], capture_output=True, text=True).stdout.split()
    if seen != [shown, shown]:
        raise RuntimeError(f"could not disguise {name} {version} as {shown}: it reports {seen}")
    done.touch()
    return py


def fetch_wheel(version: str, dest: Path) -> tuple[Path, str]:
    """Download the release's py3-none-any wheel and check its sha256 against data/wheels.json."""
    w = (json.loads(WHEELS.read_text(encoding="utf-8")) if WHEELS.exists() else {}).get(version)
    if not w:
        raise HashMismatch(f"no PyPI sha256 for openminion {version} in data/wheels.json: run `fixwatch wheels`")
    # PyPI's documented short URL for a file: /packages/<python tag>/<first letter>/<project>/<filename>
    url = f"https://files.pythonhosted.org/packages/py3/o/openminion/{w['filename']}"
    for attempt in range(3):  # urlopen does not retry the way uv did
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read()
            break
        except (OSError, http.client.HTTPException) as e:  # IncompleteRead is not an OSError
            if attempt == 2:
                raise OSError(f"download failed for {w['filename']}: {e!r}") from e
            time.sleep(5)
    sha = hashlib.sha256(data).hexdigest()
    if sha != w["sha256"]:
        raise HashMismatch(f"sha256 mismatch for {w['filename']}: downloaded {sha}, PyPI metadata {w['sha256']}")
    (dest / w["filename"]).write_bytes(data)
    return dest / w["filename"], sha


def installed_sha256(py: Path) -> str | None:
    """sha256 of the wheel file the venv was installed from, as checked by fetch_wheel. None for dev."""
    m = py.parent.parent / SHA_MARKER
    return m.read_text(encoding="utf-8").strip() if m.exists() else None


def installed_version(py: Path) -> str:
    out = subprocess.run([str(py), "-c", "import openminion;print(openminion.__version__)"],
                         capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def dev_commit(py: Path) -> str | None:
    """Commit the dev venv was installed from (PEP 610 direct_url.json)."""
    for f in py.parent.parent.glob("**/site-packages/openminion-*.dist-info/direct_url.json"):
        return json.loads(f.read_text(encoding="utf-8")).get("vcs_info", {}).get("commit_id")
    return None


KEEP_ENV = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "LANG")


def check_env(tmp: str) -> dict:
    """Allowlisted env for untrusted check code: no secrets, no OPENMINION_*/PYTHON* overrides, home is tmp."""
    env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
    for k in ("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "OPENMINION_HOME"):
        env[k] = tmp
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    return env


# Windows only. It will not delete a file that is still open, so `with TemporaryDirectory()` around an open sqlite file ends a
# finished check with PermissionError (exit 1 after FIXED:). And output to a file is cp1252 there, so printing "→" crashes.
WINDOWS_START = """import runpy, sys, tempfile
tempfile.TemporaryDirectory.__init__.__defaults__ = (None, None, None, True)
for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="backslashreplace")
del sys.argv[0]
runpy.run_path(sys.argv[0], run_name="__main__")"""


def _kill_tree(p: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def scrub(text: str, tmp: str) -> str:
    """Drop local paths (the run's temp dir, the temp root, the home dir) so stored output names no user."""
    for path, mark in ((tmp, "<tmp>"), (tempfile.gettempdir(), "<tmp>"), (str(Path.home()), "~")):
        if len(path) > 1:  # HOME=/ must not turn every "/" into "~"
            for form in {path, path.replace("\\", "/"), path.replace("\\", "\\\\")}:  # as printed, and as repr() prints it
                text = text.replace(form, mark)
    return text


def run_once(script: Path, version: str, timeout: int = 300, shown: str | None = None, project=None) -> Run:
    """One run. `shown` runs the same wheel under another version label (see disguised_env)."""
    kw = {"project": project} if project else {}
    py = disguised_env(version, shown, **kw) if shown else ensure_env(version, **kw)
    with tempfile.TemporaryDirectory(prefix="fixwatch-", ignore_cleanup_errors=True) as tmp:  # Windows: sqlite -shm may still be locked
        # Fresh home per run so no state leaks between versions or repeats; -I drops PYTHON* vars, user site, script dir.
        # Output goes to files, not pipes: a leftover grandchild holding a pipe must not hide a finished check's output.
        t = time.monotonic()
        # The capture files live in the temp root, not in the check's cwd where it could list or clean them.
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as fo, \
                tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as fe:
            start = ["-c", WINDOWS_START] if os.name == "nt" else []
            p = subprocess.Popen([str(py), "-I", *start, str(script.resolve())], cwd=tmp, env=check_env(tmp),
                                 stdout=fo, stderr=fe, start_new_session=os.name != "nt")
            try:
                rc = p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                rc = None
            _kill_tree(p)  # always: on POSIX the session kill also reaps orphans
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:  # taskkill refused (access denied): do not hang the matrix
                p.kill()
                p.wait()
            fo.seek(0)
            fe.seek(0)
            out, err = scrub(fo.read(), tmp), scrub(fe.read(), tmp)
        rc, err = (124, "TIMEOUT") if rc is None else (rc, err)
    return Run(version, rc, round(time.monotonic() - t, 2), tail(out), tail(err),
               hashlib.sha256((out + err).encode()).hexdigest()[:16], installed_sha256(py))


def run_check(script: Path, version: str, repeats: int = 3, timeout: int = 300) -> list[Run]:
    return [run_once(script, version, timeout) for _ in range(repeats)]


def has_marker(text: str, kind: str) -> bool:
    """True if a line starts with `KIND:` (so "DEBUG:" is not BUG and "UNFIXED:" is not FIXED)."""
    return re.search(rf"(?m)^{re.escape(kind)}:", text) is not None


def classify(r: Run) -> str:
    if r.rc == 0 and has_marker(r.stdout_tail, "FIXED"):
        return "FIXED"
    if r.rc == 1 and has_marker(r.stdout_tail, "BUG"):
        return "BUG"
    return "ERROR"


def outcome(runs: list[Run]) -> str:
    """Collapse repeats: all FIXED, all BUG, FIXED/BUG mix is FLAKY, any ERROR is ERROR."""
    kinds = {classify(r) for r in runs}
    if not kinds or "ERROR" in kinds:
        return "ERROR"
    return kinds.pop() if len(kinds) == 1 else "FLAKY"


def host() -> dict:
    return {"os": platform.platform(), "python": "3.12 (uv)", "runner_python": sys.version.split()[0]}


def as_dict(r: Run) -> dict:
    return asdict(r)
