"""Deterministic Python AST & Markdown contract drift analyzer."""

from __future__ import annotations

import ast
import re
import shlex
import tomllib
from pathlib import Path
from typing import Any


IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
        "htmlcov",
        "docs",
        "examples",
        "bench",
        "tests",
        "dist",
        "build",
        "node_modules",
    }
)

CLI_FLAG_RE = re.compile(r"(?<![A-Za-z0-9-])(--[a-z][a-z0-9-]{1,40})\b")
BACKTICK_IDENT_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{2,50})(?:\(\))?`")
API_SECTION_RE = re.compile(
    r"^#{2,3}\s+.*\b(public\s+api|api\s+exports?|public\s+exports?|exports?|public\s+symbols?|sdk\s+api|api\s+reference)\b",
    re.IGNORECASE,
)
PKG_VERSION_SPEC_RE = re.compile(
    r"(?P<pkg>[A-Za-z][A-Za-z0-9_.-]{1,60})\s*(?:==|@|\s*\(\s*v|\s+v)(?P<ver>\d+\.\d+\.\d+)\b",
    re.IGNORECASE,
)
STANDALONE_VERSION_RE = re.compile(
    r"^\s*[-*]?\s*\*{0,2}(?:current\s+)?version\*{0,2}\s*:\s*`?v?(?P<ver>\d+\.\d+\.\d+)`?\b",
    re.IGNORECASE,
)
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
SHELL_SPLIT_RE = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")


def _is_ignored(repo_root: Path, path: Path) -> bool:
    """Return True if any path segment relative to repo_root is in IGNORED_DIRS."""
    try:
        rel_parts = path.resolve().relative_to(repo_root.resolve()).parts
    except ValueError:
        return True
    return any(part in IGNORED_DIRS or part.endswith(".egg-info") for part in rel_parts)


def _norm_pkg(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _ensure_within_root(root: Path, target: Path) -> Path:
    resolved_root = root.resolve()
    resolved_target = target.resolve()
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise PermissionError(
            f"Workspace boundary violation: {resolved_target} escapes {resolved_root}"
        ) from exc
    return resolved_target


def extract_pyproject_meta(repo_root: Path) -> dict[str, Any]:
    pyproject = repo_root / "pyproject.toml"
    if not pyproject.exists():
        return {"name": repo_root.name, "version": "0.0.0", "scripts": {}}
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    proj = data.get("project") or {}
    return {
        "name": str(proj.get("name") or repo_root.name),
        "version": str(proj.get("version") or "0.0.0"),
        "scripts": dict(proj.get("scripts") or {}),
    }


def _extract_func_signature(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    rel: str,
    *,
    drop_self: bool = False,
) -> dict[str, Any]:
    args = node.args
    posonly = [a.arg for a in args.posonlyargs]
    regular = [a.arg for a in args.args]
    if drop_self:
        if posonly and posonly[0] in {"self", "cls"}:
            posonly = posonly[1:]
        elif regular and regular[0] in {"self", "cls"}:
            regular = regular[1:]
    kwonly = [a.arg for a in args.kwonlyargs]
    all_pos = posonly + regular
    num_defaults = len(args.defaults)
    req_pos = all_pos[: len(all_pos) - num_defaults] if num_defaults else list(all_pos)
    req_kw = [a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None]
    return {
        "location": f"{rel}:L{node.lineno}",
        "posonly": posonly,
        "args": regular,
        "kwonly": kwonly,
        "all_params": all_pos + kwonly,
        "required": req_pos + req_kw,
        "max_positional": None if args.vararg else len(all_pos),
        "has_vararg": args.vararg is not None,
        "has_kwarg": args.kwarg is not None,
    }


def scan_python_ast(repo_root: Path) -> dict[str, Any]:
    """Extract __all__ exports, public symbols, function signatures, CLI progs, and CLI flags."""
    repo_root = repo_root.resolve()
    exports: list[str] = []
    public_defs: dict[str, str] = {}
    function_signatures: dict[str, dict[str, Any]] = {}
    cli_flags: dict[str, str] = {}
    cli_progs: set[str] = set()
    scanned_files: list[str] = []

    py_files = sorted(
        p for p in repo_root.rglob("*.py") if not _is_ignored(repo_root, p)
    )

    for py_path in py_files:
        rel = str(py_path.relative_to(repo_root))
        scanned_files.append(rel)
        try:
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            # Capture __all__ = [...] or (...)
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                        if isinstance(node.value, (ast.List, ast.Tuple)):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                    if elt.value not in exports:
                                        exports.append(elt.value)

            # Capture argparse.ArgumentParser(prog="...") / add_argument("--flag") / click.option
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                elif isinstance(node.func, ast.Name):
                    func_name = node.func.id

                if func_name in {"ArgumentParser", "Typer", "group", "command"}:
                    for kw in node.keywords:
                        if kw.arg in {"prog", "name"} and isinstance(kw.value, ast.Constant):
                            if isinstance(kw.value.value, str) and kw.value.value.strip():
                                cli_progs.add(kw.value.value.strip())

                if func_name in {"add_argument", "option", "Option"}:
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            if arg.value.startswith("--"):
                                cli_flags.setdefault(arg.value, f"{rel}:L{node.lineno}")

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.startswith("_"):
                    public_defs.setdefault(node.name, f"{rel}:L{node.lineno}")
                    function_signatures.setdefault(
                        node.name, _extract_func_signature(node, rel, drop_self=False)
                    )
            elif isinstance(node, ast.ClassDef):
                if not node.name.startswith("_"):
                    public_defs.setdefault(node.name, f"{rel}:L{node.lineno}")
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                            function_signatures.setdefault(
                                node.name, _extract_func_signature(item, rel, drop_self=True)
                            )

    return {
        "repo_root": str(repo_root),
        "scanned_files": scanned_files,
        "exports": sorted(exports),
        "public_defs": public_defs,
        "function_signatures": function_signatures,
        "cli_flags": cli_flags,
        "cli_progs": sorted(cli_progs),
    }


def _extract_cli_flags_from_command(
    command_lines: list[tuple[int, str]],
    allowed_progs: set[str],
    pkg_module: str,
    rel: str,
    doc_flags: dict[str, str],
) -> None:
    """Inspect a possibly backslash-continued shell command and collect flags for target CLIs only."""
    if not command_lines or not allowed_progs:
        return

    full_cmd = " ".join(text.rstrip("\\").strip() for _, text in command_lines).strip()
    if not full_cmd or full_cmd.startswith("#"):
        return

    for subcmd in SHELL_SPLIT_RE.split(full_cmd):
        subcmd = subcmd.strip()
        if not subcmd:
            continue
        if subcmd.startswith("$ "):
            subcmd = subcmd[2:].strip()
        try:
            tokens = shlex.split(subcmd, comments=True)
        except ValueError:
            tokens = subcmd.split()
        if not tokens:
            continue

        idx = 0
        while idx < len(tokens) and (
            ENV_ASSIGN_RE.match(tokens[idx]) or tokens[idx] in {"env", "sudo", "uv", "poetry"}
        ):
            if tokens[idx] in {"uv", "poetry"}:
                if idx + 1 < len(tokens) and tokens[idx + 1] == "run":
                    idx += 2
                    continue
                break
            idx += 1
        if idx >= len(tokens):
            continue

        head = Path(tokens[idx]).name
        rest_idx = idx + 1
        matched = head in allowed_progs
        if not matched and head in {"python", "python3"}:
            if idx + 2 < len(tokens) and tokens[idx + 1] == "-m" and tokens[idx + 2] == pkg_module:
                matched = True
                rest_idx = idx + 3

        if not matched:
            continue

        for tok in tokens[rest_idx:]:
            if tok == "--":
                break
            flag_cand = tok.split("=", 1)[0]
            if CLI_FLAG_RE.fullmatch(flag_cand) and flag_cand not in {"--help", "--version"}:
                # Find the exact physical line where this flag appeared
                loc_lineno = command_lines[0][0]
                for ln, txt in command_lines:
                    if flag_cand in txt:
                        loc_lineno = ln
                        break
                doc_flags.setdefault(flag_cand, f"{rel}:L{loc_lineno}")


def _extract_python_calls(block_lines: list[tuple[int, str]], rel: str) -> list[dict[str, Any]]:
    """Parse a Markdown Python fenced code block and return AST Call records with exact line numbers."""
    if not block_lines:
        return []
    start_lineno = block_lines[0][0]
    cleaned_lines: list[str] = []
    for _, line in block_lines:
        stripped = line
        if stripped.startswith(">>> "):
            stripped = stripped[4:]
        elif stripped.startswith("... "):
            stripped = stripped[4:]
        cleaned_lines.append(stripped)
    source = "\n".join(cleaned_lines)

    trees: list[tuple[int, ast.AST]] = []
    try:
        trees.append((start_lineno, ast.parse(source)))
    except SyntaxError:
        for ln, raw in block_lines:
            cand = raw.strip()
            if cand.startswith(">>> "):
                cand = cand[4:]
            if not cand or cand.startswith("#"):
                continue
            try:
                trees.append((ln, ast.parse(cand)))
            except SyntaxError:
                continue

    calls: list[dict[str, Any]] = []
    line_map = {ln: raw for ln, raw in block_lines}
    for base_ln, tree in trees:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name):
                continue
            pos_count = 0
            has_starargs = False
            for arg in node.args:
                if isinstance(arg, ast.Starred):
                    has_starargs = True
                else:
                    pos_count += 1
            kw_names: list[str] = []
            has_kwargs = False
            for kw in node.keywords:
                if kw.arg is None:
                    has_kwargs = True
                else:
                    kw_names.append(kw.arg)
            exact_ln = base_ln + getattr(node, "lineno", 1) - 1
            calls.append(
                {
                    "func": node.func.id,
                    "pos_count": pos_count,
                    "has_starargs": has_starargs,
                    "keywords": kw_names,
                    "has_kwargs": has_kwargs,
                    "location": f"{rel}:L{exact_ln}",
                    "line": line_map.get(exact_ln, "").strip()[:140],
                }
            )
    return calls


def scan_markdown_docs(
    repo_root: Path,
    *,
    cli_progs: set[str] | None = None,
) -> dict[str, Any]:
    """Extract documented symbols, target-CLI flags, Python call sites, and package version claims."""
    repo_root = repo_root.resolve()
    meta = extract_pyproject_meta(repo_root)
    pkg_name_norm = _norm_pkg(meta["name"])
    pkg_module = meta["name"].replace("-", "_")

    allowed_progs: set[str] = set(meta.get("scripts", {}).keys())
    if cli_progs:
        allowed_progs.update(cli_progs)
    if not allowed_progs and (repo_root / "pyproject.toml").exists():
        # Include any ArgumentParser(prog=...) discovered in AST if caller didn't pass cli_progs
        ast_data = scan_python_ast(repo_root)
        allowed_progs.update(ast_data.get("cli_progs") or [])
        if not allowed_progs and ast_data.get("cli_flags"):
            allowed_progs.update({meta["name"], meta["name"].replace("_", "-")})

    md_files = sorted(
        p for p in repo_root.rglob("*.md") if not _is_ignored(repo_root, p)
    )
    doc_flags: dict[str, str] = {}
    doc_symbols: dict[str, str] = {}
    doc_versions: list[dict[str, str]] = []
    doc_py_calls: list[dict[str, Any]] = []
    scanned_docs: list[str] = []

    shell_langs = {"", "bash", "sh", "zsh", "shell", "console", "text"}
    py_langs = {"python", "py", "python3"}

    for md_path in md_files:
        rel = str(md_path.relative_to(repo_root))
        scanned_docs.append(rel)
        lines = md_path.read_text(encoding="utf-8", errors="ignore").splitlines()

        in_fence = False
        fence_lang = ""
        py_block_lines: list[tuple[int, str]] = []
        cmd_accum: list[tuple[int, str]] = []

        for lineno, line in enumerate(lines, 1):
            loc = f"{rel}:L{lineno}"
            stripped = line.strip()

            if stripped.startswith("```"):
                if not in_fence:
                    in_fence = True
                    fence_lang = stripped[3:].strip().split()[0].lower() if stripped[3:].strip() else ""
                    py_block_lines = []
                    cmd_accum = []
                else:
                    if cmd_accum:
                        _extract_cli_flags_from_command(cmd_accum, allowed_progs, pkg_module, rel, doc_flags)
                        cmd_accum = []
                    if fence_lang in py_langs and py_block_lines:
                        doc_py_calls.extend(_extract_python_calls(py_block_lines, rel))
                        py_block_lines = []
                    in_fence = False
                    fence_lang = ""
                continue

            if in_fence:
                if fence_lang in py_langs:
                    py_block_lines.append((lineno, line))
                elif fence_lang in shell_langs:
                    if stripped.endswith("\\"):
                        cmd_accum.append((lineno, line))
                    else:
                        cmd_accum.append((lineno, line))
                        _extract_cli_flags_from_command(cmd_accum, allowed_progs, pkg_module, rel, doc_flags)
                        cmd_accum = []
                continue

            # Outside code fences: extract backtick identifiers & package-scoped versions
            for m in BACKTICK_IDENT_RE.finditer(line):
                doc_symbols.setdefault(m.group(1), loc)

            # Check explicit `<pkg>==X.Y.Z` / `<pkg> (vX.Y.Z)` / `<pkg> vX.Y.Z`
            matched_pkg_spec = False
            for m in PKG_VERSION_SPEC_RE.finditer(line):
                matched_pkg_spec = True
                if _norm_pkg(m.group("pkg")) == pkg_name_norm:
                    doc_versions.append({"version": m.group("ver"), "location": loc, "line": stripped[:120]})

            # Check standalone `Version: X.Y.Z` or `Current version: vX.Y.Z` when no other package is named
            if not matched_pkg_spec:
                sm = STANDALONE_VERSION_RE.match(line)
                if sm:
                    doc_versions.append({"version": sm.group("ver"), "location": loc, "line": stripped[:120]})

        # Flush any unclosed code fence safely
        if cmd_accum:
            _extract_cli_flags_from_command(cmd_accum, allowed_progs, pkg_module, rel, doc_flags)
        if fence_lang in py_langs and py_block_lines:
            doc_py_calls.extend(_extract_python_calls(py_block_lines, rel))

    return {
        "scanned_docs": scanned_docs,
        "doc_flags": doc_flags,
        "doc_symbols": doc_symbols,
        "doc_versions": doc_versions,
        "doc_py_calls": doc_py_calls,
    }


