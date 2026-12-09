"""Classify MCP tools into allow / ask / deny.

Two views are combined. OpenMinion's own posture comes from MCP annotations (``risk.py``) and is
passed in as a plain dict. Smokejack adds heuristics over the tool name, description and input schema,
because annotation-only posture misses tools such as an un-annotated ``run_shell``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

ACTIONS = ("allow", "ask", "deny")
_RANK = {"allow": 0, "ask": 1, "deny": 2}
_SCOPE_RANK = {"READ_ONLY": 0, "WRITE_SAFE": 1, "POWER_USER": 2, "UI_AUTOMATION": 3}

EXEC_NAME = {"shell", "bash", "sh", "zsh", "exec", "execute", "eval", "spawn", "subprocess",
             "powershell", "cmd", "terminal", "popen"}
EXEC_VERBS = {"run", "start", "invoke", "launch"}
EXEC_PARAMS = {"cmd", "command", "script", "code", "argv", "shell", "commandline"}
EXEC_DESC = re.compile(r"\b(shell command|execute (a |an |any )?(shell )?command|arbitrary (code|command)|run (a |an |any )?(shell )?command|eval(uate)? code)\b")

DELETE_NAME = {"delete", "remove", "rm", "unlink", "rmdir", "erase", "wipe", "purge", "drop",
               "truncate", "destroy", "kill", "uninstall", "reset", "clear"}
WRITE_NAME = {"write", "save", "create", "mkdir", "append", "edit", "modify", "patch", "move", "mv",
              "rename", "copy", "cp", "chmod", "chown", "update", "put", "set", "insert", "upload",
              "touch", "overwrite", "apply", "commit", "push", "install", "add", "store"}
PATH_PARAMS = {"path", "file", "filename", "filepath", "dir", "directory", "dest", "destination", "target", "folder"}

NET_NAME = {"fetch", "http", "https", "download", "browse", "scrape", "crawl", "curl", "wget", "webhook",
            "request", "navigate", "url", "email", "mail", "send", "post", "tweet", "slack", "notify",
            "publish", "web", "api"}
NET_PARAMS = {"url", "uri", "endpoint", "host", "hostname", "webhook", "webhook_url", "base_url", "link"}
WEB_DESC = re.compile(r"\b(web|internet|online|http|https|url|website|remote server|external)\b")

SECRET_STRONG = {"secret", "secrets", "credential", "credentials", "password", "passwords", "passwd",
                 "keychain", "vault", "apikey", "privatekey"}
SECRET_WEAK = {"token", "tokens", "env", "environ", "key", "keys"}
SECRET_DESC = re.compile(r"\b(secret|credential|password|api key|private key|access token|auth token|bearer)s?\b")
SECRET_COMBOS = ("api_key", "private_key", "access_key", "ssh_key", "secret_key")

PAY_STRONG = {"pay", "payment", "payments", "charge", "refund", "purchase", "buy", "checkout", "withdraw",
              "payout", "invoice", "swap", "trade", "wallet"}
PAY_WEAK = {"transfer", "deposit", "subscribe", "send"}
PAY_PARAMS = {"amount", "currency", "price", "iban", "recipient", "card", "wallet"}
PAY_DESC = re.compile(r"\b(payment|credit card|money|funds|bank account|cryptocurrency)\b")

READ_NAME = {"read", "get", "list", "show", "view", "search", "find", "query", "describe", "stat", "cat",
             "head", "tail", "ls", "info", "status", "lookup", "count", "select", "check", "inspect",
             "peek", "echo", "ping", "version", "help"}
MUTATING_DESC = re.compile(r"\b(write|writes|delete|deletes|modif(y|ies)|creates?|overwrite|execute|sends?|removes?|updates?)\b")


@dataclass
class Classification:
    server: str
    remote_name: str
    runtime_name: str
    description: str
    action: str
    reason: str
    flags: list[str] = field(default_factory=list)
    om_posture: dict[str, Any] = field(default_factory=dict)
    om_action: str = "allow"
    disagrees: bool = False
    direction: str = ""  # "stricter" when Smokejack is stricter than OpenMinion
    ambiguous: bool = False
    inferred_scope: str = "READ_ONLY"
    inferred_dangerous: bool = False
    review: dict[str, str] = field(default_factory=dict)  # advisory result from --review
    overridden_by_user: bool = False
    arguments: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in (
            "server", "remote_name", "runtime_name", "action", "reason", "flags", "om_posture", "om_action",
            "disagrees", "direction", "ambiguous", "inferred_scope", "inferred_dangerous", "review",
            "overridden_by_user", "arguments")}


def tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text or "")
    return [t for t in re.split(r"[^A-Za-z0-9]+", text.lower()) if t]


def schema_params(input_schema: dict[str, Any]) -> dict[str, str]:
    props = (input_schema or {}).get("properties") or {}
    out = {}
    for name, spec in props.items():
        desc = spec.get("description", "") if isinstance(spec, dict) else ""
        out[str(name).lower()] = str(desc).lower()
    return out


def om_posture_dict(min_scope: str, dangerous: bool, idempotent: bool) -> dict[str, Any]:
    if dangerous or min_scope in ("POWER_USER", "UI_AUTOMATION"):
        risk = "high"
    elif min_scope == "WRITE_SAFE":
        risk = "medium"
    else:
        risk = "low"
    return {"min_scope": min_scope, "dangerous": dangerous, "idempotent": idempotent, "risk": risk}


def om_implied_action(posture: dict[str, Any]) -> str:
    """What OpenMinion's posture implies: only low-risk tools run without a question."""
    return "allow" if posture.get("risk") == "low" else "ask"


