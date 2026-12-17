"""`starter doctor`: deterministic first-run checks, each with a plain fix.

No model is called here. Every check reads something real (a version, a port, a
pulled model list, a public status API) and says what to do when it is wrong.
"""

from __future__ import annotations

import json
import os
import platform
import socket
import sys
from dataclasses import dataclass, field
from importlib import metadata
from typing import Callable

import httpx

from . import OPENMINION_PIN, ollama, portal
from .paths import StarterPaths
from .profiles import CORTENSOR_DISCORD, PORTAL_SITE, configured_agents, configured_model

OK, WARN, FAIL, INFO = "ok", "warn", "FAIL", "info"
GH = "https://github.com/openminion/openminion/issues"
# Model calls one tool-using turn made on OpenMinion 0.1.26 (local llama3.1:8b, measured
# 2026-12-14). Replaced by your own average once `.starter/receipts.jsonl` has turns.
MEASURED_CALLS_PER_TOOL_TURN = 8


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""
    ref: str = ""


@dataclass
class DoctorContext:
    paths: StarterPaths
    env: dict[str, str]
    client: httpx.Client | None  # None means offline: skip network checks
    pulled_models: list[str] | None = None
    notes: dict[str, object] = field(default_factory=dict)


def check_python(ctx: DoctorContext) -> Check:
    version = platform.python_version()
    if sys.version_info < (3, 11):
        return Check("Python", FAIL, f"Python {version}", fix="Use Python 3.11 or newer (`uv python install 3.12`).")
    return Check("Python", OK, f"Python {version}")


def check_openminion(ctx: DoctorContext) -> Check:
    try:
        installed = metadata.version("openminion")
    except metadata.PackageNotFoundError:
        return Check("OpenMinion", FAIL, "openminion is not installed", fix="Run `uv sync` in this folder.")
    if installed != OPENMINION_PIN:
        return Check(
            "OpenMinion",
            WARN,
            f"openminion {installed}; this starter is tested on {OPENMINION_PIN}",
            fix=f"Run `uv sync` to get the pinned {OPENMINION_PIN}, or rerun `make test` on {installed}.",
        )
    return Check("OpenMinion", OK, f"openminion {installed} (pinned)")


