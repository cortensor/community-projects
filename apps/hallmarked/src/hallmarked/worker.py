"""Reviewer worker: one OS process, one OpenMinion Agent turn, one output file.

    python -m hallmarked.worker SPEC_FILE

The spec is JSON written by the orchestrator:
  job_dir, worker, attempt, provider, model, repo_dir, base_sha, head_sha,
  rubric_dir, skill_dir (str|null; folder whose SKILL.md is the instructions, default rubric_dir),
  home (str|null; absolute <job_dir>/homes/<id>[.judge], default <job_dir>/homes/<worker>),
  home_prepared (bool; the orchestrator already prepared the home: the worker only checks its marker),
  role ("reviewer" default | "judge"), message (str; the whole message of a judge), out_name (str|null;
  output file stem, default <worker>.attempt<n>), feedback (str|null), message_file (str|null; offline test hook,
  its text is the whole message), turn_timeout_s (float|null; passed to agent.run),
  lessons (str|null; reviewer only, see hallmarked.lessons), memory ("fallback:lessons_file" default:
  the lessons are appended to the instructions | "used": they are pinned as an OpenMinion memory block
  instead, only for providers a verified probe showed memory reaching turns).
  kind ("triage" | absent): issue triage; the reviewer then reads `triage_dir` (a triage snapshot
  folder, hallmarked.triage) instead of repo_dir/base_sha, with the triage tools and message.
Judges get no snapshot tools and need no repository.
Output: <job_dir>/out/<out_name>.json with worker, attempt, reply,
error, stats, run_id, elapsed_s, openminion_version. Exit 0 when a reply was
written, 1 when an error was written.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from hallmarked.findings import FindingsLog, openminion_version, scrub

MARKER = ".hallmarked-prepared.json"
SKILL_MESSAGE = ("Use the hallmarked-code-review skill to review the pull request in this snapshot. "
                 "Use the snapshot tools to read changed files and diffs. Reply with only the review JSON.")
_CLI_TIMEOUT_S = 600
_ERR_TAIL = 1500
FEEDBACK_MAX = 4000
_TRUNCATED = "\n[feedback truncated]"
ROLES = ("reviewer", "judge")
MEMORY_USED = "used"  # hallmarked.lessons.MEMORY_USED; not imported here so the worker stays light
LESSONS_SEPARATOR = "\n\n"
# Plan 0 (S5) pinned into both stores because which one a turn reads is not known; the memory probe does the same.
MEMORY_STORES = (Path(".openminion") / "memory" / "memory.db", Path(".openminion") / "state" / "brain" / "memory.db")
JUDGE_RUNTIME = {"memory_enabled": False, "memory_dynamic_retrieval_enabled": False}
# Used when OpenMinion's setup catalog cannot be imported.
_FALLBACK_CREDENTIAL_ENV = {
    "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY",
    "cerebras": "CEREBRAS_API_KEY", "groq": "GROQ_API_KEY", "cortensor-portal": "CORTENSOR_API_KEY",
    "cortensor-router": "CORTENSOR_API_KEY", "minimax": "MINIMAX_API_KEY", "kimi": "MOONSHOT_API_KEY",
    "zai": "ZAI_API_KEY", "zai-coding": "ZAI_API_KEY", "deepseek": "DEEPSEEK_API_KEY",
    "qwen-dashscope": "DASHSCOPE_API_KEY", "gemini": "GEMINI_API_KEY", "xai": "XAI_API_KEY",
    "mistral": "MISTRAL_API_KEY", "together": "TOGETHER_API_KEY",
    "custom-openai-compatible": "OPENAI_COMPATIBLE_API_KEY",
    "custom-anthropic-compatible": "ANTHROPIC_COMPATIBLE_API_KEY",
}


class WorkerSetupError(RuntimeError):
    pass


def openminion_cli() -> str:
    return os.path.join(os.path.dirname(sys.executable), "openminion")


def _credential_envs() -> dict[str, str]:
    """provider id -> credential env var name, from OpenMinion's setup catalog when importable."""
    try:
        from openminion.modules.llm.setup_catalog import list_setup_presets
        found = {p.preset_id: p.credential_env for p in list_setup_presets() if p.credential_env}
    except Exception:  # noqa: BLE001 - any import or catalog problem: use the static list
        return dict(_FALLBACK_CREDENTIAL_ENV)
    return found or dict(_FALLBACK_CREDENTIAL_ENV)