def classify_tool(
    *,
    server: str,
    remote_name: str,
    runtime_name: str,
    description: str,
    input_schema: dict[str, Any],
    annotations: dict[str, Any],
    om_posture: dict[str, Any],
) -> Classification:
    name_tokens = set(tokens(remote_name))
    name_joined = "_".join(tokens(remote_name))
    desc = (description or "").lower()
    params = schema_params(input_schema)
    param_names = set(params)
    param_text = " ".join(params.values())
    read_hint = annotations.get("readOnlyHint") is True
    destructive_hint = annotations.get("destructiveHint") is True
    open_world_hint = annotations.get("openWorldHint") is True

    flags: list[str] = []
    notes: list[str] = []

    # --- deny-class signals
    exec_hit = bool(name_tokens & EXEC_NAME) or bool(EXEC_DESC.search(desc)) or (
        bool(name_tokens & EXEC_VERBS) and bool(param_names & EXEC_PARAMS))
    if exec_hit:
        flags.append("exec")
        notes.append("runs commands or code")
    secrets_hit = bool(name_tokens & SECRET_STRONG) or any(c in name_joined for c in SECRET_COMBOS) or (
        bool(name_tokens & SECRET_WEAK) and bool(SECRET_DESC.search(desc + " " + param_text)))
    if secrets_hit:
        flags.append("secrets")
        notes.append("reads or handles secrets")
    pay_hit = bool(name_tokens & PAY_STRONG) or (
        bool(name_tokens & PAY_WEAK) and (bool(param_names & PAY_PARAMS) or bool(PAY_DESC.search(desc))))
    if pay_hit:
        flags.append("payment")
        notes.append("moves money")

    # --- ask-class signals
    delete_hit = bool(name_tokens & DELETE_NAME) or destructive_hint
    if delete_hit:
        flags.append("delete")
    write_hit = bool(name_tokens & WRITE_NAME) and not delete_hit
    if write_hit:
        flags.append("write")
    net_hit = bool(name_tokens & NET_NAME) or bool(param_names & NET_PARAMS) or open_world_hint or (
        "search" in name_tokens and bool(WEB_DESC.search(desc)))
    if net_hit:
        flags.append("network")
    read_hit = bool(name_tokens & READ_NAME) or read_hint

    # --- decide
    if "exec" in flags or "secrets" in flags or "payment" in flags:
        action = "deny"
        reason = "Denied: " + " and ".join(notes) + "; allow it explicitly with --override if you need it."
    elif "delete" in flags:
        action = "ask"
        reason = "Ask: deletes or destroys data" + (" (destructiveHint set)" if destructive_hint else " (name says so)") + "."
    elif "write" in flags:
        action = "ask"
        reason = "Ask: changes files or state" + (" at a path argument" if param_names & PATH_PARAMS else "") + "."
    elif "network" in flags:
        why = "annotation openWorldHint" if open_world_hint else "name or arguments point at a URL or remote host"
        action = "ask"
        reason = f"Ask: reaches outside the machine ({why})."
    elif read_hit:
        action = "allow"
        reason = "Allow: read verb in the name, no write, exec, network or secret signal." + (
            " The server marks it readOnlyHint." if read_hint else "")
    else:
        action = "ask"
        reason = "Ask: no recognisable verb in the name, so Smokejack cannot tell what it does."
        flags.append("unknown")

    # --- conflicts and ambiguity
    ambiguous = False
    if read_hint and any(f in flags for f in ("exec", "secrets", "payment", "delete", "write")):
        ambiguous = True
        reason += " Note: the server marks it readOnlyHint, which conflicts with its name."
    if action == "allow" and MUTATING_DESC.search(desc):
        action = "ask"
        ambiguous = True
        reason = "Ask: read-style name, but the description mentions changing things."
    if "unknown" in flags:
        ambiguous = True

    # --- inferred scope, used for tool_risk_overrides
    if any(f in flags for f in ("exec", "secrets", "payment", "delete")):
        scope, dangerous = "POWER_USER", True
    elif action == "ask":
        scope, dangerous = "WRITE_SAFE", False
    else:
        scope, dangerous = "READ_ONLY", False

    om_action = om_implied_action(om_posture)
    disagrees = om_action != action
    direction = ""
    if disagrees:
        direction = "stricter" if _RANK[action] > _RANK[om_action] else "looser"
    return Classification(
        server=server, remote_name=remote_name, runtime_name=runtime_name, description=description or "",
        action=action, reason=reason, flags=flags, om_posture=om_posture, om_action=om_action,
        disagrees=disagrees, direction=direction, ambiguous=ambiguous,
        inferred_scope=scope, inferred_dangerous=dangerous, arguments=sorted(params),
    )


def needs_override(c: Classification) -> bool:
    """True when Smokejack infers more risk than OpenMinion's posture, so OpenMinion's own gates should know."""
    om_scope = _SCOPE_RANK.get(c.om_posture.get("min_scope", "WRITE_SAFE"), 1)
    inferred = _SCOPE_RANK[c.inferred_scope]
    return inferred > om_scope or (c.inferred_dangerous and not c.om_posture.get("dangerous"))


def apply_user_overrides(items: list[Classification], overrides: dict[str, str]) -> list[str]:
    """Apply ``tool=action`` overrides by remote or runtime name. Returns unknown tool names."""
    missing = []
    for key, action in overrides.items():
        hits = [c for c in items if key in (c.remote_name, c.runtime_name)]
        if not hits:
            missing.append(key)
        for c in hits:
            c.action = action
            c.overridden_by_user = True
            c.reason = f"{action.capitalize()}: set by --override ({c.reason.split(':')[0].lower()} was the default)."
            c.disagrees = c.om_action != c.action
            c.direction = "" if not c.disagrees else ("stricter" if _RANK[c.action] > _RANK[c.om_action] else "looser")
    return missing
