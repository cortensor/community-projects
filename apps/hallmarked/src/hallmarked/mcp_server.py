"""`hallmarked mcp serve`: Hallmarked's own tools published through OpenMinion's `mcp serve` (stdio).

Route (plan 0 S6 left it untested, task 3 showed it works on 0.1.25): OpenMinion loads tool
registrars from the entry-point group `openminion.modules.tool.runtime.plugins`; pyproject.toml
registers this module's REGISTRAR there as plugin `hallmarked`. External plugin tools must be
named `plugin.<plugin id>.*`, and `mcp serve` publishes them with its `openminion.tool.` prefix.

Every OpenMinion runtime in this environment loads the entry point (it cannot be denied by
policy), so the registrar is inert (provider-only, no tools) unless HALLMARKED_MCP_PUBLISH=1,
which only `hallmarked mcp serve` sets. Reviewer and judge agents therefore never see these tools.

Exactly two tools: `verify_bundle` (offline verify, read-only) and `request_verified_review`,
which only plans a job and returns the `hallmarked review ...` command: it never starts model
work and never touches the network. The serve home is a dedicated OpenMinion home whose
runtime.mcp_publish includes `plugin.hallmarked.*` only (S6: an empty include list publishes
every runtime tool).
"""
from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict

PUBLISH_ENV = "HALLMARKED_MCP_PUBLISH"
PLUGIN_ID = "hallmarked"
TOOL_NAMES = ("verify_bundle", "request_verified_review")
INCLUDE_TOOLS = [f"plugin.{PLUGIN_ID}.*"]
PUBLISHED_PREFIX = "openminion.tool."  # OpenMinion 0.1.25 runtime.mcp_publish.name_prefix default (cannot be empty)
ROUTE = "openminion_entry_point_registrar"
NOT_STARTED_NOTE = ("Hallmarked never starts a review from MCP. Run the command yourself: it calls the roster's "
                    "models (paid) and writes a signed bundle.")


def runtime_name(tool: str) -> str:
    return f"plugin.{PLUGIN_ID}.{tool}"


def published_name(tool: str) -> str:
    """The name a client sees in tools/list."""
    return PUBLISHED_PREFIX + runtime_name(tool)


# -- the two tools (pure; also usable without OpenMinion) ----------------------------------------

class VerifyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bundle: str
    public_key: Optional[str] = None
    allow_unpinned: bool = False


class ReviewArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roster: str
    out: str
    pr: Optional[str] = None
    repo: Optional[str] = None
    base: Optional[str] = None
    head: Optional[str] = None
    base_branch: Optional[str] = None
    rubric: Optional[str] = None
    key: Optional[str] = None
    interactive: bool = False


def verify_bundle_tool(args: dict[str, Any]) -> dict[str, Any]:
    """verify_bundle on a local bundle folder; the result keys mirror `hallmarked verify --json`."""
    from hallmarked.signing import load_key
    from hallmarked.verify import verify_bundle

    a = VerifyArgs.model_validate(args)
    public_raw = load_key(Path(a.public_key)) if a.public_key else None
    report = verify_bundle(Path(a.bundle), public_raw, a.allow_unpinned)
    return {"bundle_ok": report.ok, "signature": report.signature, "rechecked": report.rechecked,
            "failures": [f.model_dump() for f in report.failures]}


def request_verified_review(args: dict[str, Any]) -> dict[str, Any]:
    """Plan a review job: the `hallmarked review` command for these arguments. Nothing runs."""
    a = ReviewArgs.model_validate(args)
    local = [a.repo, a.base, a.head]
    if a.pr is not None and any(v is not None for v in local):
        raise ValueError("use either pr or repo/base/head, not both")
    if a.pr is None and any(v is None for v in local):
        raise ValueError("give pr OWNER/REPO#N, or all of repo, base and head")
    if a.pr is None and a.base_branch is not None:
        raise ValueError("base_branch is only valid with pr")
    argv = ["hallmarked", "review"]
    argv += ["--pr", a.pr] if a.pr is not None else ["--repo", a.repo, "--base", a.base, "--head", a.head]
    argv += ["--base-branch", a.base_branch] if a.base_branch is not None else []
    argv += ["--roster", a.roster, "--out", a.out]
    argv += ["--rubric", a.rubric] if a.rubric is not None else []
    argv += ["--key", a.key] if a.key is not None else []
    argv += ["--interactive"] if a.interactive else []
    return {"started": False, "argv": argv, "command": shlex.join(argv), "note": NOT_STARTED_NOTE}


def _handler(fn):
    def handler(args: dict[str, Any], ctx: Any) -> dict[str, Any]:
        return fn(args)
    return handler