def clean_env(home: Path, provider: str | None) -> dict[str, str]:
    """Environment for an openminion subprocess: no inherited OPENMINION_* settings, OPENMINION_HOME
    set to `home`, and no credential variable of any provider other than `provider`."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENMINION_")}
    creds = _credential_envs()
    keep = creds.get(provider) if provider else None
    for name in set(creds.values()):
        if name != keep:
            env.pop(name, None)
    from hallmarked.mcp_server import PUBLISH_ENV
    env.pop(PUBLISH_ENV, None)  # plugin.hallmarked.* registers only through serve_env
    env["OPENMINION_HOME"] = str(home)
    return env


def _skill_name(text: str) -> str:
    m = re.match(r"---\s*\n(.*?)\n---", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if line.startswith("name:"):
                return line.split(":", 1)[1].strip().strip("'\"")
    raise WorkerSetupError("rubric SKILL.md has no `name:` in its front matter")


def _run_cli(home: Path, log: FindingsLog, block: str, operation: str, provider: str, model: str,
             args: list[str]) -> str:
    env = clean_env(home, provider)
    argv = [openminion_cli(), *args]
    with log.call(block, operation, provider, model) as rec:
        try:
            done = subprocess.run(argv, env=env, capture_output=True, text=True,
                                  timeout=_CLI_TIMEOUT_S, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise WorkerSetupError(scrub(f"openminion {operation} failed to run: "
                                         f"{type(exc).__name__}: {exc}")[-_ERR_TAIL:]) from exc
        rec["exit_code"] = done.returncode
        if done.returncode != 0:
            tail = scrub("\n".join(x.strip() for x in (done.stdout, done.stderr) if x and x.strip()))[-_ERR_TAIL:]
            raise WorkerSetupError(f"openminion {operation} exited {done.returncode}: {tail}")
    return done.stdout


def _json_out(stdout: str, operation: str) -> dict:
    try:
        data = json.loads(stdout)
    except ValueError as exc:
        raise WorkerSetupError(f"openminion {operation} did not print JSON: "
                               f"{scrub(stdout.strip())[-300:]}") from exc
    if not isinstance(data, dict):
        raise WorkerSetupError(f"openminion {operation} printed a non-object JSON value")
    return data


def _read_marker(home: Path) -> dict:
    try:
        data = json.loads((home / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def prepare_home(home: Path, provider: str, model: str, rubric_dir: Path,
                 log: FindingsLog | None = None, max_steps: int | None = None,
                 role: str = "reviewer") -> None:
    """Idempotent: config init, provider setup (not for echo) and skill ingest/admit, once per home.
    With `max_steps`, runtime.agent_loop_max_steps in the home's agents.json is set to it. For
    role "judge", runtime.memory_enabled and memory_dynamic_retrieval_enabled are set to false so
    no memory from an earlier call reaches a judge.

    The marker records only real providers (echo runs no setup), so a home first prepared
    with echo can later be set up for a real provider; the reverse is refused.
    """
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    log = log or FindingsLog(home / "setup-findings.jsonl")
    skill_text = (Path(rubric_dir) / "SKILL.md").read_text(encoding="utf-8")
    skill_sha = hashlib.sha256(skill_text.encode("utf-8")).hexdigest()
    marker = _read_marker(home)
    if provider == "echo" and marker.get("provider"):
        raise WorkerSetupError(f"home {home} was set up for provider {marker['provider']!r}; "
                               "refusing to run it as 'echo' (never mix echo and live)")
    run = lambda block, op, args: _run_cli(home, log, block, op, provider, model, args)  # noqa: E731

    if not (home / ".openminion" / "agents.json").is_file():
        run("setup", "config init", ["config", "init"])
        marker = {}  # a fresh config invalidates any stale marker
    if provider != "echo" and not (marker.get("provider") == provider and marker.get("model") == model):
        run("setup", "setup", ["setup", "--no-chat", "--provider", provider, "--model", model])
        marker = {**marker, "provider": provider, "model": model}
        _write_marker(home, marker)
    if role not in ROLES:
        raise WorkerSetupError(f"unknown worker role {role!r}")
    if max_steps is not None:
        _set_max_steps(home, max_steps)
    if role == "judge":
        _set_runtime(home, JUDGE_RUNTIME)
    if marker.get("skill_sha256") == skill_sha and marker.get("skill_version_hash"):
        return

    name = _skill_name(skill_text)
    src = home / "skills-src" / name / "SKILL.md"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(skill_text, encoding="utf-8")
    info = _json_out(run("skills", "skill ingest", ["skill", "ingest", "--file", str(src),
                                                    "--scope", "global", "--trust", "trusted_local"]),
                     "skill ingest")
    skill_id, version_hash = info.get("skill_id"), info.get("version_hash")
    if not info.get("ok") or not skill_id or not version_hash:
        raise WorkerSetupError(f"skill ingest gave no skill_id/version_hash: {scrub(json.dumps(info))[:300]}")
    listing = _json_out(run("skills", "skill list", ["skill", "list", "--json"]), "skill list")
    active = next((s.get("version_hash") for s in listing.get("skills") or []
                   if isinstance(s, dict) and s.get("skill_id") == skill_id), None)
    if active != version_hash:
        run("skills", "skill admit", [
            "skill", "admit", "--skill-id", skill_id, "--version-hash", version_hash,
            "--expected-active-version-hash", active or "none",
            "--target-status", "verified", "--reason", "hallmarked rubric",
            "--verification-check", "manual_review", "--verification-result", "passed",
            "--verification-evidence-ref", f"rubric-sha256:{skill_sha}"])
    _write_marker(home, {**marker, "skill_id": skill_id, "skill_version_hash": version_hash,
                         "skill_sha256": skill_sha})


def _write_marker(home: Path, data: dict) -> None:
    (home / MARKER).write_text(json.dumps(data, indent=2), encoding="utf-8")


def _set_max_steps(home: Path, max_steps: int) -> None:
    if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 1:
        raise WorkerSetupError(f"max_steps must be a positive integer, got {max_steps!r}")
    _set_runtime(home, {"agent_loop_max_steps": max_steps})


def _set_runtime(home: Path, values: dict) -> None:
    """Set runtime.<key> in the home's agents.json; system.runtime.<key> would override it, so it is removed."""
    path = home / ".openminion" / "agents.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkerSetupError(f"cannot read {path}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(cfg, dict) or not isinstance(cfg.setdefault("runtime", {}), dict):
        raise WorkerSetupError(f"{path} has no runtime object")
    cfg["runtime"].update(values)
    system_runtime = (cfg.get("system") or {}).get("runtime") if isinstance(cfg.get("system"), dict) else None
    if isinstance(system_runtime, dict):
        for key in values:
            system_runtime.pop(key, None)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _plain(obj: Any) -> Any:
    """JSON-safe copy of result.stats (a dict or an object)."""
    if hasattr(obj, "model_dump"):
        obj = obj.model_dump()
    elif hasattr(obj, "__dict__") and not isinstance(obj, dict):
        obj = vars(obj)
    return json.loads(json.dumps(obj, default=str))


