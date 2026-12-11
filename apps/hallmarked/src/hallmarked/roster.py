"""Roster: which workers, providers and models a job uses, the spec's roster rules, and preflight."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from hallmarked.findings import scrub
from hallmarked.worker import clean_env, openminion_cli

ECHO = "echo"
DEFAULT_CONCURRENCY = 2
_PREFLIGHT_TIMEOUT_S = 600
_MSG_TAIL = 300


def normalise_model(model: str) -> str:
    """Identity of a model across providers: lowercase, provider prefix such as 'openai/' removed."""
    return model.strip().lower().rsplit("/", 1)[-1]


def normalise_provider(provider: str) -> str:
    return provider.strip().lower()


class WorkerSpec(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)

    @field_validator("provider")
    @classmethod
    def _provider_form(cls, v: str) -> str:
        v = normalise_provider(v)
        if not v:
            raise ValueError("provider must not be blank")
        return v

    @field_validator("model")
    @classmethod
    def _model_form(cls, v: str) -> str:
        if not normalise_model(v):
            raise ValueError("model must not be blank (or only a provider prefix)")
        return v


class Roster(BaseModel):
    workers: list[WorkerSpec]
    judges: list[WorkerSpec] = Field(default_factory=list)
    concurrency: dict[str, int] = Field(default_factory=lambda: {"cortensor-portal": 1})

    @model_validator(mode="after")
    def _unique_ids(self) -> "Roster":
        ids = [w.id for w in self.workers] + [j.id for j in self.judges]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate worker or judge ids: {dupes}")
        return self

    @field_validator("concurrency")
    @classmethod
    def _positive(cls, v: dict[str, int]) -> dict[str, int]:
        if any(n < 1 for n in v.values()):
            raise ValueError("concurrency limits must be at least 1")
        return {normalise_provider(k): n for k, n in v.items()}

    def concurrency_for(self, provider: str) -> int:
        return self.concurrency.get(normalise_provider(provider), DEFAULT_CONCURRENCY)


class RosterVerdict(BaseModel):
    ok: bool
    reduced: bool = False
    offline: bool = False
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def load_roster(path: Path) -> Roster:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: roster must be a mapping with a `workers` list")
    return Roster.model_validate(data)


def check_roster(roster: Roster, allow_echo: bool) -> RosterVerdict:
    """Apply the spec's roster rules (providers are already normalised by WorkerSpec).

    Needs two different models on two different providers; the same model through two providers
    counts once. `reduced` means more worker slots than distinct models. `echo` needs allow_echo,
    marks the job offline and waives the two-provider rule, but echo workers are never mixed with
    live providers (that would let a live worker ride on the waiver), with or without the flag.

    With judges listed, every worker needs an eligible judge pair (judging.assign_judges) or the
    roster fails; a worker whose pair leaves no eligible second opinion only gets a warning (its
    split findings go to the human gate).
    """
    reasons: list[str] = []
    workers = roster.workers
    if not workers:
        return RosterVerdict(ok=False, reasons=["roster has no workers"])
    judges = roster.judges
    everyone = workers + judges
    echo = [w for w in everyone if w.provider == ECHO]
    offline = bool(echo) and allow_echo
    if echo and not allow_echo:
        reasons.append("provider 'echo' is only allowed with --allow-echo")
    if echo and len(echo) != len(everyone):
        reasons.append("echo workers and judges cannot be mixed with live providers")
    models = {normalise_model(w.model) for w in workers}
    providers = {w.provider for w in workers}
    if not offline:
        if len(models) < 2:
            reasons.append("need at least two different models "
                           "(the same model through two providers counts once)")
        if len(providers) < 2:
            reasons.append("need at least two different providers")
    if judges:
        if len(judges) < 2:
            reasons.append("need at least two judges")
        elif len({normalise_model(j.model) for j in judges}) < 2:
            reasons.append("need at least two different judge models "
                           "(the same model through two providers counts once)")
        elif not offline and len({j.provider for j in judges}) < 2:
            reasons.append("need judges on at least two different providers")
    warnings: list[str] = []
    if len(judges) >= 2:
        from hallmarked.judging import assign_judges, pick_second_opinion  # judging imports this module
        pool = [*judges, *workers]
        for w in workers:
            pair = assign_judges(w.model, list(judges), allow_same_provider=offline)
            if pair is None:
                reasons.append(f"no eligible judge pair for worker {w.id}")
            elif pick_second_opinion(w.model, pair, pool) is None:
                warnings.append(f"no eligible second opinion for worker {w.id}; splits go to the human gate")
    reduced = len(models) < len(workers)
    return RosterVerdict(ok=not reasons, reduced=reduced,
                         offline=offline, reasons=reasons, warnings=warnings)


def _failed(reason: str, checks: list[dict] | None = None, summary: Any = None) -> dict:
    return {"ok": False, "summary": summary if isinstance(summary, dict) else {},
            "failed_checks": checks or [], "reason": scrub(reason)[:_MSG_TAIL * 2]}


def preflight(worker_home: Path, timeout_s: float = _PREFLIGHT_TIMEOUT_S, provider: str | None = None) -> dict:
    """Run `openminion doctor --check-turn --json` for one worker home. Never raises.

    The check turn is a real (paid) model call for a live provider."""
    try:
        env = clean_env(Path(worker_home), provider)
        argv = [openminion_cli(), "doctor", "--check-turn", "--json"]
    except Exception as exc:  # noqa: BLE001 - preflight must never raise
        return _failed(f"doctor could not be prepared: {type(exc).__name__}: {exc}")
    try:
        done = subprocess.run(argv, env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout_s, stdin=subprocess.DEVNULL)
    except Exception as exc:  # noqa: BLE001 - preflight must never raise
        return _failed(f"doctor failed to run: {type(exc).__name__}: {exc}")
    try:
        data = json.loads(done.stdout)
    except ValueError:
        tail = scrub((done.stdout.strip() or done.stderr.strip()))[-_MSG_TAIL:]
        return _failed(f"doctor exited {done.returncode} without JSON on stdout: {tail}")
    if not isinstance(data, dict):
        return _failed(f"doctor exited {done.returncode} with non-object JSON")
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    checks = [c for c in data.get("checks") or [] if isinstance(c, dict)]
    failed = [{"name": scrub(str(c.get("id") or c.get("name") or "?")),
               "message": scrub(str(c.get("message") or c.get("summary") or ""))[:_MSG_TAIL]}
              for c in checks if c.get("status") == "fail"]
    ok = summary.get("ok") is True and not failed and done.returncode == 0
    out = {"ok": ok, "summary": summary, "failed_checks": failed}
    if not ok:
        why = []
        if done.returncode != 0:
            why.append(f"doctor exited {done.returncode}")
        if summary.get("ok") is not True:
            why.append("summary.ok is not true")
        if failed:
            why.append(f"{len(failed)} failing check(s)")
        out["reason"] = "; ".join(why)
    return out
