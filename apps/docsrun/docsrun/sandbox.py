"""A throwaway place to run one docs page: fresh HOME, fresh copy of the docs tree, clean env.

Each page gets its own sandbox so commands on a page see the state earlier commands left,
the way a reader following the page would. Nothing from the host environment leaks in
except PATH to the pinned OpenMinion install and the model endpoint the page may use.
"""
from __future__ import annotations

import json
import os
import re
import resource
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

TAIL = 4000
NAME_ASSIGN = re.compile(r"(?:^|\bexport\s+|\s)([A-Za-z_][A-Za-z0-9_]*)=")


@dataclass
class ModelEndpoint:
    """Where the sandbox's configured provider points (OpenAI-compatible)."""

    base_url: str
    model: str
    api_key: str
    label: str

    @classmethod
    def from_env(cls, prefix: str = "DOCSRUN_") -> "ModelEndpoint | None":
        base = os.environ.get(prefix + "MODEL_BASE_URL", "")
        key = os.environ.get(prefix + "MODEL_API_KEY", "")
        if not base or not key:
            return None
        return cls(base, os.environ.get(prefix + "MODEL", "gpt-6-luna"), key, os.environ.get(prefix + "MODEL_LABEL", base))


@dataclass
class RunResult:
    exit_code: int | None
    seconds: float
    timed_out: bool
    output: str  # merged stdout+stderr tail

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ok"] = self.ok
        return d


def _limits() -> None:  # runs in the child before exec
    os.setsid()
    resource.setrlimit(resource.RLIMIT_CPU, (300, 300))
    resource.setrlimit(resource.RLIMIT_FSIZE, (200 << 20, 200 << 20))


