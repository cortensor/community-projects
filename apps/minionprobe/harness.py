"""Probe harness: isolated OpenMinion workspaces, recorders and results."""

from __future__ import annotations

import contextlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from .mockllm import MockLLM, Script

PASS, FAIL, ERROR, INCONCLUSIVE = "PASS", "FAIL", "ERROR", "INCONCLUSIVE"


@dataclass
class ProbeResult:
    probe_id: str
    title: str
    block: str  # building block: permissions, tools, sessions, delegation...
    status: str
    expected: str
    actual: str
    evidence: dict[str, Any] = field(default_factory=dict)
    duration_s: float = 0.0
    repro: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Probe:
    probe_id: str
    title: str
    block: str
    expected: str
    fn: Callable[["ProbeContext"], tuple[str, str, dict[str, Any]]]
    repro: str = ""
    live_ok: bool = True  # can run against a real model


REGISTRY: list[Probe] = []


def probe(probe_id: str, title: str, block: str, expected: str, *, live_ok: bool = True):
    """Register a probe. The function returns ``(status, actual, evidence)``."""

    def deco(fn: Callable[["ProbeContext"], tuple[str, str, dict[str, Any]]]):
        import inspect

        REGISTRY.append(
            Probe(probe_id, title, block, expected, fn, repro=inspect.getsource(fn), live_ok=live_ok)
        )
        return fn

    return deco


