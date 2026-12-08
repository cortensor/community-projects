"""Deterministic Python AST & Markdown contract drift analyzer."""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path
from typing import Any


CLI_FLAG_RE = re.compile(r"(?<![A-Za-z0-9-])(--[a-z][a-z0-9-]{1,40})\b")
BACKTICK_IDENT_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{2,50})(?:\(\))?`")
VERSION_RE = re.compile(r"\b(?:v|version\s*[:=]?\s*|==)(\d+\.\d+\.\d+)\b", re.IGNORECASE)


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


def scan_python_ast(repo_root: Path) -> dict[str, Any]:
    """Extract __all__ exports, top-level public symbols, and argparse/typer CLI flags."""
    repo_root = repo_root.resolve()
    exports: list[str] = []
    public_defs: dict[str, str] = {}
    cli_flags: dict[str, str] = {}
    scanned_files: list[str] = []

    py_files = sorted(
        p
        for p in repo_root.rglob("*.py")
        if ".venv" not in p.parts
        and "__pycache__" not in p.parts
        and "tests" not in p.parts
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

            # Capture argparse add_argument("--flag") / click.option("--flag")
            if isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                elif isinstance(node.func, ast.Name):
                    func_name = node.func.id
                if func_name in {"add_argument", "option", "Option"}:
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            if arg.value.startswith("--"):
                                cli_flags.setdefault(arg.value, f"{rel}:L{node.lineno}")

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not node.name.startswith("_"):
                    public_defs.setdefault(node.name, f"{rel}:L{node.lineno}")

    return {
        "repo_root": str(repo_root),
        "scanned_files": scanned_files,
        "exports": sorted(exports),
        "public_defs": public_defs,
        "cli_flags": cli_flags,
    }


def scan_markdown_docs(repo_root: Path) -> dict[str, Any]:
    """Extract documented symbols, CLI flags, and version claims from Markdown files."""
    repo_root = repo_root.resolve()
    md_files = sorted(
        p
        for p in repo_root.rglob("*.md")
        if ".venv" not in p.parts and "node_modules" not in p.parts
    )
    doc_flags: dict[str, str] = {}
    doc_symbols: dict[str, str] = {}
    doc_versions: list[dict[str, str]] = []
    scanned_docs: list[str] = []

    for md_path in md_files:
        rel = str(md_path.relative_to(repo_root))
        scanned_docs.append(rel)
        lines = md_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for lineno, line in enumerate(lines, 1):
            loc = f"{rel}:L{lineno}"
            for m in CLI_FLAG_RE.finditer(line):
                flag = m.group(1)
                if flag not in {"--help", "--version"}:
                    doc_flags.setdefault(flag, loc)
            for m in BACKTICK_IDENT_RE.finditer(line):
                ident = m.group(1)
                doc_symbols.setdefault(ident, loc)
            for m in VERSION_RE.finditer(line):
                ver = m.group(1)
                # Only track package version mentions near package name or "version"
                if "version" in line.lower() or "==" in line or line.lstrip().startswith("#"):
                    doc_versions.append({"version": ver, "location": loc, "line": line.strip()[:120]})

    return {
        "scanned_docs": scanned_docs,
        "doc_flags": doc_flags,
        "doc_symbols": doc_symbols,
        "doc_versions": doc_versions,
    }


def compute_drift(repo_root: Path) -> dict[str, Any]:
    """Cross-check Python AST against Markdown documentation deterministically."""
    repo_root = repo_root.resolve()
    meta = extract_pyproject_meta(repo_root)
    code = scan_python_ast(repo_root)
    docs = scan_markdown_docs(repo_root)

    findings: list[dict[str, Any]] = []
    exports_set = set(code["exports"])
    public_defs = code["public_defs"]
    all_code_symbols = exports_set | set(public_defs.keys())
    doc_symbols = docs["doc_symbols"]

    # 1. UNDOCUMENTED_EXPORT: exported in __all__ but never mentioned in docs
    for sym in code["exports"]:
        if sym not in doc_symbols:
            findings.append(
                {
                    "kind": "UNDOCUMENTED_EXPORT",
                    "severity": "MEDIUM",
                    "symbol_or_flag": sym,
                    "source_location": public_defs.get(sym, "__init__.py"),
                    "doc_location": docs["scanned_docs"][0] if docs["scanned_docs"] else "README.md",
                    "evidence": f"Symbol `{sym}` is exported in `__all__` but absent from all Markdown docs.",
                    "suggested_fix": f"Document `{sym}` in README.md public API section or remove from `__all__`.",
                }
            )

    # 2. PHANTOM_EXPORT: CamelCase or snake_case API symbol documented in API section but missing from code
    for md_rel in docs["scanned_docs"]:
        md_text = (repo_root / md_rel).read_text(encoding="utf-8", errors="ignore")
        in_api_section = False
        for lineno, line in enumerate(md_text.splitlines(), 1):
            if line.startswith("#"):
                in_api_section = any(k in line.lower() for k in ("api", "export", "symbol", "sdk", "contract"))
                continue
            if not in_api_section:
                continue
            for m in BACKTICK_IDENT_RE.finditer(line):
                sym = m.group(1)
                # Filter out common keywords/types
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

    # 3. CLI_FLAG_DRIFT: flag documented in README/docs but absent from argparse/typer AST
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

    # 4. VERSION_MISMATCH: README/docs cite a different semver for this package than pyproject.toml
    pkg_ver = meta["version"]
    pkg_name = meta["name"].lower()
    if pkg_ver and pkg_ver != "0.0.0":
        for dv in docs["doc_versions"]:
            line_low = dv["line"].lower()
            if (pkg_name in line_low or "current version" in line_low or "release" in line_low) and dv["version"] != pkg_ver:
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

    sev_weight = {"CRITICAL": 35, "HIGH": 25, "MEDIUM": 12, "LOW": 5}
    drift_score = min(100, sum(sev_weight.get(f["severity"], 10) for f in findings))

    return {
        "repo_name": meta["name"],
        "package_version": pkg_ver,
        "verdict": "DRIFT_DETECTED" if findings else "CLEAN",
        "drift_score": drift_score,
        "findings": findings,
        "checked_exports": code["exports"],
        "checked_cli_flags": sorted(code["cli_flags"].keys()),
        "scanned_files": code["scanned_files"],
        "scanned_docs": docs["scanned_docs"],
    }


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
