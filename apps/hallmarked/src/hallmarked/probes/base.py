"""Probe framework: result model, probe protocol, and a runner that isolates each probe.

Every probe runs in its own subprocess (`python -m hallmarked.probes.runner SPEC`) so a hang is
killed at the timeout. The parent is the authority on block, name, provider, model, offline flag,
duration and OpenMinion version; a probe only supplies status, reason and details. Everything that
reaches the bundle (reason, details, findings-log lines, captured output) is scrubbed first.

Bundle layout written by run_probes under OUT/bundle: job.json (kind "probe"),
probes/<block>.<name>.<provider>.json (one ProbeResult each) and the usual ledger and manifest.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator

from hallmarked.bundle import BundleWriter
from hallmarked.checks import CHECKS_VERSION
from hallmarked.findings import FindingsLog, _scrub_leaves, openminion_version, scrub
from hallmarked.worker import clean_env

ECHO = "echo"
CREATED_AT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"  # UTC; probe job.json "created_at", orders probe bundles
PROBE_STATUSES = ("worked", "worked_with_workaround", "failed", "not_supported", "not_run")
PROBE_FILE_RE = re.compile(r"probes/([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)\.json")
_ID_RE = re.compile(r"[A-Za-z0-9_-]+")
_REASON_MAX = 300
_STDOUT_TAIL = 2000
_MAX_FINDINGS = 500
_KILL_GRACE_S = 5


class ProbeResult(BaseModel):
    """One probe on one provider. `offline` is True exactly when provider == "echo"."""
    model_config = ConfigDict(extra="forbid")

    block: str
    name: str
    status: Literal["worked", "worked_with_workaround", "failed", "not_supported", "not_run"]
    reason: str = ""
    provider: str
    model: str
    duration_ms: int | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    offline: bool = False
    openminion_version: str | None = None
    findings: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("block", "name", "provider")
    @classmethod
    def _id_form(cls, v: str) -> str:
        if not _ID_RE.fullmatch(v):
            raise ValueError(f"{v!r} is not a plain identifier (letters, digits, _ and -)")
        return v

    @field_validator("reason")
    @classmethod
    def _one_line(cls, v: str) -> str:
        if "\n" in v or "\r" in v:
            raise ValueError("reason must be one line")
        return v

    @field_validator("duration_ms")
    @classmethod
    def _duration(cls, v: int | None) -> int | None:
        if v is not None and (isinstance(v, bool) or v < 0):
            raise ValueError("duration_ms must be a non-negative integer")
        return v

    def check_consistency(self) -> list[str]:
        """Rules beyond field types; the empty list means consistent."""
        problems = []
        if self.status != "worked" and not self.reason.strip():
            problems.append(f"status {self.status} needs a reason")
        if self.offline and self.provider != ECHO:
            problems.append(f"offline result claims non-echo provider {self.provider!r}")
        if self.provider == ECHO and not self.offline:
            problems.append("echo result is not marked offline")
        return problems


@dataclass
class ProbeContext:
    home: Path
    provider: str
    model: str
    log: FindingsLog
    timeout_s: int
    scratch: Path


@runtime_checkable
class Probe(Protocol):
    block: str
    name: str
    needs_live: bool

    def run(self, ctx: ProbeContext) -> ProbeResult: ...


def load_probe(path: str) -> Probe:
    """Import "module:attribute"; a class is instantiated with no arguments."""
    module_name, sep, attr = path.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"probe path {path!r} is not module:attribute")
    obj = getattr(importlib.import_module(module_name), attr)
    if isinstance(obj, type):
        obj = obj()
    for field in ("block", "name", "needs_live", "run"):
        if not hasattr(obj, field):
            raise ValueError(f"probe {path} has no {field!r}")
    return obj


def probe_path(probe: Any) -> str:
    """Import path of a probe: an explicit `import_path` attribute, a path string as given, or the
    probe's class (which must be importable and constructible without arguments)."""
    if isinstance(probe, str):
        return probe
    explicit = getattr(probe, "import_path", None)
    if isinstance(explicit, str):
        return explicit
    cls = type(probe)
    return f"{cls.__module__}:{cls.__qualname__}"


# -- child side ----------------------------------------------------------------------------

