"""Install a stranger's project (Python or JavaScript), start it with no network, and look at it from outside.

Two containers, so that untrusted code never has a network:
1. Install: has internet, but runs no code of the project: pip takes ready-made wheels only, and
   npm runs no install scripts and gets a package.json with nothing but plain versions.
2. Run: no network at all. The probe joins this container and talks to 127.0.0.1.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets as rnd
import subprocess
import tempfile
import threading
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .models import Finding
from .scanners import ScanError, mask, store_network
from .shell import MAX_OUTPUT, run_capped

log = logging.getLogger(__name__)

IMAGE = "check-runner:0.1.0"
NODE_IMAGE = "node:24-slim"
FONTS = Path(__file__).parent / "rules" / "fonts.js"
OUTSIDE_IMAGE = "check-outside:0.1.0"
URL = "http://127.0.0.1:8000"
INSTALL_SECONDS = 300
START_SECONDS = 40
BUILD_SECONDS = 360  # a JavaScript project is built before it starts
SCRIPT_SECONDS = 20
DISK_SECONDS = 15  # how often we look at the size of what a JavaScript project wrote
MAX_DISK_MB = 3000
MIN_FREE_MB = 3000  # of the disk of this computer: below it, a project that still writes is stopped
TOO_BIG = "This project is too big for our closed box."
MAX_REQUIREMENTS = 200
_SKIP = {"tests", "test", "docs", "examples", "node_modules", ".venv", "venv"}
_WEB = re.compile(r"^(\w+)\s*(?::[^=\n]+)?=\s*(Flask|FastAPI)\(", re.M)
_FACTORY = re.compile(r"^def (create_app|make_app)\(", re.M)
_PLAIN = re.compile(r"^[A-Za-z0-9][\w.-]*(\[[\w,. -]+\])?\s*([<>=!~][^;@/\\]*)?(;.*)?$")
_CLOSED = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges"]
_LIMITS = [*_CLOSED, "--pids-limit", "128", "--memory", "768m", "--memory-swap", "768m", "--cpus", "1.5"]
_NODE_LIMITS = [*_CLOSED, "--pids-limit", "512", "--memory", "1800m", "--memory-swap", "1800m", "--cpus", "4"]


@dataclass
class Plan:
    kind: str  # web, script or none
    command: list[str] = field(default_factory=list)
    entry: str = ""
    extra: list[str] = field(default_factory=list)
    node: bool = False
    folder: str = ""  # where it is started from, inside the project: the folder of package.json, or of the Python app


@dataclass
class Launch:
    """What happened when the project was started."""

    plan: Plan
    started: bool
    step: str  # install, start or run
    log: str = ""


def _docker(*args: str, timeout: int | None = None, limit: int = MAX_OUTPUT) -> subprocess.CompletedProcess[str]:
    """Who gives a time limit handles ``TimeoutExpired``. For the short commands, a slow Docker is our problem."""

    try:
        return run_capped(["docker", *args], timeout=timeout or 60, limit=limit)
    except FileNotFoundError as exc:
        raise ScanError("Docker is not installed.") from exc
    except subprocess.TimeoutExpired as exc:
        if timeout:
            raise
        raise ScanError("Docker did not answer in time.") from exc


def _sources(project: Path) -> list[Path]:
    files = [
        path for path in project.rglob("*.py")
        if path.is_file() and not _SKIP & set(path.relative_to(project).parts[:-1])  # a folder can be called x.py
    ]
    return sorted(files, key=lambda p: (len(p.parts), p.name not in {"app.py", "main.py"}, str(p)))


def make_plan(project: Path) -> Plan:
    """Decide how to start it, only from names and text. Nothing is imported."""

    python = _python_plan(project)
    if python.kind == "web":
        return python
    node = node_plan(project)
    return node if node.kind != "none" else python


def _python_plan(project: Path) -> Plan:
    files = _sources(project)
    for path in files[:300]:
        text = path.read_text("utf-8", errors="replace")
        factory = _FACTORY.search(text)
        found = factory if factory and "Flask(" in text else _WEB.search(text)
        if not found:
            continue
        relative = path.relative_to(project)
        # An app in backend/app.py is started from backend/, where its own imports work.
        # Folders with __init__.py are part of the name of the module, so we stop above them.
        base = path.parent
        while base != project and (base / "__init__.py").is_file():
            base = base.parent
        folder = base.relative_to(project).as_posix()
        module = ".".join(path.relative_to(base).with_suffix("").parts).removesuffix(".__init__")
        if not re.fullmatch(r"[\w.]+", module) or not re.fullmatch(r"[\w./-]+", folder):
            continue
        folder = "" if folder == "." else folder
        target = f"{module}:{found[1]}"
        if found is factory or found[2] == "Flask":
            command = ["python", "-m", "flask", "--app", target, "run", "--host", "127.0.0.1", "--port", "8000"]
            return Plan("web", command, str(relative), folder=folder)
        command = ["python", "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", "8000"]
        return Plan("web", command, str(relative), ["uvicorn"], folder=folder)
    if (project / "manage.py").is_file():
        return Plan("web", ["python", "manage.py", "runserver", "127.0.0.1:8000", "--noreload"], "manage.py")
    for name in ("main.py", "app.py", "run.py"):
        if (project / name).is_file():
            return Plan("script", ["python", name], name)
    return Plan("none")


def node_plan(project: Path) -> Plan:
    """Next.js, Vite, or a server that starts with "node file.js". The nearest to the top wins."""

    listed = [
        p for p in project.rglob("package.json")
        if not _SKIP & set(p.relative_to(project).parts[:-1]) and len(p.relative_to(project).parts) <= 4
    ]
    for path in sorted(listed, key=lambda p: (len(p.parts), str(p)))[:40]:
        data = _package(path)
        names = {**_table(data, "dependencies"), **_table(data, "devDependencies")}
        folder = path.parent.relative_to(project).as_posix()
        if not re.fullmatch(r"[\w./-]+", folder):
            continue
        tools = "node_modules/.bin"
        start = str(_table(data, "scripts").get("start", ""))
        server = re.fullmatch(r"(?:NODE_ENV=\w+ )?node ([\w./-]+)", start)
        if "next" in names:
            # From version 16 on, Next.js builds with Turbopack. It cannot use our empty fonts, and some
            # projects only build with one of the two. So the other way is tried before saying that it fails.
            old = re.match(r"\D*(\d+)", str(names["next"]))
            build = f"{tools}/next build"
            if not old or int(old[1]) >= 16:
                ways = [f"{build} --webpack", build] if _uses_google_fonts(path.parent) else [build, f"{build} --webpack"]
                build = f"{{ {ways[0]} || {{ echo '{_OTHER_WAY}' >&2; rm -rf .next; {ways[1]}; }}; }}"
            # Webpack reads this file only with the right ending. It is our copy, so we can rename it.
            rename = (
                "if grep -qs 'export default' postcss.config.js; then "
                "[ -f postcss.config.mjs ] && rm postcss.config.js || mv postcss.config.js postcss.config.mjs; fi; "
            )
            run = f"{rename}{build} && exec {tools}/next start -H 127.0.0.1 -p 8000"
        elif "vite" in names:
            run = f"{tools}/vite build --outDir /tmp/dist && exec {tools}/vite preview --outDir /tmp/dist --host 127.0.0.1 --port 8000 --strictPort"
        elif server and _inside(project, path.parent / server[1]):
            run = f"exec node {server[1]}"
        else:
            continue
        return Plan("web", ["sh", "-c", run], str(path.relative_to(project)), node=True, folder=folder)
    return Plan("none")


_OTHER_WAY = "=== the other way to build"


def _uses_google_fonts(folder: Path) -> bool:
    files = [p for p in folder.rglob("*") if p.suffix in {".ts", ".tsx", ".js", ".jsx"} and "node_modules" not in p.parts]
    return any("next/font/google" in p.read_text("utf-8", errors="replace") for p in files[:2000] if p.is_file())


def _inside(project: Path, wanted: Path) -> bool:
    """Is it a file of this project? Never look anywhere else on the disk."""

    root = project.resolve()
    tries = (Path(f"{wanted}{end}").resolve() for end in ("", ".js", "/index.js"))
    return any(file.is_relative_to(root) and file.is_file() for file in tries)


def _package(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8", errors="replace"))
    except (ValueError, RecursionError, OSError):  # OSError: a folder called package.json
        return {}
    return data if isinstance(data, dict) else {}


def _table(data: dict, name: str) -> dict:
    return data[name] if isinstance(data.get(name), dict) else {}


_VERSION = re.compile(r"(npm:(@[\w.-]+/)?[\w.-]+@)?[\w.*+ |<>=~^-]*")
_PACKAGE = re.compile(r"(@[\w.~-]+/)?[\w.~-]+")


def clean_package(path: Path) -> tuple[dict, list[str], str]:
    """What npm is allowed to see: names and versions. No links, folders or scripts.

    Returns the new package.json, what was refused, and the lock file when all of it is from npm.
    """

    data, clean, refused = _package(path), {"name": "project", "version": "0.0.0", "private": True}, []
    for name in ("dependencies", "devDependencies", "optionalDependencies"):
        for package, version in _table(data, name).items():
            if _PACKAGE.fullmatch(package) and isinstance(version, str) and _VERSION.fullmatch(version):
                clean.setdefault(name, {})[package] = version
            else:
                refused.append(package[:80])
    lock = path.with_name("package-lock.json")
    rows = _table(_package(lock), "packages") if lock.is_file() and not refused else {}
    kept = {place: _lock_row(place, row) for place, row in rows.items()}
    if not rows or "" not in rows or not all(kept.values()):
        return clean, refused, ""
    kept[""] = clean
    return clean, refused, json.dumps({"name": "project", "version": "0.0.0", "lockfileVersion": 3, "packages": kept})


_LOCK_FIELDS = ("version", "integrity", "bin", "engines", "os", "cpu", "libc", "dev", "optional", "devOptional", "peer", "inBundle")
_LOCK_LISTS = ("dependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta")


def _lock_row(place: str, row: object) -> dict | None:
    """One package of a lock file, written again with the fields we know. None if it is not from npm."""

    if place == "":
        return {"name": "project"}
    if not isinstance(row, dict) or row.get("link") or not re.fullmatch(r"(node_modules/(@[\w.~-]+/)?[\w.~-]+/?)+", place):
        return None
    new = {name: row[name] for name in _LOCK_FIELDS if name in row}
    address = str(row.get("resolved", ""))
    if not address.startswith("https://registry.npmjs.org/") and not row.get("inBundle"):
        return None
    if address:
        new["resolved"] = address
    for name in _LOCK_LISTS:
        if table := _table(row, name):
            if name != "peerDependenciesMeta" and not all(isinstance(v, str) and _VERSION.fullmatch(v) for v in table.values()):
                return None
            new[name] = table
    return new


def requirements_file(project: Path, folder: str = "") -> Path | None:
    """The list of packages nearest to the app: next to it first, then at the top of the project."""

    for place in dict.fromkeys([project / folder, project]):
        for name in ("requirements.txt", "pyproject.toml"):
            if (place / name).is_file():
                return place / name
    return None


def requirements(project: Path, folder: str = "") -> tuple[list[str], list[str]]:
    """Return the packages to install, and the lines refused because they are not plain."""

    lines: list[str] = []
    listed = requirements_file(project, folder)
    if listed and listed.name == "requirements.txt":
        lines = listed.read_text("utf-8", errors="replace").splitlines()
    elif listed:
        try:
            data = tomllib.loads(listed.read_text("utf-8", errors="replace"))
            lines = [str(x) for x in data.get("project", {}).get("dependencies", [])]
        except (tomllib.TOMLDecodeError, AttributeError, TypeError):
            lines = []
    wanted, refused = [], []
    for line in lines[: MAX_REQUIREMENTS * 3]:
        text = re.sub(r"(^|\s)#.*$", "", line).strip()
        if text:
            (wanted if _PLAIN.match(text) else refused).append(text)
    return wanted[:MAX_REQUIREMENTS], refused


# When our box is the problem, the project must not be blamed for it.
_OUR_LIMITS = (
    (r"ENOSPC|No space left|heap out of memory|ENOMEM|took more than \d+ seconds", "This project is too big for our closed box."),
    (r"npm error (code )?(network|ETIMEDOUT|ECONNRESET|E403|E5\d\d)|ProxyError|ReadTimeoutError", "We could not download the packages of this project."),
)


class Running:
    """One project, installed and started. Use it with ``with``: it always cleans up."""

    def __init__(self, project: Path, hidden: set[str]) -> None:
        self._project, self._hidden = project, hidden
        self._name = f"jungle-{rnd.token_hex(6)}"
        self.launch: Launch | None = None
        self.launch_node = False
        self._cannot = ""  # why our side could not even try
        self._closed = threading.Event()
        self._too_big = False
        self._watchers: list[threading.Thread] = []
        self._disk: str | None = None  # where Docker keeps its volumes

    def __enter__(self) -> "Running":
        return self  # nothing is made until somebody asks to start it

    def __exit__(self, *_: object) -> None:
        def gone(*args: str) -> bool:
            """Each removal on its own, and more than once: a slow Docker must not leave a stranger's app running."""

            for _ in range(3):
                try:
                    if _docker(*args).returncode == 0:
                        return True
                except (ScanError, OSError):
                    pass
                time.sleep(1)
            return False

        # The project first, while the watcher still looks at it.
        left = [name for name in (self._name, f"{self._name}-get", f"{self._name}-see") if not gone("rm", "-f", name)]
        self._closed.set()
        for watcher in self._watchers:
            watcher.join(90)  # so that it cannot start one more container on a volume we remove
        gone("rm", "-f", f"{self._name}-size")
        if not gone("volume", "rm", "-f", self._name):
            left.append("its volume")
        if left:
            log.warning("Not removed from Docker: %s. The next start removes them.", ", ".join(left))

    def _free_mb(self) -> int | None:
        """Megabytes free on the disk where Docker keeps its volumes, asked from here. None if we cannot tell."""

        try:
            if self._disk is None:
                told = _docker("info", "-f", "{{.DockerRootDir}}")
                if told.returncode != 0 or not told.stdout.strip().startswith("/"):
                    return None
                self._disk = told.stdout.strip()
            usage = os.statvfs(self._disk)
            return usage.f_bavail * usage.f_frsize // 2**20
        except (ScanError, OSError):
            return None

    def _measure(self) -> tuple[int, int] | None:
        """Megabytes that the project wrote, and megabytes free on that disk. None if we cannot tell.

        A container of ours does it, never the project's own: there it could hide a folder from us.
        """

        name = f"{self._name}-size"
        try:
            done = _docker(
                "run", "--rm", "--name", name, "--network", "none", "--read-only", "--cap-drop", "ALL",
                "--cap-add", "DAC_READ_SEARCH", "--security-opt", "no-new-privileges", "--pids-limit", "32", "--memory", "128m",
                "-v", f"{self._name}:/v:ro", IMAGE, "sh", "-c",
                # A pipe would hide a count that failed, and a failed count has to stop the project.
                'free=$(df -m --output=avail /v | tail -1) && size=$(du -sm /v) && echo "$free ${size%%[!0-9]*}"', timeout=45,
            )
        except (ScanError, OSError, subprocess.TimeoutExpired):
            return None  # a tree made to be slow to count is too big as well
        finally:
            try:
                _docker("rm", "-f", name)  # killing the command does not stop the container
            except (ScanError, OSError):
                pass
        numbers = done.stdout.split()
        if done.returncode != 0 or len(numbers) != 2 or not all(n.isdigit() for n in numbers):
            return None
        return int(numbers[1]), int(numbers[0])

    def _watch_free(self) -> None:
        """Every two seconds: is the disk of this computer nearly full? It also sees a file that is open and already deleted."""

        while not self._closed.wait(2):
            free = self._free_mb()
            if free is None:
                continue  # we cannot tell from here right now: the other watcher asks from its container
            if free < MIN_FREE_MB:
                return self._stop_project()

    def _watch_size(self) -> None:
        """Every fifteen seconds: how much did the project write? A measure that fails stops it too.

        Packages are installed in a real volume, and a JavaScript project also builds in it. Docker cannot
        cap its size without root. So we look while it works, in two threads, so that a slow count never
        holds the quick look.
        """

        while not self._closed.wait(DISK_SECONDS):
            seen = self._measure()
            if self._closed.is_set():
                return  # the audit ended while we measured: nothing to stop
            if seen is None or seen[0] > MAX_DISK_MB or seen[1] < MIN_FREE_MB:
                return self._stop_project()

    def _stop_project(self) -> None:
        """Stop the install and the run, and go on stopping until the audit ends.

        Going on closes the gap in which a container could start just after we looked.
        """

        self._too_big = True
        while True:
            for name in (self._name, f"{self._name}-get"):
                try:
                    _docker("kill", name)
                except (ScanError, OSError):
                    pass  # Docker is slow: the next round tries again
            if self._closed.wait(2):
                return

    def start(self) -> Launch:
        if self._cannot:
            raise ScanError(self._cannot)
        if self.launch is None:
            try:
                launch = self._start()
                ours = next((text for sign, text in _OUR_LIMITS if re.search(sign, launch.log)), "")
                if self._too_big:
                    raise ScanError(TOO_BIG)
                if ours and not launch.started:
                    raise ScanError(ours)
            except ScanError as exc:
                self._cannot = str(exc)
                raise
            if not launch.started:
                # Both ways to build failed. The first one is the way that fits the project.
                launch.log = launch.log.partition(_OTHER_WAY)[0] or launch.log
            launch.log = mask(launch.log, self._hidden)[-6000:]
            self.launch = launch
        return self.launch

    def _start(self) -> Launch:
        plan = make_plan(self._project)
        self.launch_node = plan.node
        if plan.kind == "none":
            return Launch(plan, False, "start")
        if _docker("volume", "create", self._name).returncode != 0:
            raise ScanError("The container for running projects is not ready.")
        # From the install on, for Python and for JavaScript: pip and npm both write in this volume,
        # and a list of packages chosen by a stranger can be as big as they want.
        self._watchers = [threading.Thread(target=look, name="jungle-disk", daemon=True) for look in (self._watch_free, self._watch_size)]
        for watcher in self._watchers:
            watcher.start()
        if plan.node:
            clean, refused, lock = clean_package(self._project / plan.entry)
            failed = self._install_node(plan, clean, lock)
            if self._too_big:
                raise ScanError(TOO_BIG)
            if failed:
                return Launch(plan, False, "install", failed)
            return self._note(self._run(plan), refused)
        wanted, refused = requirements(self._project, plan.folder)
        packages = [*wanted, *plan.extra]
        if packages:
            failed = self._install(packages)
            if self._too_big:
                raise ScanError(TOO_BIG)
            if failed:
                return Launch(plan, False, "install", failed)
        return self._note(self._run(plan), refused)

    @staticmethod
    def _note(launch: Launch, refused: list[str]) -> Launch:
        if refused and not launch.started:
            launch.log += "\nNot installed, because only plain package names are allowed: " + ", ".join(refused[:5])
        return launch

    def _install(self, packages: list[str]) -> str:
        try:
            done = _docker(
                "run", "--rm", "--name", f"{self._name}-get", "--read-only", "--tmpfs", "/tmp:size=512m",
                *store_network(), *_LIMITS, "-v", f"{self._name}:/deps", IMAGE,
                "pip", "install", "--no-cache-dir", "--only-binary=:all:", "--no-input", "-q",
                "--index-url", "https://pypi.org/simple", "--target", "/deps", "--", *packages,
                timeout=INSTALL_SECONDS,
            )
        except subprocess.TimeoutExpired:
            _docker("rm", "-f", f"{self._name}-get")  # killing the command does not stop the container
            return f"ERROR: installing took more than {INSTALL_SECONDS} seconds."
        if done.returncode in {125, 127}:
            raise ScanError("The container for running projects is not ready.")
        return "" if done.returncode == 0 else (done.stderr or done.stdout)

    def _install_node(self, plan: Plan, clean: dict, lock: str) -> str:
        options = "--ignore-scripts --no-audit --no-fund --loglevel=error --registry=https://registry.npmjs.org/"
        script = (
            'mkdir -p "/work/$1" && cp /in/* "/work/$1/" && cd "/work/$1" && export npm_config_cache=/work/.cache && '
            f"{{ [ -f package-lock.json ] && npm ci {options} || npm install --legacy-peer-deps {options}; }}; "
            "code=$?; rm -rf /work/.cache; chmod -R a+rwX /work; exit $code"
        )
        with tempfile.TemporaryDirectory(prefix="jungle-npm-") as folder:
            Path(folder).chmod(0o755)
            (Path(folder) / "package.json").write_text(json.dumps(clean), "utf-8")
            if lock:
                (Path(folder) / "package-lock.json").write_text(lock, "utf-8")
            try:
                done = _docker(
                    "run", "--rm", "--name", f"{self._name}-get", "--read-only", "--tmpfs", "/tmp:size=512m",
                    *store_network(), *_NODE_LIMITS, "-e", "HOME=/tmp", "-v", f"{self._name}:/work", "-v", f"{folder}:/in:ro",
                    NODE_IMAGE, "sh", "-c", script, "npm", plan.folder, timeout=INSTALL_SECONDS,
                )
            except subprocess.TimeoutExpired:
                _docker("rm", "-f", f"{self._name}-get")  # killing the command does not stop the container
                return f"ERROR: installing took more than {INSTALL_SECONDS} seconds."
        if done.returncode in {125, 127}:
            raise ScanError("The container for running projects is not ready.")
        return "" if done.returncode == 0 else (done.stderr or done.stdout)

    def _run(self, plan: Plan) -> Launch:
        where = [
            "--tmpfs", "/tmp:size=64m", "--tmpfs", "/work:size=160m,mode=1777", *_LIMITS,
            "-e", "PYTHONPATH=/deps:/work", "-v", f"{self._name}:/deps:ro",
        ]
        if plan.node:
            where = [
                "--tmpfs", "/tmp:size=256m,mode=1777", *_NODE_LIMITS, "-v", f"{self._name}:/work",
                "-v", f"{FONTS}:/opt/fonts.js:ro",
                "-e", "NEXT_FONT_GOOGLE_MOCKED_RESPONSES=/opt/fonts.js", "-e", "NEXT_TELEMETRY_DISABLED=1", "-e", "CI=1", "-e", "HOST=127.0.0.1",
            ]
        # What we installed stays: a node_modules that came inside the project is not used.
        inside = (
            'tar -C /src --exclude=node_modules --exclude=package-lock.json -cf - . | tar -C /work --no-same-owner -xf - 2>/dev/null; '
            'cd "/work/$0" && exec "$@"'
        ) if plan.node else 'cp -r /src/. /work/ && cd "/work/$0" && exec "$@"'
        if self._too_big:
            raise ScanError(TOO_BIG)
        done = _docker(
            "run", "-d", "--name", self._name, "--network", "none", "--read-only",
            "--log-driver", "local", "--log-opt", "max-size=5m", "--log-opt", "max-file=1", "--log-opt", "compress=false",
            "--user", "65534:65534", *where, "-e", "HOME=/tmp", "-e", "PORT=8000",
            "-v", f"{self._project.resolve()}:/src:ro",
            NODE_IMAGE if plan.node else IMAGE, "sh", "-c", inside, plan.folder or ".", *plan.command,
        )
        if done.returncode != 0:
            raise ScanError("The container could not be started.")
        limit = BUILD_SECONDS if plan.node else START_SECONDS if plan.kind == "web" else SCRIPT_SECONDS
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if self._too_big:
                raise ScanError(TOO_BIG)
            state = _docker("inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", self._name).stdout.split()
            if state[:1] == ["false"]:
                return Launch(plan, plan.kind == "script" and state[1] == "0", "run", self._log())
            if plan.kind == "web" and self._answers():
                return Launch(plan, True, "run", self._log())
            time.sleep(0.7)
        # A script that is still working after a while did start. A web page that never answers did not.
        log = self._log()
        if plan.kind == "web":
            log += f"\nERROR: nothing answered on port 8000 after {limit} seconds."
        return Launch(plan, plan.kind == "script", "run", log)

    def _answers(self) -> bool:
        check = ["python", "-c", "import socket;socket.create_connection(('127.0.0.1',8000),1).close()"]
        if self.launch_node:
            check = ["node", "-e", "require('net').connect(8000,'127.0.0.1').on('connect',()=>process.exit(0)).on('error',()=>process.exit(1))"]
        return _docker("exec", self._name, *check).returncode == 0

    def _log(self) -> str:
        done = _docker("logs", "--tail", "1500", self._name, limit=1_000_000)
        return done.stdout + done.stderr

    def probe(self, hints: list[str]) -> dict:
        """Send the probe into the app's own network, where nothing else exists."""

        if self._too_big:
            raise ScanError(TOO_BIG)
        try:
            done = _docker(
                "run", "--rm", "--name", f"{self._name}-see", "--network", f"container:{self._name}", "--read-only",
                "--user", "65534:65534", *_LIMITS, IMAGE, "python", "/opt/probe.py",
                json.dumps(hints[:40]), timeout=240,
            )
        except subprocess.TimeoutExpired as exc:
            raise ScanError("The outside test ran out of time.") from exc
        finally:
            _docker("rm", "-f", f"{self._name}-see")  # killing the command does not stop the container
        try:
            return json.loads(done.stdout)
        except json.JSONDecodeError as exc:
            raise ScanError("The outside test did not finish.") from exc


    def knife(self, script: str, *args: str) -> str:
        """Run a tool from the outside box in the app's own network. It writes /tmp/o.json."""

        if self._too_big:
            raise ScanError(TOO_BIG)
        try:
            done = _docker(
                "run", "--rm", "--name", f"{self._name}-see", "--network", f"container:{self._name}",
                "--read-only", "--tmpfs", "/tmp:size=128m",
                "--user", "65534:65534", *_LIMITS, OUTSIDE_IMAGE,
                "sh", "-c", script + " >/dev/null 2>&1; cat /tmp/o.json", "knife", *args, timeout=240,
            )
        except subprocess.TimeoutExpired as exc:
            raise ScanError("The outside test ran out of time.") from exc
        finally:
            _docker("rm", "-f", f"{self._name}-see")  # killing the command does not stop the container
        if done.returncode != 0:
            raise ScanError("The outside test did not finish.")
        return done.stdout


