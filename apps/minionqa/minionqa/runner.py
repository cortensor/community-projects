"""Case execution across providers.

Providers:
  echo    OpenMinion echo provider — pipeline bring-up, never calls tools.
  ollama  Local Ollama model via OpenMinion (real tool trajectories).
  fake    Deterministic scripted stand-in that replays each case's
          expected trajectory. For harness self-tests and demos only;
          clearly labelled in reports, never presented as a model run.

Real providers run in an isolated work directory holding
.openminion/agents.json (created with `openminion config init`, then
patched: native tool-call strategy and raised timeouts for local
models — see README "What We Learned"). Each case gets its own
session_id so cases cannot pollute each other.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .cases import Case, Suite
from .tools import EXAMPLE_TOOLS, recorded_calls, reset_recorder
from .trajectory import CaseVerdict, ToolCall, check_case

PROXY_VARS = [
    "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
    "ALL_PROXY", "all_proxy",
]


@dataclass
class CaseResult:
    case_id: str
    provider: str
    verdict: CaseVerdict | None
    answer: str = ""
    trajectory: list[ToolCall] = field(default_factory=list)
    elapsed_s: float = 0.0
    error: str | None = None
    session_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.error is None and bool(self.verdict and self.verdict.passed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "provider": self.provider,
            "passed": self.passed,
            "error": self.error,
            "elapsed_s": round(self.elapsed_s, 2),
            "session_id": self.session_id,
            "answer": self.answer,
            "trajectory": [c.to_dict() for c in self.trajectory],
            "checks": [
                {"name": c.name, "passed": c.passed, "detail": c.detail}
                for c in (self.verdict.checks if self.verdict else [])
            ],
            "metadata": self.metadata,
        }


def _prepare_workdir(workdir: Path, provider: str, model: str | None) -> Path:
    """Create/patch .openminion/agents.json inside workdir."""
    workdir.mkdir(parents=True, exist_ok=True)
    config_path = workdir / ".openminion" / "agents.json"
    if not config_path.exists():
        init_provider = provider if provider in {"echo", "ollama"} else "echo"
        subprocess.run(
            [sys.executable, "-m", "openminion", "config", "init",
             "--provider", init_provider],
            cwd=workdir, check=True, capture_output=True, text=True,
        )
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    cfg.setdefault("agents", {}).setdefault("openminion", {})["provider"] = provider
    runtime = cfg.setdefault("runtime", {})
    # Local small models are slow: one OpenMinion turn is several LLM
    # calls with ~2-3k-token prompts. Default 90s chat timeout aborts
    # every real turn on CPU hardware.
    runtime["chat_turn_timeout_seconds"] = 600.0
    runtime["brain_turn_timeout_seconds"] = 900.0
    if provider == "ollama":
        ollama = cfg.setdefault("providers", {}).setdefault("ollama", {})
        if model:
            ollama["model"] = model
        # Default "fallback" strategy text-parses tool calls; small
        # models then answer from memory and never call tools.
        ollama["tool_call_strategy"] = "native"
        ollama["timeout_seconds"] = 300
    config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return workdir


def _run_case_openminion(
    suite: Suite, case: Case, provider: str, workdir: Path
) -> CaseResult:
    from openminion import Agent

    session_id = f"minionqa-{provider}-{case.id}-{uuid.uuid4().hex[:8]}"
    reset_recorder()
    t0 = time.time()
    try:
        agent = Agent(
            instructions=suite.instructions,
            tools=EXAMPLE_TOOLS,
            session_id=session_id,
        )
        result = agent.run(case.prompt)
        answer = getattr(result, "text", "") or ""
        meta = getattr(result, "metadata", {}) or {}
        keep = {
            k: meta[k]
            for k in ("tool_calls_count", "tool_errors", "brain_status",
                      "llm_call_counts_by_purpose")
            if isinstance(meta, dict) and k in meta
        }
        error = None
    except Exception as exc:  # a crashed turn is a case error, not a harness crash
        answer, keep = "", {}
        error = f"{type(exc).__name__}: {exc}"
    elapsed = time.time() - t0
    trajectory = recorded_calls()
    verdict = check_case(case, trajectory, answer) if error is None else None
    return CaseResult(
        case_id=case.id, provider=provider, verdict=verdict, answer=answer,
        trajectory=trajectory, elapsed_s=elapsed, error=error,
        session_id=session_id, metadata=keep,
    )


def _run_case_fake(suite: Suite, case: Case) -> CaseResult:
    """Replay the expected trajectory deterministically (self-test only)."""
    t0 = time.time()
    trajectory = [
        ToolCall(tool=e.tool, args=dict(e.args), result="(fake)")
        for e in case.expect.tool_calls
    ]
    answer = " ".join(case.expect.answer_contains) or "done"
    verdict = check_case(case, trajectory, answer)
    return CaseResult(
        case_id=case.id, provider="fake", verdict=verdict, answer=answer,
        trajectory=trajectory, elapsed_s=time.time() - t0,
        session_id="fake", metadata={"scripted": True},
    )


def run_suite(
    suite: Suite,
    providers: list[str],
    workdir: Path,
    model: str | None = None,
    only: set[str] | None = None,
) -> list[CaseResult]:
    cases = [c for c in suite.cases if only is None or c.id in only]
    results: list[CaseResult] = []
    for provider in providers:
        if provider == "fake":
            results.extend(_run_case_fake(suite, c) for c in cases)
            continue
        provider_dir = _prepare_workdir(workdir / provider, provider, model)
        old_cwd = Path.cwd()
        saved_env = {
            k: os.environ.get(k) for k in PROXY_VARS + ["NO_PROXY", "no_proxy"]
        }
        try:
            os.chdir(provider_dir)
            if provider == "ollama":
                # httpx chokes parsing NO_PROXY entries like [::1] when a
                # proxy env is present; local Ollama needs no proxy anyway.
                for k in PROXY_VARS:
                    os.environ.pop(k, None)
                os.environ["NO_PROXY"] = "127.0.0.1,localhost"
                os.environ["no_proxy"] = "127.0.0.1,localhost"
            for case in cases:
                print(f"[{provider}] running {case.id} ...", flush=True)
                results.append(
                    _run_case_openminion(suite, case, provider, provider_dir)
                )
        finally:
            os.chdir(old_cwd)
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    return results