def run_in_child(spec: dict[str, Any]) -> None:
    """Executed by hallmarked.probes.runner: run one probe and write its raw result to spec['out']."""
    for p in spec.get("sys_path", []):
        if p and p not in sys.path:
            sys.path.append(p)
    try:
        probe = load_probe(spec["probe"])
        ctx = ProbeContext(home=Path(spec["home"]), provider=spec["provider"], model=spec["model"],
                           log=FindingsLog(Path(spec["findings"])), timeout_s=int(spec["timeout_s"]),
                           scratch=Path(spec["scratch"]))
        result = probe.run(ctx)
        data = result.model_dump(mode="json") if isinstance(result, BaseModel) else dict(result)
    except Exception as exc:  # noqa: BLE001 - a probe that raises is a failed probe
        data = {"status": "failed", "reason": f"{type(exc).__name__}: {exc}", "details": {}}
    Path(spec["out"]).write_text(json.dumps(data, default=str), encoding="utf-8")


# -- parent side ---------------------------------------------------------------------------

def _one_line(text: str, secrets: Iterable[str]) -> str:
    return " ".join(scrub(str(text), secrets).split())[:_REASON_MAX]


def _kill(proc: subprocess.Popen) -> None:
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except (OSError, ProcessLookupError):
        pass
    try:
        proc.wait(timeout=_KILL_GRACE_S)
    except subprocess.TimeoutExpired:
        pass


def _read_findings(path: Path, secrets: tuple[str, ...]) -> list[dict]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict] = []
    for line in lines[:_MAX_FINDINGS]:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(_scrub_leaves(rec, secrets))
    return out


def _tail(path: Path, secrets: tuple[str, ...]) -> str:
    try:
        text = path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return scrub(text, secrets)[-_STDOUT_TAIL:]