# Pages with these names are for the owner. If a stranger gets one, somebody should look.
_FOR_OWNER = re.compile(
    r"(?i)/(admin\w*|backups?|config\w*|console|database|db|debug|dump|env|errors?|internal|logs?|panel|phpinfo|private|secret|server-status|staff|tmp|temp)/?$"
)


def find_pages(running: Running, hidden: set[str]) -> tuple[list[str], list[Finding]]:
    """Feroxbuster knocks on common names. Return every page there is, and the ones that look private."""

    out = running.knife(
        'feroxbuster -u "$1" -w /opt/words.txt --silent --no-state --json -o /tmp/o.json -t 10 -d 1', URL
    )
    pages, found = [], []
    for line in out.splitlines():
        row = json.loads(line)
        if row.get("type") != "response" or row["status"] == 404:
            continue
        path = mask(str(row["path"]), hidden)[:200]
        pages.append(path)
        if row["status"] == 200 and _FOR_OWNER.search(path):
            found.append(Finding(
                id="", goal="pages", tool="Feroxbuster", rule="private-page", file=path, line=1, fact=True,
                title=f"{path} answers to anyone, and its name looks private", tool_severity="low",
                fix="Check that this page asks for a login before it shows anything.",
            ))
    return pages, found


_WAPITI_LEVEL = {0: "low", 1: "low", 2: "medium", 3: "high", 4: "critical"}
_OUR_BOX = {"Unencrypted Channels", "HTTP Strict Transport Security (HSTS)", "TLS/SSL misconfigurations"}