class PageSandbox:
    def __init__(self, corpus: Path, venv_bin: Path, endpoint: ModelEndpoint | None, keep: bool = False,
                 seed: bool = True):
        self.id = "docsrun-" + uuid.uuid4().hex[:12]
        self.root = Path(tempfile.mkdtemp(prefix=self.id + "-"))
        self.home = self.root / "home"
        self.work = self.root / "work"
        self.home.mkdir()
        (self.root / "tmp").mkdir()
        shutil.copytree(corpus, self.work, symlinks=True)
        if shutil.which("git") and not (self.work / ".git").exists():  # a reader works in a clone
            subprocess.run(["git", "init", "-q"], cwd=self.work, env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"},
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        self.venv_bin = Path(venv_bin)
        self.endpoint = endpoint
        self.keep = keep
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.venv_bin}:/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "NO_COLOR": "1",
            "DOCSRUN_SANDBOX": self.id,
            "VIRTUAL_ENV": str(self.venv_bin.parent),
            "TMPDIR": str(self.root / "tmp"),
        }
        self.seeded = bool(seed and endpoint)
        self.seed_result: RunResult | None = None
        self.config_paths: list[Path] = []
        if self.seeded:
            self.env["CORTENSOR_API_KEY"] = endpoint.api_key
            self._seed()
        self._state = self.root / "state.sh"  # the page shell's variables and directory, outside HOME and the docs tree
        self._state.write_text("")
        self._setup_done: list[str] = []
        self._names: set[str] = set()
        self.setup_log: list[dict] = []
        self._baseline = self._snapshot()

    def _snapshot(self) -> dict[str, float]:
        snap: dict[str, float] = {}
        for base, label in ((self.home, "~"), (self.work, ".")):
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git", "node_modules")]
                for f in filenames:
                    p = Path(dirpath) / f
                    try:
                        snap[f"{label}/{p.relative_to(base)}"] = p.stat().st_mtime
                    except OSError:
                        pass
        return snap

    def changed_files(self, limit: int = 30) -> list[str]:
        """Files the page's examples created or changed so far, in the sandbox HOME (~) and the docs tree (.)."""
        now = self._snapshot()
        out = [f"{p} ({'new' if p not in self._baseline else 'changed'})" for p, m in sorted(now.items())
               if self._baseline.get(p) != m]
        return out[:limit] + ([f"... and {len(out) - limit} more"] if len(out) > limit else [])

    def _seed(self) -> None:
        """Configure a default provider the way a Cortensor builder does (setup with the Portal preset),
        then point it at the sandbox's model endpoint. 0.1.25's setup writes ./.openminion/agents.json in the
        directory it runs from, while a bare launch reads ~/.openminion/agents.json, so the seed runs setup
        from HOME and copies the result into the docs tree for the SDK's project-scoped default."""
        self.seed_result = self._exec(["openminion", "setup", "--provider", "cortensor-portal", "--model", "gemma4", "--no-chat"],
                                      timeout=90, cwd=self.home)
        home_cfg = self.home / ".openminion" / "agents.json"
        if home_cfg.exists():
            self._point_at_endpoint(home_cfg)
            (self.work / ".openminion").mkdir(exist_ok=True)
            shutil.copy(home_cfg, self.work / ".openminion" / "agents.json")
            self.config_paths = [home_cfg, self.work / ".openminion" / "agents.json"]

    def _point_at_endpoint(self, cfg_path: Path) -> None:
        cfg = json.loads(cfg_path.read_text())
        for agent in cfg.get("agents", {}).values():
            for conn in agent.get("model_connections", {}).values():
                conn["models"] = [self.endpoint.model]
                conn.setdefault("provider_config_overrides", {})["base_url"] = self.endpoint.base_url
        prov = cfg.get("providers", {}).get("openai")
        if prov:
            prov["base_url"] = self.endpoint.base_url
            prov["model"] = self.endpoint.model
        cfg_path.write_text(json.dumps(cfg, indent=1))

    def _exec(self, argv: list[str], timeout: float, cwd: Path | None = None) -> RunResult:
        t = time.monotonic()
        p = subprocess.Popen(argv, cwd=cwd or self.work, env=self.env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, preexec_fn=_limits)
        timed_out = False
        try:
            out, _ = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._killpg(p.pid)
            out, _ = p.communicate()
        self._killpg(p.pid)
        text = out.decode("utf-8", "replace")
        if self.endpoint:
            text = text.replace(self.endpoint.api_key, "***")
        if len(text) > TAIL:  # keep the start too: CLI errors often come first, followed by a long usage text
            head = TAIL * 3 // 8
            text = text[:head] + f"\n...[{len(text) - TAIL} characters cut]...\n" + text[-(TAIL - head):]
        return RunResult(None if timed_out else p.returncode, round(time.monotonic() - t, 2), timed_out, text)

    @staticmethod
    def _killpg(pid: int) -> None:
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def setup(self, preamble: list[str] | None) -> list[dict]:
        """Run the page's setup lines (variables, exports, cd, file copies) once each, in page order, the way a
        reader's shell would, and keep the resulting variables and directory for every later command. A line that
        runs again for a later example is not repeated, so `d="$(mktemp -d)"` keeps one value for the whole page."""
        if preamble is None:  # tool calls such as --help: leave the page state alone
            return []
        pre = list(preamble)
        if pre[: len(self._setup_done)] != self._setup_done:  # a different page's lines: start over
            self._setup_done, self._names = [], set()
            self._state.write_text("")
        new = pre[len(self._setup_done):]
        if not new:
            return []
        names = sorted({m.group(1) for line in new for m in NAME_ASSIGN.finditer(line)} | self._names)
        self._names = set(names)
        ran = []
        for line in new:
            # `cd <repo>` after a clone is a no-op here: the working directory already is the checkout.
            body = f"{line} 2>/dev/null || :" if line.startswith("cd ") else line
            keep = f"declare -p {' '.join(names)} 2>/dev/null; " if names else ""  # bare `declare -p` would dump everything
            script = (f"source {self._state} 2>/dev/null\n{body}\nrc=$?\n"
                      f"{{ {keep}printf 'cd %q 2>/dev/null || :\\n' \"$PWD\"; }} > {self._state}.new\n"
                      f"mv {self._state}.new {self._state}\nexit $rc")
            r = self._exec(["bash", "-c", script], 60)
            ran.append({"line": line, "exit_code": r.exit_code, "output": r.output[-600:]})
            self._setup_done.append(line)
        self.setup_log.extend(ran)
        return ran

    def run_shell(self, cmd: str, preamble: list[str] | None = None, timeout: float = 60) -> RunResult:
        self.setup(preamble)
        return self._exec(["bash", "-c", f"source {self._state} 2>/dev/null\n{cmd}"], timeout)

    def run_tty(self, cmd: str, preamble: list[str] | None = None, timeout: float = 20) -> RunResult:
        """The same command in a pseudo-terminal whose input stays open and empty: a reader's terminal before they type."""
        self.setup(preamble)
        runner = Path(__file__).with_name("ptyrun.py")
        return self._exec([str(self.venv_bin / "python"), str(runner), f"source {self._state} 2>/dev/null\n{cmd}"], timeout)

    def run_python(self, code: str, timeout: float = 60, preamble: list[str] | None = None) -> RunResult:
        self.setup(preamble)
        f = self.work / f"_docsrun_{uuid.uuid4().hex[:8]}.py"
        f.write_text(code)
        try:  # the page's exported variables apply to Python too; it runs in the docs tree, like a reader's `python x.py`
            return self._exec(["bash", "-c", f"source {self._state} 2>/dev/null; cd {self.work}; exec {self.venv_bin / 'python'} {f.name}"], timeout)
        finally:
            f.unlink(missing_ok=True)

    def leftovers(self) -> list[int]:
        """Processes that escaped their group (daemons) but still carry this sandbox's marker."""
        found = []
        marker = f"DOCSRUN_SANDBOX={self.id}".encode()
        for d in Path("/proc").iterdir():
            if not d.name.isdigit():
                continue
            try:
                if marker in (d / "environ").read_bytes():
                    found.append(int(d.name))
            except OSError:
                continue
        return found

    def close(self) -> list[int]:
        killed = self.leftovers()
        for pid in killed:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        if not self.keep:
            shutil.rmtree(self.root, ignore_errors=True)
        return killed

    def __enter__(self) -> "PageSandbox":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