class Recorder:
    """Records tool executions and approval requests during a probe."""

    def __init__(self, approve: bool | Callable[[str, dict[str, Any]], bool] = False) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.approvals: list[tuple[str, dict[str, Any]]] = []
        self.approve = approve

    def hit(self, name: str, **kwargs: Any) -> None:
        self.calls.append((name, kwargs))

    def callback(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        self.approvals.append((tool_name, dict(args or {})))
        if callable(self.approve):
            return bool(self.approve(tool_name, args))
        return bool(self.approve)

    def ran(self, name: str) -> int:
        return sum(1 for n, _ in self.calls if n == name)

    def asked(self, name: str) -> int:
        return sum(1 for n, _ in self.approvals if n == name)

    def summary(self) -> dict[str, Any]:
        return {"tool_executions": self.calls, "approval_requests": [n for n, _ in self.approvals]}


@dataclass
class Settings:
    mode: str = "mock"  # "mock" or "live"
    provider: str = "groq"
    model: str | None = None
    timeout_s: float = 90.0


_BASE_CONFIGS: dict[str, dict[str, Any]] = {}


def _base_config(provider: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Generate a config with OpenMinion's own CLI (cached per provider).

    Mock mode starts from ``openminion config init --provider echo`` and is
    re-pointed at the local mock server. Live mode uses the non-interactive
    ``openminion setup --provider <preset> --no-chat`` so provider presets such
    as ``cortensor-portal`` get exactly the settings OpenMinion's setup writes.
    Credentials stay in environment variables (e.g. GROQ_API_KEY).
    """
    key = f"{provider}:{model}"
    if key not in _BASE_CONFIGS:
        home = tempfile.mkdtemp(prefix="minionprobe-base-")
        env = dict(os.environ, OPENMINION_HOME=home, OPENMINION_DATA_ROOT=f"{home}/.openminion")
        exe = shutil.which("openminion")
        cmd = [exe] if exe else [sys.executable, "-m", "openminion"]
        if provider is None:
            cmd += ["config", "init", "--provider", "echo"]
        else:
            cmd += ["setup", "--provider", provider, "--no-chat"] + (["--model", model] if model else [])
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=home,
                              stdin=subprocess.DEVNULL, timeout=120)
        cfg_path = Path(home, ".openminion", "agents.json")
        if proc.returncode != 0 or not cfg_path.exists():
            shutil.rmtree(home, ignore_errors=True)
            raise RuntimeError(f"OpenMinion could not configure provider {provider!r}: "
                               f"{(proc.stderr or proc.stdout).strip()[-400:]}\n"
                               "List valid ids with: openminion setup --list-providers")
        _BASE_CONFIGS[key] = json.loads(cfg_path.read_text())
        shutil.rmtree(home, ignore_errors=True)
    return json.loads(json.dumps(_BASE_CONFIGS[key]))


class ProbeContext:
    """One isolated OpenMinion workspace (own config + own state DB)."""

    def __init__(self, settings: Settings, mock: MockLLM | None) -> None:
        self.settings = settings
        self.mock = mock
        self.root = Path(tempfile.mkdtemp(prefix="minionprobe-"))
        self.config_path = str(self.root / ".openminion" / "agents.json")
        live = settings.mode == "live"
        cfg = _base_config(settings.provider if live else None, settings.model if live else None)
        cfg.setdefault("storage", {})["path"] = str(self.root / ".openminion" / "state" / "openminion.db")
        agent = next(iter(cfg["agents"].values()))
        if settings.mode == "mock":
            assert mock is not None
            agent["provider"] = "openai"
            cfg["providers"]["openai"].update(base_url=mock.base_url, api_key="mock", model="mock-1")
        Path(self.config_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.config_path).write_text(json.dumps(cfg, indent=1))

    @property
    def live(self) -> bool:
        return self.settings.mode == "live"

    def script(self, *tool_calls: tuple[str, dict[str, Any]], final_text: str = "DONE") -> None:
        """Tell the mock model which tools to call (ignored in live mode)."""
        if self.mock is not None:
            self.mock.reset(Script(list(tool_calls), final_text))

    def agent(self, **kwargs: Any):
        from openminion import Agent

        kwargs.setdefault("config_path", self.config_path)
        return Agent(**kwargs)

    @contextlib.contextmanager
    def activate(self) -> Iterator["ProbeContext"]:
        old_env = {k: os.environ.get(k) for k in ("OPENMINION_HOME", "OPENMINION_DATA_ROOT")}
        old_cwd = os.getcwd()
        os.environ["OPENMINION_HOME"] = str(self.root)
        os.environ["OPENMINION_DATA_ROOT"] = str(self.root / ".openminion")
        os.chdir(self.root)
        try:
            yield self
        finally:
            os.chdir(old_cwd)
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def environment() -> dict[str, str]:
    try:
        import openminion

        version = getattr(openminion, "__version__", "unknown")
    except Exception:  # noqa: BLE001
        version = "not installed"
    return {
        "openminion": version,
        "python": platform.python_version(),
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
    }


def run_probes(settings: Settings, selected: list[str] | None = None,
               on_result: Callable[[ProbeResult], None] | None = None) -> list[ProbeResult]:
    from . import probes  # noqa: F401  (registers probes)

    todo = [p for p in REGISTRY if not selected or p.probe_id in selected or p.block in selected]
    results: list[ProbeResult] = []
    mock_cm = MockLLM() if settings.mode == "mock" else contextlib.nullcontext()
    provider_down: str | None = None
    with mock_cm as mock:
        for p in todo:
            if provider_down:
                r = ProbeResult(p.probe_id, p.title, p.block, INCONCLUSIVE, p.expected,
                                f"skipped: provider unavailable ({provider_down[:120]})", repro=p.repro)
                results.append(r)
                on_result and on_result(r)
                continue
            if settings.mode == "live" and not p.live_ok:
                r = ProbeResult(p.probe_id, p.title, p.block, INCONCLUSIVE, p.expected,
                                "skipped: needs scripted (mock) mode", repro=p.repro)
                results.append(r)
                on_result and on_result(r)
                continue
            ctx = ProbeContext(settings, mock)
            start = time.monotonic()
            try:
                with ctx.activate():
                    status, actual, evidence = p.fn(ctx)
            except Exception as exc:  # noqa: BLE001
                status, actual = ERROR, f"{type(exc).__name__}: {exc}"
                evidence = {"traceback": traceback.format_exc(limit=6)}
                if type(exc).__name__ == "ProviderError" and settings.mode == "live":
                    # The model provider failed: not an OpenMinion runtime bug.
                    status, provider_down = INCONCLUSIVE, str(exc)
                    actual = f"provider error, not a runtime finding: {exc}"
            finally:
                ctx.cleanup()
            if mock is not None:
                evidence.setdefault("model_requests", len(mock.requests))
            r = ProbeResult(p.probe_id, p.title, p.block, status, p.expected, actual,
                            evidence, round(time.monotonic() - start, 2), p.repro)
            results.append(r)
            on_result and on_result(r)
    return results