def wapiti(running: Running, pages: list[str], hidden: set[str]) -> list[Finding]:
    """Wapiti walks the app and tries its forms. Our box has no HTTPS, so it is not asked about that."""

    starts = [URL + page for page in dict.fromkeys(pages) if page.startswith("/") and not page.startswith("//")][:30]
    out = running.knife(
        'u="$1"; shift; for p in "$@"; do set -- "$@" -s "$p"; shift; done; '
        'wapiti -u "$u/" "$@" -m common,-ssl,-ssrf --flush-session --no-bugreport '
        "--max-scan-time 120 --max-attack-time 40 -f json -o /tmp/o.json", URL, *starts,
    )
    data = json.loads(out)
    found = []
    for part in ("vulnerabilities", "anomalies"):
        for name, rows in data.get(part, {}).items():
            fix = str((data.get("classifications", {}).get(name) or {}).get("sol", ""))
            for row in rows if name not in _OUR_BOX else []:
                field_name = f" (in '{row['parameter']}')" if row.get("parameter") else ""
                found.append(Finding(
                    id="", goal="wapiti", tool="Wapiti", rule=re.sub(r"\W+", "-", name.lower()).strip("-"),
                    title=mask(f"{name}{field_name}: {row['info']}", hidden)[:400], line=1, fact=True,
                    file=mask(str(row["path"]), hidden)[:200], fix=fix[:500],
                    # An anomaly is a page that broke, not a way in.
                    tool_severity="medium" if part == "anomalies" else _WAPITI_LEVEL.get(row.get("level"), "medium"),
                ))
    return found


