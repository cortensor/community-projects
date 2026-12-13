"""Tools exposed to the MinionTest agents, plus deterministic helpers.

Safety rules enforced here (not trusted to the model):
- files can only be read inside the project folder;
- tests can only be written as tests/test_*.py, and only after human approval
  (a bare @tool is treated by OpenMinion as a write that needs confirmation);
- a test replacement must still parse as Python;
- a documented exception that the code does not raise is a source bug (decided from
  pytest's "DID NOT RAISE" and the docstring, not by the model);
- tool results stay under the SDK's 1200-char cut (finding F12).
"""

import ast
import importlib.machinery
import importlib.util
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

from openminion import tool

PROJECT_ROOT = Path.cwd().resolve()
TESTS_DIR = PROJECT_ROOT / "tests"
MAX_OUTPUT_CHARS = 20000
MAX_TOOL_RESULT_CHARS = 1150  # SDK cuts each tool result string at 1200 chars (F12)


def _inside_project(path: str) -> Path:
    resolved = (PROJECT_ROOT / path).resolve()
    if not resolved.is_relative_to(PROJECT_ROOT):
        raise ValueError(f"path outside project: {path}")
    return resolved


def extract_spec_entries(source: str) -> dict[str, str]:
    """{function name: signature + docstring} for public functions (no implementation)."""
    entries: dict[str, str] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
            header = ast.unparse(node).splitlines()[0]
            doc = ast.get_docstring(node) or "(no docstring)"
            entries[node.name] = header + '\n    """' + doc + '"""'
    return entries


def extract_call_deps(source: str) -> dict[str, set[str]]:
    """{public function: public functions it calls}. Lets a test's spec include helpers it relies on."""
    tree = ast.parse(source)
    public = {
        n.name
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")
    }
    deps: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in public:
            deps[node.name] = {
                c.func.id
                for c in ast.walk(node)
                if isinstance(c, ast.Call)
                and isinstance(c.func, ast.Name)
                and c.func.id in public
                and c.func.id != node.name
            }
    return deps


_LITERAL = r"""(?:'[^']*'|"[^"]*"|-?\d+(?:\.\d+)?|True|False|None)"""
_EXAMPLE = re.compile(rf"({_LITERAL})\s*->\s*({_LITERAL})")


def extract_examples(source: str) -> list[tuple[str, Any, Any]]:
    """Docstring examples written as `input -> output` for one-argument functions.

    Returns [(function, input, expected)]. These are the most explicit part of a spec.
    """
    examples: list[tuple[str, Any, Any]] = []
    for node in ast.parse(source).body:
        if not isinstance(node, ast.FunctionDef) or len(node.args.args) != 1:
            continue
        for raw_in, raw_out in _EXAMPLE.findall(ast.get_docstring(node) or ""):
            try:
                examples.append(
                    (node.name, ast.literal_eval(raw_in), ast.literal_eval(raw_out))
                )
            except (ValueError, SyntaxError):
                continue
    return examples


def asserted_values(test_src: str, function: str) -> dict[Any, Any]:
    """{input: expected} for `assert function(<literal>) == <literal>` in a test."""
    found: dict[Any, Any] = {}
    try:
        tree = ast.parse(textwrap.dedent(test_src))
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Compare) and len(node.ops) == 1):
            continue
        if not isinstance(node.ops[0], ast.Eq):
            continue
        call, other = node.left, node.comparators[0]
        if not isinstance(call, ast.Call):
            call, other = other, call
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == function
            and len(call.args) == 1
        ):
            try:
                found[ast.literal_eval(call.args[0])] = ast.literal_eval(other)
            except (ValueError, SyntaxError):
                continue
    return found


def changes_documented_example(
    old_src: str, new_src: str, examples: list[tuple[str, Any, Any]]
) -> tuple[str, Any, Any] | None:
    """The docstring example an edit would break: asserted before, changed after."""
    for function, given, expected in examples:
        before = asserted_values(old_src, function)
        after = asserted_values(new_src, function)
        if before.get(given) == expected and after.get(given, expected) != expected:
            return function, given, expected
    return None


_DID_NOT_RAISE = re.compile(r"DID NOT RAISE (?:<class '(?:\w+\.)*(\w+)'>|(\w+))")


def _raises_target(item: ast.withitem) -> str | None:
    """'ValueError' for `pytest.raises(ValueError, ...)`, else None."""
    call = item.context_expr
    if not (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "raises"
        and call.args
    ):
        return None
    target = call.args[0]
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return None