def _read_doc_line(repo_root: Path, doc_location: str) -> str:
    """Return the exact raw line text at `rel/path.md:L<n>`, or '' if unavailable."""
    if ":L" not in doc_location:
        return ""
    rel, _, line_part = doc_location.rpartition(":L")
    try:
        lineno = int(line_part)
    except ValueError:
        return ""
    path = repo_root / rel
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1]
    return ""


def compute_drift(repo_root: Path) -> dict[str, Any]:
    """Cross-check Python AST against Markdown documentation deterministically."""
    repo_root = repo_root.resolve()
    meta = extract_pyproject_meta(repo_root)
    code = scan_python_ast(repo_root)
    cli_progs = set(meta.get("scripts", {}).keys()) | set(code.get("cli_progs") or [])
    docs = scan_markdown_docs(repo_root, cli_progs=cli_progs)

    findings: list[dict[str, Any]] = []
    exports_set = set(code["exports"])
    public_defs = code["public_defs"]
    func_sigs = code.get("function_signatures") or {}
    all_code_symbols = exports_set | set(public_defs.keys())
    doc_symbols = docs["doc_symbols"]

    default_doc = "README.md" if "README.md" in docs["scanned_docs"] else (
        docs["scanned_docs"][0] if docs["scanned_docs"] else "README.md"
    )

    # 1. UNDOCUMENTED_EXPORT: exported in __all__ but never mentioned in docs
    for sym in code["exports"]:
        if sym not in doc_symbols:
            findings.append(
                {
                    "kind": "UNDOCUMENTED_EXPORT",
                    "severity": "MEDIUM",
                    "symbol_or_flag": sym,
                    "source_location": public_defs.get(sym, "__init__.py"),
                    "doc_location": default_doc,
                    "evidence": f"Symbol `{sym}` is exported in `__all__` but absent from all Markdown docs.",
                    "suggested_fix": f"Document `{sym}` in {default_doc} public API section or remove from `__all__`.",
                }
            )

    # 2. PHANTOM_EXPORT: API symbol documented inside a Public API / Exports section but missing from AST
    for md_rel in docs["scanned_docs"]:
        md_text = (repo_root / md_rel).read_text(encoding="utf-8", errors="ignore")
        in_api_section = False
        in_fence = False
        for lineno, line in enumerate(md_text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            if line.startswith("#"):
                in_api_section = bool(API_SECTION_RE.match(line))
                continue
            if not in_api_section:
                continue
            for m in BACKTICK_IDENT_RE.finditer(line):
                sym = m.group(1)
                if sym.startswith("__") and sym.endswith("__"):
                    continue
                if sym in {"str", "int", "bool", "dict", "list", "None", "True", "False", "json", "bash", "python"}:
                    continue
                if sym not in all_code_symbols and ("_" in sym or (sym[0].isupper() and any(c.islower() for c in sym))):
                    findings.append(
                        {
                            "kind": "PHANTOM_EXPORT",
                            "severity": "CRITICAL",
                            "symbol_or_flag": sym,
                            "source_location": "src/ (not found in AST)",
                            "doc_location": f"{md_rel}:L{lineno}",
                            "evidence": f"Documented API symbol `{sym}` at {md_rel}:L{lineno} does not exist in Python AST.",
                            "suggested_fix": f"Remove or rename phantom symbol `{sym}` in {md_rel}:L{lineno} to match actual exports.",
                        }
                    )

    # 3. CLI_FLAG_DRIFT: flag documented on a target CLI invocation but absent from argparse/typer AST
    for flag, dloc in docs["doc_flags"].items():
        if flag not in code["cli_flags"]:
            findings.append(
                {
                    "kind": "CLI_FLAG_DRIFT",
                    "severity": "HIGH",
                    "symbol_or_flag": flag,
                    "source_location": "CLI parser (flag not registered)",
                    "doc_location": dloc,
                    "evidence": f"CLI flag `{flag}` is documented at {dloc} but not registered in any add_argument/option call.",
                    "suggested_fix": f"Implement `{flag}` in CLI parser or update {dloc} to use an implemented flag.",
                }
            )

    # 4. VERSION_MISMATCH: README/docs cite a different semver for THIS package than pyproject.toml
    pkg_ver = meta["version"]
    if pkg_ver and pkg_ver != "0.0.0":
        for dv in docs["doc_versions"]:
            if dv["version"] != pkg_ver:
                findings.append(
                    {
                        "kind": "VERSION_MISMATCH",
                        "severity": "HIGH",
                        "symbol_or_flag": f"v{dv['version']} != v{pkg_ver}",
                        "source_location": "pyproject.toml",
                        "doc_location": dv["location"],
                        "evidence": f"Docs at {dv['location']} state version {dv['version']} while pyproject.toml declares {pkg_ver}.",
                        "suggested_fix": f"Update version string at {dv['location']} from {dv['version']} to {pkg_ver}.",
                    }
                )

    # 5. SIGNATURE_DRIFT: Python call sites in Markdown code blocks mismatch ast.FunctionDef.args
    seen_sig_keys: set[tuple[str, str, str]] = set()
    for call in docs.get("doc_py_calls") or []:
        fname = call["func"]
        sig = func_sigs.get(fname)
        if not sig:
            continue
        loc = call["location"]
        all_pos = sig["posonly"] + sig["args"]
        valid_kw = set(sig["args"] + sig["kwonly"])

        # 5a. Unknown keyword argument
        if not sig["has_kwarg"]:
            for kw in call["keywords"]:
                if kw not in valid_kw:
                    key = (fname, f"unknown_kw:{kw}", loc)
                    if key not in seen_sig_keys:
                        seen_sig_keys.add(key)
                        findings.append(
                            {
                                "kind": "SIGNATURE_DRIFT",
                                "severity": "HIGH",
                                "symbol_or_flag": f"{fname}(..., {kw}=...)",
                                "source_location": sig["location"],
                                "doc_location": loc,
                                "evidence": (
                                    f"Documented call `{fname}(..., {kw}=...)` at {loc} passes unknown keyword "
                                    f"`{kw}` (valid params: {', '.join(sig['all_params']) or 'none'})."
                                ),
                                "suggested_fix": f"Update `{fname}()` call at {loc} to match `{sig['location']}` parameters.",
                            }
                        )

        # 5b. Too many positional arguments
        max_pos = sig["max_positional"]
        if max_pos is not None and call["pos_count"] > max_pos:
            key = (fname, f"too_many_pos:{call['pos_count']}", loc)
            if key not in seen_sig_keys:
                seen_sig_keys.add(key)
                findings.append(
                    {
                        "kind": "SIGNATURE_DRIFT",
                        "severity": "HIGH",
                        "symbol_or_flag": f"{fname}({call['pos_count']} positional args > {max_pos})",
                        "source_location": sig["location"],
                        "doc_location": loc,
                        "evidence": (
                            f"Documented call to `{fname}` at {loc} passes {call['pos_count']} positional "
                            f"arguments, but `{sig['location']}` accepts at most {max_pos}."
                        ),
                        "suggested_fix": f"Adjust positional arguments in `{fname}()` at {loc} to match `{sig['location']}`.",
                    }
                )

        # 5c. Missing required parameters (when neither *args nor **kwargs are unpacked)
        if not call["has_starargs"] and not call["has_kwargs"]:
            covered = set(all_pos[: call["pos_count"]]) | set(call["keywords"])
            missing = [p for p in sig["required"] if p not in covered]
            if missing:
                key = (fname, f"missing:{','.join(missing)}", loc)
                if key not in seen_sig_keys:
                    seen_sig_keys.add(key)
                    findings.append(
                        {
                            "kind": "SIGNATURE_DRIFT",
                            "severity": "HIGH",
                            "symbol_or_flag": f"{fname}(missing: {', '.join(missing)})",
                            "source_location": sig["location"],
                            "doc_location": loc,
                            "evidence": (
                                f"Documented call to `{fname}` at {loc} omits required parameter(s): "
                                f"{', '.join(missing)} (defined at {sig['location']})."
                            ),
                            "suggested_fix": f"Pass required parameter(s) `{', '.join(missing)}` in `{fname}()` at {loc}.",
                        }
                    )

    sev_weight = {"CRITICAL": 35, "HIGH": 25, "MEDIUM": 12, "LOW": 5}
    drift_score = min(100, sum(sev_weight.get(f["severity"], 10) for f in findings))

    doc_line_snippets: dict[str, str] = {}
    for f in findings:
        dloc = f.get("doc_location", "")
        if dloc and dloc not in doc_line_snippets:
            snippet = _read_doc_line(repo_root, dloc)
            if snippet:
                doc_line_snippets[dloc] = snippet

    return {
        "repo_name": meta["name"],
        "package_version": pkg_ver,
        "verdict": "DRIFT_DETECTED" if findings else "CLEAN",
        "drift_score": drift_score,
        "findings": findings,
        "checked_exports": code["exports"],
        "checked_cli_flags": sorted(code["cli_flags"].keys()),
        "checked_signatures": sorted(func_sigs.keys()),
        "scanned_files": code["scanned_files"],
        "scanned_docs": docs["scanned_docs"],
        "doc_line_snippets": doc_line_snippets,
    }


def scan_repository(repo_root: Path) -> dict[str, Any]:
    """Alias for compute_drift(repo_root) providing the full repository contract audit snapshot."""
    return compute_drift(repo_root)


def apply_confined_patch(repo_root: Path, relative_file: str, find_text: str, replace_text: str) -> dict[str, Any]:
    """Apply an exact, workspace-confined text patch to a Markdown file."""
    target = _ensure_within_root(repo_root, repo_root / relative_file)
    if not target.exists():
        raise FileNotFoundError(f"Target file does not exist: {relative_file}")
    if target.suffix.lower() not in {".md", ".txt", ".rst"}:
        raise PermissionError("SpecDrift patch tool only permits modifying documentation files (.md/.txt/.rst)")
    content = target.read_text(encoding="utf-8")
    count = content.count(find_text)
    if count != 1:
        raise ValueError(f"Expected exact 1 match for find_text in {relative_file}, found {count}")
    updated = content.replace(find_text, replace_text, 1)
    target.write_text(updated, encoding="utf-8")
    return {"ok": True, "file": relative_file, "bytes_before": len(content), "bytes_after": len(updated)}