def _write_out(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def build_message(feedback: str | None, message_file: str | None, base: str = SKILL_MESSAGE) -> str:
    """The turn's user message (`base`, the code-review message unless given); revision feedback
    goes here (never into the instructions), capped at FEEDBACK_MAX characters including the
    truncation marker."""
    if message_file:
        return Path(message_file).read_text(encoding="utf-8")
    if not feedback:
        return base
    if len(feedback) > FEEDBACK_MAX:
        feedback = feedback[:FEEDBACK_MAX - len(_TRUNCATED)] + _TRUNCATED
    return f"{base}\n\n{feedback}"




def _skill_dir(spec: dict) -> Path:
    return Path(spec.get("skill_dir") or spec["rubric_dir"])


def out_name(spec: dict) -> str:
    name = spec.get("out_name") or f"{spec['worker']}.attempt{int(spec['attempt'])}"
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", name):
        raise WorkerSetupError(f"unsafe out_name {name!r}")
    return name


def agent_arguments(spec: dict) -> dict:
    """instructions, tools and message for the Agent turn. Reviewers get the snapshot tools and
    SKILL_MESSAGE (+ feedback); judges get no tools and the spec's own message."""
    role = spec.get("role") or "reviewer"
    if role not in ROLES:
        raise WorkerSetupError(f"unknown worker role {role!r}")
    instructions = (_skill_dir(spec) / "SKILL.md").read_text(encoding="utf-8")
    lessons = spec.get("lessons") or ""
    if role == "reviewer" and lessons and spec.get("memory") != MEMORY_USED:
        instructions += LESSONS_SEPARATOR + lessons
    if role == "judge":
        message = spec.get("message_file") and build_message(None, spec["message_file"]) or spec.get("message")
        if not isinstance(message, str) or not message.strip():
            raise WorkerSetupError("a judge spec needs `message` (or message_file for echo)")
        return {"instructions": instructions, "tools": [], "message": message}
    if spec.get("kind") == "triage":
        from hallmarked.triage import TRIAGE_MESSAGE, TriageSnapshot, build_triage_tools

        snap = TriageSnapshot(Path(spec["triage_dir"]))
        return {"instructions": instructions, "tools": build_triage_tools(snap),
                "message": build_message(spec.get("feedback"), spec.get("message_file"), TRIAGE_MESSAGE)}
    if spec.get("kind") is not None:
        raise WorkerSetupError(f"unknown job kind {spec['kind']!r}")
    from hallmarked.snapshot import GitSnapshot
    from hallmarked.tools import build_agent_tools

    src = GitSnapshot(Path(spec["repo_dir"]), spec["base_sha"], spec["head_sha"])
    return {"instructions": instructions, "tools": build_agent_tools(src),
            "message": build_message(spec.get("feedback"), spec.get("message_file"))}


_HOME_NAME_RE = re.compile(r"[A-Za-z0-9_-]+(\.judge)?")


def home_for(spec: dict) -> Path:
    """The OpenMinion home of this call: spec["home"] when given (the orchestrator passes
    <job_dir>/homes/<id>.judge for every judge-role call), else <job_dir>/homes/<worker>.
    An explicit home must be an absolute path directly under <job_dir>/homes."""
    homes = Path(os.path.normpath(Path(spec["job_dir"]) / "homes"))
    given = spec.get("home")
    if not given:
        return homes / spec["worker"]
    path = Path(os.path.normpath(given))
    if not Path(given).is_absolute() or path.parent != homes or not _HOME_NAME_RE.fullmatch(path.name):
        raise WorkerSetupError(f"spec home must be <job_dir>/homes/<id> or <id>.judge, got {given!r}")
    return path


def _require_prepared(home: Path, skill_dir: Path) -> None:
    skill_sha = hashlib.sha256((skill_dir / "SKILL.md").read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    marker = _read_marker(home)
    if marker.get("skill_sha256") != skill_sha or not marker.get("skill_version_hash"):
        raise WorkerSetupError(f"home {home.name} is not prepared for this skill (the orchestrator prepares it)")


def pin_lessons(home: Path, text: str, log: FindingsLog, provider: str, model: str) -> None:
    """Pin the lessons as the active_mission memory block in each memory store of `home`."""
    for store in MEMORY_STORES:
        out = _json_out(_run_cli(home, log, "memory", "memory blocks pin", provider, model,
                                 ["memory", "blocks", "--sqlite", str(home / store), "pin", "active_mission", text,
                                  "--agent-id", "openminion"]), "memory blocks pin")
        if not out.get("ok"):
            raise WorkerSetupError("memory blocks pin stored no block")


def run_spec(spec: dict, record: dict) -> None:
    job_dir = Path(spec["job_dir"])
    worker, attempt = spec["worker"], int(spec["attempt"])
    provider, model = spec["provider"], spec["model"]
    home = home_for(spec)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["OPENMINION_HOME"] = str(home)
    log = FindingsLog(job_dir / "findings" / f"{worker}.jsonl")

    args = agent_arguments(spec)  # validates the role and message before any setup call
    role = spec.get("role") or "reviewer"
    if spec.get("home_prepared"):  # run_job prepared and preflighted it; never prepare it here (no races)
        _require_prepared(home, _skill_dir(spec))
    else:
        prepare_home(home, provider, model, _skill_dir(spec), log=log, role=role)
    if role == "reviewer" and spec.get("memory") == MEMORY_USED and spec.get("lessons") and attempt == 1:
        pin_lessons(home, spec["lessons"], log, provider, model)  # once per home; attempt 2 reuses it
    instructions, message = args["instructions"], args["message"]
    turn_timeout = spec.get("turn_timeout_s")
    session_id = f"{job_dir.name}-{worker}"
    if (spec.get("role") or "reviewer") == "judge":  # a fresh session per judge call: no earlier findings in context
        session_id += "-" + hashlib.sha256(out_name(spec).encode("utf-8")).hexdigest()[:16]

    with log.call("agent", "construct", provider, model):
        from openminion import Agent
        agent = Agent(instructions=instructions, tools=args["tools"], session_id=session_id)
    try:
        with log.call("agent", "run", provider, model) as rec:
            result = agent.run(message, session_id=session_id, timeout_seconds=turn_timeout)
            rec["run_id"] = getattr(result, "run_id", None)
            record["reply"] = result.text if isinstance(result.text, str) else str(result.text)
            record["run_id"] = None if getattr(result, "run_id", None) is None else str(result.run_id)
            record["stats"] = _plain(getattr(result, "stats", None) or {})
            rec["tokens"] = record["stats"] if isinstance(record["stats"], dict) else None
    finally:
        with log.call("agent", "close", provider, model):
            agent.close()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    t0 = time.perf_counter()
    record: dict[str, Any] = {"worker": None, "attempt": None, "reply": None, "error": None,
                              "stats": {}, "run_id": None, "elapsed_s": 0.0,
                              "openminion_version": openminion_version()}
    out_path: Path | None = None
    spec: dict = {}
    try:
        if len(argv) != 1:
            raise WorkerSetupError("usage: python -m hallmarked.worker SPEC_FILE")
        spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        record["worker"], record["attempt"] = spec["worker"], int(spec["attempt"])
        out_path = Path(spec["job_dir"]) / "out" / f"{out_name(spec)}.json"
        if spec.get("message_file") and spec["provider"] != "echo":
            raise WorkerSetupError("message_file is an offline test hook and is only honoured for provider 'echo'")
        cleaned = clean_env(home_for(spec), spec["provider"])
        os.environ.clear()  # the in-process Agent reads os.environ
        os.environ.update(cleaned)
        run_spec(spec, record)
    except BaseException as exc:  # noqa: BLE001 - a traceback must never be the only output
        record["reply"] = None
        record["error"] = scrub(f"{type(exc).__name__}: {exc}")[:4000]
    record["elapsed_s"] = round(time.perf_counter() - t0, 3)
    if record["error"] is None and record["reply"] is None:
        record["error"] = "agent returned no reply"
    text = json.dumps(record, ensure_ascii=False, indent=2)
    try:
        if out_path is None:
            raise OSError("no output path")
        _write_out(out_path, record)
    except OSError:
        print(text, file=sys.stderr)
        return 1
    return 1 if record["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