def _run_one(probe: Any, ppath: str, provider: str, model: str, home: Path, scratch: Path,
             timeout_s: int, secrets: tuple[str, ...]) -> ProbeResult:
    offline = provider == ECHO
    base = dict(block=probe.block, name=probe.name, provider=provider, model=model, offline=offline,
                openminion_version=openminion_version())
    if probe.needs_live and offline:
        return ProbeResult(status="not_run", reason="needs a live provider",
                           duration_ms=0, **base)
    scratch.mkdir(parents=True)
    spec_path, out_path = scratch / "spec.json", scratch / "result.json"
    stdout_path, stderr_path = scratch / "stdout.txt", scratch / "stderr.txt"
    findings_path = scratch / "findings.jsonl"
    spec_path.write_text(json.dumps({
        "probe": ppath, "home": str(home), "provider": provider, "model": model,
        "findings": str(findings_path), "timeout_s": timeout_s, "scratch": str(scratch / "work"),
        "out": str(out_path), "sys_path": [p for p in sys.path if p]}), encoding="utf-8")
    (scratch / "work").mkdir()
    start = time.perf_counter()
    timed_out = False
    exit_code: int | None = None
    try:
        env = clean_env(home, provider)
        with open(stdout_path, "wb") as so, open(stderr_path, "wb") as se:
            proc = subprocess.Popen([sys.executable, "-m", "hallmarked.probes.runner", str(spec_path)],
                                    env=env, stdin=subprocess.DEVNULL, stdout=so, stderr=se,
                                    start_new_session=True)
            try:
                exit_code = proc.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill(proc)
    except OSError as exc:
        return ProbeResult(status="failed", reason=_one_line(f"could not start probe: {exc}", secrets),
                           duration_ms=int((time.perf_counter() - start) * 1000), **base)
    duration_ms = int((time.perf_counter() - start) * 1000)
    findings = _read_findings(findings_path, secrets)
    stdout_tail = _tail(stdout_path, secrets).strip()

    status, reason, details = "failed", "", {}
    if timed_out:
        reason = "timeout"
    else:
        try:
            raw = json.loads(out_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("result is not an object")
            status, reason = raw.get("status"), str(raw.get("reason") or "")
            details = raw.get("details") if isinstance(raw.get("details"), dict) else {}
            if status not in PROBE_STATUSES:
                status, reason, details = "failed", f"probe returned unknown status {raw.get('status')!r}", {}
        except (OSError, ValueError) as exc:
            err = _tail(stderr_path, secrets).strip().splitlines()
            reason = f"probe process exited {exit_code} without a result" + (f": {err[-1]}" if err else "")
            if not err:
                reason += f" ({type(exc).__name__})"
    details = _scrub_leaves(details, secrets)
    if stdout_tail:
        details = {**details, "stdout_tail": stdout_tail}
    if status == "failed" and not reason.strip():
        reason = "probe failed without a reason"
    if status != "worked" and not reason.strip():
        reason = f"probe reported {status} without a reason"
    try:
        return ProbeResult(status=status, reason=_one_line(reason, secrets), duration_ms=duration_ms,
                           details=details, findings=findings, **base)
    except ValueError as exc:  # e.g. details not JSON-shaped as a dict of Any: still close the bundle
        return ProbeResult(status="failed", reason=_one_line(f"invalid probe result: {exc}", secrets),
                           duration_ms=duration_ms, findings=findings, **base)


def run_probes(probes: Iterable[Any], homes: dict[str, Path], out: Path, key: bytes | None, *,
               allow_echo: bool, timeout_s: int, models: dict[str, str] | None = None,
               setup_errors: dict[str, str] | None = None, job_extra: dict[str, Any] | None = None) -> Path:
    """Run every probe against every provider in `homes` and write a signed probe bundle.

    `probes`: probe objects or "module:attribute" strings. `homes`: provider -> prepared home.
    `models`: provider -> model name (default: the provider name for echo, "unknown" otherwise).
    `setup_errors`: provider -> reason its home could not be prepared; its probes are recorded
    `not_run` with that reason. The bundle is written to out/bundle (out may hold prepared homes but no bundle); the
    scratch folder out/scratch is removed afterwards. Returns the bundle folder. A probe that
    raises, hangs or prints a secret never prevents the bundle from closing."""
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or timeout_s < 1:
        raise ValueError("timeout_s must be a positive integer")
    providers = sorted(set(homes) | set(setup_errors or {}))
    if not providers:
        raise ValueError("no providers to probe")
    if ECHO in providers and not allow_echo:
        raise ValueError("provider 'echo' is only allowed with allow_echo")
    for p in providers:
        if not _ID_RE.fullmatch(p):
            raise ValueError(f"provider {p!r} is not a plain identifier")
    loaded = []
    for probe in probes:
        ppath = probe_path(probe)
        obj = load_probe(ppath) if isinstance(probe, str) else probe
        loaded.append((obj, ppath))
    keys = [(o.block, o.name) for o, _ in loaded]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate probe block/name")
    for block, name in keys:
        if not _ID_RE.fullmatch(block) or not _ID_RE.fullmatch(name):
            raise ValueError(f"probe {block!r}.{name!r} is not a plain identifier")
    models = models or {}
    secrets = tuple(v for n, v in os.environ.items() if n.upper().endswith(("_API_KEY", "_KEY", "_TOKEN",
                                                                             "_SECRET", "_PASSWORD")) and len(v) >= 6)
    out = Path(out)
    job = {"id": out.resolve().name, "kind": "probe", "checks_version": CHECKS_VERSION,
           "offline": all(p == ECHO for p in providers), "providers": providers,
           "models": {p: models.get(p, ECHO if p == ECHO else "unknown") for p in providers},
           "probes": [{"block": o.block, "name": o.name, "needs_live": bool(o.needs_live)} for o, _ in loaded],
           "timeout_s": timeout_s, "openminion_version": openminion_version(),
           "created_at": datetime.now(timezone.utc).strftime(CREATED_AT_FORMAT)}
    job = {**(job_extra or {}), **job}
    out.mkdir(parents=True, exist_ok=True)
    scratch_root = out / "scratch"
    try:
        writer = BundleWriter(out / "bundle", job)
        for provider in providers:
            model = job["models"][provider]
            for n, (probe, ppath) in enumerate(loaded):
                if provider in (setup_errors or {}):
                    result = ProbeResult(
                        block=probe.block, name=probe.name, provider=provider, model=model,
                        status="not_run", reason=_one_line(setup_errors[provider], secrets),
                        offline=provider == ECHO, openminion_version=openminion_version())
                else:
                    result = _run_one(probe, ppath, provider, model, Path(homes[provider]),
                                      scratch_root / f"{provider}.{n}", timeout_s, secrets)
                writer.add_json(f"probes/{probe.block}.{probe.name}.{provider}.json",
                                result.model_dump(mode="json"), kind="probe_result")
        writer.close(key)
    finally:
        shutil.rmtree(scratch_root, ignore_errors=True)
    return out / "bundle"