def check_config(ctx: DoctorContext) -> Check:
    if not ctx.paths.config.is_file():
        return Check("Project config", FAIL, "no project config yet", fix="Run `starter init`.")
    try:
        config = json.loads(ctx.paths.config.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return Check("Project config", FAIL, f"unreadable config: {exc}", fix="Run `starter init --force`.")
    agents = sorted(config.get("agents", {}))
    mode = config.get("runtime", {}).get("process_mode", "?")
    detail = f"{ctx.paths.config.relative_to(ctx.paths.root)}; agents: {', '.join(agents)}; process_mode: {mode}"
    if mode != "single-process":
        return Check(
            "Project config",
            WARN,
            detail,
            fix="Run `starter init --force` to run in-process (no daemon).",
            ref=f"{GH}/603",
        )
    return Check("Project config", OK, detail)


def _port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def check_stray_daemon(ctx: DoctorContext) -> Check:
    port = 18789
    if ctx.paths.config.is_file():
        try:
            config = json.loads(ctx.paths.config.read_text(encoding="utf-8"))
            port = int(config.get("runtime", {}).get("ipc_port", port) or port)
        except (OSError, ValueError, json.JSONDecodeError):
            pass
    if _port_open("127.0.0.1", port):
        return Check(
            "OpenMinion daemon",
            WARN,
            f"something is listening on 127.0.0.1:{port}, the default OpenMinion daemon port",
            fix=(
                "The starter runs in-process and ignores it, but `openminion run` in your shell will route "
                "to that daemon. If a run fails with \"Session ... belongs to target\", stop it with "
                "`openminion daemon stop` from the folder that started it."
            ),
            ref=f"{GH}/603",
        )
    return Check("OpenMinion daemon", OK, f"nothing on 127.0.0.1:{port}")


def check_proxy_env(ctx: DoctorContext) -> Check:
    for name in ("NO_PROXY", "no_proxy"):
        value = ctx.env.get(name, "")
        if "[" in value:
            return Check(
                "Proxy settings",
                WARN,
                f"{name} contains a bracketed IPv6 entry",
                fix=f"Drop the bracketed entry, for example `export {name}=localhost,127.0.0.1,::1`.",
                ref=f"{GH}/834",
            )
    return Check("Proxy settings", OK, "no NO_PROXY entries known to crash OpenMinion")


def check_ollama(ctx: DoctorContext) -> Check:
    if ctx.client is None:
        return Check("Ollama", INFO, "skipped (offline)")
    try:
        ctx.pulled_models = ollama.list_models(ctx.client)
    except httpx.HTTPError as exc:
        return Check(
            "Ollama",
            FAIL,
            f"not reachable at {ollama.base_url()} ({type(exc).__name__})",
            fix="Install Ollama from https://ollama.com and start it (`ollama serve`), or use another profile.",
        )
    shown = ", ".join(ctx.pulled_models[:6]) + (" ..." if len(ctx.pulled_models) > 6 else "")
    return Check("Ollama", OK, f"{len(ctx.pulled_models)} model(s) pulled: {shown or 'none'}")


def check_local_model(ctx: DoctorContext) -> Check:
    if ctx.client is None or ctx.pulled_models is None:
        return Check("Local model", INFO, "skipped (Ollama not checked)")
    wanted = configured_model(ctx.paths, "local") if ctx.paths.config.is_file() else ""
    best = ollama.pick_model(ctx.pulled_models)
    if wanted and wanted not in ctx.pulled_models:
        hint = f" (`starter init --force` would pick {best})" if best else ""
        return Check(
            "Local model",
            FAIL,
            f"config wants `{wanted}` but Ollama does not have it",
            fix=f"`ollama pull {wanted}`{hint}. Note `openminion config init --provider ollama` writes `llama3.1` without checking.",
        )
    model = wanted or best
    if not model:
        return Check(
            "Local model",
            FAIL,
            "no pulled model that can call tools",
            fix="`ollama pull llama3.1:8b`, the model this starter was tested on. Gemma 4 (`gemma4:e2b`), the "
            "family Cortensor is testing, should work too but has not been run locally here.",
        )
    ctx.notes["local_model"] = model
    try:
        caps = ollama.capabilities(ctx.client, model)
    except httpx.HTTPError:
        caps = []
    if caps and "tools" not in caps:
        return Check(
            "Local model",
            WARN,
            f"`{model}` does not declare tool calling (capabilities: {', '.join(caps)})",
            fix="Pull a tool-calling model: `llama3.1:8b` (tested here), or `gemma4:e2b` or `qwen3`.",
        )
    detail = f"`{model}`" + (f" (capabilities: {', '.join(caps)})" if caps else "")
    if ollama.family(model) != "gemma4":
        return Check(
            "Local model",
            OK,
            detail,
            fix="Optional: try Gemma 4, the family Cortensor is testing: `ollama pull gemma4:e2b`, then "
            "`starter init --force --model gemma4:e2b`. Not yet run locally by this starter.",
        )
    return Check("Local model", OK, detail)


def check_context_window(ctx: DoctorContext) -> Check:
    model = str(ctx.notes.get("local_model", "") or "")
    if ctx.client is None or not model:
        return Check("Ollama context window", INFO, "skipped (no local model checked)")
    try:
        window = ollama.model_num_ctx(ctx.client, model)
    except httpx.HTTPError:
        return Check("Ollama context window", INFO, f"could not read `{model}`'s settings")
    if window is None:
        try:  # a loaded model shows the window the server gave it, OLLAMA_CONTEXT_LENGTH included
            window = ollama.loaded_context_length(ctx.client, model)
        except httpx.HTTPError:
            window = None
    if window and window >= ollama.STARTER_NUM_CTX:
        return Check("Ollama context window", OK, f"`{model}` runs with a {window:,}-token window")
    shown = (
        f"a {window:,}-token window"
        if window
        else f"Ollama's default window ({ollama.OLLAMA_DEFAULT_NUM_CTX:,} tokens unless the server sets OLLAMA_CONTEXT_LENGTH)"
    )
    variant = ollama.context_variant_name(model)
    return Check(
        "Ollama context window",
        WARN,
        (
            f"`{model}` gets {shown}. OpenMinion {OPENMINION_PIN} never sets Ollama's num_ctx, and its act calls "
            "measured 4,366 to 4,468 tokens, so Ollama drops the earliest messages, your request included, "
            "without an error"
        ),
        fix=(
            f"`starter init` creates and uses `{variant}` (same weights, no download), or set "
            f"OLLAMA_CONTEXT_LENGTH={ollama.STARTER_NUM_CTX} for the Ollama server and restart it."
        ),
    )


def _calls_per_turn(ctx: DoctorContext) -> tuple[float, str]:
    receipts = ctx.paths.receipts
    calls: list[int] = []
    if receipts.is_file():
        for line in receipts.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("outcome") == "ok" and record.get("tool_calls", 0) > 0 and record.get("llm_calls"):
                calls.append(int(record["llm_calls"]))
    if calls:
        return sum(calls) / len(calls), f"your average over {len(calls)} tool turn(s)"
    return float(MEASURED_CALLS_PER_TOOL_TURN), "measured on 0.1.26 with one tool call"


def check_portal_health(ctx: DoctorContext) -> Check:
    if ctx.client is None:
        return Check("Portal health", INFO, "skipped (offline)")
    try:
        health = portal.fetch_health(ctx.client, "24h")
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return Check("Portal health", WARN, f"public status API unreachable ({type(exc).__name__})")
    ctx.notes["portal_health"] = health
    calls, source = _calls_per_turn(ctx)
    odds = portal.chance_all_complete(health.success_rate, round(calls))
    detail = (
        f"{health.line()}. One tool turn makes about {calls:.0f} model calls ({source}); "
        f"if failures were independent, {odds:.1%} of turns would finish without a failed call"
    )
    status = OK if health.success_rate >= 0.9 else WARN
    fix = (
        ""
        if status == OK
        else "Develop on `local`, keep Portal for recorded runs, and read each receipt's outcome. "
        "OpenMinion does not retry Portal calls."
    )
    return Check("Portal health", status, detail, fix=fix, ref=f"{GH}/888" if status == WARN else "")


def check_portal_key(ctx: DoctorContext) -> Check:
    key = ctx.env.get("CORTENSOR_API_KEY", "").strip()
    if not key:
        return Check(
            "Portal key",
            INFO,
            "CORTENSOR_API_KEY not set, so the `portal` profile is off",
            fix=f"Sign up at {PORTAL_SITE}, create a free key under API keys, then `export CORTENSOR_API_KEY=...`.",
        )
    if ctx.client is None:
        return Check("Portal key", INFO, "set (not verified offline)")
    try:
        models = portal.list_models(ctx.client, key)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        rid = exc.response.headers.get("x-request-id", "")
        return Check(
            "Portal key",
            FAIL if code in (401, 403) else WARN,
            f"Portal answered HTTP {code}" + (f" (request {rid})" if rid else ""),
            fix=f"Check the key, or ask in the Cortensor Discord ({CORTENSOR_DISCORD}) whether it is active."
            if code in (401, 403)
            else "",
        )
    except httpx.HTTPError as exc:
        return Check("Portal key", WARN, f"Portal unreachable ({type(exc).__name__})")
    ctx.notes["portal_models"] = models.models
    rid = f" (request {models.request_id})" if models.request_id else ""
    return Check("Portal key", OK, f"accepted; models: {', '.join(models.models) or 'none listed'}{rid}")


def check_router(ctx: DoctorContext) -> Check:
    url = ctx.env.get("CORTENSOR_ROUTER_URL", "").strip()
    session = ctx.env.get("CORTENSOR_SESSION_ID", "").strip()
    if url:
        if not session:
            return Check(
                "Router profile",
                FAIL,
                "CORTENSOR_ROUTER_URL is set but CORTENSOR_SESSION_ID is not",
                fix="Set the session id you created on your router. OpenMinion would silently use session 1.",
                ref=f"{GH}/1133",
            )
        if session == "1":
            return Check(
                "Router profile",
                WARN,
                "CORTENSOR_SESSION_ID is 1, the built-in default",
                fix="Make sure session 1 is really yours; OpenMinion also falls back to 1 when unset.",
                ref=f"{GH}/1133",
            )
        return Check("Router profile", OK, f"{url}, session {session}")
    if ctx.client is None:
        return Check("Router profile", INFO, "not configured")
    try:
        about = portal.fetch_router_about(ctx.client)
    except (httpx.HTTPError, ValueError) as exc:
        return Check("Router profile", INFO, f"not configured; public router unreachable ({type(exc).__name__})")
    trial = (
        f"public router {about.chain_name or 'router1'} offers keyless trial completions "
        f"({about.limit_line()}, session {about.completion_session})"
        if about.trial_enabled
        else "public router trial is off"
    )
    return Check(
        "Router profile",
        INFO,
        f"not configured; {trial}",
        fix="`starter trial` sends one keyless request there, but expect to wait: ours on Dec 14 and Dec 17 "
        "2026 timed out (HTTP 504 after about 300 s). OpenMinion's provider cannot reach that route "
        "itself: it rewrites /api/v1/ to /api/v2/.",
    )


def check_github(ctx: DoctorContext) -> Check:
    if ctx.client is None:
        return Check("GitHub API", INFO, "skipped (offline); the agent uses the bundled issue snapshot")
    headers = {"Accept": "application/vnd.github+json"}
    token = ctx.env.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = ctx.client.get("https://api.github.com/rate_limit", headers=headers)
        response.raise_for_status()
        search = response.json().get("resources", {}).get("search", {})
    except (httpx.HTTPError, ValueError) as exc:
        return Check("GitHub API", WARN, f"unreachable ({type(exc).__name__}); the agent will use the snapshot")
    remaining, limit = search.get("remaining", 0), search.get("limit", 0)
    status = OK if remaining > 2 else WARN
    return Check(
        "GitHub API",
        status,
        f"{remaining} of {limit} searches left this minute" + ("" if token else " (no token)"),
        fix="" if status == OK else "Wait a minute or set GITHUB_TOKEN; the agent falls back to the snapshot.",
    )


CHECKS: list[Callable[[DoctorContext], Check]] = [
    check_python,
    check_openminion,
    check_config,
    check_stray_daemon,
    check_proxy_env,
    check_ollama,
    check_local_model,
    check_context_window,
    check_portal_key,
    check_portal_health,
    check_router,
    check_github,
]


def run_checks(ctx: DoctorContext) -> list[Check]:
    results = []
    for check in CHECKS:
        try:
            results.append(check(ctx))
        except Exception as exc:  # a broken check must never hide the others
            results.append(Check(check.__name__.removeprefix("check_"), WARN, f"check crashed: {exc!r}"))
    return results


def ready_profiles(ctx: DoctorContext, results: list[Check]) -> list[str]:
    by_name = {check.name: check for check in results}
    ready = ["offline"]
    if by_name.get("Local model") and by_name["Local model"].status in (OK, WARN) and "local" in configured_agents(ctx.paths):
        ready.append("local")
    if by_name.get("Portal key") and by_name["Portal key"].status == OK:
        ready.append("portal")
    if by_name.get("Router profile") and by_name["Router profile"].status in (OK, WARN):
        ready.append("router")
    return ready


def default_env() -> dict[str, str]:
    return dict(os.environ)
