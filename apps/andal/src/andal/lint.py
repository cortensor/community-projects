"""Static checks for OpenMinion 0.1.x agent projects.

Each rule is a trap that was reproduced or is tracked upstream. Every finding
names the issue so the builder can read the evidence. Pure AST/text analysis;
nothing is imported or executed from the scanned project.
"""

from __future__ import annotations

import ast
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

VALID_SCOPES = {"READ_ONLY", "WRITE_SAFE", "POWER_USER", "UI_AUTOMATION"}
SKIP_DIRS = {".venv", "venv", ".git", "node_modules", "__pycache__", ".andal", "runs", "site-packages"}


@dataclass
class Finding:
    rule: str
    severity: str  # error | warn | info
    file: str
    line: int
    message: str
    ref: str
    fix: str


def _const(node):
    return node.value if isinstance(node, ast.Constant) else None


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _is_tool_decorator(dec) -> ast.Call | bool:
    target = dec.func if isinstance(dec, ast.Call) else dec
    name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
    if name == "tool":
        return dec if isinstance(dec, ast.Call) else True
    return False


def _tool_defs(tree: ast.AST) -> dict[str, tuple[str, ast.FunctionDef, ast.Call | None]]:
    """python identifier -> (exposed tool name, def node, decorator call)."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                hit = _is_tool_decorator(dec)
                if hit:
                    call = hit if isinstance(hit, ast.Call) else None
                    exposed = _const(_kw(call, "name")) if call else None
                    out[node.name] = (exposed or node.name, node, call)
    return out


def check_python(path: Path, rel: str) -> list[Finding]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=rel)
    except (SyntaxError, UnicodeDecodeError):
        return []
    findings: list[Finding] = []
    tools = _tool_defs(tree)

    for ident, (exposed, fn, call) in tools.items():
        if call is not None:
            scope = _const(_kw(call, "min_scope"))
            if isinstance(scope, str) and scope.upper() not in VALID_SCOPES:
                findings.append(Finding(
                    "invalid-min-scope", "error", rel, call.lineno,
                    f"@tool {exposed!r} uses min_scope={scope!r}. The decorator accepts it, then the run fails after "
                    f"approval with RUNTIME_ERROR {scope!r} (reproduced on 0.1.27).",
                    "openminion#1105, openminion#1124", f"Use one of {sorted(VALID_SCOPES)}."))
        if fn.args.vararg or fn.args.kwarg:
            findings.append(Finding(
                "tool-varargs", "warn", rel, fn.lineno,
                f"@tool {exposed!r} takes *args/**kwargs; those parameters are dropped from the tool schema.",
                "openminion#931", "Declare every parameter explicitly with a type annotation."))

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "Agent"):
            continue
        tool_list = _kw(node, "tools")
        offered: set[str] = set()
        if isinstance(tool_list, (ast.List, ast.Tuple)):
            for elt in tool_list.elts:
                if isinstance(elt, ast.Name) and elt.id in tools:
                    offered.add(tools[elt.id][0])
                elif isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    offered.add(elt.value)
                elif isinstance(elt, ast.Name):
                    offered.add(elt.id)
        forced = _kw(node, "forced_tools")
        if isinstance(forced, (ast.List, ast.Tuple)) and offered:
            for elt in forced.elts:
                name = _const(elt)
                if isinstance(name, str) and name not in offered and "." not in name:
                    findings.append(Finding(
                        "forced-tool-unknown", "error", rel, elt.lineno,
                        f"forced_tools names {name!r}, which is not among this Agent's tools {sorted(offered)}; "
                        "OpenMinion drops it silently and the tool is never forced.",
                        "openminion#1104", "Use the exposed tool name (the @tool name= or the function name)."))
        instructions = _const(_kw(node, "instructions"))
        if isinstance(instructions, str):
            named = sorted(n for n in offered if re.search(rf"\b{re.escape(n)}\b", instructions))
            if named:
                findings.append(Finding(
                    "tool-named-in-instructions", "info", rel, node.lineno,
                    f"instructions mention tool name(s) {named}. On providers that validate tool calls server-side "
                    "(Groq via OpenRouter), OpenMinion's internal calls offer only submit_output, and a model that "
                    "follows the instruction gets HTTP 400 tool_use_failed.",
                    "openminion#1230, openminion#1273",
                    "Describe the capability instead of the tool name, or route through the Andal gateway, which "
                    "retries that 400 (retry:upstream_tool_validation_400)."))
        if _kw(node, "output_type") is not None:
            findings.append(Finding(
                "output-type-schema", "info", rel, node.lineno,
                "output_type is validated locally, but its JSON schema is not sent to the model, so field names and "
                "formats must also be spelled out in instructions.",
                "openminion#853", "List every field and format in instructions (see the bench 'structured' task)."))

    dangerous = [exposed for exposed, fn, call in tools.values()
                 if call is not None and _const(_kw(call, "dangerous")) is True]
    if dangerous:
        text = path.read_text(encoding="utf-8-sig")
        if "approval_callback" not in text:
            findings.append(Finding(
                "dangerous-without-callback", "warn", rel, 1,
                f"dangerous tool(s) {dangerous} but no approval_callback in this file: runs stop at "
                "'Policy confirmation required' and the tool never executes in unattended use.",
                "OpenMinion examples/sdk/README.md (Handoff approval)",
                "Pass approval_callback=... (e.g. andal.trust.TrustGate) or answer on the waiting thread_id."))
    return findings


def check_agents_json(path: Path, rel: str) -> list[Finding]:
    raw = path.read_bytes()
    findings = []
    if raw.startswith(b"\xef\xbb\xbf"):
        findings.append(Finding(
            "agents-json-bom", "error", rel, 1,
            "agents.json starts with a UTF-8 BOM (Windows PowerShell 5 Set-Content adds one); OpenMinion fails to "
            "load it.", "openminion#1055",
            "Re-save as UTF-8 without BOM, e.g. andal setup writes BOM-free files."))
    try:
        json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        findings.append(Finding("agents-json-invalid", "error", rel, 1, f"agents.json is not valid JSON: {exc}",
                                "-", "Fix the JSON syntax."))
    return findings


def check_environment(env: dict[str, str]) -> list[Finding]:
    findings = []
    for var in ("NO_PROXY", "no_proxy"):
        value = env.get(var, "")
        if re.search(r"\[[0-9a-fA-F:]+\]", value):
            findings.append(Finding(
                "no-proxy-ipv6", "error", f"env:{var}", 0,
                f"{var} contains a bracketed IPv6 entry ({value!r}); httpx inside OpenMinion crashes on it.",
                "openminion#897, openminion#1068, openminion#1157", "Remove the [::1]-style entry."))
    return findings


def scan(root: str | Path, env: dict[str, str] | None = None) -> list[Finding]:
    root = Path(root)
    findings: list[Finding] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            rel = str(p.relative_to(root)).replace("\\", "/")
            if name.endswith(".py"):
                findings += check_python(p, rel)
            elif name == "agents.json":
                findings += check_agents_json(p, rel)
    findings += check_environment(dict(os.environ) if env is None else env)
    order = {"error": 0, "warn": 1, "info": 2}
    return sorted(findings, key=lambda f: (order[f.severity], f.file, f.line))


def as_dicts(findings: list[Finding]) -> list[dict]:
    return [asdict(f) for f in findings]