# -- the OpenMinion registrar ----------------------------------------------------------------------

def publishing() -> bool:
    return os.environ.get(PUBLISH_ENV) == "1"


class _GatedRegistrar:
    """ToolModuleRegistrar for plugin `hallmarked`; provider-only with no tools unless publishing."""
    module_id = PLUGIN_ID

    def __init__(self) -> None:
        self._inner: Any = None

    @property
    def is_provider_only(self) -> bool:
        return not publishing()

    def _built(self) -> Any:
        if self._inner is None:
            from openminion.modules.tool.framework import ToolDecl, ToolFamilySpec, build_registrar
            self._inner = build_registrar(ToolFamilySpec(
                module_id=PLUGIN_ID, min_scope_default="READ_ONLY", common_tags=("hallmarked",),
                tools=(
                    ToolDecl(runtime_name("verify_bundle"), VerifyArgs, _handler(verify_bundle_tool),
                             "Verify a Hallmarked evidence bundle offline (manifest, hash chain, signature, re-run "
                             "checks and judging). Read-only.",
                             idempotent=True, tags=("read_only",), capabilities=("read_only",)),
                    ToolDecl(runtime_name("request_verified_review"), ReviewArgs,
                             _handler(request_verified_review),
                             "Plan a verified code review: returns the `hallmarked review` command to run. "
                             "Starts nothing and calls no model.",
                             idempotent=True, tags=("read_only",), capabilities=("read_only",)),
                )))
        return self._inner

    def get_manifest(self, ctx: Any) -> Any:
        return self._built().get_manifest(ctx) if publishing() else None

    def register(self, registry: Any, ctx: Any) -> None:
        if publishing():
            self._built().register(registry, ctx)


REGISTRAR = _GatedRegistrar()


# -- serving ---------------------------------------------------------------------------------------

def default_home() -> Path:
    return Path.home() / ".cache" / "hallmarked" / "mcp-home"


def prepare_home(home: Path) -> None:
    """A dedicated OpenMinion home: `config init` once, then runtime.mcp_publish enabled for
    plugin.hallmarked.* only. Nothing is written to stdout (it carries the MCP protocol)."""
    from hallmarked.worker import _set_runtime, clean_env, openminion_cli

    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    if not (home / ".openminion" / "agents.json").is_file():
        done = subprocess.run([openminion_cli(), "config", "init"], env=clean_env(home, None),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                              text=True, timeout=120)
        if done.returncode != 0:
            raise RuntimeError(f"openminion config init exited {done.returncode}: {done.stderr.strip()[-300:]}")
    _set_runtime(home, {"mcp_publish": {"enabled": True, "include_tools": list(INCLUDE_TOOLS)}})


def serve_env(home: Path) -> dict[str, str]:
    """No provider credentials (the server calls no model), OPENMINION_HOME=home, publishing on."""
    from hallmarked.worker import clean_env

    env = clean_env(Path(home), None)
    env[PUBLISH_ENV] = "1"
    return env


def serve(home: Path) -> int:
    """Run `openminion mcp serve` on this process's stdin/stdout until the client closes stdin."""
    from hallmarked.worker import openminion_cli

    prepare_home(home)
    return subprocess.run([openminion_cli(), "mcp", "serve"], env=serve_env(home)).returncode


def stdio_exchange(argv: list[str], calls: list[tuple[str, dict]], *, timeout_s: float,
                   env: dict[str, str] | None = None) -> list[dict]:
    """A minimal JSON-RPC client: `initialize`, `notifications/initialized`, then each (method,
    params); stdin is closed and the replies are returned in request order (initialize first).
    The server's process group is killed afterwards, whatever happened."""
    requests = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                            "clientInfo": {"name": "hallmarked", "version": "0"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"}]
    requests += [{"jsonrpc": "2.0", "id": i, "method": m, "params": p} for i, (m, p) in enumerate(calls, 2)]
    payload = "".join(json.dumps(r) + "\n" for r in requests)
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env=env, start_new_session=True)
    try:
        out, err = proc.communicate(payload, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"MCP server gave no complete answer within {timeout_s:.0f}s") from None
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
        proc.wait()
    by_id: dict[int, dict] = {}
    for line in out.splitlines():
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict) and isinstance(msg.get("id"), int):
            by_id[msg["id"]] = msg
    missing = [i for i in range(1, len(calls) + 2) if i not in by_id]
    if missing:
        raise RuntimeError(f"MCP server did not answer request(s) {missing} (exit {proc.returncode}): "
                           f"{' '.join(err.split())[-300:]}")
    return [by_id[i] for i in range(1, len(calls) + 2)]