def routes(project: Path) -> list[str]:
    """Addresses written in the code, so the probe knows where to knock."""

    found: list[str] = []
    for path in _sources(project)[:300]:
        text = path.read_text("utf-8", errors="replace")
        for route in re.findall(r"""@\w+\.(?:route|get)\(\s*["'](/[^"'<{]*)["']""", text):
            names = re.findall(r"""request\.args(?:\.get\(|\[)\s*["'](\w+)["']""", text)
            query = "&".join(f"{n}=1" for n in dict.fromkeys(names[:4]))
            found.append(f"{route}?{query}" if query else route)
    return list(dict.fromkeys([*found, *_node_routes(project)]))


def _node_routes(project: Path) -> list[str]:
    """Next.js names its pages with folders. Express writes them in the code."""

    found: list[str] = []
    files = [p for p in project.rglob("*") if p.suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs"} and p.is_file()]  # chart.js can be a folder
    for path in sorted(p for p in files if not _SKIP & set(p.relative_to(project).parts))[:600]:
        parts = path.relative_to(project).with_suffix("").as_posix()
        page = re.search(r"(?:^|/)app/(.*/)?(?:page|route)$", parts)
        old = re.search(r"(?:^|/)pages/(.+)$", parts)
        if page:
            parts = [x for x in (page[1] or "").split("/") if x and not x.startswith(("(", "@"))]
            found.append("/" + "/".join(parts))
        elif old and not old[1].startswith("_"):
            found.append("/" + re.sub(r"(^|/)index$", "", old[1]))
        else:
            text = path.read_text("utf-8", errors="replace")[:200_000]
            found += re.findall(r"""\b(?:app|router|server)\.get\(\s*["'`](/[\w./-]*)["'`]""", text)
    return [r for r in dict.fromkeys(found) if re.fullmatch(r"/[\w./-]*", r)][:40]


def crash_finding(launch: Launch, project: Path) -> Finding:
    """Point at the line of the project where the start failed."""

    lines = [line for line in launch.log.splitlines() if line.strip()]
    errors = [n for n, l in enumerate(lines) if re.match(r"^\W*((\w+\.)*\w*(Error|Exception|NotFound|Exit)\b|ERROR)", l)]
    # Python tells the cause at the end, and Node at the start.
    at = (errors[0] if launch.plan.node else errors[-1]) if errors else len(lines) - 1
    last = lines[at].strip() if lines else "It stopped without a message."
    if last.endswith(":") and at + 1 < len(lines):
        last += " " + lines[at + 1].strip()
    file, line = launch.plan.entry, 1
    if launch.step == "install":
        listed = requirements_file(project, launch.plan.folder)
        file = launch.plan.entry if launch.plan.node or not listed else listed.relative_to(project).as_posix()
        last = next((lines[n].strip() for n in errors if "No matching" in lines[n] or "Could not" in lines[n]), last)
        if launch.plan.node:
            last = next((l.strip() for l in lines if re.match(r"npm error (?!code)\w", l)), last)
    family = "E404" in launch.log and any(
        f"'{name}@" in launch.log for name in (_package(p).get("name") for p in project.rglob("package.json")) if name
    )
    for name, number in re.findall(r'File "/work/([^"]+)", line (\d+)', launch.log):
        if _own(project, name):
            file, line = name, int(number)
    if launch.plan.node and launch.step != "install":
        for name, number in re.findall(r"(?:/work/|\./|^)((?:[\w@()\[\]-]+/)*[\w.\[\]-]+\.[jt]sx?):(\d+)", launch.log, re.M):
            for path in (name, f"{launch.plan.folder}/{name}"):
                if "node_modules" not in path and _own(project, path):
                    file, line = path.removeprefix("./"), int(number)
    closed = re.search(r"gaierror|EAI_AGAIN|ENOTFOUND|fonts\.g(?:oogleapis|static)|Failed to fetch|name resolution|Name or service not known|Network is unreachable", launch.log)
    outside = re.search(r"EROFS|(?:ENOENT|EACCES)[^\n]*(?:mkdir|open) '/(?!work)|Read-only file system", launch.log)
    generated = re.search(r"@prisma/client|PrismaClient|prisma generate|\.prisma/", launch.log)
    missing = re.match(r"KeyError: '([A-Z][A-Z0-9_]+)'", last)
    # A command that prints how to use it and leaves is not broken: it only wanted arguments.
    usage = launch.plan.kind == "script" and re.search(r"(?im)^usage: ", launch.log)
    advice = (
        "It uses another package of this same repo, and for now we only install one package at a time." if family
        else "It uses Prisma, which downloads a program and writes code before the start. Our closed box does not do that, so we cannot tell if it starts." if generated
        else "It needs the internet to start, and our closed box has none. It may start fine on your computer." if closed
        else f"It needs the setting {missing[1]}, which we do not have. Write it in the README, and fail with a clear message." if missing
        else "It writes outside its own folder, and our closed box does not allow that. Read the folder from a setting." if outside
        else "It is a command that asks for arguments, and we started it with none. That says nothing bad about it." if usage
        else ""
    )
    return Finding(
        fix=advice, id="runs-1", tool="Docker", rule=f"{launch.step}-failed", title=last[:200], file=file,
        line=line,
        tool_severity="low" if closed or family or generated or usage else "medium" if missing or outside else "high", evidence=launch.log,
    )


def _own(project: Path, name: str) -> bool:
    """Is this a file of the project? A log can name any path, and we must not go and look outside."""

    root = project.resolve()
    file = (root / name).resolve()
    return file.is_relative_to(root) and file.is_file()


def outside_findings(report: dict, hidden: set[str]) -> list[Finding]:
    found = [
        Finding(
            id=f"outside-{n}", tool="probe", rule=str(row["rule"])[:60], title=str(row["title"])[:200],
            file=mask(str(row["path"]), hidden)[:200], line=1, tool_severity=row["severity"],
            evidence=mask(str(row["evidence"]), hidden)[:4000],
            fix="It may only need the internet or a database, which our closed box does not have."
            if row["rule"] in {"crash", "no-answer"} else "",
        )
        for n, row in enumerate(report.get("findings", [])[:40], 1)
    ]
    load = report.get("load") or {}
    if load.get("failed"):
        found.append(Finding(
            id="outside-load", tool="probe", rule="falls-under-load",
            title=f"{load['failed']} of {load['requests']} quick visits failed", file="/", line=1,
            tool_severity="medium", evidence=json.dumps(load),
        ))
    return found