def documented_raise_missing(
    test_src: str, failure: str, spec_entries: dict[str, str]
) -> tuple[str, str, str] | None:
    """(function, exception, docstring sentence) when pytest reports DID NOT RAISE for an
    exception the function's docstring documents ("Raises ValueError ...").

    Deterministic facts only: pytest's own failure text, the test's AST and the docstring.
    Applies only when the `pytest.raises` block calls exactly one public function, so the
    failing call is unambiguous. It trusts the test's choice of input, which the benchmark
    oracle measures.
    """
    match = _DID_NOT_RAISE.search(failure)
    if match is None:
        return None
    exception = match.group(1) or match.group(2)
    try:
        tree = ast.parse(textwrap.dedent(test_src))
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        if not any(_raises_target(item) == exception for item in node.items):
            continue
        called = {
            call.func.id
            for stmt in node.body
            for call in ast.walk(stmt)
            if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id in spec_entries
        }
        if len(called) != 1:
            continue
        function = called.pop()
        doc = " ".join(spec_entries[function].split())
        # sentences end at '.', '!' or '?' followed by a space, so '0..100' stays whole
        rule = re.compile(rf"\braises? {re.escape(exception)}\b", re.I)
        for sentence in re.split(r"(?<=[.!?])\s+", doc):
            if rule.search(sentence):
                return function, exception, sentence.strip(' "')
    return None


def extract_spec(source: str) -> str:
    """The module spec: module docstring + every public signature and docstring."""
    module_doc = ast.get_docstring(ast.parse(source))
    parts = ['"""' + module_doc + '"""'] if module_doc else []
    parts.extend(extract_spec_entries(source).values())
    return "\n\n".join(parts)


@tool(min_scope="READ_ONLY", idempotent=True)
def read_spec(path: str) -> str:
    """Read the SPEC of a Python module: public function signatures and docstrings, no implementation."""
    spec = extract_spec(_inside_project(path).read_text(encoding="utf-8"))
    return spec[:MAX_TOOL_RESULT_CHARS]


@tool
def write_test_file(filename: str, content: str) -> str:
    """Create or overwrite a pytest file inside tests/. filename must look like test_<name>.py."""
    name = Path(filename).name
    if not (name.startswith("test_") and name.endswith(".py")):
        raise ValueError("filename must look like test_<name>.py")
    TESTS_DIR.mkdir(exist_ok=True)
    target = TESTS_DIR / name
    target.write_text(content, encoding="utf-8")
    return f"wrote tests/{name} ({len(content.splitlines())} lines)"


def _find_function(tree: ast.AST, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def function_source(path: Path, name: str) -> str | None:
    """Source of a top-level test function or a method inside a test class."""
    text = path.read_text(encoding="utf-8")
    node = _find_function(ast.parse(text), name)
    return ast.get_source_segment(text, node) if node else None


def replace_function(path: Path, name: str, new_source: str) -> str:
    """Swap one function definition for new_source; refuses results that do not parse."""
    text = path.read_text(encoding="utf-8")
    target = _find_function(ast.parse(text), name)
    if target is None or target.end_lineno is None:
        return f"error: no function named {name}"
    lines = text.splitlines()
    start = min([target.lineno] + [d.lineno for d in target.decorator_list]) - 1
    indent = " " * target.col_offset
    body = textwrap.dedent(new_source).strip("\n").splitlines()
    body = [indent + line if line.strip() else "" for line in body]
    candidate = "\n".join(lines[:start] + body + lines[target.end_lineno :]) + "\n"
    try:
        ast.parse(candidate)
    except SyntaxError as exc:
        return f"error: replacement does not parse: {exc}"
    path.write_text(candidate, encoding="utf-8")
    return f"replaced {name}"


def _module_resolves(name: str, root: Path) -> bool:
    """Find a module without importing it: the project root first, then the installed environment."""
    parts = name.split(".")
    spec = importlib.machinery.PathFinder.find_spec(parts[0], [str(root)])
    if spec is None:
        spec = importlib.util.find_spec(parts[0])
    for depth in range(1, len(parts)):
        if spec is None:
            return False
        locations = spec.submodule_search_locations
        # e.g. os.path: an attribute of a plain module, not checkable here
        if locations is None:
            return True
        spec = importlib.machinery.PathFinder.find_spec(
            ".".join(parts[: depth + 1]), list(locations)
        )
    return spec is not None


def unresolved_imports(source: str, root: Path = PROJECT_ROOT) -> list[str]:
    """Absolute imports in source whose module cannot be found (nothing is imported or run)."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return []
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.append(node.module)
    missing: list[str] = []
    for name in names:
        if name not in missing and not _module_resolves(name, root):
            missing.append(name)
    return missing


def pytest_run(filename: str) -> str:
    """Run pytest on tests/<filename>; return exit code + output. Not an agent tool."""
    name = Path(filename).name
    target = TESTS_DIR / name
    if not target.exists():
        return f"tests/{name} does not exist yet"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(target),
            "-q",
            "--tb=short",
            "--no-header",
            "-rf",
            "-p",
            "no:cacheprovider",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    output = (proc.stdout + proc.stderr).strip()
    if len(output) > MAX_OUTPUT_CHARS:
        output = "...(truncated)...\n" + output[-MAX_OUTPUT_CHARS:]
    return f"exit_code={proc.returncode}\n{output}"
